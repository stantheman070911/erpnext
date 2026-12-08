# erpnext_tw

Taiwan localization, compliance, and AI custom app built on top of **ERPNext (`version-16`)** as a dependency.

## Local Development (Docker Compose)

ERPNext and Frappe are not forked or vendored into this repository. `compose.yaml` pulls `frappe/erpnext:version-16`, mounts this repo into `/home/frappe/frappe-bench/apps/erpnext_tw`, creates `dev.localhost`, and installs `erpnext` + `erpnext_tw`.

### Start

```bash
docker-compose up
```

- Web UI: `http://localhost:8000`
- Login: `Administrator` / `admin` (override via `ADMIN_PASSWORD` in `.env`)

### Common Bench Commands

```bash
# Run migrations after adding DocTypes, fields, or patches
docker-compose exec app bench --site dev.localhost migrate

# Open an interactive Frappe console
docker-compose exec app bench --site dev.localhost console

# Run app tests (the first run on a fresh site completes the setup wizard with the Taiwan chart)
docker-compose exec app bench --site dev.localhost set-config allow_tests true
docker-compose exec app bench --site dev.localhost run-tests --app erpnext_tw
```

### Reset Local State

```bash
docker-compose down -v
```
