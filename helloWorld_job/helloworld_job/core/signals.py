from __future__ import annotations

import logging
import signal
import threading
from typing import Callable, Optional


def _is_signal_available(sig: int) -> bool:
    try:
        signal.getsignal(sig)
        return True
    except Exception:
        return False


class SignalManager:
    """
    Installs common signal handlers for a long-running service:
      - SIGHUP (kill -HUP <pid>)  -> reload (e.g., config)
      - SIGTERM (kill -TERM  <pid>) -> graceful shutdown (systemd/kill default)
      - SIGINT (kill -INT <pid>)  -> graceful shutdown (Ctrl+C)
      - SIGUSR1 (kill -USR1 <pid>) -> optional custom hook
      - SIGUSR2 (kill -USR2 <pid>) -> optional custom hook
    --> Find process: ps aux | grep helloworld_job
    --> If running under systemd: systemctl kill -s <signal> helloworld-job.service
    Exposes a threading.Event 'stop_event' you can check in loops.
    """
    def __init__(
        self,
        logger: logging.Logger,
        on_reload: Optional[Callable[[], None]] = None,
        on_shutdown: Optional[Callable[[], None]] = None,
        on_usr1: Optional[Callable[[], None]] = None,
        on_usr2: Optional[Callable[[], None]] = None,
    ) -> None:
        self.logger = logger
        self.on_reload = on_reload
        self.on_shutdown = on_shutdown
        self.on_usr1 = on_usr1
        self.on_usr2 = on_usr2
        self.stop_event = threading.Event()
        self._installed = False

    def install(self) -> None:
        """Register handlers. Safe on platforms missing some signals."""
        if self._installed:
            return
        self._installed = True

        def safe_signal(sig: int, handler: Callable):
            if _is_signal_available(sig):
                try:
                    signal.signal(sig, handler)
                    self.logger.debug("Signal handler registered: %s", signal.Signals(sig).name)
                except Exception as exc:
                    self.logger.warning("Failed to register handler for %s: %s", sig, exc)

        # --- Handlers ---
        def _handle_sighup(signum, frame):
            self.logger.info("SIGHUP received -> reload requested")
            try:
                if self.on_reload:
                    self.on_reload()
                else:
                    self.logger.debug("No on_reload callback set.")
            except Exception as exc:
                self.logger.exception("Error reloading on SIGHUP: %s", exc)

        def _handle_shutdown(signum, frame):
            name = "SIGTERM" if signum == signal.SIGTERM else "SIGINT"
            self.logger.info("%s received -> graceful shutdown requested", name)
            # Set stop event first so loops can stop quickly
            self.stop_event.set()
            try:
                if self.on_shutdown:
                    self.on_shutdown()
            except Exception as exc:
                self.logger.exception("Error during shutdown hook: %s", exc)

        def _handle_usr1(signum, frame):
            self.logger.info("SIGUSR1 received")
            try:
                if self.on_usr1:
                    self.on_usr1()
            except Exception as exc:
                self.logger.exception("Error in SIGUSR1 hook: %s", exc)

        def _handle_usr2(signum, frame):
            self.logger.info("SIGUSR2 received")
            try:
                if self.on_usr2:
                    self.on_usr2()
            except Exception as exc:
                self.logger.exception("Error in SIGUSR2 hook: %s", exc)

        # --- Register safely ---
        safe_signal(getattr(signal, "SIGHUP", 1), _handle_sighup)
        safe_signal(signal.SIGTERM, _handle_shutdown)
        safe_signal(signal.SIGINT, _handle_shutdown)
        # Optional custom signals (may not exist on Windows)
        if hasattr(signal, "SIGUSR1"):
            safe_signal(signal.SIGUSR1, _handle_usr1)
        if hasattr(signal, "SIGUSR2"):
            safe_signal(signal.SIGUSR2, _handle_usr2)


def bind_command_signals(
    command,
    *,
    reload_fn: Optional[Callable[[], None]] = None,
    shutdown_fn: Optional[Callable[[], None]] = None,
    usr1_fn: Optional[Callable[[], None]] = None,
    usr2_fn: Optional[Callable[[], None]] = None,
) -> SignalManager:
    """
    Convenience: create a SignalManager bound to a Command instance.
    Defaults:
      - reload_fn   -> command.reload (if present) else no-op
      - shutdown_fn -> command.stop_gracefully (if present) else set stop_event
    """
    logger = getattr(command, "logger", logging.getLogger("helloworld_job.signals"))

    # Build default reload/shutdown if not provided
    if reload_fn is None:
        reload_fn = getattr(command, "reload", None)

    if shutdown_fn is None:
        if hasattr(command, "stop_gracefully"):
            shutdown_fn = command.stop_gracefully
        else:
            # Create a small wrapper that sets command.stop_event if present
            def _default_shutdown():
                ev = getattr(command, "stop_event", None)
                if hasattr(ev, "set"):
                    ev.set()
                setattr(command, "_stop", True)
                logger.debug("Default shutdown: stop_event/_stop set.")

            shutdown_fn = _default_shutdown

    sm = SignalManager(
        logger=logger,
        on_reload=reload_fn,
        on_shutdown=shutdown_fn,
        on_usr1=usr1_fn,
        on_usr2=usr2_fn,
    )
    sm.install()
    return sm
