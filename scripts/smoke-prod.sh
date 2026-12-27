#!/usr/bin/env bash
# Build the production images and run them with docker-compose.prod.yml, then check that
# the deployment works: migrations applied, API proxy, no open /admin, secrets enforced.
# Uses throwaway values, its own project name and volumes, and never reads .env.
set -euo pipefail
cd "$(dirname "$0")/.."

export POSTGRES_USER=smoke POSTGRES_PASSWORD=smoke POSTGRES_DB=smoke
# Plain postgresql://, as Railway provides it
export DATABASE_URL=postgresql://smoke:smoke@db:5432/smoke
export REDIS_URL=redis://redis:6379/0
export FRONTEND_URL=http://frontend:3000 BACKEND_URL=http://backend:8000
export SECRET_KEY=smoke-secret-key JWT_SECRET_KEY=smoke-jwt-secret-key
# Do not inherit real credentials or overrides from the caller's shell
unset RAPIDAPI_KEY ANTHROPIC_API_KEY SMTP_USER SMTP_PASSWORD ADMIN_ENABLED ADMIN_PASSWORD NEXT_PUBLIC_API_URL

dc() { docker compose --env-file /dev/null -p travelai-smoke -f docker-compose.prod.yml "$@"; }

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then dc ps -a; dc logs --tail 40 migrate backend frontend monitor; fi
  dc down --volumes --rmi local --remove-orphans >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

dc build
dc up -d backend frontend monitor

echo "== migrations applied"
dc exec -T backend alembic current 2>/dev/null | grep "(head)"

echo "== HTTP checks"
dc exec -T backend python - <<'PY'
import time, urllib.error, urllib.request

def status(url):
    try:
        return urllib.request.urlopen(url, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code

def expect(url, *codes):
    for _ in range(30):
        try:
            got = status(url)
            break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit(f"FAIL {url}: no answer")
    print("ok  " if got in codes else "FAIL", got, url)
    if got not in codes:
        raise SystemExit(1)

expect("http://backend:8000/health", 200)
expect("http://backend:8000/admin/", 404)
expect("http://frontend:3000/en", 200)
# 401/403 comes from the backend, so the frontend's /api proxy reaches it
expect("http://frontend:3000/api/auth/me", 401, 403)
PY

echo "== monitor is running"
[ -n "$(dc ps monitor --status running --quiet)" ]

echo "== backend listens on PORT"
dc run --rm -T -d --no-deps --name travelai-smoke-port -e PORT=9123 backend >/dev/null
trap 'docker rm -f travelai-smoke-port >/dev/null 2>&1; cleanup' EXIT
for _ in $(seq 20); do
  if docker exec travelai-smoke-port python -c \
    "import urllib.request as u; u.urlopen('http://localhost:9123/health')" 2>/dev/null; then ok=1; break; fi
  sleep 1
done
[ "${ok:-}" = 1 ]

echo "== public default secrets are refused"
for svc in backend monitor; do
  if dc run --rm -T --no-deps -e SECRET_KEY=change-me-in-production "$svc" \
    python -c "import app.config" >/dev/null 2>&1; then
    echo "FAIL: $svc started with a public default secret"; exit 1
  fi
done

echo "Production smoke test passed"
