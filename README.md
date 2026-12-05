# Axolotl Status

Internal, self-hosted monitoring, status page and incident management service.

The backend is Django + Django REST Framework. The frontend (`frontend/`) is a
React + TypeScript SPA that consumes the versioned REST API under `/api/v1` and
renders the public status pages.

## Requirements

- Python 3.13 (3.12 is also supported)
- PostgreSQL 15+

## Layout

```
.
├── backend/                 Django project and applications
│   ├── api/                 Cross-cutting HTTP layer (routers, errors, pagination)
│   ├── apps/                Domain applications
│   │   ├── accounts/        Users, roles, API tokens
│   │   ├── heartbeats/      Partitioned heartbeat storage and retention helpers
│   │   └── probes/          Probes, episodes, maintenance, scripts
│   ├── config/              Settings (base/dev/prod), URLs, WSGI/ASGI
│   ├── engine/              Probe engine (state machine, scheduling, executors)
│   └── tests/
├── frontend/                React SPA and public status page (see frontend/README.md)
├── docs/api/openapi.yaml    Generated API contract (checked in)
└── .agents/                 Local agent scratch space (git-ignored)
```

## Quick start

```bash
cd backend
python3.13 -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scriptsctivate
pip install -r requirements-dev.txt
cp .env.example .env             # manage.py loads it; then edit DATABASE_URL and secrets
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
python manage.py probe_worker    # separate process: active probing + push watchdog
python manage.py housekeeping    # separate process: rollups, partitions, retention
```

`requirements.txt` contains the pinned runtime dependencies for production;
`requirements-dev.txt` adds test and lint tooling. `uv` remains optional for
local development (`uv.lock`), but it is not needed to install or run the app.

The API contract is generated from the code and checked in at
`docs/api/openapi.yaml`:

```bash
cd backend
python manage.py spectacular --file ../docs/api/openapi.yaml --validate
```

## Common commands

```bash
make setup        # create .venv and install requirements-dev.txt
make lint         # ruff check
make format       # ruff format + fix
make test         # pytest
make check        # django system checks (dev settings)
make migrate      # apply migrations
make worker       # run the probe worker
make housekeeping # run rollups, partitions, snapshots and retention
```

## Containers

`docker-compose.yml` runs PostgreSQL, the web API, the probe worker, the
housekeeping process and nginx. The public status page JSON is served directly
from the snapshot volume; the API remains the fallback.

```bash
cp backend/.env.example .env   # then set DJANGO_SETTINGS_MODULE=config.settings.prod,
                              # DJANGO_SECRET_KEY (50+ chars), AXOLOTL_SECRET_KEY,
                              # DJANGO_ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS
docker compose up --build -d
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

## Configuration

All settings are environment variables. See `backend/.env.example` for the full
list. Production settings refuse to start when required secrets are missing.

## Frontend

The SPA and the public status page live in `frontend/`; see
[frontend/README.md](frontend/README.md). The handoff notes are in
[docs/frontend-handoff.md](docs/frontend-handoff.md) and the machine-readable
contract is [docs/api/openapi.yaml](docs/api/openapi.yaml).

```bash
cd frontend
npm install
npm run dev       # http://localhost:5173, proxies /api to 127.0.0.1:8000
```

## Security notes

- Session authentication with CSRF protection is the primary mechanism; API
  tokens are available for automation and are hashed at rest.
- Probe credentials are encrypted with Fernet using `AXOLOTL_SECRET_KEY`, which
  must be different from `DJANGO_SECRET_KEY`.
- The public status page is served from a file snapshot so it stays available
  when the database or the web process is down. It never reports "operational"
  for unknown data.
- Probe scripts run in a separate process without database credentials.
- Python probe CPU/memory limits are enforced on Linux. Windows development
  runs the same scripts with the hard timeout only, as production is Linux.
- Never commit `.env` files or logs. CI runs `detect-private-key` and ruff
  security rules.

## License

Internal use only. Not for redistribution.
