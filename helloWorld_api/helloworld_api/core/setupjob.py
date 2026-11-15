# !/usr/bin/env python
# # -*- coding: utf-8 -*-

import os
import sys
import json
import logging
import collections
import logging.config
from pathlib import Path
import yaml
from .yaml_loader import YamlLoader, find_package_root


class MissingEnvironmentVariableError(RuntimeError):
    """A required environment variable is not set."""


class Config:

    def __init__(self, args):
        self._args = args
        self.values = None

        self.__set_config(args)

    def __set_config(self, args):
        if args.configfile:
            self.values = self.__get_config(args)
        else:
            self.values = self.__get_config_from_environment(os.getenv('CURRENT_ENV', 'local'))

    def __load_config_file(self, path: Path) -> dict:
        """
        Load a config file in JSON or YAML format, based on extension.
        Supported:
          - .json
          - .yaml
          - .yml
        """
        suffix = path.suffix.lower()
        with path.open("r", encoding="utf-8") as f:
            if suffix == ".json":
                data = json.load(f)
            elif suffix in (".yaml", ".yml"):
                data = yaml.safe_load(f) or {}
            else:
                raise ValueError(f"Unsupported config file extension: {suffix} (path={path})")
        if not isinstance(data, dict):
            raise ValueError(f"Config file {path} must contain a top-level mapping/object.")
        return data

    def __get_config_from_environment(self, env="local"):
        """
        Load configuration file based on environment, preferring a 'configs' dir
        at the same level as the package. Supports:
          - CONFIG_DIR (absolute or relative)
          - <project_root>/configs
          - <cwd>/configs
          - <package_root>/configs (compat fallback)

        And both JSON and YAML formats:
          - config.<env>.json
          - config.<env>.yaml
          - config.<env>.yml
        """
        package_root = find_package_root(Path(__file__).resolve())
        project_root = package_root.parent

        # Candidate config dirs (in order)
        candidates = []

        # 1) Env override
        env_dir = os.getenv("CONFIG_DIR")
        if env_dir:
            candidates.append(Path(env_dir).expanduser().resolve())

        # 2) Project-level configs  3) cwd configs  4) package-level configs (compat)
        candidates.extend([project_root / "configs", Path.cwd() / "configs", package_root / "configs"])

        exts = [".yaml", ".json"]
        tried = []

        for base in candidates:
            for ext in exts:
                cfg = base / f"config.{env}{ext}"
                tried.append(str(cfg))
                if cfg.exists():
                    data = self.__load_config_file(cfg)
                    data["root_dir"] = str(project_root)
                    data["config_path"] = str(cfg)
                    data["config_dir"] = str(base)
                    return data

        raise FileNotFoundError(
            "Configuration file not found for environment "
            f"'{env}'. Tried:\n  - " + "\n  - ".join(tried)
        )

    def __get_config(self, args):
        if args.configfile:
            return self.__get_config_from_file(args.configfile)

    def __get_config_from_file(self, configfile):
        """
        Load a config file passed explicitly via --configfile.
        Supports JSON and YAML based on extension.
        """
        path = Path(os.path.realpath(configfile))
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")

        data = self.__load_config_file(path)
        # For explicit configfile, root_dir = project root (one up from this file's package)
        project_root = find_package_root(Path(__file__).resolve()).parent

        data["root_dir"] = str(project_root)
        data["config_path"] = str(path)
        data["config_dir"] = str(path.parent)
        return data


class _Setup:
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            if isinstance(value, dict):
                # Recursively convert nested dictionaries to Struct objects
                setattr(self, key, _Setup(**value))
            else:
                setattr(self, key, value) # set attribute

class Setup:

    def __init__(self, args, config):
        self._config = config
        self._args = args
        self.setup_file = "setup.yaml"
        self.settings = collections.defaultdict(dict)
        self.__set_settings()

    def __set_settings(self):
        dict_setup = YamlLoader(self._args, self._config).loader(self.setup_file)
        self.settings = _Setup(**dict_setup)   # Object
        return self.settings

class Logger:

    def __init__(self, args):
        self._args = args
        self.log = None
        self.__set_logging_withconfigfile()

    def __set_logging_withconfigfile(self):
        config_path = self.__resolve_config_path()

        with config_path.open("rt", encoding="utf-8") as f:
            cfg = json.load(f)

        self.__absolutize_file_handler(cfg)
        logging.config.dictConfig(cfg)
        self.log = self.__build_logger()

    def __resolve_config_path(self) -> Path:
        """--logconfigfile if the CLI provided one, else <package>/configs/logging.json."""
        cli_path = getattr(self._args, "logconfigfile", None)
        if cli_path:
            p = Path(cli_path).expanduser()
            if not p.exists():
                raise FileNotFoundError(f"--logconfigfile not found: {p}")
            return p.resolve()

        package_dir = Path(__file__).resolve().parents[1]
        config_path = package_dir / "configs" / "logging.json"
        if not config_path.exists():
            raise FileNotFoundError(f"Logging config not found: {config_path}")
        return config_path

    @staticmethod
    def __absolutize_file_handler(cfg):
        """If the file handler path is relative, resolve it against the cwd."""
        fh = cfg.get("handlers", {}).get("file_handler")
        if not (fh and fh.get("filename")):
            return
        fn = Path(fh["filename"])
        if not fn.is_absolute():
            fh["filename"] = str((Path.cwd() / fn).resolve())

    def __build_logger(self):
        """Apply the CLI logging flags and return the logger to expose."""
        level = getattr(logging, self._args.loglevel, logging.ERROR)

        if self._args.quiet:
            logging.disable(logging.CRITICAL)
            return logging.getLogger(self._args.logger) if self._args.logger else logging.getLogger()

        # If user passed a logger name that doesn't exist, fall back to root
        target_name = self._args.logger or ""
        logger = logging.getLogger(target_name)
        if target_name and logger is logging.getLogger():  # same object -> not found
            logger = logging.getLogger()  # root fallback

        logger.setLevel(level)
        logging.getLogger().setLevel(level)

        if self._args.stream:
            self.__add_console_handler(logger, level)

        return logger

    @staticmethod
    def __add_console_handler(logger, level):
        """Add a stdout handler unless the logger already has a console one."""
        # FileHandler subclasses StreamHandler, so exclude it or a file handler counts as "console"
        has_console = any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                          for h in logger.handlers)
        if has_console:
            return

        ch = logging.StreamHandler(stream=sys.stdout)
        ch.setLevel(level)
        ch.setFormatter(logging.Formatter(
            "%(asctime)s - %(levelname)s - %(filename)s:%(lineno)d - %(message)s"
        ))
        logger.addHandler(ch)
        logger.propagate = False


class Environment:

    def __init__(self, required_env_vars):
        self._required_env_vars = required_env_vars

    def check_environment_vars(self):
        for var in self._required_env_vars:
            if not os.getenv(var, False):
                sys.tracebacklimit = 0
                raise MissingEnvironmentVariableError(f"Required Environment variable not found: {var}!")
