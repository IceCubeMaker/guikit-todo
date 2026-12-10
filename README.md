# guikit-todo

A small to-do list web app built with the [guikit](https://github.com/IceCubeMaker/guikit) web layer
(the same design tokens and `gk-*` widgets as the GTK apps on this machine), with a tiny stdlib
Python server that persists items to a JSON file.

- No build step, no dependencies: Python 3 stdlib + the vendored `guikit.css` / `guikit.js`.
- REST API (`/api/todos`) so the list survives reloads and is shared across browsers.
- Same look as the rest of the machine: colours come from guikit roles, so it restyles with the theme.
- Optional **due** and **do** dates per task. The list is grouped by the task's day (due, else do):
  each of the next 7 days, then `Next week`, `In 2 weeks`, `In 3 weeks`, `In a month`, `In 2 months`…
  `In half a year`, `In a year`, `In 2 years`…, with `Overdue` at the top and `No date` at the end.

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
| `POST` | `/api/todos` | `{"text": "...", "do": "YYYY-MM-DD", "due": "YYYY-MM-DD"}` | create one (`do`/`due` optional) |
| `PATCH` | `/api/todos/<id>` | `{"done": true}` / `{"text": "..."}` / `{"do": "YYYY-MM-DD", "due": null}` | update one (`null` clears a date) |
| `DELETE` | `/api/todos/<id>` | — | delete one |

A task is `{id, text, done, created, do, due}`; `do` and `due` are `YYYY-MM-DD` strings or `null`.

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
