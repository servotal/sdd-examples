"""Pushgateway run metrics: gauges, grouping key, failure semantics and a real HTTP push."""
import contextlib
import io
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from helloworld_job.core import metrics
from helloworld_job.core.metrics import JobMetrics, track_run
from helloworld_job.job import main
from helloworld_job.mywork.hello_command import HelloCommand
from helloworld_job.test.support import IsolatedRunTestCase


def _value(job_metrics, name):
    return job_metrics.registry.get_sample_value(name)


class RecordTests(unittest.TestCase):
    def test_success_sets_all_gauges(self):
        m = JobMetrics('app', 'hi', 'local', gateway_url='')
        m.record(True, started=100.0, finished=102.5)
        self.assertEqual(_value(m, 'job_last_run_timestamp_seconds'), 102.5)
        self.assertEqual(_value(m, 'job_last_success_timestamp_seconds'), 102.5)
        self.assertEqual(_value(m, 'job_last_run_success'), 1)
        self.assertEqual(_value(m, 'job_duration_seconds'), 2.5)

    def test_failure_does_not_set_last_success(self):
        m = JobMetrics('app', 'hi', 'local', gateway_url='')
        m.record(False, started=100.0, finished=101.0)
        self.assertEqual(_value(m, 'job_last_run_success'), 0)
        # Absent from the push, so pushadd keeps the previous success timestamp in the gateway
        self.assertIsNone(_value(m, 'job_last_success_timestamp_seconds'))


class PushTests(unittest.TestCase):
    def test_disabled_without_url_does_not_push(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(metrics.PUSHGATEWAY_ENV, None)
            m = JobMetrics('app', 'hi', 'local')
        with mock.patch.object(metrics, 'pushadd_to_gateway') as push:
            self.assertFalse(m.enabled)
            self.assertFalse(m.push())
        push.assert_not_called()

    def test_url_is_read_from_environment(self):
        with mock.patch.dict(os.environ, {metrics.PUSHGATEWAY_ENV: 'http://gw:9091'}):
            self.assertEqual(JobMetrics('app', 'hi', 'local').gateway_url, 'http://gw:9091')

    def test_push_uses_job_and_grouping_key(self):
        m = JobMetrics('app', 'bye', 'pro', gateway_url='http://gw:9091')
        with mock.patch.object(metrics, 'pushadd_to_gateway') as push:
            self.assertTrue(m.push())
        push.assert_called_once_with('http://gw:9091', job='app', registry=m.registry,
                                     grouping_key={'subcommand': 'bye', 'env': 'pro'},
                                     timeout=metrics.PUSH_TIMEOUT)

    def test_push_failure_is_logged_not_raised(self):
        logger = mock.MagicMock()
        m = JobMetrics('app', 'hi', 'local', gateway_url='http://gw:9091', logger=logger)
        with mock.patch.object(metrics, 'pushadd_to_gateway', side_effect=OSError('down')):
            self.assertFalse(m.push())
        logger.warning.assert_called_once()


class TrackRunTests(unittest.TestCase):
    def test_success_records_and_pushes(self):
        m = mock.MagicMock()
        with track_run(m):
            pass
        self.assertTrue(m.record.call_args.args[0])
        m.push.assert_called_once()

    def test_failure_records_pushes_and_reraises(self):
        m = mock.MagicMock()
        with self.assertRaisesRegex(RuntimeError, 'boom'):
            with track_run(m):
                raise RuntimeError('boom')
        self.assertFalse(m.record.call_args.args[0])
        m.push.assert_called_once()

    def test_push_false_skips_push(self):
        m = mock.MagicMock()
        with track_run(m, push=False):
            pass
        m.record.assert_called_once()
        m.push.assert_not_called()


class _Capture(BaseHTTPRequestHandler):
    received = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        _Capture.received.append((self.path, body.decode()))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


class MainIntegrationTests(IsolatedRunTestCase):
    def _run(self, argv):
        with contextlib.redirect_stdout(io.StringIO()):
            main(argv)

    def test_run_pushes_metrics_to_a_real_http_endpoint(self):
        _Capture.received = []
        server = HTTPServer(('127.0.0.1', 0), _Capture)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}'

        with mock.patch.dict(os.environ, {metrics.PUSHGATEWAY_ENV: url}):
            self._run(['hi'])

        self.assertEqual(len(_Capture.received), 1)
        path, body = _Capture.received[0]
        self.assertEqual(path, '/metrics/job/helloworld_job/env/local/subcommand/hi')
        self.assertIn('job_last_success_timestamp_seconds', body)
        self.assertIn('job_last_run_success 1.0', body)

    def test_dry_run_does_not_push(self):
        with mock.patch.dict(os.environ, {metrics.PUSHGATEWAY_ENV: 'http://gw:9091'}):
            with mock.patch.object(metrics, 'pushadd_to_gateway') as push:
                self._run(['hi', '--dry-run'])
        push.assert_not_called()

    def test_failed_command_pushes_failure_and_propagates(self):
        with mock.patch.dict(os.environ, {metrics.PUSHGATEWAY_ENV: 'http://gw:9091'}):
            with mock.patch.object(metrics, 'pushadd_to_gateway') as push:
                with mock.patch.object(HelloCommand, 'hello_world', side_effect=RuntimeError('boom')):
                    with self.assertRaisesRegex(RuntimeError, 'boom'):
                        self._run(['hi'])
        registry = push.call_args.kwargs['registry']
        self.assertEqual(registry.get_sample_value('job_last_run_success'), 0)

    def test_unreachable_gateway_does_not_fail_the_job(self):
        with mock.patch.dict(os.environ, {metrics.PUSHGATEWAY_ENV: 'http://127.0.0.1:1'}):
            self._run(['hi'])   # push error is logged, job still succeeds


if __name__ == '__main__':
    unittest.main()
