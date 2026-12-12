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
  are no delete buttons, and deletion is delayed ~5s with an **Undo** toast. Swipe right for
  **Good enough for now** (see below). Labelled hints pinned to the revealed edge say which
  direction does what while you swipe; small swipes snap back and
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
- Tasks **auto-delete by default** once their day (due, else do) has passed. Untick
  *Auto-delete when overdue* in the sheet (`expire: false`) and an overdue task instead rolls
  forward to today on read (both dates shift together, preserving any do→due gap) — i.e. it
  transfers to the next day, day after day, until it is done or re-dated.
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
- **Good enough for now:** tasks/habits carry an optional *Done when* minimum outcome.
  Swiping a row right (there is no button for this) stops for today without finishing a task:
  a task is rescheduled to its due date when that date is in the future (`do` becomes the due
  date), otherwise it is unscheduled (`do`/`due` cleared, restarting the 7-day unscheduled
  clock). For habits, swiping right counts as today's checkoff and advances to the next
  occurrence just like a full checkoff. (The API still accepts `finish_quality` on checkoff
  for compatibility.) To bring an item back instead, the editor's **Schedule for today** button
  saves any edits and schedules it for today.
- **Labels:** every kind carries any number of labels (`labels`, max 10; editor field is
  comma-separated, a leading `#` is stripped, grouping is case-insensitive; the legacy singular
  `label` is kept as a mirror of the first). Rows show muted `#tag` buttons — tap one (or use
  the header **Labels** menu) to filter the list to that label's tasks, with a clearable filter
  bar above the list. The Labels menu lists every label with its open count and supports inline
  **rename** and two-step **delete** across all items. Search also matches labels. Tasks dated
  **7+ days out** are grouped by label instead of by date bucket when 3 or more far-out items
  share a label (an item joins its first qualifying label) — the `#label` group sits at its
  soonest member's place in the timeline and sorts by date inside; labels with only 1–2 far-out
  items stay in their date buckets, as do near-term (under 7 days) items regardless of label.
- **Time blocks:** switch the sheet's type to **Block** to plan "spend X minutes on #label"
  (date + minutes + at least one label required, optional start time and title; blank titles
  become `60 min - #home`-style generated text from the first label). A block sits in its day's
  group like an event (no checkbox, never expires); its **N tasks** button expands the open
  top-level tasks carrying any of the block's labels — soonest first, including far-future
  ones, which is the point: you commit time to the group without scheduling every task.
  Checking tasks off inside the block works as normal; the block itself is removed by swiping
  it away when spent. Blocks can be converted to/from other kinds in the editor (converting
  to a block requires minutes + a label).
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
  reschedules it to the next occurrence instead of finishing it. Rescheduling is automatic and
  always anchors on the scheduled day: a checkoff advances the scheduled day by one interval,
  and missed occurrences roll forward in whole intervals on read to the next upcoming occurrence
  — never left overdue, never piling up as a backlog, never auto-checked-off. By default a
  habit **cannot be checked off before its scheduled date**; tick *Can check off in advance*
  (`allow_in_advance`) to allow it (each advance checkoff jumps another interval). Habits can't
  be subtasks or dependencies. Plain tasks can't carry a repeat interval (`repeat_days` on a
  task is rejected), but omitting `kind` with `repeat_days` implies a habit, and older repeating
  tasks migrate to habits on load. Unscheduled habits are subject to the 7-day unscheduled
  cleanup.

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
| `POST` | `/api/todos` | `{"text": "...", "do": "YYYY-MM-DD", "start": "YYYY-MM-DD", "due": "YYYY-MM-DD", "expire": true, "parent": "<id>", "depends_on": "<id>", "repeat_days": N, "auto_reschedule": false, "allow_in_advance": false, "kind": "task", "event_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM", "location": "...", "notes": "...", "label": "home", "labels": ["home"], "minutes": 60}` | create one (`start`/`do`/`due`/`expire`/`parent`/`depends_on`/`repeat_days`/`auto_reschedule`/`allow_in_advance`/`label`/`labels`/`minutes` optional; `kind` defaults to `task`; `expire` defaults to `true`, repeat/start options default `false`, `repeat_days` blank = one-off; events require `event_date`; blocks require a date, minutes, and a label) |
| `PATCH` | `/api/todos/<id>` | `{"done": true}` / `{"text": "..."}` / `{"start": "YYYY-MM-DD" or null, "do": "YYYY-MM-DD" or null, "due": "YYYY-MM-DD" or null}` / `{"repeat_days": N or null, "auto_reschedule": true, "allow_in_advance": true} / `{"kind": "event", "event_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "start_time": "HH:MM", "end_time": "HH:MM", "location": "...", "notes": "..."} / {"kind": "task"}`` / `{"parent": "<id> or null", "depends_on": "<id> or null"}` / `{"label": "home" or null}` / `{"labels": ["home", "garden"]}` | update one (`null`/empty clears a date/link/labels; habit checkoff reschedules; `labels` wins over `label` when both are sent) |
| `DELETE` | `/api/todos/<id>` | — | delete one (subtasks promoted; dependency links cleared) |
| `POST` | `/api/labels/rename` | `{"from": "home", "to": "house"}` | rename a label on every item (case-insensitive; merges duplicates) |
| `POST` | `/api/labels/remove` | `{"label": "home"}` | remove a label everywhere (blocks left with no labels are deleted) |
| `POST` | `/api/import` | `{"mode": "replace"\|"merge", "items": [...]}` | import exported items atomically (validated like stored data) |

A task is `{id, text, done, created, kind, start, do, due, expire, parent, depends_on, repeat_days, label, labels,
unscheduled_since,
event_date, end_date, start_time, end_time, location,
notes, minutes (blocks only), done_at, updated_at}` (`done_at` is set when a task is checked off, cleared on uncheck;
`updated_at` stamps every create/edit — the merge key for future local/sync modes); `kind` is `task` (default), `event`, `habit`, or `block` (habits require `repeat_days`, scheduled on
`due` else `do`); `start`/`do`/`due`/`event_date`/`end_date` are
`YYYY-MM-DD` strings or `null`, `start_time`/`end_time` are `HH:MM` or `null`.
`start` blocks checking off before that date; `expire` (default `true`) makes a task vanish once
its scheduled day has passed, while `expire: false` rolls it forward to today on read instead;
`parent` (`null` or a task id) makes it a subtask; `depends_on`
(`null` or a task id) blocks checking it off until that task is checked off;
`repeat_days` (`null` or positive integer) makes it a repeating habit scheduled on `due` else `do`;
`auto_reschedule` (default `false`) is a legacy no-op — habits always auto-reschedule.
Self-references, missing targets, and cycles are rejected; `done` can't become `true` while the
dependency isn't checked. Expired tasks are pruned when the list is read; expired habits are
always auto-rescheduled on read (rolled forward to their next occurrence) and are not checked
off automatically; habits cannot be checked off before their scheduled date unless
`allow_in_advance` is set.

## Theme

The UI uses [Web Awesome](https://webawesome.com/) 3.16.0, **vendored** under
`static/vendor/webawesome/` (loader, chunks, and the components actually used:
button, input, textarea, checkbox, icon, callout) with the default theme in
Web Awesome's dark scheme (`wa-dark`), remapped onto the
[Catppuccin Mocha](https://catppuccin.com) palette (`--ctp-*` variables;
mauve accent, crust text on pastel fills; flattened mantle form surfaces and
text-only tags keep the chrome quiet). Icons are Font Awesome SVGs served
locally from `static/vendor/icons/solid/` via `setIconPath`, so the app shell
needs no external requests. The page's `--gk-*` variables are aliased to Web
Awesome tokens (`--wa-color-*`) so existing custom CSS kept working through
the migration. Text selection/highlighting is disabled across the app chrome
(form fields remain selectable). To upgrade: replace the vendored files with
the same paths from a newer `@awesome.me/webawesome` package `dist-cdn/` build.

## Hosting

Deployed on **franz2** as a systemd service on `127.0.0.1:8470`, exposed to the tailnet with
`tailscale serve`:

```
https://franz2.tailf2d239.ts.net:8470
```

See `deploy/guikit-todo.service` and `deploy/install.sh`.
