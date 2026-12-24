import tempfile
import unittest
from pathlib import Path

import make_bundle as mb


class FilterTests(unittest.TestCase):
    def test_build_directories(self):
        self.assertTrue(mb.should_skip_dir("build"))
        self.assertTrue(mb.should_skip_dir("Build-Release"))
        self.assertFalse(mb.should_skip_dir("build_tools"))

    def test_languages_and_secrets(self):
        self.assertTrue(mb.should_include_file(Path("a.rs")))
        self.assertTrue(mb.should_include_file(Path("a.ts")))
        self.assertTrue(mb.should_include_file(Path("appsettings.json")))
        self.assertFalse(mb.should_include_file(Path("appsettings.Production.json")))

    def test_exclusions_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "a.py").write_text("x")
            (root / ".env").write_text("x")
            excluded = []
            files, _ = mb.collect_files(root, excluded)
            self.assertEqual([p.name for p in files], ["a.py"])
            self.assertEqual(excluded, [".env"])


if __name__ == "__main__":
    unittest.main()
