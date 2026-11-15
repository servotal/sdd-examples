#!/usr/bin/env python
# # -*- coding: utf-8 -*-

"""
API Helloworld
"""
import os
import shlex
import argparse
import connexion
import importlib

from connexion.middleware import MiddlewarePosition
from connexion.resolver import RestyResolver
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware


from prometheus_client import Info
from .api import health
from .core.management import Management, ManagementMiddleware
from .core.prometheus.middleware import PrometheusMiddleware
from .core.setupjob import Config, Setup, Logger, Environment

required_env_vars = ['CURRENT_ENV']
app_name = 'helloworld_api'

# Module level: registered once even if create_app() runs several times.
APP_INFO = Info('app', 'Application info')
APP_INFO.info({'version': importlib.import_module(app_name).__version__})

def parse_args(argv=None):
    """Parse command line arguments (argv=None reads sys.argv)."""
    version = importlib.import_module(app_name).__version__
    parser = argparse.ArgumentParser(prog=app_name,
                                     description="HellWorld API — Simple hello and bye API tools.",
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

    args = parser.parse_args(argv)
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
    _logger.debug('Config: %s', _config)
    _logger.debug('Setup: %s', _setup.__dict__)
    _logger.debug('Logger: %s', _logger)

    return _args, _logger, _config,  _setup

def create_app(config, setup):
    # Parse, Config and Logging
    app = connexion.AsyncApp(__name__, specification_dir=setup.dirs.swagger)

    # Management endpoints (/z/health/liveness, /z/health/readiness, /z/info, ...).
    # Liveness is fixed in core/management.py; readiness is defined by the developer in api/health.py.
    health.configure(config)
    management = Management(app_name=app_name,
                            version=importlib.import_module(app_name).__version__,
                            readiness=lambda: health.readiness())
    app.management = management

    # ASGI-level middlewares (BEFORE_EXCEPTION = also applied to 400/404/500 and
    # answering CORS preflight before routing).
    app.add_middleware(
        CORSMiddleware,
        position=MiddlewarePosition.BEFORE_EXCEPTION,
        allow_origins=['*'],
        allow_methods=['*'],
        allow_headers=['*'],
    )
    # Liveness/readiness gauges are refreshed right before each /metrics scrape.
    app.add_middleware(PrometheusMiddleware, position=MiddlewarePosition.BEFORE_EXCEPTION, before_scrape=management.collect_metrics)
    app.add_middleware(ManagementMiddleware, position=MiddlewarePosition.BEFORE_EXCEPTION, management=management, prefix='/hello/v1.0/z')
    app.add_middleware(GZipMiddleware, position=MiddlewarePosition.BEFORE_EXCEPTION, minimum_size=1024)

    return app

def main():
    # Parse args, load config, init logger, check environment variables
    _, logger, config, setup = _init(parse_args())
    app = create_app(config, setup)

    logger.info('Main API service')
    options = {"swagger_ui": True}
    app.add_api('api.yaml', resolver=RestyResolver('api'), options=options)
    app.run(host=config['service']['host'], port=int(config['service']['port']))

def main_gunicorn():
    """
    App factory for gunicorn:
        gunicorn 'helloworld_api.app:main_gunicorn()' -k uvicorn.workers.UvicornWorker ...
    sys.argv holds gunicorn's own flags, so app options come from APP_ARGS
    (e.g. APP_ARGS="-l DEBUG").
    """
    app_args= shlex.split(os.getenv('APP_ARGS', ''))
    _, logger, config, setup = _init(parse_args(app_args))
    logger.info('Started API')

    app = create_app(config, setup)
    logger.info('Gunicorn main service')
    options = {"swagger_ui": True}
    app.add_api('api.yaml', resolver=RestyResolver('api'), options=options)

    return app

if __name__ == "__main__":
    main()
