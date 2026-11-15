"""Command line parsing: subcommand selection and option validation.

Run from the project root:  python -m pytest helloworld_job/test
"""
import contextlib
import io
import unittest

from helloworld_job import __version__
from helloworld_job.job import parse_args
from helloworld_job.mywork.bye_command import ByeCommand
from helloworld_job.mywork.hello_command import HelloCommand


def _parse_expecting_exit(argv):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        with unittest.TestCase().assertRaises(SystemExit) as ctx:
            parse_args(argv)
    return ctx.exception.code, err.getvalue()


class ParseArgsTests(unittest.TestCase):
    def test_hi_selects_hello_command(self):
        args = parse_args(['hi'])
        self.assertIs(args.command_class, HelloCommand)
        self.assertEqual(args.subcommand, 'hi')

    def test_bye_selects_bye_command(self):
        self.assertIs(parse_args(['bye']).command_class, ByeCommand)

    def test_defaults(self):
        args = parse_args(['hi'])
        self.assertEqual(args.loglevel, 'ERROR')
        self.assertFalse(args.stream)
        self.assertFalse(args.quiet)
        self.assertIsNone(args.configfile)

    def test_global_options_go_before_subcommand(self):
        args = parse_args(['-l', 'DEBUG', '-s', 'bye', '--dry-run'])
        self.assertEqual(args.loglevel, 'DEBUG')
        self.assertTrue(args.stream)
        self.assertTrue(args.dry_run)

    def test_missing_subcommand_exits_with_code_2(self):
        code, err = _parse_expecting_exit([])
        self.assertEqual(code, 2)
        self.assertIn('you must specify a subcommand', err)

    def test_unknown_subcommand_exits_with_code_2(self):
        code, _ = _parse_expecting_exit(['nope'])
        self.assertEqual(code, 2)

    def test_invalid_loglevel_exits_with_code_2(self):
        code, _ = _parse_expecting_exit(['-l', 'LOUD', 'hi'])
        self.assertEqual(code, 2)

    def test_stream_and_quiet_are_mutually_exclusive(self):
        code, _ = _parse_expecting_exit(['-s', '-q', 'hi'])
        self.assertEqual(code, 2)

    def test_version_flag_prints_version(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            parse_args(['-V'])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, out.getvalue())


if __name__ == '__main__':
    unittest.main()
