"""Management endpoints (liveness / readiness / info / version).

It is a Starlette ``Router`` plus an ASGI middleware that mounts it under a
prefix, so it works on top of Connexion's AsyncApp.

Endpoints (relative to the prefix, e.g. /hello/v1.0/z):
    GET /health/liveness   process is alive, runs nothing      -> always 200
    GET /health/readiness  calls the developer's readiness fn  -> 200 UP / 503 DOWN (with components)
    GET /info              app name, version, host
    GET /version           build version

Who defines what:
    * liveness is fixed here (the process answers => alive).
    * readiness is defined by the developer in api/health.py. This module only
      calls that function (passed to `Management(readiness=...)`), applies a
      timeout, exposes the result and records the Prometheus gauges.

The readiness function returns a dict:
    {"status": "UP" | "DOWN", "components": {"db": {"status": "UP"}, ...}}
`run_checks()` below builds that dict from plain checks, if you want it.
"""
import asyncio
import inspect
import logging
import os
import socket

import anyio
from prometheus_client import Gauge
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route, Router

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 5.0

# Module level: registered once even if Management is instantiated several times.
LIVENESS_GAUGE = Gauge('app_liveness', '1 if the process is alive')
READINESS_GAUGE = Gauge('app_readiness', '1 if the service is ready, else 0')
CHECK_GAUGE = Gauge('health_check_up', '1 if the component is UP, else 0', ['check'])


def is_up(state):
    return state.get('status') == 'UP'


def status_code(state):
    return 200 if is_up(state) else 503


async def _run_check(name, func):
    try:
        with anyio.fail_after(DEFAULT_TIMEOUT):
            if inspect.iscoroutinefunction(func):
                ok = await func()
            else:
                ok = await anyio.to_thread.run_sync(func, abandon_on_cancel=True)
        return bool(ok)
    except TimeoutError:
        logger.error('Health check %r timed out after %ss', name, DEFAULT_TIMEOUT)
    except Exception:
        logger.exception('Health check %r failed', name)
    return False


async def run_checks(checks):
    """Run `checks` ({name: sync-or-async callable returning truthy}) concurrently.

    Each check has its own timeout (DEFAULT_TIMEOUT); an exception or timeout counts as DOWN.
    Returns the state dict the readiness function must return.
    """
    results = {}

    async def one(name, func):
        results[name] = await _run_check(name, func)

    async with anyio.create_task_group() as tg:
        for name, func in checks.items():
            tg.start_soon(one, name, func)

    return {'status': 'UP' if all(results.values()) else 'DOWN',
            'components': {n: {'status': 'UP' if ok else 'DOWN'} for n, ok in sorted(results.items())}}


def tcp_check(host, port, timeout=2.0):
    """Ready-made async check: can we open a TCP connection to host:port?"""
    async def check():
        async with asyncio.timeout(timeout):
            _, writer = await asyncio.open_connection(host, port)
        writer.close()
        await writer.wait_closed()
        return True
    return check


class Management:
    def __init__(self, app_name, version, readiness, timeout=DEFAULT_TIMEOUT):
        """`readiness`: async callable (defined by the developer) returning the state dict."""
        self.app_name = app_name
        self.version = version
        self.timeout = timeout
        self._readiness = readiness

    async def readiness_state(self):
        """Call the developer's readiness function (global timeout) and record the gauges."""
        try:
            with anyio.fail_after(self.timeout):
                state = await self._readiness()
        except TimeoutError:
            logger.error('Readiness timed out after %ss', self.timeout)
            state = {'status': 'DOWN', 'components': {}}
        except Exception:
            logger.exception('Readiness failed')
            state = {'status': 'DOWN', 'components': {}}

        READINESS_GAUGE.set(1 if is_up(state) else 0)
        for name, comp in (state.get('components') or {}).items():
            CHECK_GAUGE.labels(name).set(1 if is_up(comp) else 0)
        return state

    async def collect_metrics(self):
        """Refresh liveness/readiness gauges; call right before a Prometheus scrape."""
        LIVENESS_GAUGE.set(1)
        await self.readiness_state()

    # ---------------------------------------------------------------- handlers
    # ASGI route handlers: Starlette dispatches them as coroutines, so the
    # `async` keyword stays even when the body awaits nothing.
    async def liveness(self, request):  # NOSONAR
        LIVENESS_GAUGE.set(1)
        return JSONResponse({'status': 'UP'})

    async def readiness(self, request):
        state = await self.readiness_state()
        return JSONResponse(state, status_code=status_code(state))

    async def info(self, request):  # NOSONAR
        return JSONResponse({'app_name': self.app_name, 'version': self.version,
                             'hostname': socket.gethostname(), 'pid': os.getpid()})

    async def get_version(self, request):  # NOSONAR
        return JSONResponse({'version': self.version})

    @staticmethod
    async def _not_found(scope, receive, send):
        await JSONResponse({'detail': 'Not Found'}, status_code=404)(scope, receive, send)

    def router(self):
        return Router(default=self._not_found, routes=[
            Route('/health/liveness', self.liveness),
            Route('/health/readiness', self.readiness),
            Route('/info', self.info),
            Route('/version', self.get_version),
        ])


class ManagementMiddleware:
    """Mounts a Management router under `prefix`."""

    def __init__(self, app, management, prefix='/z'):
        self.app = app
        self.prefix = prefix.rstrip('/')
        self.router = Router(default=Management._not_found,
                             routes=[Mount(self.prefix, app=management.router())])

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and (
                scope['path'] == self.prefix or scope['path'].startswith(self.prefix + '/')):
            await self.router(scope, receive, send)
        else:
            await self.app(scope, receive, send)
