"""CORS + Prometheus middleware tests (stdlib unittest; also runs under pytest).

Run from the project root:  CURRENT_ENV=local python -m unittest discover -s helloworld_api/test
"""
import unittest

from starlette.testclient import TestClient

from types import SimpleNamespace

from helloworld_api.app import create_app

SETUP = SimpleNamespace(dirs=SimpleNamespace(swagger='swagger/'))
from connexion.resolver import RestyResolver

ORIGIN = 'http://example.com'
BASE = '/hello/v1.0'


def build_client():
    app = create_app(config={}, setup=SETUP)
    app.add_api('api.yaml', resolver=RestyResolver('api'))
    return TestClient(app, raise_server_exceptions=False)


class MiddlewareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = build_client()

    def test_cors_header_on_success(self):
        r = self.client.get(f'{BASE}/z/health/liveness', headers={'Origin': ORIGIN})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get('access-control-allow-origin'), '*')

    def test_cors_header_on_404(self):
        r = self.client.get(f'{BASE}/nope', headers={'Origin': ORIGIN})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.headers.get('access-control-allow-origin'), '*')

    def test_cors_header_on_405(self):
        # error responses (here 405) also carry the CORS header
        r = self.client.post(f'{BASE}/auxiliar/version', headers={'Origin': ORIGIN})
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.headers.get('access-control-allow-origin'), '*')

    def test_preflight(self):
        r = self.client.options(f'{BASE}/auxiliar/version', headers={
            'Origin': ORIGIN,
            'Access-Control-Request-Method': 'GET',
            'Access-Control-Request-Headers': 'x-request-service-name',
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get('access-control-allow-origin'), '*')
        self.assertIn('GET', r.headers.get('access-control-allow-methods', ''))

    def test_metrics_endpoint_counts_requests(self):
        self.client.get(f'{BASE}/z/health/liveness')
        self.client.get(f'{BASE}/does/not/exist')
        body = self.client.get('/metrics').text
        self.assertIn('http_requests_total{method="GET",path="/hello/v1.0/z/health/liveness",status="200"}', body)
        # unknown paths collapse into one label (no cardinality explosion)
        self.assertIn('path="unmatched",status="404"', body)
        self.assertNotIn('does/not/exist', body)
        self.assertIn('app_info{version=', body)
        self.assertIn('app_liveness 1.0', body)
        self.assertIn('app_readiness 1.0', body)


if __name__ == '__main__':
    unittest.main()
