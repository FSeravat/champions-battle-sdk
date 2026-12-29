import json
from pathlib import Path
import tempfile
import unittest

from tools.bootstrap import prepare, revision


class DependencyTests(unittest.TestCase):
    manifest = json.loads(Path("vcpkg.json").read_text())

    def test_checked_in_manifest(self):
        self.assertEqual(revision(self.manifest), self.manifest["builtin-baseline"])

    def test_invalid_revision(self):
        for pin in (None, "", "main", "a" * 39, "a" * 41, "x" * 40):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                revision({**self.manifest, "builtin-baseline": pin})

    def test_unreviewed_inputs(self):
        for change in ({"dependencies": ["ffmpeg"]}, {"features": {}},
                       {"dependencies": None}):
            with self.assertRaises(ValueError):
                revision({**self.manifest, **change})

    def test_existing_checkout(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileExistsError):
                prepare(Path(directory))
