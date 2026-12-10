#!/usr/bin/env bash
# Install/refresh guikit-todo on the host it runs on (franz2): systemd unit + tailnet serve.
# Run from a checkout:  ./deploy/install.sh
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8470}"
UNIT=guikit-todo.service
TS_BIN="${TAILSCALE_BIN:-/home/franz/global/tailscale}"
TS_SOCK="${TAILSCALE_SOCKET:-/run/user/1000/tailscaled.sock}"

echo "==> installing $UNIT from $REPO"
sudo install -m 644 "$REPO/deploy/$UNIT" "/etc/systemd/system/$UNIT"
sudo systemctl daemon-reload
sudo systemctl enable --now "$UNIT"
sleep 1
sudo systemctl --no-pager --lines=0 status "$UNIT" || true

echo "==> exposing on the tailnet at :$PORT"
"$TS_BIN" --socket "$TS_SOCK" serve --bg --https="$PORT" "http://127.0.0.1:$PORT"

host="$("$TS_BIN" --socket "$TS_SOCK" status --json 2>/dev/null \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo franz2)"
echo "==> done: https://$host:$PORT"
