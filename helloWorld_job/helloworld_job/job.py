import os
import sys
import argparse
import importlib

from .core.metrics import JobMetrics, track_run
from .core.setupjob import Config, Setup, Logger, Environment

from .mywork.hello_command import HelloCommand
from .mywork.bye_command import ByeCommand

required_env_vars = ['CURRENT_ENV']
app_name = 'helloworld_job'

def parse_args(argv=None):
    """Parse command line arguments (argv=None reads sys.argv)."""
    version = importlib.import_module(app_name).__version__
    parser = argparse.ArgumentParser(prog=app_name,
                                     description="HellWorld JOB CLI — Simple hello and bye tools.",
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    # Basic
    parser.add_argument('-V', '--version', action='version', version=f"%(prog)s {version}")
    parser.add_argument('-c', '--configfile', help='json config file location.', type=str, default=None)
    parser.add_argument('-l', '--loglevel', help='logger loglevel (default=ERROR)', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'], default='ERROR')
    parser.add_argument('--logger', help=argparse.SUPPRESS, action='store', choices=['operations', 'logfile', 'console', 'consoleandlogfile'], default='logfile')
    parser.add_argument('--logconfigfile', help=argparse.SUPPRESS, default=None)

    # Output options
    group_output = parser.add_mutually_exclusive_group()
    group_output.add_argument('-s', '--stream', help='enable log output to console', action='store_true')
    group_output.add_argument('-q', '--quiet', help='disable stdout, stderr and log output', action='store_true')

    # ---------------------------
    # Run / options — shared by every subcommand
    # ---------------------------
    run_opts = argparse.ArgumentParser(add_help=False)
    run_opts.add_argument('--dry-run', help="do not write", action='store_true')
    run_opts.add_argument("-S", "--status", help="show current status and exit", action="store_true")

    # ---------------------------
    # Subcommands
    # ---------------------------

    subparsers = parser.add_subparsers( title="Available commands", dest="subcommand", help="Subcommand to run (e.g. hi, bye)", required=False)

    # --- HELLO ---
    parser_hello = subparsers.add_parser('hi', parents=[run_opts], help='Hello world application', description="Run HI command")
    parser_hello.set_defaults(command_class=HelloCommand)

    # --- BYE ---
    parser_bye = subparsers.add_parser('bye', parents=[run_opts], help='Bye application', description="Run BYE command")
    parser_bye.set_defaults(command_class=ByeCommand)

    args = parser.parse_args(argv)

    if args.subcommand is None:
        parser.print_help(sys.stderr)
        sys.stderr.write("\nERROR: you must specify a subcommand (e.g. hi, bye.)\n")
        sys.exit(2)
    return args


def _init(_args):
    """
    Setup, Config and Logging.
    - Checks required env vars.
    - Loads config file or env config.
    - Builds logger (writing operations.log in cwd if that's how Logger is set up).
    """
    Environment(required_env_vars).check_environment_vars()
    _config = Config(_args).values
    _setup = Setup(_args, _config).settings
    _logger = Logger(_args).log

    _logger.info('App initialized.')
    _logger.debug('Args: %s', _args)
    _logger.debug('Setup: %s', _setup.__dict__)
    _logger.debug('Logger: %s', _logger)

    return _args, _logger, _config,  _setup


def main(argv=None):
    args, logger, config, setup = _init(parse_args(argv))
    logger.info('Started Job')

    # Factory pattern
    cmd = args.command_class.factory(args=args, config=config, setup=setup, logger=logger)
    metrics = JobMetrics(app_name, args.subcommand, os.getenv('CURRENT_ENV'), logger=logger)
    with track_run(metrics, push=not args.dry_run):
        cmd.run()

    logger.info('End Job')


if __name__ == "__main__":
    main()
