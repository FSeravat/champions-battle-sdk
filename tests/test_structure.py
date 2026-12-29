import shutil
import tempfile
import unittest
from pathlib import Path

from check_structure import ROOT, check


class StructureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("modules", "docs", "bindings", "samples", "fixtures"):
            shutil.copytree(ROOT / folder, self.root / folder)
        shutil.copy(ROOT / "README.md", self.root)
        shutil.copy(ROOT / "PLATFORMS.md", self.root)
        shutil.copy(ROOT / "THIRD-PARTY.md", self.root)
        shutil.copy(ROOT / "LICENSE-REVIEW.md", self.root)
        (self.root / "tests").mkdir()
        shutil.copy(ROOT / "tests/check_structure.py", self.root / "tests")
        self.core = self.root / "modules/champions-core"
        check(self.root)

    def test_adr_template(self):
        path = self.root / "docs/adr-template.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "Approval status"),
            (original.replace("## Evidence", "## Results"), "Evidence"),
            (original.split("## Reversibility")[0] + "## Reversibility\n  ", "Reversibility"),
            (original + "\n[Review](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_empty(self):
        (self.core / "README.md").write_text("")
        with self.assertRaisesRegex(ValueError, "description"):
            check(self.root)

    def test_cycle(self):
        path = self.core / "README.md"
        path.write_text(path.read_text().rstrip()[:-1] + "live")
        with self.assertRaisesRegex(ValueError, "cycle"):
            check(self.root)

    def test_capture(self):
        (self.core / "input.cpp").write_text('#include <opencv2/videoio.hpp>')
        with self.assertRaisesRegex(ValueError, "Capture"):
            check(self.root)
