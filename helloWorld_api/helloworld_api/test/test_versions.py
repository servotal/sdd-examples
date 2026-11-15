"""The version lives in three places; this keeps them aligned."""
import tomllib
import unittest
from pathlib import Path

import yaml

from helloworld_api import __version__

ROOT = Path(__file__).resolve().parents[2]


class VersionTests(unittest.TestCase):
    def test_pyproject_package_and_spec_versions_match(self):
        pyproject = tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version']
        spec = yaml.safe_load((ROOT / 'helloworld_api/swagger/api.yaml').read_text())['info']['version']
        self.assertEqual(pyproject, __version__)
        self.assertEqual(spec, __version__)


if __name__ == '__main__':
    unittest.main()
