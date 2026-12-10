# guikit-todo

A small to-do list web app built with the [guikit](https://github.com/IceCubeMaker/guikit) web layer
(the same design tokens and `gk-*` widgets as the GTK apps on this machine), with a tiny stdlib
Python server that persists items to a JSON file.

- No build step, no dependencies: Python 3 stdlib + the vendored `guikit.css` / `guikit.js`.
- REST API (`/api/todos`) so the list survives reloads and is shared across browsers.
- Same look as the rest of the machine: colours come from guikit roles, so it restyles with the theme.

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
| `POST` | `/api/todos` | `{"text": "..."}` | create one |
| `PATCH` | `/api/todos/<id>` | `{"done": true}` / `{"text": "..."}` | update one |
| `DELETE` | `/api/todos/<id>` | — | delete one |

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
