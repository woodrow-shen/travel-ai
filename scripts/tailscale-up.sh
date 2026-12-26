#!/usr/bin/env bash
# Run Travel-AI on this machine and share it with your tailnet over HTTPS.
# Not public: only devices signed in to your tailnet can open it.
#
#   scripts/tailscale-up.sh          build, start and share
#   scripts/tailscale-up.sh down     stop sharing (containers keep running)
#
# TAILSCALE_PORT (default 8443) can be 443 if nothing else uses it.
set -euo pipefail
cd "$(dirname "$0")/.."

port="${TAILSCALE_PORT:-8443}"

if [ "${1:-up}" = down ]; then
  tailscale serve --https="$port" --set-path /api/v1 off || true
  tailscale serve --https="$port" off
  exit
fi

host=$(tailscale status --json | python3 -c \
  'import json, sys; d = json.load(sys.stdin); print((d.get("CertDomains") or [""])[0])')
if [ -z "$host" ]; then
  echo "Tailscale is not connected, or HTTPS certificates are off (admin console > DNS)." >&2
  exit 1
fi
export TAILSCALE_URL="https://$host"
[ "$port" = 443 ] || TAILSCALE_URL="$TAILSCALE_URL:$port"

# Refuse to replace something else that is already served on this port
if tailscale serve status --json | PORT="$port" python3 -c '
import json, os, sys
web = json.load(sys.stdin).get("Web") or {}
root = [h.get("/", {}).get("Proxy", "") for k, v in web.items()
        if k.endswith(":" + os.environ["PORT"]) for h in [v.get("Handlers") or {}]]
sys.exit(0 if any(p and p != "http://127.0.0.1:3000" for p in root) else 1)'; then
  echo "Port $port already serves something else (tailscale serve status). Set TAILSCALE_PORT." >&2
  exit 1
fi

docker compose -f docker-compose.yml -f docker-compose.tailscale.yml up -d --build

# Email and Google links use /api/v1 on the backend; the frontend handles the rest
tailscale serve --bg --https="$port" http://127.0.0.1:3000 >/dev/null
tailscale serve --bg --https="$port" --set-path /api/v1 http://127.0.0.1:8000/api/v1 >/dev/null

echo
echo "Open:                 $TAILSCALE_URL"
echo "Google redirect URI:  $TAILSCALE_URL/api/v1/auth/google/callback"
