from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from ..core.basecommand import BaseCommand
from ..core.signals import bind_command_signals


class HelloCommand(BaseCommand):
    """
    A simple command class that prints "Hello world" with the current date and time.

    """
    def __init__(self, args, config, setup, logger) -> None:
        super().__init__(args, config or {}, setup, logger)

        some_value = "Some value"
        self.logger.info(
            "This is a logging info message with some value: %s",
            some_value,
        )

    @staticmethod
    def factory(args, config, setup, logger) -> "HelloCommand":
        return HelloCommand(args=args, config=config, setup=setup, logger=logger)

    def run(self) -> None:
        # Composition root: wire dependencies here
        self.logger.info("Running command...")

        bind_command_signals(self)

        self.logger.info("PID: %s", os.getpid())

        self.logger.info(f"Executing {self.args.subcommand.upper()} Job logic...")
        try:
            self.hello_world()
        except Exception:
            self.logger.exception("Command failed")
            raise

    def hello_world(self) -> Any:
        self.logger.info("Hello World!")
        print(f"Hello world {datetime.now()}!")
