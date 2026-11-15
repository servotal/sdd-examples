import logging
import os
from pathlib import Path

logger = logging.getLogger(Path(__file__).stem)


def version():
    return os.environ.get('BUILD_VERSION', 'Unknown'), 200
