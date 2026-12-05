#!/usr/bin/env bash
set -euo pipefail

BENCH_DIR="/home/frappe/frappe-bench"
APP_NAME="erpnext_tw"
APP_DIR="$BENCH_DIR/apps/$APP_NAME"
SITE_NAME="${SITE_NAME:-dev.localhost}"
DB_HOST="${DB_HOST:-db}"
DB_PORT="${DB_PORT:-3306}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"
REDIS_CACHE="${REDIS_CACHE:-redis://redis-cache:6379}"
REDIS_QUEUE="${REDIS_QUEUE:-redis://redis-queue:6379}"

cd "$BENCH_DIR"

# 1. Register mounted custom app in the bench Python environment
SITE_PACKAGES="$("$BENCH_DIR/env/bin/python" -c "import sysconfig; print(sysconfig.get_paths()['purelib'])")"
echo "$APP_DIR" > "$SITE_PACKAGES/$APP_NAME.pth"

# Worker, scheduler and socketio pass their command as arguments. The app service
# owns bench config and site creation; compose starts them once it is healthy.
if [ "$#" -gt 0 ]; then
  exec "$@"
fi

# 2. Register custom app in sites/apps.txt and configure shared bench settings
"$BENCH_DIR/env/bin/python" - <<PY
import json
from pathlib import Path

apps_path = Path("$BENCH_DIR/sites/apps.txt")
apps = [a.strip() for a in apps_path.read_text().splitlines() if a.strip()] if apps_path.exists() else []
if "$APP_NAME" not in apps:
    apps.append("$APP_NAME")
apps_path.write_text("\n".join(apps) + "\n")

cfg_path = Path("$BENCH_DIR/sites/common_site_config.json")
cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
cfg.update({
    "db_host": "$DB_HOST",
    "db_port": int("$DB_PORT"),
    "redis_cache": "$REDIS_CACHE",
    "redis_queue": "$REDIS_QUEUE",
    "redis_socketio": "$REDIS_CACHE",
    # socketio authenticates each connection by calling back to the web server
    "webserver_host": "app",
    "webserver_port": 8000,
    "developer_mode": 1,
    "default_site": "$SITE_NAME",
})
cfg_path.write_text(json.dumps(cfg, indent=2) + "\n")
PY

echo "$SITE_NAME" > "$BENCH_DIR/sites/currentsite.txt"

# 4. Create site and install ERPNext + erpnext_tw on first boot
if [ ! -f "$BENCH_DIR/sites/$SITE_NAME/site_config.json" ]; then
  bench new-site "$SITE_NAME" \
    --mariadb-user-host-login-scope=% \
    --db-root-password "$DB_ROOT_PASSWORD" \
    --admin-password "$ADMIN_PASSWORD" \
    --install-app erpnext \
    --install-app "$APP_NAME" \
    --set-default
fi

# 5. Compile zh_TW .po to .mo for every app: the sites volume holds no compiled translations,
#    so without this the desk shows English. erpnext_tw/locale/zh_TW.po covers every string the
#    simplified zh catalog would supply. Clearing the cache drops translations merged before.
bench compile-po-to-mo --locale zh_TW
bench --site "$SITE_NAME" clear-cache

# 6. Start live-reloading Frappe dev server
exec bench --site "$SITE_NAME" serve --port 8000
