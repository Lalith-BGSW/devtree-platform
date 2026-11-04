import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tool"))

from app.runtime_paths import cache_dir, data_dir, env_file


class RuntimePathsTest(unittest.TestCase):
    def test_source_defaults(self):
        with patch.dict(os.environ, {"DEVTREE_DATA_DIR": ""}), patch.object(sys, "frozen", False, create=True):
            backend = Path(__file__).resolve().parents[1]
            self.assertEqual(data_dir(), backend / "data")
            self.assertEqual(cache_dir(), backend / ".cache")
            self.assertEqual(env_file(), backend / ".env")

    def test_configured_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"DEVTREE_DATA_DIR": directory}):
                self.assertEqual(data_dir(), Path(directory).resolve())
                self.assertEqual(cache_dir(), data_dir() / "cache")
                self.assertEqual(env_file(), data_dir() / ".env")

    def test_frozen_defaults_and_cache(self):
        import usb_dts_tool
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"DEVTREE_DATA_DIR": "", "LOCALAPPDATA": directory}), patch.object(sys, "frozen", True, create=True):
                self.assertEqual(data_dir(), Path(directory) / "DevtreePlatform")
                workbook = Path(directory) / "workbook.xlsx"
                workbook.touch()
                cached = Path(usb_dts_tool._cache_path(str(workbook)))
                self.assertEqual(cached.parent, data_dir() / "cache")


if __name__ == "__main__":
    unittest.main()