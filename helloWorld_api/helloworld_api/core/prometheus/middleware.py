"""ASGI middleware that records Prometheus HTTP metrics and serves /metrics.

Works at the ASGI layer, so it also sees responses produced before the handlers
are reached (404 from routing, 400 from request validation, CORS preflight...).
"""
import logging
import time

from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, Counter, Histogram, generate_latest

# Defined once at import time: registering the same metric twice in the default
# registry raises, and create_app() may be called more than once (tests).
REQUESTS = Counter(
    'http_requests_total', 'Total HTTP requests', ['method', 'path', 'status'])
LATENCY = Histogram(
    'http_request_duration_seconds', 'HTTP request latency in seconds', ['method', 'path'])

logger = logging.getLogger(__name__)

UNMATCHED = 'unmatched'


class PrometheusMiddleware:
    def __init__(self, app, metrics_path='/metrics', registry=REGISTRY, before_scrape=None):
        self.app = app
        self.metrics_path = metrics_path
        self.registry = registry
        self.before_scrape = before_scrape  # optional async callable run before each scrape

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        path = scope['path']
        if path == self.metrics_path:
            await self._serve_metrics(send)
            return

        method = scope['method']
        status = {'code': 500}  # if the app raises before responding
        start = time.perf_counter()

        async def send_wrapper(message):
            if message['type'] == 'http.response.start':
                status['code'] = message['status']
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # Unknown URLs would otherwise create one label value per path.
            label = UNMATCHED if status['code'] == 404 else path
            REQUESTS.labels(method, label, str(status['code'])).inc()
            LATENCY.labels(method, label).observe(time.perf_counter() - start)

    async def _serve_metrics(self, send):
        if self.before_scrape is not None:
            try:
                await self.before_scrape()
            except Exception:
                logger.exception('before_scrape hook failed')
        body = generate_latest(self.registry)
        await send({'type': 'http.response.start', 'status': 200,
                    'headers': [(b'content-type', CONTENT_TYPE_LATEST.encode())]})
        await send({'type': 'http.response.body', 'body': body})
