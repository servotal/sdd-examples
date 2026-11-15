# 🍊 Hello World API — Simple API

Simple API that returns a "Hello, World!" message.
This project is designed to demonstrate the basics of creating a RESTful API.

## Requirements

- Python ≥ 3.12 and [uv](https://docs.astral.sh/uv/)
- Environment variable `CURRENT_ENV` (required; the app refuses to start without it)

```bash
uv sync
source .venv/bin/activate
```

All commands below are run from the project root (`helloworld_api/`).

## Configuration

There are two `configs/` folders on purpose; they hold different things:

| Folder | Contents | Used at runtime |
|---|---|---|
| `configs/` (project root) | `config.<env>.yaml` (service host/port, credentials...) and `setup.yaml` (directories such as `swagger`, `states`, `persist`) | Yes |
| `helloworld_api/configs/` (inside the package) | `logging.json` (log format, handlers, `operations.log`) and `example.*` templates to copy | `logging.json` only; the `example.*` files are templates |

`config.<env>.yaml` and `setup.yaml` are searched in this order, first match wins:

1. `CONFIG_DIR` (environment variable, absolute or relative)
2. `<project root>/configs`
3. `<cwd>/configs`
4. `<package>/configs` (fallback)

`<env>` is the value of `CURRENT_ENV` (`config.local.yaml` for `CURRENT_ENV=local`); `.json` is also
accepted. `logging.json` is always read from `helloworld_api/configs/` unless you pass `--logconfigfile`.
The log file `operations.log` is written in the current working directory.

`configs/config.*.yaml` can hold credentials: it is git-ignored, so do not commit it. Copy
`helloworld_api/configs/example.*` as a starting point.

## Running

### 1. Development: `python -m`

Uses Connexion's built-in server (`app.main`, uvicorn under the hood; the app is a Connexion `AsyncApp`, no Flask). Host and port come from the
`service` section of `configs/config.<env>.yaml` (`127.0.0.1:8080` in `config.local.yaml`).

```bash
CURRENT_ENV=local python -m helloworld_api -l DEBUG -s
```

App options go directly on the command line:

| Option | Description |
|---|---|
| `-l, --loglevel` | `DEBUG`, `INFO`, `WARNING`, `ERROR` (default), `CRITICAL` |
| `-s, --stream` | Also log to the console (besides `operations.log`) |
| `-q, --quiet` | Disable all output |
| `-c, --configfile` | Use a specific JSON/YAML config file |

### 2. Gunicorn

Connexion 3 is ASGI, so gunicorn must use the **uvicorn worker**, and the app is
built by the factory `main_gunicorn()` (the parentheses and quotes are required):

```bash
CURRENT_ENV=local gunicorn 'helloworld_api.app:main_gunicorn()' \
  -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:9090 -w 1 --reload --timeout 900
```

Gunicorn's command line belongs to gunicorn, so **app options are passed via
`APP_ARGS`**. The two log levels are independent:

- `APP_ARGS="-l DEBUG -s"` → application log level
- `--log-level debug` → gunicorn's own log level

```bash
CURRENT_ENV=local APP_ARGS="-l DEBUG -s" gunicorn 'helloworld_api.app:main_gunicorn()' \
  -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:9090 -w 1 --reload --timeout 900 --log-level debug
```

### 3. Docker

Multi-stage image: dependencies are installed with `uv` from `uv.lock`, and the
runtime runs gunicorn + uvicorn worker as a non-root user on port `9090`.

```bash
docker build -t helloworld-api .
```

```bash
docker run --rm -p 9090:9090 helloworld-api
```

Configurable through environment variables:

| Variable | Default | Description |
|---|---|---|
| `CURRENT_ENV` | `local` | Selects `configs/config.<env>.yaml` |
| `APP_ARGS` | *(empty)* | App options, e.g. `-l DEBUG -s` |
| `WEB_CONCURRENCY` | `1` | Number of gunicorn workers |
| `CONFIG_DIR` | — | Alternative config directory (e.g. a mounted volume) |

```bash
docker run --rm -p 9090:9090 -e APP_ARGS="-l DEBUG -s" -e WEB_CONCURRENCY=2 helloworld-api
```

The image includes `configs/`. To use other configs without rebuilding, mount them:

```bash
docker run --rm -p 9090:9090 -v "$PWD/configs:/config:ro" -e CONFIG_DIR=/config -e CURRENT_ENV=pro helloworld-api
```

## Endpoints

Everything is served under `/hello/v1.0` (so `GET /` returns 404), except `/metrics`:

| Path | Description |
|---|---|
| `/hello/v1.0/ui/` | Swagger UI |
| `/hello/v1.0/openapi.json` | OpenAPI spec |
| `/hello/v1.0/auxiliar/version` | Build version (`BUILD_VERSION` env var) |
| `/hello/v1.0/health` | In the OpenAPI spec. Only `{"status": "UP"\|"DOWN"}` (200 / 503), no dependency details |
| `/hello/v1.0/z/health/liveness` | Always 200 while the process is alive (fixed, runs nothing) |
| `/hello/v1.0/z/health/readiness` | Infra probe. Detailed state with `components` (200 UP / 503 DOWN) |
| `/hello/v1.0/z/info` | App name, version, host |
| `/hello/v1.0/z/version` | Version |
| `/metrics` | Prometheus metrics (at the root, not under `/hello/v1.0`) |

## Health

| Endpoint | Defined by | Response |
|---|---|---|
| `/hello/v1.0/z/health/liveness` | `core/management.py` (fixed) | Always `200 {"status": "UP"}` |
| `/hello/v1.0/z/health/readiness` | the developer, in `api/health.py` | Detailed: `{"status", "components"}`, 200 / 503 |
| `/hello/v1.0/health` (in the spec) | the developer, in `api/health.py` | Only `{"status": "UP"\|"DOWN"}`, 200 / 503 |

The developer defines **when the service is ready** only in
[`helloworld_api/api/health.py`](helloworld_api/api/health.py), in `readiness()`. The plumbing
(routes, global timeout, metrics) lives in `core/management.py` and is not edited.
`readiness()` is async and returns the detailed state; `run_checks` builds it from plain checks
(sync or async callables returning truthy; an exception or a timeout counts as DOWN) and runs
them concurrently:

```python
async def readiness():
    return await run_checks({
        'db': lambda: ping_db(CONFIG),                  # CONFIG = loaded configuration
        'upstream': tcp_check('db.internal', 5432),     # ready-made TCP check
    })
```

State returned (`503` if any component is DOWN):

```json
{"status": "UP", "components": {"db": {"status": "UP"}, "upstream": {"status": "UP"}}}
```

`/hello/v1.0/health` is a regular spec endpoint (`get()` in `api/health.py`) that reuses the same
`readiness()` and drops `components`. `/z/*` and `/metrics` are not in the spec; restricting them
to internal traffic is left to infrastructure (ingress/proxy), since they share the app's port.

## Metrics

`/metrics` is served by an ASGI middleware (`core/prometheus/middleware.py`):

| Metric | Description |
|---|---|
| `app_liveness` | `1` while the process answers |
| `app_readiness` | `1` if all readiness checks pass, `0` otherwise |
| `health_check_up{check="..."}` | `1`/`0` per component returned by `readiness()` |
| `http_requests_total{method,path,status}` | Requests (unknown URLs are grouped as `path="unmatched"`) |
| `http_request_duration_seconds` | Request latency histogram |
| `app_info{version}` | Application version |

The liveness/readiness gauges are refreshed right before each scrape.

## Local Prometheus + Grafana

```bash
docker compose -f monitoring/docker-compose.yml up -d
```

| Service | URL |
|---|---|
| Prometheus | http://localhost:9091 (9090 is used by the app) |
| Grafana | http://localhost:3000 (`admin` / `admin`, local use only) |

Prometheus scrapes `host.docker.internal:9090` (the app run with gunicorn on the host;
edit `monitoring/prometheus/prometheus.yml` if you use another port). Grafana has the
dashboard *helloworld_api - Liveness / Readiness* pre-provisioned.

```bash
docker compose -f monitoring/docker-compose.yml down
```

## Tests

```bash
CURRENT_ENV=local uv run pytest helloworld_api/test
```
