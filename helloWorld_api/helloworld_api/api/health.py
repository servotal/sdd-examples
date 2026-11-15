"""Service health. The developer owns this file: here you decide when the service is ready.

* `readiness()` computes the DETAILED state. It is used by
    - GET /hello/v1.0/z/health/readiness   (infra probe, with components)
    - the `app_readiness` / `health_check_up` Prometheus metrics
* `get()` is the handler of GET /hello/v1.0/health in the OpenAPI spec and
  returns only UP/DOWN (no dependency details).

Liveness is not defined here: it is fixed in core/management.py (the process answers => alive).

`readiness()` must be async and return
    {"status": "UP" | "DOWN", "components": {"name": {"status": "UP" | "DOWN"}, ...}}
`run_checks` builds that from plain checks (sync or async callables returning truthy;
an exception or a timeout counts as DOWN) and runs them concurrently.
"""
import logging

from ..core.management import run_checks, status_code, tcp_check  # noqa: F401  (tcp_check: handy in checks)

logger = logging.getLogger(__name__)

# Loaded configuration, set once by create_app() via configure(). Use it in your checks.
CONFIG = {}


def configure(config):
    global CONFIG
    CONFIG = config or {}


async def readiness():
    """Define here when the service is ready."""
    return await run_checks({
        # 'db': lambda: ping_db(CONFIG),
        # 'upstream': tcp_check('db.internal', 5432),
    })


async def get():
    """GET /health (in the spec): only UP/DOWN."""
    state = await readiness()
    return {'status': state['status']}, status_code(state)
