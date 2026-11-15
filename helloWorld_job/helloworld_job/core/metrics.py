"""Run metrics for a batch job, pushed to a Prometheus Pushgateway when the job ends.

A job lives for seconds, so Prometheus cannot scrape it: the job pushes its metrics to a
Pushgateway and Prometheus scrapes the gateway.

- Enabled by the ``PUSHGATEWAY_URL`` environment variable (e.g. ``http://pushgateway:9091``).
  Unset = metrics disabled, the job runs as usual.
- Grouping key: ``job=<app>, subcommand=<hi|bye>, env=<CURRENT_ENV>``.
- Uses ``pushadd`` (POST): only the pushed metric names are replaced, so
  ``job_last_success_timestamp_seconds`` survives a failed run, which does not include it.
- A push failure is logged and never makes the job fail.
"""
import logging
import os
import time
from contextlib import contextmanager

from prometheus_client import CollectorRegistry, Gauge, pushadd_to_gateway

PUSHGATEWAY_ENV = 'PUSHGATEWAY_URL'
PUSH_TIMEOUT = 10  # seconds


class JobMetrics:
    def __init__(self, job, subcommand, env, gateway_url=None, logger=None):
        self.gateway_url = gateway_url if gateway_url is not None else os.getenv(PUSHGATEWAY_ENV)
        self.grouping_key = {'subcommand': subcommand, 'env': env}
        self.job = job
        self.logger = logger or logging.getLogger(job)

        self.registry = CollectorRegistry()
        self.last_run = Gauge('job_last_run_timestamp_seconds',
                              'Unix time of the last run', registry=self.registry)
        self.last_result = Gauge('job_last_run_success',
                                 '1 if the last run succeeded, 0 if it failed', registry=self.registry)
        self.duration = Gauge('job_duration_seconds',
                              'Duration of the last run', registry=self.registry)

    @property
    def enabled(self):
        return bool(self.gateway_url)

    def record(self, success, started, finished):
        """Fill the gauges for one run. last_success is only set on success."""
        self.last_run.set(finished)
        self.last_result.set(1 if success else 0)
        self.duration.set(finished - started)
        if success:
            # Registered only on success: an unset gauge would export 0 and overwrite the previous
            # success timestamp in the gateway.
            Gauge('job_last_success_timestamp_seconds', 'Unix time of the last successful run',
                  registry=self.registry).set(finished)

    def push(self):
        """Send the metrics to the gateway. Returns True when pushed."""
        if not self.enabled:
            return False
        try:
            pushadd_to_gateway(self.gateway_url, job=self.job, registry=self.registry,
                               grouping_key=self.grouping_key, timeout=PUSH_TIMEOUT)
        except Exception as exc:  # network, DNS, HTTP error: metrics must not break the job
            self.logger.warning('Could not push metrics to %s: %s', self.gateway_url, exc)
            return False
        self.logger.info('Metrics pushed to %s', self.gateway_url)
        return True


@contextmanager
def track_run(metrics, push=True):
    """Time the block, record success/failure, push (unless ``push`` is False) and re-raise errors."""
    started = time.time()
    success = False
    try:
        yield
        success = True
    finally:
        metrics.record(success, started, time.time())
        if push:
            metrics.push()
