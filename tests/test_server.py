#!/usr/bin/env python3
"""Tests for guikit-todo's JSON API and static serving (stdlib unittest, no deps)."""

import datetime
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "todos.json")
        server.Handler.store = server.Store(self.data)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"null")
            finally:
                e.close()

    def test_empty_then_crud(self):
        self.assertEqual(self.call("GET", "/api/todos"), (200, []))
        status, todo = self.call("POST", "/api/todos", {"text": "  milk  "})
        self.assertEqual(status, 201)
        self.assertEqual(todo["text"], "milk")
        self.assertFalse(todo["done"])
        tid = todo["id"]

        status, updated = self.call("PATCH", "/api/todos/" + tid, {"done": True})
        self.assertEqual((status, updated["done"]), (200, True))

        status, body = self.call("DELETE", "/api/todos/" + tid)
        self.assertEqual((status, body), (200, {"deleted": True}))
        self.assertEqual(self.call("GET", "/api/todos"), (200, []))

    def test_validation_and_missing(self):
        self.assertEqual(self.call("POST", "/api/todos", {"text": "   "})[0], 400)
        self.assertEqual(
            self.call("PATCH", "/api/todos/doesnotexist", {"done": True})[0], 404
        )
        self.assertEqual(self.call("DELETE", "/api/todos/doesnotexist")[0], 404)

    def test_dates(self):
        status, todo = self.call(
            "POST",
            "/api/todos",
            {
                "text": "dated",
                "do": "2026-12-11",
                "due": "2026-12-15",
                "expire": False,
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual((todo["do"], todo["due"]), ("2026-12-11", "2026-12-15"))

        status, updated = self.call(
            "PATCH", "/api/todos/" + todo["id"], {"do": None, "due": "2027-01-02"}
        )
        self.assertEqual(
            (status, updated["do"], updated["due"]), (200, None, "2027-01-02")
        )

        status, renamed = self.call(
            "PATCH", "/api/todos/" + todo["id"], {"text": "renamed"}
        )
        self.assertEqual((status, renamed["text"]), (200, "renamed"))

        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "due": "tomorrow"})[0], 400
        )
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "due": "2026-13-40"})[0], 400
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + todo["id"], {"due": "nope"})[0], 400
        )

    def test_expires_by_default(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        status, todo = self.call(
            "POST", "/api/todos", {"text": "expired", "due": yesterday}
        )
        self.assertEqual(status, 201)
        self.assertTrue(todo["expire"])
        self.assertEqual(self.call("GET", "/api/todos"), (200, []))

    def test_unchecked_keeps_past_task(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        self.call(
            "POST",
            "/api/todos",
            {"text": "kept", "due": yesterday, "expire": False},
        )
        status, items = self.call("GET", "/api/todos")
        self.assertEqual([t["text"] for t in items], ["kept"])

    def test_done_task_does_not_expire(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        _, todo = self.call("POST", "/api/todos", {"text": "done", "due": yesterday})
        self.call("PATCH", "/api/todos/" + todo["id"], {"done": True})
        status, items = self.call("GET", "/api/todos")
        self.assertEqual([t["text"] for t in items], ["done"])

    def test_subtask_of_another_task(self):
        _, parent = self.call("POST", "/api/todos", {"text": "parent"})
        status, child = self.call(
            "POST", "/api/todos", {"text": "child", "parent": parent["id"]}
        )
        self.assertEqual((status, child["parent"]), (201, parent["id"]))

        status, renamed = self.call(
            "PATCH", "/api/todos/" + child["id"], {"parent": None}
        )
        self.assertEqual((status, renamed["parent"]), (200, None))

    def test_subtask_rejects_missing_self_and_cycle(self):
        _, a = self.call("POST", "/api/todos", {"text": "a"})
        _, b = self.call("POST", "/api/todos", {"text": "b", "parent": a["id"]})
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "parent": "missing"})[0], 400
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + a["id"], {"parent": a["id"]})[0], 400
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + a["id"], {"parent": b["id"]})[0], 400
        )

    def test_dependency_blocks_checkoff_until_done(self):
        _, dep = self.call("POST", "/api/todos", {"text": "first"})
        _, t = self.call(
            "POST", "/api/todos", {"text": "second", "depends_on": dep["id"]}
        )
        self.assertEqual(t["depends_on"], dep["id"])
        # cannot check off while dependency is unchecked
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 400
        )
        # can check off after dependency is checked off
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + dep["id"], {"done": True})[0], 200
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 200
        )
        # can uncheck itself; dependency state doesn't block unchecking
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + dep["id"], {"done": False})[0], 200
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": False})[0], 200
        )

    def test_dependency_rejects_missing_self_and_cycle(self):
        _, a = self.call("POST", "/api/todos", {"text": "a"})
        _, b = self.call("POST", "/api/todos", {"text": "b", "depends_on": a["id"]})
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "depends_on": "missing"})[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + a["id"], {"depends_on": a["id"]})[0], 400
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + a["id"], {"depends_on": b["id"]})[0], 400
        )

    def test_persists_to_disk(self):
        self.call("POST", "/api/todos", {"text": "persisted"})
        with open(self.data, encoding="utf-8") as f:
            self.assertEqual(json.load(f)[0]["text"], "persisted")
        self.assertEqual(server.Store(self.data).all()[0]["text"], "persisted")

    def test_index_served(self):
        with urllib.request.urlopen(self.base + "/") as r:
            html = r.read().decode()
        self.assertEqual(r.status, 200)
        self.assertIn('id="list"', html)
        self.assertIn("/guikit.css", html)


if __name__ == "__main__":
    unittest.main()
