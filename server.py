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
    ".png": "image/png",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
}
TODO_RE = re.compile(r"^/api/todos(?:/([0-9a-f]{8,}))?$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")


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


def clean_kind(value):
    """Validate item kind (`task`/`event`/`habit`/`block`); empty/None -> `task`."""
    if value in (None, ""):
        return "task"
    value = str(value).strip().lower()
    if value not in ("task", "event", "habit", "block"):
        raise ValueError("kind must be task, event, habit, or block")
    return value


def clean_minutes(value):
    """Validate a time-block length in minutes (1..1440); raise otherwise."""
    if isinstance(value, bool) or value in (None, ""):
        raise ValueError("blocks require minutes")
    try:
        num = int(value)
    except (TypeError, ValueError):
        raise ValueError("minutes must be a positive integer")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError("minutes must be a positive integer")
    if num < 1 or num > 1440:
        raise ValueError("minutes must be between 1 and 1440")
    return num


def clean_time(value):
    """Validate an `HH:MM` time (or empty/None -> None); raise ValueError otherwise."""
    if value in (None, ""):
        return None
    value = str(value).strip()
    if not TIME_RE.match(value):
        raise ValueError("times must be HH:MM")
    try:
        datetime.datetime.strptime(value, "%H:%M")
    except ValueError:
        raise ValueError("invalid time")
    return value


def clean_text_field(value, max_length):
    """Clean an optional free-text field (trimmed, capped); empty/None -> ''."""
    if value is None:
        return ""
    return str(value).strip()[:max_length]


def clean_label(value):
    """Clean the optional single label: trimmed, leading '#' stripped,
    inner whitespace collapsed, capped; empty/None -> ''."""
    if value is None:
        return ""
    text = str(value).strip().lstrip("#").strip()
    text = " ".join(text.split())
    return text[:40]


def clean_labels(value):
    """Clean an item's label list: accepts a list or a comma-separated
    string (or a single legacy label), dedupes case-insensitively
    preserving first-seen casing, caps at 10 labels."""
    if value is None:
        return []
    raw = list(value) if isinstance(value, (list, tuple, set)) else [value]
    out = []
    seen = set()
    for entry in raw:
        for part in str(entry).split(","):
            lab = clean_label(part)
            key = lab.lower()
            if lab and key not in seen:
                seen.add(key)
                out.append(lab)
                if len(out) >= 10:
                    return out
    return out


def clean_event_fields(event_date, end_date, start_time, end_time, location, notes):
    """Validate/normalize event fields. `event_date` is required."""
    event_date = clean_date(event_date)
    if not event_date:
        raise ValueError("events require an event date")
    end_date = clean_date(end_date) or event_date
    if end_date < event_date:
        raise ValueError("event end date must not be before its date")
    start_time = clean_time(start_time)
    end_time = clean_time(end_time)
    if end_date == event_date and start_time and end_time and end_time < start_time:
        raise ValueError("event end time must not be before its start time")
    return {
        "event_date": event_date,
        "end_date": end_date,
        "start_time": start_time,
        "end_time": end_time,
        "location": clean_text_field(location, 200),
        "notes": clean_text_field(notes, 2000),
    }


def empty_event_fields():
    return {
        "event_date": None,
        "end_date": None,
        "start_time": None,
        "end_time": None,
        "location": "",
        "notes": "",
    }


def clean_repeat_days(value):
    """Validate repeat interval in days; empty/None -> None."""
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError("repeat_days must be a positive integer")
    try:
        num = int(value)
    except (TypeError, ValueError):
        raise ValueError("repeat_days must be a positive integer")
    if num < 1:
        raise ValueError("repeat_days must be a positive integer")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError("repeat_days must be a positive integer")
    if isinstance(value, str):
        try:
            stripped = value.strip()
            if stripped != str(int(stripped)):
                raise ValueError
        except ValueError:
            raise ValueError("repeat_days must be a positive integer")
    return num


def _add_days(date_iso, days):
    return (
        datetime.date.fromisoformat(date_iso) + datetime.timedelta(days=days)
    ).isoformat()


def _reschedule_expired_habit(todo, today=None):
    """Roll an overdue recurring task forward to its next in-schedule occurrence."""
    if todo.get("kind") == "event":
        return False
    if not todo.get("repeat_days"):
        return False
    if todo.get("done"):
        return False
    today_iso = today or datetime.date.today().isoformat()
    if todo.get("due"):
        key = "due"
    elif todo.get("do"):
        key = "do"
    else:
        return False
    scheduled_iso = todo.get(key)
    if not scheduled_iso or scheduled_iso >= today_iso:
        return False
    scheduled = datetime.date.fromisoformat(scheduled_iso)
    today_date = datetime.date.fromisoformat(today_iso)
    interval = int(todo["repeat_days"])
    delta_days = (today_date - scheduled).days
    if delta_days <= 0:
        return False
    steps = max(1, (delta_days + interval - 1) // interval)
    todo[key] = _add_days(scheduled_iso, steps * interval)
    todo["updated_at"] = time.time()
    return True


def _roll_forward_overdue_task(todo, today=None):
    """Roll an overdue non-expiring task forward to today (transfer mode).

    Tasks with `expire: false` are not deleted when their day passes;
    instead both dates shift by the same delta so they land on today,
    preserving any do->due gap. Idempotent within a day.
    """
    if (
        todo.get("kind") in ("event", "block")
        or todo.get("repeat_days")
        or todo.get("done")
    ):
        return False
    if todo.get("expire", True):
        return False
    today_iso = today or datetime.date.today().isoformat()
    day_iso = todo.get("due") or todo.get("do")
    if not day_iso or day_iso >= today_iso:
        return False
    delta = (
        datetime.date.fromisoformat(today_iso) - datetime.date.fromisoformat(day_iso)
    ).days
    if delta <= 0:
        return False
    for key in ("do", "due"):
        if todo.get(key):
            todo[key] = _add_days(todo[key], delta)
    todo["updated_at"] = time.time()
    return True


def _reschedule_habit(todo, interval):
    """Advance a recurring task's scheduled day (`due`, else `do`) by `interval` days."""
    today = datetime.date.today().isoformat()
    if todo.get("due"):
        key = "due"
    elif todo.get("do"):
        key = "do"
    else:
        key = "do"
    scheduled = todo.get(key) or today
    todo[key] = _add_days(scheduled, interval)
    todo["done"] = False


UNSCHEDULED_TTL = 7 * 86400


def unscheduled_expired(todo, now=None):
    """True when a task has remained scheduleless (`do` and `due` empty) for 7 days.

    A future `start` date exempts the task until that date; once the start
    date has passed, the 7-day clock counts from the start date at the
    earliest (never from before it).
    """
    if todo.get("kind") in ("event", "block"):
        return False
    if todo.get("do") or todo.get("due"):
        return False
    try:
        since = float(todo.get("unscheduled_since") or 0)
    except (TypeError, ValueError):
        since = 0
    if since <= 0:
        return False
    now = time.time() if now is None else now
    start_iso = todo.get("start")
    if start_iso:
        today_iso = datetime.date.today().isoformat()
        if start_iso > today_iso:
            return False
        try:
            start_epoch = datetime.datetime.combine(
                datetime.date.fromisoformat(start_iso), datetime.time.min
            ).timestamp()
            since = max(since, start_epoch)
        except ValueError:
            pass
    return now - since >= UNSCHEDULED_TTL


def _check_start_date(todo, today=None):
    """Raise ValueError when checking off before the optional `start` date."""
    start = todo.get("start")
    if not start:
        return
    today_iso = today or datetime.date.today().isoformat()
    if start > today_iso:
        raise ValueError("cannot check off before start date")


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
    target = next((t for t in items if t["id"] == value), None)
    if target is None or target.get("kind") in ("event", "habit", "block"):
        raise ValueError("no such %s task" % label)
    if tid is not None and value in _descendants(items, tid, relation_key):
        raise ValueError("cannot %s a task that would create a cycle" % label)
    return value


def _after_link(items, tid, value):
    """Validate an `after_id` ordering reference to another plain task."""
    value = _ref(value)
    if value is None:
        return None
    if tid is not None and value == tid:
        raise ValueError("task cannot be after itself")
    target = next((t for t in items if t["id"] == value), None)
    if target is None or target.get("kind") in ("event", "habit", "block"):
        raise ValueError("no such predecessor task")
    if tid is not None and value in _descendants(items, tid, "after_id"):
        raise ValueError("cannot be after a task that would create a cycle")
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
    Recurring habits aren't expired away by scheduled-day checks.
    Events and time blocks are never expired away.
    """
    if todo.get("kind") in ("event", "block"):
        return False
    if todo.get("repeat_days"):
        return False
    if not todo.get("expire", True) or todo.get("done"):
        return False
    day = todo.get("due") or todo.get("do")
    return bool(day) and day < (today or datetime.date.today().isoformat())


FINISHED_TTL = 86400


def finished_expired(todo, now=None):
    """True when a finished task was checked off at least a day ago."""
    if not todo.get("done") or todo.get("kind") in ("event", "habit", "block"):
        return False
    try:
        done_at = float(todo.get("done_at") or 0)
    except (TypeError, ValueError):
        return False
    if done_at <= 0:
        return False
    now = time.time() if now is None else now
    return now - done_at >= FINISHED_TTL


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
        return self._normalize_all(items)

    @staticmethod
    def _normalize_all(items):
        ids = {t["id"] for t in items}
        for t in items:
            for key in ("parent", "depends_on"):
                if key not in t:
                    t[key] = None
                elif t.get(key) in ("", None):
                    t[key] = None
                elif t[key] not in ids:
                    t[key] = None
            if t.get("after_id") in (None, "") or t.get("after_id") not in ids:
                t["after_id"] = None
            t["plan"] = clean_text_field(t.get("plan"), 280)
            if "repeat_days" not in t:
                t["repeat_days"] = None
            else:
                try:
                    t["repeat_days"] = clean_repeat_days(t.get("repeat_days"))
                except ValueError:
                    t["repeat_days"] = None
            # repeat_from_completion retired: habits always anchor on the
            # scheduled day; drop the legacy key when present.
            t.pop("repeat_from_completion", None)
            if "auto_reschedule" not in t:
                t["auto_reschedule"] = False
            else:
                t["auto_reschedule"] = bool(t.get("auto_reschedule"))
            if "start" not in t or t.get("start") in (None, ""):
                t["start"] = None
            else:
                try:
                    t["start"] = clean_date(t["start"])
                except ValueError:
                    t["start"] = None
            if "allow_in_advance" not in t:
                t["allow_in_advance"] = False
            else:
                t["allow_in_advance"] = bool(t.get("allow_in_advance"))
            try:
                t["kind"] = clean_kind(t.get("kind"))
            except ValueError:
                t["kind"] = "task"
            for _key in ("event_date", "end_date"):
                try:
                    t[_key] = clean_date(t.get(_key))
                except ValueError:
                    t[_key] = None
            for _key in ("start_time", "end_time"):
                try:
                    t[_key] = clean_time(t.get(_key))
                except ValueError:
                    t[_key] = None
            if t.get("kind") == "event":
                t["plan"] = ""
                t["after_id"] = None
                t["done_when"] = ""
            t["location"] = clean_text_field(t.get("location"), 200)
            t["notes"] = clean_text_field(t.get("notes"), 2000)
            if t.get("kind") == "event":
                t["unscheduled_since"] = None
            elif t.get("do") or t.get("due"):
                t["unscheduled_since"] = None
            elif "unscheduled_since" not in t or t.get("unscheduled_since") in (
                None,
                "",
            ):
                # pre-countdown legacy task: start the 7-day clock at first load
                t["unscheduled_since"] = time.time()
            else:
                try:
                    t["unscheduled_since"] = float(t["unscheduled_since"])
                except (TypeError, ValueError):
                    t["unscheduled_since"] = time.time()
            if t.get("kind") in ("event", "habit", "block") or not t.get("done"):
                t["done_at"] = None
            elif t.get("done_at") in (None, ""):
                # legacy finished task: give it a full day in Finished
                t["done_at"] = time.time()
            else:
                try:
                    t["done_at"] = float(t["done_at"])
                except (TypeError, ValueError):
                    t["done_at"] = time.time()
            t["done_when"] = clean_text_field(t.get("done_when"), 280)
            _labs = clean_labels(t.get("labels"))
            _single = clean_label(t.get("label"))
            if _single and _single.lower() not in {x.lower() for x in _labs}:
                _labs.append(_single)
            t["labels"] = _labs[:10]
            t["label"] = t["labels"][0] if t["labels"] else ""
            if t.get("kind") == "block":
                try:
                    t["minutes"] = clean_minutes(t.get("minutes"))
                except ValueError:
                    t["minutes"] = 60
            else:
                t.pop("minutes", None)
            if not t.get("done"):
                t["finish_quality"] = None
            elif t.get("finish_quality") not in ("full", "good_enough"):
                t["finish_quality"] = "full"
            try:
                t["updated_at"] = float(
                    t.get("updated_at") or t.get("created") or time.time()
                )
            except (TypeError, ValueError):
                t["updated_at"] = time.time()
            for _k in (
                "habit_checkoffs",
                "habit_expired_reschedules",
                "habit_strength",
            ):
                t.pop(_k, None)
        # legacy repeating tasks migrate to habits; habits are standalone
        for t in items:
            if t.get("kind") == "task" and t.get("repeat_days"):
                t["kind"] = "habit"
            if t.get("kind") == "habit":
                if not t.get("repeat_days"):
                    t["repeat_days"] = 1
                t["start"] = None
                t.update(empty_event_fields())
                t["parent"] = None
                t["depends_on"] = None
                t["after_id"] = None
                if t.get("do") or t.get("due"):
                    t["unscheduled_since"] = None
                elif not t.get("unscheduled_since"):
                    t["unscheduled_since"] = time.time()
            if t.get("kind") == "block":
                t["parent"] = None
                t["depends_on"] = None
                t["after_id"] = None
                t["repeat_days"] = None
                t["plan"] = ""
                t["done_when"] = ""
                t["event_date"] = None
                t["end_date"] = None
                t["location"] = ""
                t["notes"] = ""
                t["unscheduled_since"] = None
        # links must point at plain tasks (guards older/hand-edited data)
        by_id = {t["id"]: t for t in items}
        for t in items:
            for key in ("parent", "depends_on", "after_id"):
                target = by_id.get(t.get(key) or "")
                if target is not None and target.get("kind") in (
                    "event",
                    "habit",
                    "block",
                ):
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
            changed = False
            removed = {
                t["id"]
                for t in self.items
                if expired(t) or unscheduled_expired(t) or finished_expired(t)
            }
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
                ids = {t["id"] for t in kept}
                for t in kept:
                    if t.get("parent") not in (None, "") and t["parent"] not in ids:
                        t["parent"] = None
                    if (
                        t.get("depends_on") not in (None, "")
                        and t["depends_on"] not in ids
                    ):
                        t["depends_on"] = None
                self.items = kept
                changed = True
            for t in self.items:
                if _reschedule_expired_habit(t):
                    changed = True
                if _roll_forward_overdue_task(t):
                    changed = True
            if changed:
                self._save()
            return list(self.items)

    def add(
        self,
        text,
        do=None,
        due=None,
        expire=True,
        parent=None,
        depends_on=None,
        repeat_days=None,
        auto_reschedule=False,
        allow_in_advance=False,
        start=None,
        kind="task",
        event_date=None,
        end_date=None,
        start_time=None,
        end_time=None,
        location="",
        notes="",
        plan="",
        after_id=None,
        done_when="",
        label="",
        labels=None,
        minutes=None,
    ):
        text = (text or "").strip()
        if not text and kind != "block":
            raise ValueError("empty text")
        eff_labels = clean_labels(labels) if labels is not None else clean_labels(label)
        with self.lock:
            raw_kind = kind
            kind = clean_kind(kind)
            if raw_kind in (None, "") and repeat_days not in (None, ""):
                kind = "habit"
            if kind == "task" and repeat_days not in (None, ""):
                raise ValueError("repeating items are habits: use kind=habit")
            if kind == "habit":
                if (
                    parent not in (None, "")
                    or depends_on not in (None, "")
                    or after_id not in (None, "")
                ):
                    raise ValueError(
                        "habits cannot be a subtask, depend on a task, or be after a task"
                    )
                interval = clean_repeat_days(repeat_days)
                if not interval:
                    raise ValueError("habits require repeat_days")
                created = time.time()
                clean_do = clean_date(do)
                clean_due = clean_date(due)
                scheduled = bool(clean_do or clean_due)
                todo = {
                    "id": uuid.uuid4().hex[:12],
                    "text": text,
                    "done": False,
                    "created": created,
                    "kind": "habit",
                    **empty_event_fields(),
                    "do": clean_do,
                    "due": clean_due,
                    "start": None,
                    "expire": True,
                    "parent": None,
                    "depends_on": None,
                    "repeat_days": interval,
                    "auto_reschedule": bool(auto_reschedule),
                    "allow_in_advance": bool(allow_in_advance),
                    "done_at": None,
                    "updated_at": created,
                    "unscheduled_since": None if scheduled else created,
                }
                todo["plan"] = clean_text_field(plan, 280)
                todo["after_id"] = None
                todo["done_when"] = clean_text_field(done_when, 280)
                todo["labels"] = list(eff_labels)
                todo["label"] = eff_labels[0] if eff_labels else ""
                todo["finish_quality"] = None
                self.items.append(todo)
                self._save()
                return todo
            if kind == "block":
                if (
                    parent not in (None, "")
                    or depends_on not in (None, "")
                    or after_id not in (None, "")
                ):
                    raise ValueError(
                        "blocks cannot be a subtask, depend on a task, or be after a task"
                    )
                block_minutes = clean_minutes(minutes)
                block_label = eff_labels[0] if eff_labels else ""
                if not block_label:
                    raise ValueError("blocks require a label")
                block_date = clean_date(do) or clean_date(due)
                if not block_date:
                    raise ValueError("blocks require a date")
                if not text:
                    text = "%d min - #%s" % (block_minutes, block_label)
                created = time.time()
                todo = {
                    "id": uuid.uuid4().hex[:12],
                    "text": text,
                    "done": False,
                    "created": created,
                    "kind": "block",
                    "event_date": None,
                    "end_date": None,
                    "start_time": clean_time(start_time),
                    "end_time": None,
                    "location": "",
                    "notes": "",
                    "do": block_date,
                    "due": None,
                    "start": None,
                    "expire": False,
                    "parent": None,
                    "depends_on": None,
                    "repeat_days": None,
                    "auto_reschedule": False,
                    "allow_in_advance": False,
                    "done_at": None,
                    "updated_at": created,
                    "unscheduled_since": None,
                }
                todo["plan"] = ""
                todo["after_id"] = None
                todo["done_when"] = ""
                todo["labels"] = list(eff_labels)
                todo["label"] = block_label
                todo["minutes"] = block_minutes
                todo["finish_quality"] = None
                self.items.append(todo)
                self._save()
                return todo
            if kind == "event":
                if (
                    parent not in (None, "")
                    or depends_on not in (None, "")
                    or after_id not in (None, "")
                ):
                    raise ValueError(
                        "events cannot be a subtask, depend on a task, or be after a task"
                    )
                ev = clean_event_fields(
                    event_date, end_date, start_time, end_time, location, notes
                )
                created = time.time()
                todo = {
                    "id": uuid.uuid4().hex[:12],
                    "text": text,
                    "done": False,
                    "created": created,
                    "kind": "event",
                    **ev,
                    "do": None,
                    "due": None,
                    "start": None,
                    "expire": True,
                    "parent": None,
                    "depends_on": None,
                    "repeat_days": None,
                    "auto_reschedule": False,
                    "allow_in_advance": False,
                    "done_at": None,
                    "updated_at": created,
                    "unscheduled_since": None,
                }
                todo["plan"] = ""
                todo["after_id"] = None
                todo["done_when"] = ""
                todo["labels"] = list(eff_labels)
                todo["label"] = eff_labels[0] if eff_labels else ""
                todo["finish_quality"] = None
                self.items.append(todo)
                self._save()
                return todo
            parent = _link(self.items, None, "parent", parent, "parent", "subtask")
            depends_on = _link(
                self.items, None, "depends_on", depends_on, "depends_on", "depend on"
            )
            after_id = _after_link(self.items, None, after_id)
            created = time.time()
            clean_do = clean_date(do)
            clean_due = clean_date(due)
            scheduled = bool(clean_do or clean_due)
            todo = {
                "id": uuid.uuid4().hex[:12],
                "text": text,
                "done": False,
                "created": created,
                "kind": "task",
                **empty_event_fields(),
                "do": clean_do,
                "due": clean_due,
                "start": clean_date(start),
                "expire": True if expire is None else bool(expire),
                "parent": parent,
                "depends_on": depends_on,
                "repeat_days": clean_repeat_days(repeat_days),
                "auto_reschedule": bool(auto_reschedule),
                "allow_in_advance": bool(allow_in_advance),
                "done_at": None,
                "updated_at": created,
                "unscheduled_since": None if scheduled else created,
            }
            todo["plan"] = clean_text_field(plan, 280)
            todo["after_id"] = after_id
            todo["done_when"] = clean_text_field(done_when, 280)
            todo["labels"] = list(eff_labels)
            todo["label"] = eff_labels[0] if eff_labels else ""
            todo["finish_quality"] = None
            self.items.append(todo)
            self._save()
            return todo

    def update(self, tid, fields):
        with self.lock:
            for todo in self.items:
                if todo["id"] != tid:
                    continue
                new = dict(todo)
                scheduled_before = bool(todo.get("do") or todo.get("due"))
                if "text" in fields and str(fields["text"]).strip():
                    new["text"] = str(fields["text"]).strip()
                old_kind = todo.get("kind") or "task"
                if "kind" in fields:
                    kind_new = clean_kind(fields["kind"])
                elif old_kind == "task" and fields.get("repeat_days") not in (None, ""):
                    kind_new = "habit"
                else:
                    kind_new = old_kind
                if (
                    kind_new == "task"
                    and "kind" in fields
                    and fields.get("repeat_days") not in (None, "")
                ):
                    raise ValueError("repeating items are habits: use kind=habit")
                if kind_new == "habit":
                    if (
                        fields.get("parent") not in (None, "")
                        or fields.get("depends_on") not in (None, "")
                        or fields.get("after_id") not in (None, "")
                    ):
                        raise ValueError(
                            "habits cannot be a subtask, depend on a task, or be after a task"
                        )

                    def _habit_bool(key):
                        if key in fields:
                            return bool(fields[key])
                        return bool(todo.get(key)) if old_kind == "habit" else False

                    interval = clean_repeat_days(
                        fields["repeat_days"]
                        if "repeat_days" in fields
                        else (todo.get("repeat_days") if old_kind == "habit" else None)
                    )
                    if not interval:
                        raise ValueError("habits require repeat_days")
                    if fields.get("finish_quality") not in (None, "") and fields.get(
                        "finish_quality"
                    ) not in ("full", "good_enough"):
                        raise ValueError("finish_quality must be full or good_enough")
                    eff_plan = clean_text_field(
                        fields["plan"]
                        if "plan" in fields
                        else (todo.get("plan") if old_kind == "habit" else ""),
                        280,
                    )
                    eff_done_when = clean_text_field(
                        fields["done_when"]
                        if "done_when" in fields
                        else (todo.get("done_when") if old_kind == "habit" else ""),
                        280,
                    )
                    if "labels" in fields:
                        eff_labels = clean_labels(fields["labels"])
                    elif "label" in fields:
                        eff_labels = clean_labels(fields["label"])
                    else:
                        eff_labels = clean_labels(
                            todo.get("labels")
                            if todo.get("labels") is not None
                            else todo.get("label")
                        )
                    eff_do = clean_date(
                        fields["do"] if "do" in fields else todo.get("do")
                    )
                    eff_due = clean_date(
                        fields["due"] if "due" in fields else todo.get("due")
                    )
                    allow_in_advance = _habit_bool("allow_in_advance")
                    new.update(
                        {
                            "kind": "habit",
                            **empty_event_fields(),
                            "do": eff_do,
                            "due": eff_due,
                            "start": None,
                            "expire": True,
                            "parent": None,
                            "depends_on": None,
                            "repeat_days": interval,
                            "auto_reschedule": _habit_bool("auto_reschedule"),
                            "allow_in_advance": allow_in_advance,
                            "unscheduled_since": (
                                None
                                if eff_do or eff_due
                                else (
                                    todo.get("unscheduled_since")
                                    if old_kind == "habit"
                                    and todo.get("unscheduled_since")
                                    else time.time()
                                )
                            ),
                            "done": False,
                            "done_at": None,
                            "plan": eff_plan,
                            "after_id": None,
                            "done_when": eff_done_when,
                            "labels": eff_labels,
                            "label": eff_labels[0] if eff_labels else "",
                            "finish_quality": None,
                        }
                    )
                    new.pop("minutes", None)
                    if fields.get("done"):
                        scheduled = eff_due or eff_do
                        today_iso = datetime.date.today().isoformat()
                        if scheduled and scheduled > today_iso and not allow_in_advance:
                            raise ValueError("cannot check off in advance")
                        _reschedule_habit(new, interval)
                    new["updated_at"] = time.time()
                    todo.clear()
                    todo.update(new)
                    self._save()
                    return todo
                if kind_new == "block":
                    if fields.get("done"):
                        raise ValueError("time blocks cannot be checked off")
                    if (
                        fields.get("parent") not in (None, "")
                        or fields.get("depends_on") not in (None, "")
                        or fields.get("after_id") not in (None, "")
                    ):
                        raise ValueError(
                            "blocks cannot be a subtask, depend on a task, or be after a task"
                        )
                    eff_minutes = clean_minutes(
                        fields["minutes"]
                        if "minutes" in fields
                        else todo.get("minutes")
                    )
                    if "labels" in fields:
                        eff_labels = clean_labels(fields["labels"])
                    elif "label" in fields:
                        eff_labels = clean_labels(fields["label"])
                    else:
                        eff_labels = clean_labels(
                            todo.get("labels")
                            if todo.get("labels") is not None
                            else todo.get("label")
                        )
                    if not eff_labels:
                        raise ValueError("blocks require a label")
                    if "do" in fields:
                        eff_do = clean_date(fields["do"])
                    elif "due" in fields:
                        eff_do = clean_date(fields["due"])
                    else:
                        eff_do = (
                            todo.get("do") or todo.get("due") or todo.get("event_date")
                        )
                    if not eff_do:
                        raise ValueError("blocks require a date")
                    eff_start = clean_time(
                        fields["start_time"]
                        if "start_time" in fields
                        else (
                            todo.get("start_time")
                            if old_kind in ("block", "event")
                            else None
                        )
                    )
                    new.update(
                        {
                            "kind": "block",
                            **empty_event_fields(),
                            "do": eff_do,
                            "due": None,
                            "start": None,
                            "expire": False,
                            "parent": None,
                            "depends_on": None,
                            "repeat_days": None,
                            "auto_reschedule": False,
                            "allow_in_advance": False,
                            "done": False,
                            "done_at": None,
                            "plan": "",
                            "after_id": None,
                            "done_when": "",
                            "finish_quality": None,
                            "unscheduled_since": None,
                        }
                    )
                    new["labels"] = eff_labels
                    new["label"] = eff_labels[0] if eff_labels else ""
                    new["minutes"] = eff_minutes
                    new["start_time"] = eff_start
                    new["updated_at"] = time.time()
                    todo.clear()
                    todo.update(new)
                    self._save()
                    return todo
                if kind_new == "event":
                    if fields.get("done"):
                        raise ValueError("events cannot be checked off")
                    if (
                        fields.get("parent") not in (None, "")
                        or fields.get("depends_on") not in (None, "")
                        or fields.get("after_id") not in (None, "")
                    ):
                        raise ValueError(
                            "events cannot be a subtask, depend on a task, or be after a task"
                        )

                    def _ev(key, default=None):
                        if key in fields:
                            return fields[key]
                        return todo.get(key) if old_kind == "event" else default

                    _evf = clean_event_fields(
                        _ev("event_date"),
                        _ev("end_date"),
                        _ev("start_time"),
                        _ev("end_time"),
                        _ev("location", ""),
                        _ev("notes", ""),
                    )
                    new.update(
                        {
                            "kind": "event",
                            **_evf,
                            "done": False,
                            "do": None,
                            "due": None,
                            "start": None,
                            "expire": True,
                            "parent": None,
                            "depends_on": None,
                            "repeat_days": None,
                            "auto_reschedule": False,
                            "allow_in_advance": False,
                            "done_at": None,
                            "plan": "",
                            "after_id": None,
                            "done_when": "",
                            "finish_quality": None,
                            "unscheduled_since": None,
                        }
                    )
                    new.pop("minutes", None)
                    if "labels" in fields:
                        new["labels"] = clean_labels(fields["labels"])
                    elif "label" in fields:
                        new["labels"] = clean_labels(fields["label"])
                    else:
                        new["labels"] = clean_labels(
                            todo.get("labels")
                            if todo.get("labels") is not None
                            else todo.get("label")
                        )
                    new["label"] = new["labels"][0] if new["labels"] else ""
                    new["updated_at"] = time.time()
                    todo.clear()
                    todo.update(new)
                    self._save()
                    return todo
                checkoff_requested = (
                    bool(fields.get("done")) if "done" in fields else False
                )
                if "done" in fields:
                    new["done"] = bool(fields["done"])
                for key in ("do", "due", "start"):
                    if key in fields:
                        new[key] = clean_date(fields[key])
                if "expire" in fields:
                    new["expire"] = bool(fields["expire"])
                if "repeat_days" in fields:
                    new["repeat_days"] = clean_repeat_days(fields["repeat_days"])
                if "auto_reschedule" in fields:
                    new["auto_reschedule"] = bool(fields["auto_reschedule"])
                if "allow_in_advance" in fields:
                    new["allow_in_advance"] = bool(fields["allow_in_advance"])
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
                if "after_id" in fields:
                    new["after_id"] = _after_link(self.items, tid, fields["after_id"])
                if "plan" in fields:
                    new["plan"] = clean_text_field(fields["plan"], 280)
                if "done_when" in fields:
                    new["done_when"] = clean_text_field(fields["done_when"], 280)
                if "labels" in fields:
                    new["labels"] = clean_labels(fields["labels"])
                elif "label" in fields:
                    new["labels"] = clean_labels(fields["label"])
                new["labels"] = clean_labels(
                    new.get("labels")
                    if new.get("labels") is not None
                    else new.get("label")
                )
                new["label"] = new["labels"][0] if new["labels"] else ""
                if fields.get("finish_quality") not in (None, "") and fields.get(
                    "finish_quality"
                ) not in ("full", "good_enough"):
                    raise ValueError("finish_quality must be full or good_enough")
                repeat_days = int(new.get("repeat_days") or 0)
                habit_checkoff = checkoff_requested and repeat_days > 0
                if new.get("done") or habit_checkoff:
                    _check_start_date(new)
                    _check_dependency(self.items, new.get("depends_on"))
                    if habit_checkoff:
                        scheduled = new.get("due") or new.get("do")
                        today_iso = datetime.date.today().isoformat()
                        if (
                            scheduled
                            and scheduled > today_iso
                            and not new.get("allow_in_advance")
                        ):
                            raise ValueError("cannot check off in advance")
                if habit_checkoff:
                    _reschedule_habit(new, repeat_days)
                elif new.get("repeat_days") and new.get("done"):
                    new["done"] = False
                new["kind"] = "task"
                new.pop("repeat_from_completion", None)
                new.pop("minutes", None)
                new.update(empty_event_fields())
                if old_kind == "habit":
                    new["repeat_days"] = None
                    new["auto_reschedule"] = False
                    new["allow_in_advance"] = False
                if new.get("done"):
                    if not todo.get("done") or not todo.get("done_at"):
                        new["done_at"] = time.time()
                    if fields.get("finish_quality") in ("full", "good_enough"):
                        new["finish_quality"] = fields["finish_quality"]
                    elif checkoff_requested:
                        new["finish_quality"] = "full"
                    elif new.get("finish_quality") not in ("full", "good_enough"):
                        new["finish_quality"] = "full"
                else:
                    new["done_at"] = None
                    new["finish_quality"] = None
                new["updated_at"] = time.time()
                scheduled_after = bool(new.get("do") or new.get("due"))
                if scheduled_after:
                    new["unscheduled_since"] = None
                elif scheduled_before:
                    new["unscheduled_since"] = time.time()
                elif not new.get("unscheduled_since"):
                    new["unscheduled_since"] = time.time()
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

    def rename_label(self, old, new):
        """Rename a label on every item (case-insensitive match)."""
        old_clean = clean_label(old)
        new_clean = clean_label(new)
        if not old_clean:
            raise ValueError("label required")
        if not new_clean:
            raise ValueError("new label required")
        old_key = old_clean.lower()
        changed = 0
        with self.lock:
            for t in self.items:
                labs = clean_labels(t.get("labels") or t.get("label"))
                if old_key not in {x.lower() for x in labs}:
                    continue
                replaced = []
                seen = set()
                for lab in labs:
                    cand = new_clean if lab.lower() == old_key else lab
                    if cand.lower() in seen:
                        continue
                    seen.add(cand.lower())
                    replaced.append(cand)
                t["labels"] = replaced[:10]
                t["label"] = t["labels"][0] if t["labels"] else ""
                t["updated_at"] = time.time()
                changed += 1
            if changed:
                self._save()
        return changed

    def remove_label(self, label):
        """Remove a label from every item. Blocks left label-less are
        deleted (a block is a session for its label). Returns
        (items_changed, blocks_removed)."""
        key = clean_label(label).lower()
        if not key:
            raise ValueError("label required")
        changed = 0
        blocks_removed = 0
        with self.lock:
            kept = []
            for t in self.items:
                labs = clean_labels(t.get("labels") or t.get("label"))
                if key not in {x.lower() for x in labs}:
                    kept.append(t)
                    continue
                remaining = [x for x in labs if x.lower() != key]
                if t.get("kind") == "block" and not remaining:
                    blocks_removed += 1
                    continue
                t["labels"] = remaining
                t["label"] = remaining[0] if remaining else ""
                t["updated_at"] = time.time()
                changed += 1
                kept.append(t)
            if changed or blocks_removed:
                self.items = kept
                self._save()
        return changed, blocks_removed

    def import_items(self, plain, mode="merge"):
        """Import exported items (`replace` all or `merge` by id); validate atomically."""
        if mode not in ("merge", "replace"):
            raise ValueError("import mode must be merge or replace")
        if not isinstance(plain, list):
            raise ValueError("import items must be a list")
        cleaned = []
        seen = set()
        for raw in plain:
            if not isinstance(raw, dict):
                raise ValueError("imported items must be objects")
            text = str(raw.get("text") or "").strip()
            if not text:
                raise ValueError("imported item missing text")
            tid = str(raw.get("id") or "").strip()
            if not re.fullmatch(r"[0-9a-f]{8,}", tid):
                tid = uuid.uuid4().hex[:12]
            if tid in seen:
                raise ValueError("duplicate id in import: " + tid)
            seen.add(tid)
            item = dict(raw)
            item["id"] = tid
            item["text"] = text
            for key in ("do", "due", "start", "event_date", "end_date"):
                if key in item:
                    item[key] = clean_date(item[key])
            for key in ("start_time", "end_time"):
                if key in item:
                    item[key] = clean_time(item[key])
            if "kind" in item:
                item["kind"] = clean_kind(item["kind"])
            elif item.get("repeat_days") not in (None, ""):
                item["kind"] = "habit"
            if item.get("repeat_days") not in (None, ""):
                item["repeat_days"] = clean_repeat_days(item["repeat_days"])
            cleaned.append(item)
        cleaned = self._normalize_all(cleaned)
        for t in cleaned:
            if t.get("kind") == "event" and not t.get("event_date"):
                raise ValueError("imported event missing event_date")
        with self.lock:
            if mode == "replace":
                merged = cleaned
            else:
                merged = list(self.items)
                pos = {t["id"]: i for i, t in enumerate(merged)}
                for t in cleaned:
                    if t["id"] in pos:
                        merged[pos[t["id"]]] = t
                    else:
                        pos[t["id"]] = len(merged)
                        merged.append(t)
            self.items = self._normalize_all(merged)
            self._save()
            return len(cleaned)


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
        if path == "/api/import":
            body = self._body()
            try:
                count = self.store.import_items(
                    body.get("items"), body.get("mode", "merge")
                )
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json(
                {"imported": count, "mode": body.get("mode", "merge")}, 200
            )
        if path == "/api/labels/rename":
            body = self._body()
            try:
                changed = self.store.rename_label(body.get("from"), body.get("to"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"renamed": changed}, 200)
        if path == "/api/labels/remove":
            body = self._body()
            try:
                changed, blocks_removed = self.store.remove_label(body.get("label"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json(
                {"removed": changed, "blocks_removed": blocks_removed}, 200
            )
        if path == "/api/todos":
            body = self._body()
            try:
                created = self.store.add(
                    text=body.get("text"),
                    do=body.get("do"),
                    due=body.get("due"),
                    expire=body.get("expire", True),
                    parent=body.get("parent"),
                    depends_on=body.get("depends_on"),
                    repeat_days=body.get("repeat_days"),
                    auto_reschedule=body.get("auto_reschedule", False),
                    allow_in_advance=body.get("allow_in_advance", False),
                    start=body.get("start"),
                    kind=body.get("kind"),
                    event_date=body.get("event_date"),
                    end_date=body.get("end_date"),
                    start_time=body.get("start_time"),
                    end_time=body.get("end_time"),
                    location=body.get("location"),
                    notes=body.get("notes"),
                    plan=body.get("plan"),
                    after_id=body.get("after_id"),
                    done_when=body.get("done_when"),
                    label=body.get("label"),
                    labels=body.get("labels"),
                    minutes=body.get("minutes"),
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
