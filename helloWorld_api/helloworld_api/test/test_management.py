"""Health tests: liveness (fixed), readiness (developer-defined) and the spec's /health.

Run from the project root:  CURRENT_ENV=local python -m pytest helloworld_api/test
"""
import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from connexion.resolver import RestyResolver
from starlette.testclient import TestClient

from helloworld_api.api import health
from helloworld_api.app import create_app
from helloworld_api.core import management
from helloworld_api.core.management import run_checks

SETUP = SimpleNamespace(dirs=SimpleNamespace(swagger='swagger/'))
Z = '/hello/v1.0/z'
HEALTH = '/hello/v1.0/health'


def build():
    app = create_app(config={}, setup=SETUP)
    app.add_api('api.yaml', resolver=RestyResolver('api'))
    return app, TestClient(app, raise_server_exceptions=False)


def readiness_returning(state):
    async def fake():
        return state
    return mock.patch.object(health, 'readiness', fake)


UP = {'status': 'UP', 'components': {'db': {'status': 'UP'}}}
DOWN = {'status': 'DOWN', 'components': {'db': {'status': 'DOWN'}, 'cache': {'status': 'UP'}}}


class EndpointTests(unittest.TestCase):
    def test_default_readiness_without_checks_is_up(self):
        _, c = build()
        r = c.get(f'{Z}/health/readiness')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'status': 'UP', 'components': {}})

    def test_readiness_shows_components_and_503_when_down(self):
        with readiness_returning(DOWN):
            _, c = build()
            r = c.get(f'{Z}/health/readiness')
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json(), DOWN)

    def test_spec_health_returns_only_status(self):
        with readiness_returning(UP):
            _, c = build()
            r = c.get(HEALTH)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'status': 'UP'})

    def test_spec_health_503_without_components(self):
        with readiness_returning(DOWN):
            _, c = build()
            r = c.get(HEALTH)
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json(), {'status': 'DOWN'})

    def test_health_is_in_openapi_and_z_is_not(self):
        _, c = build()
        paths = c.get('/hello/v1.0/openapi.json').json()['paths']
        self.assertIn('/health', paths)
        self.assertFalse([p for p in paths if p.startswith('/z')])

    def test_liveness_ignores_readiness(self):
        with readiness_returning(DOWN):
            _, c = build()
            r = c.get(f'{Z}/health/liveness')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'status': 'UP'})

    def test_readiness_function_raising_is_down(self):
        async def boom():
            raise RuntimeError('x')
        with mock.patch.object(health, 'readiness', boom):
            _, c = build()
            self.assertEqual(c.get(f'{Z}/health/readiness').status_code, 503)

    def test_global_readiness_timeout_is_down(self):
        async def slow():
            await asyncio.sleep(1)
            return UP
        with mock.patch.object(health, 'readiness', slow):
            app, c = build()
            app.management.timeout = 0.1
            self.assertEqual(c.get(f'{Z}/health/readiness').status_code, 503)

    def test_info_version_and_removed_route(self):
        _, c = build()
        self.assertEqual(c.get(f'{Z}/version').json(), {'version': '1.0.0'})
        self.assertEqual(c.get(f'{Z}/info').json()['app_name'], 'helloworld_api')
        self.assertEqual(c.get(f'{Z}/health').status_code, 404)  # replaced by /hello/v1.0/health
        self.assertEqual(c.get(f'{Z}/nope').status_code, 404)


class RunChecksTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_up(self):
        r = await run_checks({'a': lambda: True})
        self.assertEqual(r, {'status': 'UP', 'components': {'a': {'status': 'UP'}}})

    async def test_down_raising_and_async(self):
        async def fine():
            return True

        def boom():
            raise RuntimeError('x')

        r = await run_checks({'bad': lambda: False, 'boom': boom, 'fine': fine})
        self.assertEqual(r['status'], 'DOWN')
        self.assertEqual({n: c['status'] for n, c in r['components'].items()},
                         {'bad': 'DOWN', 'boom': 'DOWN', 'fine': 'UP'})

    async def test_timeout_per_check(self):
        with mock.patch.object(management, 'DEFAULT_TIMEOUT', 0.1):
            r = await run_checks({'slow': lambda: time.sleep(1) or True})
        self.assertEqual(r['components']['slow']['status'], 'DOWN')

    async def test_empty_is_up(self):
        self.assertEqual(await run_checks({}), {'status': 'UP', 'components': {}})


if __name__ == '__main__':
    unittest.main()
