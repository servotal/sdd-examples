"""Shared fixtures: isolated cwd, restored logging state and restored signal handlers.

Config is read from a temporary CONFIG_DIR and Logger writes operations.log relative to the
cwd, so every test runs in a temporary working directory.
"""
import logging
import os
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class IsolatedRunTestCase(unittest.TestCase):
    def setUp(self):
        root = logging.getLogger()
        saved_logging = (root.level, list(root.handlers), logging.root.manager.disable)
        self.addCleanup(self._restore_logging, saved_logging)

        saved_signals = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        self.addCleanup(self._restore_signals, saved_signals)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name) / 'work'   # ../tmp/persist must land inside the temp dir
        work.mkdir()
        previous_cwd = os.getcwd()
        os.chdir(work)
        self.addCleanup(os.chdir, previous_cwd)
        self.work = work

        # config.<env>.yaml is git-ignored (real configs hold secrets), so tests bring their own
        config_dir = Path(tmp.name) / 'configs'
        config_dir.mkdir()
        shutil.copy(PROJECT_ROOT / 'configs' / 'setup.yaml', config_dir / 'setup.yaml')
        (config_dir / 'config.local.yaml').write_text('poll_seconds: 15\n', encoding='utf-8')

        env = mock.patch.dict(os.environ, {'CURRENT_ENV': 'local', 'CONFIG_DIR': str(config_dir)})
        env.start()
        self.addCleanup(env.stop)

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

    @staticmethod
    def _restore_signals(saved):
        for sig, handler in saved.items():
            signal.signal(sig, handler)
