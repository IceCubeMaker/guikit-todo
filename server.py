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
        changed = False
        for t in items:
            if "parent" not in t:
                t["parent"] = None
                changed = True
            if t.get("parent") not in (None, "") and t["parent"] not in ids:
                t["parent"] = None
                changed = True
            if "order" not in t:
                t["order"] = 0
                changed = True
        # keep original relative order stable by assigning sequential orders per sibling group where missing/zero-collisions
        # (only if we had to add order fields)
        if changed:
            groups = {}
            for t in items:
                groups.setdefault(t.get("parent"), []).append(t)
            for sibs in groups.values():
                if all(s.get("order", 0) == 0 for s in sibs) and len(sibs) > 1:
                    for i, s in enumerate(sibs):
                        s["order"] = i
        return items

    def _save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def all(self):
        with self.lock:
            removed = {t["id"] for t in self.items if expired(t)}
            if removed:
                # promote children of expired tasks so they don't disappear silently
                kept = []
                for t in self.items:
                    if t["id"] in removed:
                        continue
                    if t.get("parent") in removed:
                        # walk up until non-removed ancestor
                        p = t.get("parent")
                        seen = set()
                        while p in removed and p not in seen:
                            seen.add(p)
                            p = next(
                                (x.get("parent") for x in self.items if x["id"] == p),
                                None,
                            )
                        t["parent"] = p
                    kept.append(t)
                # also clear dangling parents
                ids = {t["id"] for t in kept}
                for t in kept:
                    if t.get("parent") not in (None, "") and t["parent"] not in ids:
                        t["parent"] = None
                self.items = kept
                self._save()
            return list(self.items)

    def _children(self, tid):
        return [t for t in self.items if t.get("parent") == tid]

    def _descendants(self, tid):
        out = []
        stack = [tid]
        seen = {tid}
        while stack:
            cur = stack.pop()
            for child in self._children(cur):
                cid = child["id"]
                if cid not in seen:
                    seen.add(cid)
                    out.append(cid)
                    stack.append(cid)
        return set(out)

    def _next_order(self, parent):
        sibs = [t.get("order", 0) for t in self.items if t.get("parent") == parent]
        return (max(sibs) + 1) if sibs else 0

    def add(self, text, do=None, due=None, expire=True, parent=None, order=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("empty text")
        with self.lock:
            if parent in ("", None):
                parent = None
            else:
                parent = str(parent)
                if not any(t["id"] == parent for t in self.items):
                    raise ValueError("no such parent")
            if order is None:
                order = self._next_order(parent)
            else:
                try:
                    order = float(order)
                except (TypeError, ValueError):
                    raise ValueError("order must be a number")
            todo = {
                "id": uuid.uuid4().hex[:12],
                "text": text,
                "done": False,
                "created": time.time(),
                "do": clean_date(do),
                "due": clean_date(due),
                "expire": True if expire is None else bool(expire),
                "parent": parent,
                "order": order,
            }
            self.items.append(todo)
            self._save()
            return todo

    def update(self, tid, fields):
        with self.lock:
            for todo in self.items:
                if todo["id"] == tid:
                    if "text" in fields and str(fields["text"]).strip():
                        todo["text"] = str(fields["text"]).strip()
                    if "done" in fields:
                        todo["done"] = bool(fields["done"])
                    for key in ("do", "due"):
                        if key in fields:
                            todo[key] = clean_date(fields[key])
                    if "expire" in fields:
                        todo["expire"] = bool(fields["expire"])
                    if "parent" in fields:
                        parent = fields["parent"]
                        if parent in ("", None):
                            todo["parent"] = None
                        else:
                            parent = str(parent)
                            if parent == tid:
                                raise ValueError("task cannot be its own parent")
                            if not any(t["id"] == parent for t in self.items):
                                raise ValueError("no such parent")
                            if parent in self._descendants(tid):
                                raise ValueError(
                                    "cannot move a task under its own descendant"
                                )
                            todo["parent"] = parent
                    if "order" in fields:
                        try:
                            todo["order"] = float(fields["order"])
                        except (TypeError, ValueError):
                            raise ValueError("order must be a number")
                    self._save()
                    return todo
        return None

    def delete(self, tid):
        with self.lock:
            for i, todo in enumerate(self.items):
                if todo["id"] == tid:
                    parent = todo.get("parent")
                    for child in self.items:
                        if child.get("parent") == tid:
                            child["parent"] = parent
                    self.items.pop(i)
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
                    body.get("order"),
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
