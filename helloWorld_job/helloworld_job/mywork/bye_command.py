from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from ..core.basecommand import BaseCommand
from ..core.signals import bind_command_signals


class ByeCommand(BaseCommand):
    """
    A simple command class that prints "Farewell for now" with the current date and time.

    """
    def __init__(self, args, config, setup, logger) -> None:
        super().__init__(args, config or {}, setup, logger)

    @staticmethod
    def factory(args, config, setup, logger) -> "ByeCommand":
        return ByeCommand(args=args, config=config, setup=setup, logger=logger)

    def run(self) -> None:
        # Composition root: wire dependencies here
        self.logger.info("Running command...")

        bind_command_signals(self)

        self.logger.info("PID: %s", os.getpid())

        self.logger.info(f"Executing {self.args.subcommand.upper()} Job logic...")
        try:
            self.bye_world()
        except Exception:
            self.logger.exception("Command failed")
            raise

    def bye_world(self) -> Any:
        self.logger.info("Print bye!")
        print(f"Farewell for now! {datetime.now()}!")
