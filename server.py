#!/usr/bin/env python3
"""guikit-todo: a small to-do list web app (guikit web layer) with a JSON-file API.

Serves the static app from ./static and a tiny REST API backed by ./data/todos.json.
Stdlib only; run with `python3 server.py [--host H] [--port P] [--data PATH]`.
"""

import argparse
import datetime
import json
import os
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".json": "application/json",
}
TODO_RE = re.compile(r"^/api/todos(?:/([0-9a-f]{8,}))?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def clean_date(value):
    """Validate a `YYYY-MM-DD` date (or empty/None -> None); raise ValueError otherwise."""
    if value in (None, ""):
        return None
    value = str(value)
    if not DATE_RE.match(value):
        raise ValueError("dates must be YYYY-MM-DD")
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError("invalid date")
    return value


def _descendants(items, tid, key):
    """Ids reachable from `tid` by following `key` (e.g. children / dependents)."""
    out = set()
    stack = [tid]
    seen = {tid}
    while stack:
        cur = stack.pop()
        for t in items:
            if t.get(key) != cur:
                continue
            nid = t["id"]
            if nid not in seen:
                seen.add(nid)
                out.add(nid)
                stack.append(nid)
    return out


def _ref(value):
    if value in (None, ""):
        return None
    return str(value)


def _link(items, tid, field, value, relation_key, label):
    """Validate a reference `value` to another task; return cleaned id or None."""
    value = _ref(value)
    if value is None:
        return None
    if tid is not None and value == tid:
        raise ValueError("task cannot %s itself" % label)
    if not any(t["id"] == value for t in items):
        raise ValueError("no such %s task" % label)
    if tid is not None and value in _descendants(items, tid, relation_key):
        raise ValueError("cannot %s a task that would create a cycle" % label)
    return value


def _check_dependency(items, depends_on):
    """Raise ValueError if `depends_on` points at an unchecked task."""
    if not depends_on:
        return
    dep = next((t for t in items if t["id"] == depends_on), None)
    if dep is not None and not dep.get("done"):
        raise ValueError("cannot check off until dependency is checked off")


def expired(todo, today=None):
    """True when a task's day (due, else do) has passed and it still expires.

    Tasks expire by default: only an explicit `expire: false` keeps them around.
    """
    if not todo.get("expire", True) or todo.get("done"):
        return False
    day = todo.get("due") or todo.get("do")
    return bool(day) and day < (today or datetime.date.today().isoformat())


class Store:
    """Thread-safe list of to-dos persisted as a JSON array (atomic replace)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.items = self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            items = [t for t in data if isinstance(t, dict) and "id" in t]
        except (OSError, ValueError):
            return []
        ids = {t["id"] for t in items}
        for t in items:
            for key in ("parent", "depends_on"):
                if key not in t:
                    t[key] = None
                elif t.get(key) in ("", None):
                    t[key] = None
                elif t[key] not in ids:
                    t[key] = None
        return items

    def _save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def all(self):
        with self.lock:
            kept = [t for t in self.items if not expired(t)]
            if len(kept) != len(self.items):
                self.items = kept
                ids = {t["id"] for t in kept}
                for t in kept:
                    if t.get("parent") not in (None, "") and t["parent"] not in ids:
                        t["parent"] = None
                    if (
                        t.get("depends_on") not in (None, "")
                        and t["depends_on"] not in ids
                    ):
                        t["depends_on"] = None
                self._save()
            return list(self.items)

    def add(self, text, do=None, due=None, expire=True, parent=None, depends_on=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("empty text")
        with self.lock:
            parent = _link(self.items, None, "parent", parent, "parent", "subtask")
            depends_on = _link(
                self.items, None, "depends_on", depends_on, "depends_on", "depend on"
            )
            todo = {
                "id": uuid.uuid4().hex[:12],
                "text": text,
                "done": False,
                "created": time.time(),
                "do": clean_date(do),
                "due": clean_date(due),
                "expire": True if expire is None else bool(expire),
                "parent": parent,
                "depends_on": depends_on,
            }
            self.items.append(todo)
            self._save()
            return todo

    def update(self, tid, fields):
        with self.lock:
            for todo in self.items:
                if todo["id"] != tid:
                    continue
                new = dict(todo)
                if "text" in fields and str(fields["text"]).strip():
                    new["text"] = str(fields["text"]).strip()
                if "done" in fields:
                    new["done"] = bool(fields["done"])
                for key in ("do", "due"):
                    if key in fields:
                        new[key] = clean_date(fields[key])
                if "expire" in fields:
                    new["expire"] = bool(fields["expire"])
                if "parent" in fields:
                    new["parent"] = _link(
                        self.items,
                        tid,
                        "parent",
                        fields["parent"],
                        "parent",
                        "subtask",
                    )
                if "depends_on" in fields:
                    new["depends_on"] = _link(
                        self.items,
                        tid,
                        "depends_on",
                        fields["depends_on"],
                        "depends_on",
                        "depend on",
                    )
                if new.get("done"):
                    _check_dependency(self.items, new.get("depends_on"))
                todo.clear()
                todo.update(new)
                self._save()
                return todo
        return None

    def delete(self, tid):
        with self.lock:
            for i, todo in enumerate(self.items):
                if todo["id"] == tid:
                    removed = self.items.pop(i)
                    parent = removed.get("parent")
                    for other in self.items:
                        if other.get("parent") == tid:
                            other["parent"] = parent
                        if other.get("depends_on") == tid:
                            other["depends_on"] = None
                    self._save()
                    return True
        return False


class Handler(BaseHTTPRequestHandler):
    store = None
    server_version = "guikit-todo"

    def log_message(self, fmt, *args):  # quiet, one line per request
        print("%s %s" % (self.address_string(), fmt % args), flush=True)

    # ── helpers ─────────────────────────────────────────────────────────────
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return {}

    def _file(self, rel):
        if rel in ("/", ""):
            rel = "/index.html"
        path = os.path.realpath(os.path.join(STATIC, rel.lstrip("/")))
        if not path.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(
            path
        ):
            return self._json({"error": "not found"}, 404)
        ctype = TYPES.get(os.path.splitext(path)[1], "application/octet-stream")
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    # ── verbs ───────────────────────────────────────────────────────────────
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/guikit/stamp":
            # live reload hook the guikit web layer polls; changes when the CSS is rebuilt
            try:
                stamp = str(int(os.path.getmtime(os.path.join(STATIC, "guikit.css"))))
            except OSError:
                stamp = "0"
            body = stamp.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return self.wfile.write(body)
        m = TODO_RE.match(path)
        if m:
            todos = self.store.all()
            if m.group(1):
                hit = next((t for t in todos if t["id"] == m.group(1)), None)
                return (
                    self._json(hit, 200)
                    if hit
                    else self._json({"error": "no such todo"}, 404)
                )
            return self._json(todos)
        return self._file(path)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/todos":
            body = self._body()
            try:
                created = self.store.add(
                    body.get("text"),
                    body.get("do"),
                    body.get("due"),
                    body.get("expire", True),
                    body.get("parent"),
                    body.get("depends_on"),
                )
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json(created, 201)
        return self._json({"error": "not found"}, 404)

    def do_PATCH(self):
        m = TODO_RE.match(self.path.split("?", 1)[0])
        if m and m.group(1):
            try:
                todo = self.store.update(m.group(1), self._body())
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return (
                self._json(todo, 200)
                if todo
                else self._json({"error": "no such todo"}, 404)
            )
        return self._json({"error": "not found"}, 404)

    def do_DELETE(self):
        m = TODO_RE.match(self.path.split("?", 1)[0])
        if m and m.group(1):
            ok = self.store.delete(m.group(1))
            return self._json(
                {"deleted": True} if ok else {"error": "no such todo"},
                200 if ok else 404,
            )
        return self._json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser(description="guikit-todo server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8470)
    ap.add_argument("--data", default=os.path.join(HERE, "data", "todos.json"))
    args = ap.parse_args()

    Handler.store = Store(args.data)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(
        "guikit-todo on http://%s:%d  (data: %s)" % (args.host, args.port, args.data),
        flush=True,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
