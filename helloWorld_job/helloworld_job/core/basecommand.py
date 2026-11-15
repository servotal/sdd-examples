class BaseCommand:
    """Base command interface for App CLI."""

    def __init__(self, args, config, setup, logger):
        self.args = args
        self.config = config
        self.setup = setup
        self.logger = logger

    def run(self):
        """Each subclass must implement this."""
        raise NotImplementedError("Subclasses must implement 'run()'")
