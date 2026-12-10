# guikit-todo

A small to-do list web app built with the [guikit](https://github.com/IceCubeMaker/guikit) web layer
(the same design tokens and `gk-*` widgets as the GTK apps on this machine), with a tiny stdlib
Python server that persists items to a JSON file.

- No build step, no dependencies: Python 3 stdlib + the vendored `guikit.css` / `guikit.js`.
- REST API (`/api/todos`) so the list survives reloads and is shared across browsers.
- Same look as the rest of the machine: colours come from guikit roles, so it restyles with the theme.
- One bottom composer for adding and editing (like Todoist): type a task and press Add, or tap a
  task to open the same sheet with its name, Do/Due dates and options.
- **Due** and **do** dates per task. The list is grouped by the task's day (due, else do):
  each of the next 7 days, then `Next week`, `In 2 weeks`, `In 3 weeks`, `In a month`, `In 2 months`…
  `In half a year`, `In a year`, `In 2 years`…, with `Overdue` at the top and `No date` at the end.
- Tasks **expire by default**: once their day (due, else do) has passed they vanish. Untick
  *Disappear when overdue* in the sheet to keep one around.
- **Subtasks:** pick another task under *Subtask of* in the editor; subtasks render indented
  under their parent. Unlimited nesting; deleting a parent promotes its subtasks. (No dragging.)
- **Dependencies:** pick another task under *Depends on*; a task can't be checked off until its
  dependency is checked off. Cycles, self-references, and missing targets are rejected.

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
static/index.html    the app (guikit web layer)
static/guikit.css    generated design tokens + gk-* widgets
static/guikit.js     live reload + gk.toast and the motion layer
deploy/              systemd unit used to host it on franz2
```

## API

| Method | Path | Body | Does |
|---|---|---|---|
| `GET` | `/api/todos` | — | list all to-dos |
| `POST` | `/api/todos` | `{"text": "...", "do": "YYYY-MM-DD", "due": "YYYY-MM-DD", "expire": true, "parent": "<id>", "depends_on": "<id>"}` | create one (`do`/`due`/`expire`/`parent`/`depends_on` optional; `expire` defaults to `true`) |
| `PATCH` | `/api/todos/<id>` | `{"done": true}` / `{"text": "..."}` / `{"parent": "<id> or null", "depends_on": "<id> or null"}` | update one (`null` clears a date/link) |
| `DELETE` | `/api/todos/<id>` | — | delete one (subtasks promoted; dependency links cleared) |

A task is `{id, text, done, created, do, due, expire, parent, depends_on}`; `do`/`due` are
`YYYY-MM-DD` strings or `null`, `expire` (default `true`) marks it to vanish once its day has
passed, `parent` (`null` or a task id) makes it a subtask, and `depends_on` (`null` or a task id)
blocks checking it off until that task is checked off. Self-references, missing targets, and cycles
are rejected; `done` can't become `true` while the dependency isn't checked. Expired tasks are
pruned when the list is read.

## Regenerating the theme

`static/guikit.css` and `static/guikit.js` are produced by the guikit web layer, so the app matches
the current desktop theme:

```bash
python3 ../guikit/web/guikit_web.py static
```

## Hosting

Deployed on **franz2** as a systemd service on `127.0.0.1:8470`, exposed to the tailnet with
`tailscale serve`:

```
https://franz2.tailf2d239.ts.net:8470
```

See `deploy/guikit-todo.service` and `deploy/install.sh`.
