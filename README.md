# guikit-todo

A small to-do list web app built with [Web Awesome](https://webawesome.com/) web components
(pinned CDN build, dark theme mapped onto the machine's pink brand), with a tiny stdlib
Python server that persists items to a JSON file.

- No build step: Python 3 stdlib server; Web Awesome 3.16.0 is vendored under `static/vendor/`.
- REST API (`/api/todos`) so the list survives reloads and is shared across browsers.
- Dark Web Awesome theme (pink brand) mapped onto the previous guikit colour roles
  (`--gk-*` aliases in the page CSS), so the look stayed put.
- One bottom composer for adding and editing (like Todoist): type a task and press Add, or tap a
  task to open the same sheet with its name, Start/Do/Due dates and options.
- **Search** at the very top: filters by title (and event location/notes); matching subtasks keep
  their parent context; the Today progress bar hides while searching; `/` focuses it on desktop.
- **Export / Import JSON:** header buttons download the full list as
  `guikit-todo-YYYY-MM-DD.json` and import it back (replace-all or merge by id), the transfer
  format for backups and future local/sync modes. Every item carries `updated_at`.
- **Swipe actions (only way to delete):** swipe a row left (past ~90px) to delete it — there
  are no delete buttons. Deletion is delayed ~5s with an **Undo** toast — or swipe right to
  schedule it for today; small swipes snap back and
  vertical scrolling never triggers it. The phone viewport is locked to the screen
  (`user-scalable=no`, `touch-action: pan-y`, `viewport-fit=cover`) — scroll only, no pinch zoom.
- **Installable PWA:** `manifest.webmanifest` + `sw.js` (app-shell cache; API always network)
  + generated pink bullet-check icons. Android/Chrome: install via browser menu. iPhone
  Safari: Share -> Add to Home Screen. The shell and Web Awesome CDN assets are cached after
  first load, so relaunching works offline (data still needs the server).
- **Bullet-journal style (kept simple):** a plain paper list — bullet glyphs per kind
  (• task, ○ event, ◆ habit, × finished) that are themselves the checkboxes
  (tap •/◆ to check off, × to undo), ruled row lines, and warm paper colours.
  No decoration beyond that.
- **Symbols over words:** controls and field labels use Web Awesome/Font Awesome line icons (list/calendar/bolt,
  check/clock/undo, chart, pin, …) with full text on wide screens and icon-only on narrow screens;
  tooltips/ARIA labels keep the words. Countdown chips read `deleted in N days` (then hours/minutes).
- **Start**, **due** and **do** dates per task. Start blocks checking a task off until that day;
  the list is grouped by the task's day (due, else do):
  each of the next 7 days, then `Next week`, `In 2 weeks`, `In 3 weeks`, `In a month`, `In 2 months`…
  `In half a year`, `In a year`, `In 2 years`…, with `Today` first, then `No date`, `Overdue`.
  Unscheduled tasks are shown as if scheduled on the day they will be auto-deleted
  (`unscheduled_since` + 7 days), so they surface in that day's group — except tasks with a
  future *Start*, which are exempt from the 7-day deletion until that date (the clock then
  counts from the start date) and are grouped/sorted by their start date; the rare item with no
  deletion timestamp falls back to `No date`, which starts collapsed to a 3-item preview
  (`Show all` / tap its heading to expand; remembered, and search always shows matches).
  The `Today` section has a progress bar (`done / total`, including rendered subtasks, `0%` when
  empty); it updates as tasks are checked off.
- Tasks **expire by default**: once their day (due, else do) has passed they vanish. Untick
  *Disappear when overdue* in the sheet to keep one around.
- **Next step slot:** at the very top of the list, one spotlit actionable item (unblocked and
  started; due-today/overdue first, then habits due, then the oldest undated). Skip (›) rotates to
  the next candidate for the session; checking it off advances the slot. Hidden while searching.
- **Finished tasks:** checking a task off moves it to a **Finished** section at the bottom
  (most recently finished first; unchecking returns it). Finished tasks are auto-deleted
  **1 day** after completion (`done_at`); there is no manual clear button. The Today progress
  bar still counts today's finished tasks.
- **Unscheduled cleanup:** a task with neither *Do* nor *Due* is auto-deleted after **7 days**
  unscheduled. `unscheduled_since` tracks when it became unscheduled; scheduling clears it;
  removing the last date restarts it. The server prunes on read; an open page re-checks.
  Undated rows show a `deleted in N days` countdown (hours/minutes near the deadline).
- **Subtasks:** pick another task under *Subtask of* in the editor; subtasks render indented
  under their parent. Unlimited nesting; deleting a parent promotes its subtasks. (No dragging.)
- **Dependencies:** pick another task under *Depends on*; a task can't be checked off until its
  dependency is checked off. Cycles, self-references, and missing targets are rejected.
- **Good enough:** tasks/habits carry an optional *Done when* minimum outcome. The Next-step slot
  and editor offer a ◐ **Good enough** finish that counts exactly like a normal finish
  (habit good-enough checkoffs advance and count fully toward strength); Finished shows ◐.
- **Plan + After task:** an optional if–then plan line (“After coffee, I will …”, shown as small
  text above the title) for tasks/habits, and an *After task* ordering link — the Next-step slot
  won't offer a task until its predecessor is done, though manual checkoff isn't blocked by it.
- **Events:** switch the sheet's type to **Event** (or `kind: "event"`) for things that happen at
  a time rather than things to do: required date, optional end date, start/end times, location,
  and notes. Events have no checkbox and can't be checked off; they never expire and aren't
  subject to the 7-day unscheduled cleanup; they can't be subtasks or dependencies. They appear
  in the same date groups ahead of that day's tasks, times first, and are excluded from the
  `Today` progress bar. Multi-day events are grouped on their start date.
- **Habits** are their own kind (`kind: "habit"`, like tasks and events): switch the sheet's type
  to **Habit**, set *Next occurrence* and *Repeat every* N days (required); checking one off
  reschedules it to the next occurrence instead of finishing it; you can check it off in advance
  (when allowed) and it jumps another interval; scheduled habits aren't removed when a scheduled
  day passes. Habits can't be subtasks or dependencies. Plain tasks can't carry a repeat interval
  (`repeat_days` on a task is rejected), but omitting `kind` with `repeat_days` implies a habit,
  and older repeating tasks migrate to habits on load. Unscheduled habits are subject to the
  7-day unscheduled cleanup.
- **Can check off in advance** (habits): when off, scheduled-future checkoffs are rejected;
  when on, checking off in advance advances another interval. (Independently, *Start* can block
  checkoff until a date.)
  
  - **Habit strength `0..100`:** shown on repeating tasks; `round(100 * checkoffs /
    (checkoffs + expired_reschedules))`, clamped `0..100`, `0` before any history. `checkoffs`
    counts habit checkoffs; `expired_reschedules` counts expired reschedules. Specifically,
    expired reschedules are counted only when *Schedule next interval after completion* is
    **off**.
  - *Schedule next interval after completion* (off by default): when checking off, advance from
    the currently scheduled day or today, whichever is later, instead of strictly advancing from
    the original scheduled day.
  - *Auto-reschedule if expired* (off by default): if an unchecked habit's scheduled day passed,
    it is automatically rolled forward in whole intervals to its next upcoming occurrence (not
    left overdue; it is not checked off for you). Applies only when *Schedule next interval after
    completion* is **off**.

## Run

```bash
python3 server.py                 # http://127.0.0.1:8470
python3 server.py --port 9000 --host 0.0.0.0
```

Data lives in `data/todos.json` (override with `--data PATH`). It is created on first add and is
git-ignored.

## Layout

```
server.py            stdlib HTTP server: static files + JSON API
static/index.html    the app (Web Awesome components + custom CSS on WA tokens)
deploy/              systemd unit used to host it on franz2
```

## API

| Method | Path | Body | Does |
|---|---|---|---|
| `GET` | `/api/todos` | — | list all to-dos |
| `POST` | `/api/todos` | `{"text": "...", "do": "YYYY-MM-DD", "start": "YYYY-MM-DD", "due": "YYYY-MM-DD", "expire": true, "parent": "<id>", "depends_on": "<id>", "repeat_days": N, "repeat_from_completion": false, "auto_reschedule": false, "allow_in_advance": false, "kind": "task", "event_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM", "location": "...", "notes": "..."}` | create one (`start`/`do`/`due`/`expire`/`parent`/`depends_on`/`repeat_days`/`repeat_from_completion`/`auto_reschedule`/`allow_in_advance` optional; `kind` defaults to `task`; `expire` defaults to `true`, repeat/start options default `false`, `repeat_days` blank = one-off; events require `event_date`) |
| `PATCH` | `/api/todos/<id>` | `{"done": true}` / `{"text": "..."}` / `{"start": "YYYY-MM-DD" or null, "do": "YYYY-MM-DD" or null, "due": "YYYY-MM-DD" or null}` / `{"repeat_days": N or null, "repeat_from_completion": true, "auto_reschedule": true, "allow_in_advance": true} / `{"kind": "event", "event_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM", "location": "...", "notes": "..."} / {"kind": "task"}`` / `{"parent": "<id> or null", "depends_on": "<id> or null"}` | update one (`null` clears a date/link; habit checkoff reschedules) |
| `DELETE` | `/api/todos/<id>` | — | delete one (subtasks promoted; dependency links cleared) |
| `POST` | `/api/import` | `{"mode": "replace"\|"merge", "items": [...]}` | import exported items atomically (validated like stored data) |

A task is `{id, text, done, created, kind, start, do, due, expire, parent, depends_on, repeat_days,
repeat_from_completion, auto_reschedule, allow_in_advance, unscheduled_since, habit_checkoffs,
habit_expired_reschedules, habit_strength, event_date, end_date, start_time, end_time, location,
notes, done_at, updated_at}` (`done_at` is set when a task is checked off, cleared on uncheck;
`updated_at` stamps every create/edit — the merge key for future local/sync modes); `kind` is `task` (default), `event`, or `habit` (habits require `repeat_days`, scheduled on
`due` else `do`); `start`/`do`/`due`/`event_date`/`end_date` are
`YYYY-MM-DD` strings or `null`, `start_time`/`end_time` are `HH:MM` or `null`.
`start` blocks checking off before that date; `expire` (default `true`) makes it vanish once its
scheduled day has passed; `parent` (`null` or a task id) makes it a subtask; `depends_on`
(`null` or a task id) blocks checking it off until that task is checked off;
`repeat_days` (`null` or positive integer) makes it a repeating habit scheduled on `due` else `do`,
`repeat_from_completion` / `auto_reschedule` (both default `false`) tune rescheduling,
`habit_checkoffs` / `habit_expired_reschedules` count history, `habit_strength` (0-100) is derived. 
Self-references, missing targets, and cycles are rejected; `done` can't become `true` while the
dependency isn't checked. Expired tasks are pruned when the list is read; expired habits are only
auto-rescheduled when `auto_reschedule` is on **and** `repeat_from_completion` is off, and are not
checked off automatically.

## Theme

The UI uses [Web Awesome](https://webawesome.com/) 3.16.0, **vendored** under
`static/vendor/webawesome/` (loader, chunks, and the components actually used:
button, input, textarea, checkbox, icon, callout) with the default theme,
pink brand, and a light colour scheme. Icons are Font Awesome SVGs served
locally from `static/vendor/icons/solid/` via `setIconPath`, so the app shell
needs no external requests. The page's `--gk-*` variables are aliased to Web
Awesome tokens (`--wa-color-*`) so existing custom CSS kept working through
the migration. To upgrade: replace the vendored files with the same paths
from a newer `@awesome.me/webawesome` package `dist-cdn/` build.

## Hosting

Deployed on **franz2** as a systemd service on `127.0.0.1:8470`, exposed to the tailnet with
`tailscale serve`:

```
https://franz2.tailf2d239.ts.net:8470
```

See `deploy/guikit-todo.service` and `deploy/install.sh`.
