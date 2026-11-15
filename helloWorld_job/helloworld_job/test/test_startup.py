"""Real startup path (no stubbed setup): env vars -> parse_args -> _init -> logging -> command.

Run from the project root:  python -m pytest helloworld_job/test
"""
import contextlib
import io
import logging
import os
import unittest
from unittest import mock

from helloworld_job.core.setupjob import MissingEnvironmentVariableError
from helloworld_job.job import main
from helloworld_job.mywork.hello_command import HelloCommand
from helloworld_job.test.support import IsolatedRunTestCase


def _run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        main(argv)
    return out.getvalue()


class StartupTests(IsolatedRunTestCase):
    def test_hi_runs_end_to_end(self):
        self.assertIn('Hello world', _run(['hi']))

    def test_bye_runs_end_to_end(self):
        self.assertIn('Farewell for now!', _run(['bye']))

    def test_default_loglevel_is_error(self):
        _run(['hi'])
        self.assertEqual(logging.getLogger().level, logging.ERROR)

    def test_loglevel_option_is_applied(self):
        _run(['-l', 'DEBUG', 'hi'])
        self.assertEqual(logging.getLogger().level, logging.DEBUG)

    def test_stream_adds_console_handler(self):
        _run(['-l', 'INFO', '-s', 'hi'])
        consoles = [h for h in logging.getLogger('logfile').handlers
                    if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)]
        self.assertTrue(consoles)

    def test_run_writes_operations_log_in_cwd(self):
        _run(['-l', 'INFO', 'hi'])
        self.assertTrue((self.work / 'operations.log').exists())

    def test_setup_yaml_values_are_exposed_to_commands(self):
        seen = {}

        def capture(command_self):
            seen['states'] = command_self.setup.dirs.states

        with mock.patch.object(HelloCommand, 'hello_world', capture):
            _run(['hi'])
        self.assertEqual(seen['states'], 'states')

    def test_missing_current_env_aborts_startup(self):
        with mock.patch.dict(os.environ):
            os.environ.pop('CURRENT_ENV')
            with self.assertRaises(MissingEnvironmentVariableError):
                _run(['hi'])

    def test_unknown_environment_reports_searched_paths(self):
        with mock.patch.dict(os.environ, {'CURRENT_ENV': 'nowhere'}):
            with self.assertRaises(FileNotFoundError) as ctx:
                _run(['hi'])
        self.assertIn('config.nowhere.yaml', str(ctx.exception))

    def test_explicit_configfile_is_used(self):
        cfg = self.work / 'custom.yaml'
        cfg.write_text('poll_seconds: 3\n', encoding='utf-8')
        _run(['-c', str(cfg), 'hi'])   # must not need CONFIG_DIR / config.local.yaml

    def test_missing_configfile_fails(self):
        with self.assertRaises(FileNotFoundError):
            _run(['-c', str(self.work / 'absent.yaml'), 'hi'])


if __name__ == '__main__':
    unittest.main()
