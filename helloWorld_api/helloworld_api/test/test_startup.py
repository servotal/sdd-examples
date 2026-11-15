"""Real startup path (no stubbed setup): env vars -> APP_ARGS -> parse_args -> _init -> logging.

Runs in a temporary working directory because Setup/Logger write relative to the cwd
(operations.log, states/, ../tmp/persist).

Run from the project root:  CURRENT_ENV=local python -m pytest helloworld_api/test
"""
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helloworld_api.app import main_gunicorn

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class StartupTests(unittest.TestCase):
    def setUp(self):
        root = logging.getLogger()
        saved = (root.level, list(root.handlers), logging.root.manager.disable)
        self.addCleanup(self._restore_logging, saved)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name) / 'work'   # ../tmp/persist must land inside the temp dir
        work.mkdir()
        previous_cwd = os.getcwd()
        os.chdir(work)
        self.addCleanup(os.chdir, previous_cwd)
        self.work = work

    @staticmethod
    def _restore_logging(saved):
        level, handlers, disable = saved
        root = logging.getLogger()
        for h in list(root.handlers):
            if h not in handlers:
                root.removeHandler(h)
                h.close()
        root.setLevel(level)
        logging.disable(disable)
        target = logging.getLogger('logfile')
        for h in list(target.handlers):
            target.removeHandler(h)
            h.close()
        target.propagate = True

    def _start(self, app_args):
        env = {'CURRENT_ENV': 'local', 'CONFIG_DIR': str(PROJECT_ROOT / 'configs')}
        if app_args is not None:
            env['APP_ARGS'] = app_args
        with mock.patch.dict(os.environ, env):
            if app_args is None:
                os.environ.pop('APP_ARGS', None)
            return main_gunicorn()

    def test_default_loglevel_is_error(self):
        self._start(None)
        self.assertEqual(logging.getLogger().level, logging.ERROR)

    def test_app_args_sets_loglevel(self):
        self._start('-l DEBUG')
        self.assertEqual(logging.getLogger().level, logging.DEBUG)

    def test_app_args_stream_adds_console_handler(self):
        self._start('-l INFO -s')
        self.assertEqual(logging.getLogger().level, logging.INFO)
        # --stream adds the console handler to the target logger (--logger, default 'logfile')
        consoles = [h for h in logging.getLogger('logfile').handlers
                    if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)]
        self.assertTrue(consoles)

    def test_startup_writes_operations_log_in_cwd(self):
        self._start('-l INFO')
        logging.getLogger().info('probe')
        self.assertTrue((self.work / 'operations.log').exists())

    def test_returns_working_app(self):
        app = self._start(None)
        self.assertTrue(hasattr(app, 'management'))


if __name__ == '__main__':
    unittest.main()
