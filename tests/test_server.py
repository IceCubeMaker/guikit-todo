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

    def test_unchecked_rolls_past_task_forward_to_today(self):
        today = datetime.date.today()
        yesterday = (today - datetime.timedelta(days=1)).isoformat()
        self.call(
            "POST",
            "/api/todos",
            {"text": "kept", "due": yesterday, "expire": False},
        )
        status, items = self.call("GET", "/api/todos")
        kept = [t for t in items if t["text"] == "kept"][0]
        self.assertEqual(kept["due"], today.isoformat())
        # with both dates, the do->due gap is preserved while rolling forward
        self.call(
            "POST",
            "/api/todos",
            {
                "text": "gap",
                "do": (today - datetime.timedelta(days=3)).isoformat(),
                "due": (today - datetime.timedelta(days=1)).isoformat(),
                "expire": False,
            },
        )
        _, items = self.call("GET", "/api/todos")
        gap = [t for t in items if t["text"] == "gap"][0]
        self.assertEqual(gap["due"], today.isoformat())
        self.assertEqual(gap["do"], (today - datetime.timedelta(days=2)).isoformat())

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

    def test_repeat_days_validation_and_habits_do_not_expire(self):
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "repeat_days": 0})[0], 400
        )
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "repeat_days": -1})[0], 400
        )
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "repeat_days": 1.5})[0], 400
        )
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "repeat_days": "nope"})[0],
            400,
        )
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        _, habit = self.call(
            "POST",
            "/api/todos",
            {"text": "water plants", "do": yesterday, "repeat_days": 7},
        )
        self.assertEqual(habit["repeat_days"], 7)
        self.assertNotIn("repeat_from_completion", habit)
        status, items = self.call("GET", "/api/todos")
        self.assertEqual([t["text"] for t in items], ["water plants"])

    def test_habit_checkoff_reschedules_interval(self):
        today = datetime.date.today()
        _, t = self.call(
            "POST",
            "/api/todos",
            {"text": "habit", "do": today.isoformat(), "repeat_days": 3},
        )
        # checkoff on its day advances one interval; never `done`
        status, u1 = self.call("PATCH", "/api/todos/" + t["id"], {"done": True})
        self.assertEqual(status, 200)
        self.assertFalse(u1["done"])
        self.assertEqual(u1["do"], (today + datetime.timedelta(days=3)).isoformat())
        # and it cannot be checked off again in advance
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 400
        )

    def test_habit_checkoff_reschedules_due_else_do_and_defaults_to_today(self):
        today = datetime.date.today().isoformat()
        _, due_task = self.call(
            "POST",
            "/api/todos",
            {
                "text": "due habit",
                "do": "2026-01-01",
                "due": today,
                "repeat_days": 5,
            },
        )
        _, u = self.call("PATCH", "/api/todos/" + due_task["id"], {"done": True})
        self.assertEqual(u["do"], "2026-01-01")  # untouched
        self.assertEqual(
            u["due"],
            (datetime.date.today() + datetime.timedelta(days=5)).isoformat(),
        )

        _, no_date = self.call(
            "POST", "/api/todos", {"text": "no date", "repeat_days": 2}
        )
        _, v = self.call("PATCH", "/api/todos/" + no_date["id"], {"done": True})
        self.assertEqual(
            v["do"], (datetime.date.today() + datetime.timedelta(days=2)).isoformat()
        )

    def test_habit_checkoff_anchors_from_scheduled_day(self):
        today = datetime.date.today()
        start = today.isoformat()
        _, scheduled = self.call(
            "POST",
            "/api/todos",
            {"text": "scheduled", "do": start, "repeat_days": 4},
        )
        _, u1 = self.call("PATCH", "/api/todos/" + scheduled["id"], {"done": True})
        # advance from the currently scheduled day by one interval
        self.assertEqual(u1["do"], (today + datetime.timedelta(days=4)).isoformat())
        # next occurrence is in the future: no checkoff in advance by default
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + scheduled["id"], {"done": True})[0],
            400,
        )

        # legacy repeat_from_completion is ignored (field retired): the
        # anchor is still the scheduled day, even when it is in the past
        _, overdue = self.call(
            "POST",
            "/api/todos",
            {
                "text": "overdue legacy",
                "do": (today - datetime.timedelta(days=10)).isoformat(),
                "repeat_days": 4,
                "repeat_from_completion": True,
            },
        )
        self.assertNotIn("repeat_from_completion", overdue)
        _, w1 = self.call("PATCH", "/api/todos/" + overdue["id"], {"done": True})
        self.assertEqual(w1["do"], (today - datetime.timedelta(days=6)).isoformat())
        # ...and the next read rolls it forward in whole intervals, so
        # missed occurrences never pile up as a backlog
        _, items = self.call("GET", "/api/todos")
        rolled = next(t for t in items if t["id"] == overdue["id"])
        self.assertEqual(rolled["do"], (today + datetime.timedelta(days=2)).isoformat())

    def test_auto_reschedule_if_expired(self):
        today = datetime.date.today()
        # daily habit scheduled 3 days ago
        start = (today - datetime.timedelta(days=3)).isoformat()
        _, habit = self.call(
            "POST",
            "/api/todos",
            {"text": "daily", "do": start, "repeat_days": 1, "auto_reschedule": True},
        )
        self.assertTrue(habit["auto_reschedule"])
        status, items = self.call("GET", "/api/todos")
        d = {t["text"]: t for t in items}
        self.assertEqual(d["daily"]["do"], today.isoformat())
        self.assertFalse(d["daily"]["done"])

    def test_auto_reschedule_rolls_forward_whole_intervals(self):
        today = datetime.date.today()
        start = (today - datetime.timedelta(days=10)).isoformat()
        self.call(
            "POST",
            "/api/todos",
            {
                "text": "weekly",
                "do": start,
                "repeat_days": 3,
                "auto_reschedule": True,
            },
        )
        _, items = self.call("GET", "/api/todos")
        t = [x for x in items if x["text"] == "weekly"][0]
        scheduled = datetime.date.fromisoformat(start)
        k = 1
        target = scheduled + datetime.timedelta(days=3)
        while target < today:
            k += 1
            target = scheduled + datetime.timedelta(days=3 * k)
        self.assertEqual(t.do if hasattr(t, "do") else t["do"], target.isoformat())
        # habits always roll forward when expired, auto flag or not
        _, keep = self.call(
            "POST",
            "/api/todos",
            {"text": "also rolls", "do": start, "repeat_days": 3},
        )
        _, items = self.call("GET", "/api/todos")
        kt = [x for x in items if x["text"] == "also rolls"][0]
        self.assertEqual(kt["do"], target.isoformat())

    def test_habits_always_auto_reschedule_when_expired(self):
        today = datetime.date.today()
        for text, extra in (
            ("daily", {}),
            ("daily legacy flag", {"repeat_from_completion": True}),
        ):
            _, habit = self.call(
                "POST",
                "/api/todos",
                {
                    "text": text,
                    "do": (today - datetime.timedelta(days=3)).isoformat(),
                    "repeat_days": 1,
                    **extra,
                },
            )
            _, items = self.call("GET", "/api/todos")
            h = next(t for t in items if t["id"] == habit["id"])
            self.assertEqual(h["do"], today.isoformat())
            self.assertNotIn("habit_strength", h)

    def test_unscheduled_tasks_deleted_after_7_days(self):
        _, t = self.call("POST", "/api/todos", {"text": "inbox item"})
        self.assertIsNone(t["do"])
        self.assertIsNone(t["due"])
        self.assertGreater(t["unscheduled_since"], 0)

        store = server.Handler.store
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["unscheduled_since"] = (
                datetime.datetime.now().timestamp() - 7 * 86400 - 1
            )
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertEqual([x["text"] for x in items if x["id"] == t["id"]], [])
        self.assertNotIn(t["id"], [x["id"] for x in items])

    def test_unscheduled_after_7_days_boundary_and_scheduled_tasks_kept(self):
        _, t = self.call("POST", "/api/todos", {"text": "fresh inbox"})
        store = server.Handler.store
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["unscheduled_since"] = (
                datetime.datetime.now().timestamp() - 7 * 86400 + 30
            )
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertIn(t["id"], [x["id"] for x in items])

        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        _, scheduled = self.call(
            "POST", "/api/todos", {"text": "scheduled", "do": tomorrow}
        )
        with store.lock:
            item = next(x for x in store.items if x["id"] == scheduled["id"])
            item["unscheduled_since"] = 1  # stale; irrelevant while scheduled
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertIn(scheduled["id"], [x["id"] for x in items])

    def test_unscheduled_clock_restarts_when_date_cleared_and_cleared_when_set(self):
        today = datetime.date.today().isoformat()
        _, t = self.call("POST", "/api/todos", {"text": "x", "do": today})
        self.assertIsNone(t["unscheduled_since"])

        store = server.Handler.store
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["unscheduled_since"] = 1
            store._save()
        _, scheduled = self.call("PATCH", "/api/todos/" + t["id"], {"do": today})
        self.assertIsNone(scheduled["unscheduled_since"])

        _, cleared = self.call("PATCH", "/api/todos/" + t["id"], {"do": None})
        self.assertGreater(cleared["unscheduled_since"], 1)
        self.assertIsNone(cleared["due"])
        # cleared recently: not immediately deleted even if created long ago
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["created"] = 1
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertIn(t["id"], [x["id"] for x in items])

    def test_start_date_blocks_checkoff_until_start(self):
        today = datetime.date.today()
        start = today + datetime.timedelta(days=2)
        _, t = self.call("POST", "/api/todos", {"text": "x"})
        self.assertIsNone(t["start"])
        _, t = self.call("PATCH", "/api/todos/" + t["id"], {"start": start.isoformat()})
        self.assertEqual(t["start"], start.isoformat())
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 400
        )
        _, ok = self.call(
            "PATCH",
            "/api/todos/" + t["id"],
            {"start": today.isoformat(), "done": True},
        )
        self.assertTrue(ok["done"])
        # can uncheck even if start is in the future
        self.call("PATCH", "/api/todos/" + t["id"], {"done": False})
        _, blocked = self.call(
            "PATCH", "/api/todos/" + t["id"], {"start": start.isoformat()}
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 400
        )
        # clearing start allows checkoff
        _, unblocked = self.call("PATCH", "/api/todos/" + t["id"], {"start": None})
        self.assertIsNone(unblocked["start"])
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"done": True})[0], 200
        )
        # invalid start rejected
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + t["id"], {"start": "nope"})[0], 400
        )

    def test_habit_cannot_check_off_in_advance(self):
        today = datetime.date.today()
        tomorrow = (today + datetime.timedelta(days=1)).isoformat()
        _, habit = self.call(
            "POST",
            "/api/todos",
            {"text": "habit", "do": tomorrow, "repeat_days": 3},
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + habit["id"], {"done": True})[0], 400
        )
        # with Can check off in advance on, it advances from the scheduled day
        _, allowed = self.call(
            "PATCH", "/api/todos/" + habit["id"], {"allow_in_advance": True}
        )
        self.assertTrue(allowed["allow_in_advance"])
        _, advanced = self.call("PATCH", "/api/todos/" + habit["id"], {"done": True})
        self.assertFalse(advanced["done"])
        self.assertEqual(
            advanced["do"], (today + datetime.timedelta(days=4)).isoformat()
        )
        # turning it back off blocks advance checkoffs again
        self.call("PATCH", "/api/todos/" + habit["id"], {"allow_in_advance": False})
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + habit["id"], {"done": True})[0], 400
        )
        # on the scheduled day it works and advances one interval
        self.call("PATCH", "/api/todos/" + habit["id"], {"do": today.isoformat()})
        _, checked = self.call("PATCH", "/api/todos/" + habit["id"], {"done": True})
        self.assertFalse(checked["done"])
        self.assertEqual(
            checked["do"], (today + datetime.timedelta(days=3)).isoformat()
        )

    def test_events_create_validate_and_persist(self):
        today = datetime.date.today().isoformat()
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        status, event = self.call(
            "POST",
            "/api/todos",
            {
                "text": "Dentist",
                "kind": "event",
                "event_date": tomorrow,
                "start_time": "14:00",
                "end_time": "15:00",
                "location": "  Clinic  ",
                "notes": "  Bring card  ",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(event["kind"], "event")
        self.assertEqual(event["event_date"], tomorrow)
        self.assertEqual(event["end_date"], tomorrow)
        self.assertEqual(event["start_time"], "14:00")
        self.assertEqual(event["end_time"], "15:00")
        self.assertEqual(event["location"], "Clinic")
        self.assertEqual(event["notes"], "Bring card")
        self.assertFalse(event["done"])
        self.assertIsNone(event["do"])
        self.assertIsNone(event["due"])
        self.assertIsNone(event["parent"])
        self.assertIsNone(event["depends_on"])
        self.assertIsNone(event["repeat_days"])

        # all-day + multi-day
        _, holiday = self.call(
            "POST",
            "/api/todos",
            {
                "text": "Holiday",
                "kind": "event",
                "event_date": today,
                "end_date": (
                    datetime.date.today() + datetime.timedelta(days=2)
                ).isoformat(),
            },
        )
        self.assertIsNone(holiday["start_time"])
        self.assertEqual(
            holiday["end_date"],
            (datetime.date.today() + datetime.timedelta(days=2)).isoformat(),
        )

        # validation
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "kind": "event"})[0], 400
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {"text": "x", "kind": "event", "event_date": "nope"},
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {"text": "x", "kind": "banana", "event_date": today},
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {
                    "text": "x",
                    "kind": "event",
                    "event_date": today,
                    "start_time": "25:00",
                },
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {
                    "text": "x",
                    "kind": "event",
                    "event_date": tomorrow,
                    "end_date": today,
                },
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {
                    "text": "x",
                    "kind": "event",
                    "event_date": today,
                    "start_time": "15:00",
                    "end_time": "14:00",
                },
            )[0],
            400,
        )

        # persisted, and ordinary tasks default to kind=task with empty event fields
        reloaded = server.Store(self.data).all()
        self.assertEqual(len(reloaded), 2)
        _, task = self.call("POST", "/api/todos", {"text": "ordinary"})
        self.assertEqual(task["kind"], "task")
        self.assertIsNone(task["event_date"])
        self.assertEqual(task["location"], "")
        self.assertEqual(task["notes"], "")

    def test_events_do_not_expire_or_get_checked_off(self):
        yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        _, event = self.call(
            "POST",
            "/api/todos",
            {"text": "past event", "kind": "event", "event_date": yesterday},
        )
        status, items = self.call("GET", "/api/todos")
        self.assertEqual([t["text"] for t in items], ["past event"])
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + event["id"], {"done": True})[0], 400
        )
        _, after = self.call("GET", "/api/todos/" + event["id"])
        self.assertFalse(after["done"])

    def test_event_task_transitions_and_link_rules(self):
        today = datetime.date.today().isoformat()
        _, event = self.call(
            "POST",
            "/api/todos",
            {
                "text": "meeting",
                "kind": "event",
                "event_date": today,
                "start_time": "10:00",
                "location": "Office",
            },
        )
        _, task = self.call("POST", "/api/todos", {"text": "prep", "do": today})
        # tasks cannot be subtasks of / depend on events
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"parent": event["id"]})[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"depends_on": event["id"]})[
                0
            ],
            400,
        )
        # events cannot be subtasks / depend on tasks
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + event["id"], {"parent": task["id"]})[0],
            400,
        )
        # event -> task clears event fields
        status, converted = self.call(
            "PATCH", "/api/todos/" + event["id"], {"kind": "task", "text": "follow up"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(converted["kind"], "task")
        self.assertIsNone(converted["event_date"])
        self.assertIsNone(converted["start_time"])
        self.assertEqual(converted["location"], "")
        # task -> event requires a date and clears task scheduling
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"kind": "event"})[0], 400
        )
        status, as_event = self.call(
            "PATCH",
            "/api/todos/" + task["id"],
            {"kind": "event", "event_date": today},
        )
        self.assertEqual(status, 200)
        self.assertEqual(as_event["kind"], "event")
        self.assertIsNone(as_event["do"])
        self.assertIsNone(as_event["due"])
        self.assertIsNone(as_event["unscheduled_since"])

    def test_habits_are_their_own_kind(self):
        today = datetime.date.today().isoformat()
        status, habit = self.call(
            "POST",
            "/api/todos",
            {"text": "gym", "kind": "habit", "do": today, "repeat_days": 2},
        )
        self.assertEqual(status, 201)
        self.assertEqual(habit["kind"], "habit")
        self.assertEqual(habit["repeat_days"], 2)
        self.assertIsNone(habit["event_date"])
        self.assertIsNone(habit["parent"])

        # habit requires a repeat interval; plain tasks must not carry one
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "kind": "habit"})[0], 400
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {"text": "x", "kind": "task", "repeat_days": 3},
            )[0],
            400,
        )
        # omitting kind with repeat_days implies a habit (back-compat)
        _, implied = self.call(
            "POST", "/api/todos", {"text": "old style", "repeat_days": 3}
        )
        self.assertEqual(implied["kind"], "habit")

        # habits cannot be subtasks/dependencies or link targets
        _, task = self.call("POST", "/api/todos", {"text": "plain", "do": today})
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + habit["id"], {"parent": task["id"]})[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"parent": habit["id"]})[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"depends_on": habit["id"]})[
                0
            ],
            400,
        )

    def test_habit_kind_transitions(self):
        today = datetime.date.today().isoformat()
        _, task = self.call("POST", "/api/todos", {"text": "x", "do": today})
        # task -> habit without repeat is rejected
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"kind": "habit"})[0],
            400,
        )
        status, habit = self.call(
            "PATCH",
            "/api/todos/" + task["id"],
            {"kind": "habit", "repeat_days": 4},
        )
        self.assertEqual(status, 200)
        self.assertEqual(habit["kind"], "habit")
        self.assertEqual(habit["do"], today)
        # habit -> task clears the interval
        status, back = self.call(
            "PATCH", "/api/todos/" + habit["id"], {"kind": "task", "repeat_days": None}
        )
        self.assertEqual(
            (status, back["kind"], back["repeat_days"]), (200, "task", None)
        )
        # habit -> event clears habit fields
        _, habit2 = self.call(
            "POST",
            "/api/todos",
            {"text": "y", "kind": "habit", "do": today, "repeat_days": 1},
        )
        status, ev = self.call(
            "PATCH",
            "/api/todos/" + habit2["id"],
            {"kind": "event", "event_date": today},
        )
        self.assertEqual((status, ev["kind"], ev["repeat_days"]), (200, "event", None))

    def test_legacy_repeat_tasks_migrate_to_habits_on_load(self):
        legacy = [
            {
                "id": "aaaaaaaaaaaa",
                "text": "old habit",
                "done": False,
                "created": 1700000000,
                "do": "2026-12-10",
                "due": None,
                "start": None,
                "repeat_days": 7,
            },
            {
                "id": "bbbbbbbbbbbb",
                "text": "child of habit",
                "done": False,
                "created": 1700000001,
                "do": "2027-01-01",
                "due": None,
                "parent": "aaaaaaaaaaaa",
                "depends_on": "aaaaaaaaaaaa",
            },
        ]
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump(legacy, f)
        items = server.Store(self.data).all()
        by_text = {t["text"]: t for t in items}
        self.assertEqual(by_text["old habit"]["kind"], "habit")
        # overdue legacy habit rolls forward by its interval on read
        self.assertEqual(by_text["old habit"]["do"], "2026-12-17")
        self.assertIsNone(by_text["child of habit"]["parent"])
        self.assertIsNone(by_text["child of habit"]["depends_on"])

    def test_finished_tasks_auto_delete_after_a_day(self):
        today = datetime.date.today().isoformat()
        _, t = self.call("POST", "/api/todos", {"text": "x", "do": today})
        self.assertIsNone(t["done_at"])
        _, done = self.call("PATCH", "/api/todos/" + t["id"], {"done": True})
        self.assertTrue(done["done"])
        self.assertGreater(done["done_at"], 0)

        store = server.Handler.store
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["done_at"] = datetime.datetime.now().timestamp() - 86399
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertIn(t["id"], [x["id"] for x in items])

        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["done_at"] = datetime.datetime.now().timestamp() - 86401
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertNotIn(t["id"], [x["id"] for x in items])

    def test_uncheck_clears_done_at_and_recheck_resets_it(self):
        _, t = self.call("POST", "/api/todos", {"text": "x"})
        _, done = self.call("PATCH", "/api/todos/" + t["id"], {"done": True})
        first = done["done_at"]
        _, undone = self.call("PATCH", "/api/todos/" + t["id"], {"done": False})
        self.assertIsNone(undone["done_at"])
        _, redone = self.call("PATCH", "/api/todos/" + t["id"], {"done": True})
        self.assertGreater(redone["done_at"], 0)
        self.assertGreaterEqual(redone["done_at"], first)

    def test_legacy_done_task_gets_done_at_on_load(self):
        legacy = [
            {
                "id": "cccccccccccc",
                "text": "old done",
                "done": True,
                "created": 1700000000,
                "do": "2026-12-01",
                "due": None,
            }
        ]
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump(legacy, f)
        items = server.Store(self.data).all()
        self.assertEqual(len(items), 1)
        self.assertGreater(items[0]["done_at"], 0)

    def test_legacy_undated_task_gets_countdown_grace_on_load(self):
        legacy = [
            {
                "id": "dddddddddddd",
                "text": "old undated",
                "done": False,
                "created": 1700000000,
                "do": None,
                "due": None,
            }
        ]
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump(legacy, f)
        before = datetime.datetime.now().timestamp()
        items = server.Store(self.data).all()
        self.assertEqual(len(items), 1)
        self.assertGreaterEqual(items[0]["unscheduled_since"], before - 5)

    def test_updated_at_set_on_create_and_update(self):
        _, t = self.call("POST", "/api/todos", {"text": "x"})
        self.assertGreater(t["updated_at"], 0)
        self.assertGreaterEqual(t["updated_at"], t["created"])
        first = t["updated_at"]
        _, u = self.call("PATCH", "/api/todos/" + t["id"], {"text": "y"})
        self.assertGreaterEqual(u["updated_at"], first)

    def test_import_replace_and_merge(self):
        _, a = self.call("POST", "/api/todos", {"text": "a"})
        _, b = self.call("POST", "/api/todos", {"text": "b"})
        payload = [
            dict(a, text="a edited"),
            {
                "id": "eeeeeeeeeeee",
                "text": "c imported",
                "created": 1700000000,
                "updated_at": 1700000001,
            },
        ]
        status, result = self.call(
            "POST", "/api/import", {"mode": "replace", "items": payload}
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["imported"], 2)
        _, items = self.call("GET", "/api/todos")
        by_id = {t["id"]: t for t in items}
        self.assertNotIn(b["id"], by_id)
        self.assertEqual(by_id[a["id"]]["text"], "a edited")
        self.assertEqual(by_id["eeeeeeeeeeee"]["updated_at"], 1700000001)

        status, result = self.call(
            "POST",
            "/api/import",
            {"mode": "merge", "items": [dict(a, text="a merged")]},
        )
        self.assertEqual((status, result["imported"]), (200, 1))
        _, items = self.call("GET", "/api/todos")
        by_id = {t["id"]: t for t in items}
        self.assertEqual(by_id[a["id"]]["text"], "a merged")
        self.assertIn("eeeeeeeeeeee", by_id)

    def test_import_rejects_invalid_without_wiping(self):
        _, keep = self.call("POST", "/api/todos", {"text": "keep"})
        for body in (
            {"mode": "replace", "items": "nope"},
            {"mode": "replace", "items": [{"text": ""}]},
            {
                "mode": "replace",
                "items": [{"text": "x", "due": "nope"}],
            },
            {"mode": "bogus", "items": []},
        ):
            self.assertEqual(self.call("POST", "/api/import", body)[0], 400)
        _, items = self.call("GET", "/api/todos")
        self.assertEqual([t["text"] for t in items], ["keep"])

    def test_pwa_assets_served(self):
        with urllib.request.urlopen(self.base + "/") as r:
            index = r.read().decode()
        self.assertIn('rel="manifest"', index)
        self.assertIn("/sw.js", index)
        with urllib.request.urlopen(self.base + "/manifest.webmanifest") as r:
            self.assertEqual(r.status, 200)
            manifest = json.loads(r.read().decode())
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["background_color"], "#1e1e2e")
        sizes = {i["sizes"] for i in manifest["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)
        with urllib.request.urlopen(self.base + "/sw.js") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("guikit-todo-v10", r.read().decode())
        with urllib.request.urlopen(self.base + "/icons/icon-192.png") as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(r.headers.get_content_type() == "image/png")

    def test_plan_and_after_task(self):
        today = datetime.date.today().isoformat()
        _, first = self.call("POST", "/api/todos", {"text": "first", "do": today})
        status, second = self.call(
            "POST",
            "/api/todos",
            {
                "text": "second",
                "do": today,
                "plan": "After coffee, I will open the doc",
                "after_id": first["id"],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(second["plan"], "After coffee, I will open the doc")
        self.assertEqual(second["after_id"], first["id"])

        # after is ordering only: checkoff is not blocked by it
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + second["id"], {"done": True})[0], 200
        )
        self.call("PATCH", "/api/todos/" + second["id"], {"done": False})

        # update plan / clear after
        _, updated = self.call(
            "PATCH",
            "/api/todos/" + second["id"],
            {"plan": "  If it rains, then  ", "after_id": None},
        )
        self.assertEqual(updated["plan"], "If it rains, then")
        self.assertIsNone(updated["after_id"])

        # validation: missing, self, cycle, event/habit targets
        _, ev = self.call(
            "POST",
            "/api/todos",
            {"text": "event", "kind": "event", "event_date": today},
        )
        _, hab = self.call(
            "POST",
            "/api/todos",
            {"text": "habit", "kind": "habit", "do": today, "repeat_days": 1},
        )
        self.assertEqual(
            self.call("POST", "/api/todos", {"text": "x", "after_id": "missing"})[0],
            400,
        )
        self.assertEqual(
            self.call(
                "PATCH", "/api/todos/" + second["id"], {"after_id": second["id"]}
            )[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + second["id"], {"after_id": ev["id"]})[0],
            400,
        )
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + second["id"], {"after_id": hab["id"]})[
                0
            ],
            400,
        )
        # cycle: first after second, second (transitively) after first
        self.call("PATCH", "/api/todos/" + second["id"], {"after_id": first["id"]})
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + first["id"], {"after_id": second["id"]})[
                0
            ],
            400,
        )
        # events/habits cannot carry after_id
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {
                    "text": "ev2",
                    "kind": "event",
                    "event_date": today,
                    "after_id": first["id"],
                },
            )[0],
            400,
        )

    def test_done_when_and_good_enough_finish(self):
        today = datetime.date.today().isoformat()
        _, t = self.call(
            "POST",
            "/api/todos",
            {"text": "draft", "do": today, "done_when": "  Rough draft saved  "},
        )
        self.assertEqual(t["done_when"], "Rough draft saved")
        self.assertIsNone(t["finish_quality"])

        _, done = self.call(
            "PATCH",
            "/api/todos/" + t["id"],
            {"done": True, "finish_quality": "good_enough"},
        )
        self.assertTrue(done["done"])
        self.assertEqual(done["finish_quality"], "good_enough")

        # uncheck clears quality; plain recheck defaults to full
        _, undone = self.call("PATCH", "/api/todos/" + t["id"], {"done": False})
        self.assertIsNone(undone["finish_quality"])
        _, redone = self.call("PATCH", "/api/todos/" + t["id"], {"done": True})
        self.assertEqual(redone["finish_quality"], "full")

        # invalid quality rejected
        self.assertEqual(
            self.call(
                "PATCH",
                "/api/todos/" + t["id"],
                {"done": True, "finish_quality": "meh"},
            )[0],
            400,
        )

    def test_habit_good_enough_counts_like_full(self):
        today = datetime.date.today().isoformat()
        _, habit = self.call(
            "POST",
            "/api/todos",
            {
                "text": "gym",
                "kind": "habit",
                "do": today,
                "repeat_days": 2,
                "done_when": "Showed up and moved for 10 minutes",
            },
        )
        self.assertEqual(habit["done_when"], "Showed up and moved for 10 minutes")
        _, checked = self.call(
            "PATCH",
            "/api/todos/" + habit["id"],
            {"done": True, "finish_quality": "good_enough"},
        )
        self.assertFalse(checked["done"])
        self.assertNotIn("habit_strength", checked)
        self.assertEqual(
            checked["do"],
            (datetime.date.today() + datetime.timedelta(days=2)).isoformat(),
        )

    def test_time_blocks_create_validate_and_convert(self):
        today = datetime.date.today()
        # blank title is generated from minutes + label
        status, block = self.call(
            "POST",
            "/api/todos",
            {
                "kind": "block",
                "do": today.isoformat(),
                "minutes": 60,
                "label": "#home",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(block["kind"], "block")
        self.assertEqual(block["text"], "60 min - #home")
        self.assertEqual(block["minutes"], 60)
        self.assertEqual(block["label"], "home")
        self.assertEqual(block["do"], today.isoformat())
        self.assertIsNone(block["due"])
        # validation: label, minutes and date are required
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {"kind": "block", "do": today.isoformat(), "minutes": 30},
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {
                    "kind": "block",
                    "do": today.isoformat(),
                    "label": "home",
                    "minutes": 0,
                },
            )[0],
            400,
        )
        self.assertEqual(
            self.call(
                "POST",
                "/api/todos",
                {"kind": "block", "label": "home", "minutes": 30},
            )[0],
            400,
        )
        # blocks cannot be checked off, and never expire away
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + block["id"], {"done": True})[0], 400
        )
        self.call(
            "PATCH",
            "/api/todos/" + block["id"],
            {"do": (today - datetime.timedelta(days=3)).isoformat()},
        )
        _, items = self.call("GET", "/api/todos")
        self.assertIn(block["id"], [t["id"] for t in items])
        # patching minutes/label/start_time works
        _, updated = self.call(
            "PATCH",
            "/api/todos/" + block["id"],
            {"minutes": 45, "label": "garden", "start_time": "09:30"},
        )
        self.assertEqual(updated["minutes"], 45)
        self.assertEqual(updated["label"], "garden")
        self.assertEqual(updated["start_time"], "09:30")
        # blocks cannot be subtasks/dependencies; tasks cannot be subtasks of blocks
        _, task = self.call("POST", "/api/todos", {"text": "x"})
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"parent": block["id"]})[0],
            400,
        )
        self.assertEqual(
            self.call(
                "PATCH",
                "/api/todos/" + block["id"],
                {"kind": "block", "parent": task["id"]},
            )[0],
            400,
        )
        # converting a task to a block requires minutes + label
        self.assertEqual(
            self.call("PATCH", "/api/todos/" + task["id"], {"kind": "block"})[0],
            400,
        )
        _, converted = self.call(
            "PATCH",
            "/api/todos/" + task["id"],
            {
                "kind": "block",
                "minutes": 15,
                "label": "misc",
                "do": today.isoformat(),
            },
        )
        self.assertEqual(converted["kind"], "block")
        self.assertEqual(converted["minutes"], 15)
        # and converting back to a task drops minutes
        _, back = self.call(
            "PATCH", "/api/todos/" + task["id"], {"kind": "task", "text": "x again"}
        )
        self.assertEqual(back["kind"], "task")
        self.assertNotIn("minutes", back)

    def test_labels_normalized_and_persisted(self):
        _, t = self.call(
            "POST", "/api/todos", {"text": "x", "label": "  #Home   Office  "}
        )
        self.assertEqual(t["label"], "Home Office")
        self.assertEqual(t["labels"], ["Home Office"])
        _, u = self.call("PATCH", "/api/todos/" + t["id"], {"label": "garden"})
        self.assertEqual(u["label"], "garden")
        _, cleared = self.call("PATCH", "/api/todos/" + t["id"], {"label": " # "})
        self.assertEqual(cleared["label"], "")
        _, long_t = self.call("POST", "/api/todos", {"text": "y", "label": "x" * 50})
        self.assertEqual(long_t["label"], "x" * 40)
        _, habit = self.call(
            "POST",
            "/api/todos",
            {"text": "gym", "kind": "habit", "repeat_days": 2, "label": "Health"},
        )
        self.assertEqual(habit["label"], "Health")
        tomorrow = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        _, event = self.call(
            "POST",
            "/api/todos",
            {
                "text": "Dentist",
                "kind": "event",
                "event_date": tomorrow,
                "label": "#Family",
            },
        )
        self.assertEqual(event["label"], "Family")

    def test_multiple_labels_and_rename_remove(self):
        _, t = self.call(
            "POST",
            "/api/todos",
            {"text": "x", "labels": ["#Home", "garden", "HOME", ""]},
        )
        self.assertEqual(t["labels"], ["Home", "garden"])
        self.assertEqual(t["label"], "Home")
        # comma-separated string via legacy label field also splits
        _, u = self.call("PATCH", "/api/todos/" + t["id"], {"label": "work, urgent"})
        self.assertEqual(u["labels"], ["work", "urgent"])
        # labels list takes precedence when both are sent
        _, u2 = self.call(
            "PATCH",
            "/api/todos/" + t["id"],
            {"labels": ["only"], "label": "ignored"},
        )
        self.assertEqual(u2["labels"], ["only"])
        self.assertEqual(u2["label"], "only")
        # rename applies everywhere, deduping if the target already exists
        _, other = self.call(
            "POST",
            "/api/todos",
            {"text": "y", "labels": ["only", "house"]},
        )
        status, res = self.call(
            "POST", "/api/labels/rename", {"from": "ONLY", "to": "house"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["renamed"], 2)
        _, items = self.call("GET", "/api/todos")
        by_text = {x["text"]: x for x in items}
        self.assertEqual(by_text["x"]["labels"], ["house"])
        self.assertEqual(by_text["y"]["labels"], ["house"])
        # empty rename target rejected
        self.assertEqual(
            self.call("POST", "/api/labels/rename", {"from": "house", "to": " # "})[0],
            400,
        )
        # remove strips the label; a block left label-less is deleted
        _, block = self.call(
            "POST",
            "/api/todos",
            {
                "kind": "block",
                "do": datetime.date.today().isoformat(),
                "minutes": 30,
                "labels": ["house"],
            },
        )
        status, res = self.call("POST", "/api/labels/remove", {"label": "House"})
        self.assertEqual(status, 200)
        self.assertEqual(res["blocks_removed"], 1)
        _, items = self.call("GET", "/api/todos")
        texts = [x["text"] for x in items]
        self.assertNotIn(block["text"], texts)
        self.assertEqual(items[[x["text"] for x in items].index("x")]["labels"], [])

    def test_future_start_exempts_unscheduled_expiry(self):
        today = datetime.date.today()
        future = (today + datetime.timedelta(days=10)).isoformat()
        _, t = self.call("POST", "/api/todos", {"text": "future", "start": future})
        store = server.Handler.store
        with store.lock:
            item = next(x for x in store.items if x["id"] == t["id"])
            item["unscheduled_since"] = datetime.datetime.now().timestamp() - 30 * 86400
            store._save()
        _, items = self.call("GET", "/api/todos")
        self.assertIn(t["id"], [x["id"] for x in items])

    def test_unscheduled_clock_starts_at_start_date(self):
        today = datetime.date.today()
        # start already passed 10 days ago -> clock started then, so it expires
        past_start = (today - datetime.timedelta(days=10)).isoformat()
        _, old = self.call(
            "POST", "/api/todos", {"text": "old start", "start": past_start}
        )
        # start yesterday -> clock started yesterday, still kept
        recent_start = (today - datetime.timedelta(days=1)).isoformat()
        _, recent = self.call(
            "POST", "/api/todos", {"text": "recent start", "start": recent_start}
        )
        store = server.Handler.store
        with store.lock:
            for item in store.items:
                if item["id"] in (old["id"], recent["id"]):
                    item["unscheduled_since"] = (
                        datetime.datetime.now().timestamp() - 30 * 86400
                    )
            store._save()
        _, items = self.call("GET", "/api/todos")
        ids = [x["id"] for x in items]
        self.assertNotIn(old["id"], ids)
        self.assertIn(recent["id"], ids)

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
        self.assertIn('id="task-search"', html)
        self.assertNotIn('id="clear-done"', html)
        self.assertNotIn('id="delete-btn"', html)
        self.assertIn("pendingDeletes", html)
        self.assertIn("Next step", html)
        # good-enough-for-now is swipe-only (no symbol button anywhere);
        # tasks defer instead of finishing, habits count it as today's
        # checkoff
        self.assertIn("Good enough for now", html)
        self.assertIn("goodEnoughDeferPatch", html)
        self.assertIn("deferGoodEnoughForNow", html)
        self.assertNotIn("good-enough-btn", html)
        self.assertNotIn("good-enough-next", html)
        self.assertNotIn("circle-half-stroke", html)
        self.assertNotIn("good_enough", html)
        # schedule-for-today lives in the editor; swipes are delete/good-enough
        self.assertIn('id="schedule-today-btn"', html)
        self.assertIn("swipe-hint-inner", html)
        self.assertIn("canGoodEnough", html)
        self.assertNotIn("canSchedule", html)
        # habits: advance checkoff kept, from-completion option removed
        self.assertIn('id="task-allow-in-advance"', html)
        self.assertIn("Can check off in advance", html)
        self.assertNotIn("repeat-from-completion", html)
        self.assertNotIn("repeat_from_completion", html)
        # tasks: expire checkbox defaults to auto-delete
        self.assertIn("Auto-delete when overdue", html)
        self.assertNotIn("Disappear when overdue", html)
        # Catppuccin dark theme + no text selection in the app chrome
        self.assertIn("wa-dark", html)
        self.assertIn("--ctp-base", html)
        self.assertIn("user-select: none", html)
        # flattened form surfaces + palette scrollbars (cleaner chrome)
        self.assertIn("--wa-form-control-background-color", html)
        self.assertIn("scrollbar-color", html)
        # labels: editor field + far-future label grouping
        self.assertIn('id="task-label"', html)
        self.assertIn("FAR_LABEL_MIN_DAYS", html)
        self.assertIn("farLabelCounts", html)
        self.assertIn("labelTagHTML", html)
        # time blocks: editor fields + inline matching-tasks expansion
        self.assertIn('id="kind-block"', html)
        self.assertIn('id="task-block-minutes"', html)
        self.assertIn("blockMatches", html)
        self.assertIn("data-block-toggle", html)
        # labels panel + label filtering + multi-label editor parsing
        self.assertIn('id="labels-btn"', html)
        self.assertIn('id="labels-sheet"', html)
        self.assertIn("data-open-label", html)
        self.assertIn('id="label-filter-bar"', html)
        self.assertIn("parseLabelsInput", html)
        self.assertIn("/api/labels/rename", html)
        self.assertIn("webawesome.loader.js", html)
        self.assertNotIn("guikit.css", html)


if __name__ == "__main__":
    unittest.main()
