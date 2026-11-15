# Hello World Job - Simple Job

This is a simple example of a job that prints "Hello World" to the console.
It demonstrates how to create and run a basic job in our system.

## Requirements

- Python ≥ 3.12 and [uv](https://docs.astral.sh/uv/)
- Environment variable `CURRENT_ENV` (required; the job refuses to start without it)

```bash
uv sync
source .venv/bin/activate
```

All commands below are run from the project root (`helloWorld_job/`).

## Running

### 1. Locally: `python -m`

The job has two subcommands, `hi` and `bye`; one of them is required.

```bash
CURRENT_ENV=local python -m helloworld_job hi
```

```bash
CURRENT_ENV=local python -m helloworld_job -l DEBUG -s bye
```

Global options go **before** the subcommand:

| Option | Description |
|---|---|
| `-l, --loglevel` | `DEBUG`, `INFO`, `WARNING`, `ERROR` (default), `CRITICAL` |
| `-s, --stream` | Also log to the console (besides `operations.log`) |
| `-q, --quiet` | Disable all output |
| `-c, --configfile` | Use a specific JSON/YAML config file |

Configuration is read from `configs/config.<CURRENT_ENV>.yaml` (`CONFIG_DIR` overrides
the directory). Logs are written to `operations.log` in the current directory.

### 2. Docker

Multi-stage image: dependencies are installed with `uv` from `uv.lock`, and the
runtime runs the job as a non-root user. With no arguments it runs `hi`.

```bash
docker build -t helloworld-job .
```

```bash
docker run --rm helloworld-job
```

Anything after the image name replaces the default `hi` (options + subcommand):

```bash
docker run --rm helloworld-job -l DEBUG -s bye
```

| Variable | Default | Description |
|---|---|---|
| `CURRENT_ENV` | `local` | Selects `configs/config.<env>.yaml` |
| `CONFIG_DIR` | — | Alternative config directory (e.g. a mounted volume) |
| `PUSHGATEWAY_URL` | — | Pushgateway that receives the run metrics (unset = metrics disabled) |

```bash
docker run --rm -v "$PWD/configs:/config:ro" -e CONFIG_DIR=/config -e CURRENT_ENV=pro helloworld-job
```

## Metrics

A job lives for seconds, so Prometheus cannot scrape it. At the end of every run the job
pushes its metrics to a [Pushgateway](https://github.com/prometheus/pushgateway), and
Prometheus scrapes the gateway. Set `PUSHGATEWAY_URL` to enable it; without it the job runs
as usual and pushes nothing. `--dry-run` never pushes.

| Metric | Meaning |
|---|---|
| `job_last_run_success` | `1` if the last run succeeded, `0` if it failed |
| `job_last_run_timestamp_seconds` | Unix time of the last run |
| `job_last_success_timestamp_seconds` | Unix time of the last **successful** run (kept when a later run fails) |
| `job_duration_seconds` | Duration of the last run |

Grouping labels: `job="helloworld_job"`, `subcommand` (`hi`/`bye`) and `env` (`CURRENT_ENV`).

- A command that raises is recorded as a failure and the job exits with a non-zero code.
- A push error (gateway down) is logged as a warning and never makes the job fail.

```bash
PUSHGATEWAY_URL=http://localhost:9093 python -m helloworld_job hi
```

Alert on staleness rather than on a single failure, e.g. `time() - job_last_success_timestamp_seconds > 86400`.

### Local monitoring

`monitoring/` has a Pushgateway + Prometheus + Grafana stack with a provisioned dashboard
(`helloworld_job - Runs`). Host ports differ from the api's stack, so both can run together.

```bash
docker compose -f monitoring/docker-compose.yml up -d
```

| Service | URL |
|---|---|
| Pushgateway | http://localhost:9093 |
| Prometheus | http://localhost:9092 |
| Grafana | http://localhost:3001 (admin / admin) |

From a container, use `-e PUSHGATEWAY_URL=http://host.docker.internal:9093`.

```bash
docker compose -f monitoring/docker-compose.yml down
```

To run 

```bash
CURRENT_ENV=local PUSHGATEWAY_URL=http://localhost:9093 uv run python -m helloworld_job hi
CURRENT_ENV=local PUSHGATEWAY_URL=http://localhost:9093 uv run python -m helloworld_job bye
```

## Tests

Tests use the standard library `unittest` and run with pytest. They are self-contained:
they create a temporary config directory and working directory, so no `config.<env>.yaml`
is needed.

```bash
uv sync
```

```bash
python -m pytest helloworld_job/test
```

| File | Covers |
|---|---|
| `test_args.py` | Subcommand selection, defaults, option validation, `--version` |
| `test_commands.py` | `hi` / `bye` output and failure handling |
| `test_startup.py` | Real startup: env vars, config lookup, logging, `operations.log` |
| `test_metrics.py` | Gauges, grouping key, failure semantics, push to a real HTTP endpoint |

## Structure

```
helloworld_job/
├── job.py            # CLI: parse_args, _init, main
├── mywork/           # your commands (one class per subcommand, extend BaseCommand)
└── core/             # setupjob (Config/Setup/Logger/Environment), yaml_loader, metrics, signals, basecommand
```

To add a subcommand, create a class in `mywork/` extending `BaseCommand` with a `factory`
and a `run()`, and register it in `parse_args` with `set_defaults(command_class=...)`.
