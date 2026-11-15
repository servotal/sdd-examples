"""hi / bye commands: output, logging and failure propagation (no I/O besides stdout)."""
import contextlib
import io
import logging
import unittest
from types import SimpleNamespace
from unittest import mock

from helloworld_job.mywork.bye_command import ByeCommand
from helloworld_job.mywork.hello_command import HelloCommand
from helloworld_job.test.support import IsolatedRunTestCase


class CommandTests(IsolatedRunTestCase):
    def _run(self, command_class, subcommand):
        logger = mock.MagicMock(spec=logging.Logger)
        args = SimpleNamespace(subcommand=subcommand)
        cmd = command_class.factory(args=args, config=None, setup=None, logger=logger)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cmd.run()
        return cmd, logger, out.getvalue()

    def test_hello_prints_greeting(self):
        _, _, out = self._run(HelloCommand, 'hi')
        self.assertTrue(out.startswith('Hello world '))

    def test_bye_prints_farewell(self):
        _, _, out = self._run(ByeCommand, 'bye')
        self.assertTrue(out.startswith('Farewell for now! '))

    def test_factory_keeps_dependencies_and_defaults_config_to_empty(self):
        cmd, logger, _ = self._run(HelloCommand, 'hi')
        self.assertEqual(cmd.config, {})
        self.assertIs(cmd.logger, logger)

    def test_failure_is_logged_and_raised(self):
        logger = mock.MagicMock(spec=logging.Logger)
        cmd = ByeCommand.factory(args=SimpleNamespace(subcommand='bye'), config=None, setup=None, logger=logger)
        with mock.patch.object(ByeCommand, 'bye_world', side_effect=RuntimeError('boom')):
            with self.assertRaisesRegex(RuntimeError, 'boom'):
                cmd.run()
        logger.exception.assert_called_once()


if __name__ == '__main__':
    unittest.main()
