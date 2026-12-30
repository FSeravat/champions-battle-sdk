import json
import re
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
        for folder in ("modules", "docs", "bindings", "samples", "fixtures", "schemas",
                       "tests", "tools", ".github", "cmake"):
            shutil.copytree(ROOT / folder, self.root / folder,
                            ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "README.md", self.root)
        shutil.copy(ROOT / "CONTRIBUTING.md", self.root)
        shutil.copy(ROOT / "CODE_OF_CONDUCT.md", self.root)
        shutil.copy(ROOT / "SECURITY.md", self.root)
        shutil.copy(ROOT / "PLATFORMS.md", self.root)
        shutil.copy(ROOT / "THIRD-PARTY.md", self.root)
        shutil.copy(ROOT / "LICENSE-REVIEW.md", self.root)
        shutil.copy(ROOT / "CMakePresets.json", self.root)
        shutil.copy(ROOT / "CMakeLists.txt", self.root)
        shutil.copy(ROOT / "vcpkg.json", self.root)
        self.core = self.root / "modules/champions-core"
        check(self.root)

    def test_empty_issue_template(self):
        (self.root / ".github/ISSUE_TEMPLATE/bug.md").write_text("", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Invalid issue template: bug"):
            check(self.root)

    def test_platform_policy(self):
        path = self.root / "PLATFORMS.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "platform policy section"),
            (original.replace("### Linux", "### Desktop"), "feasibility topic: Linux"),
            (re.sub(r"(?ms)(^### macOS\n).*?(?=^### )", r"\1 \n", original),
             "feasibility topic: macOS"),
            (original.replace("### iOS", "### Mobile"), "feasibility topic: iOS"),
            (original.replace("Never blocks release", "Required"), "platform release gates"),
            (original.replace("Required", "Optional", 1), "platform release gates"),
            (original + "\n[Guide](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_versioning_policy(self):
        path = self.root / "docs/005-versioning.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "ADR 005 section: Approval status"),
            (original.replace("### Models", "### Assets"), "versioning topic: Models"),
            (original + "\n[Guide](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_release_examples(self):
        doc = (self.root / "docs/005-versioning.md").read_text(encoding="utf8")
        rows = [line.split("|")[1:4] for line in doc.splitlines() if line.startswith("|")]
        self.assertEqual([[cell.strip() for cell in row] for row in rows[2:]], [
            ["Patch", "1.2.3", "1.2.4"],
            ["Minor", "1.2.3", "1.3.0"],
            ["Major", "1.2.3", "2.0.0"],
            ["Pre-1.0 break", "0.2.3", "0.3.0"],
        ])

    def test_native_memory_policy(self):
        path = self.root / "docs/006-native-memory.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "ADR 006 section: Approval status"),
            (original.replace("## Evidence", "## Results"), "ADR 006 section: Evidence"),
            (re.sub(r"(?ms)(^## Context\n).*?(?=^## )", r"\1 \n", original),
             "ADR 006 section: Context"),
            (original.replace("### Buffers", "### Inputs"), "native memory topic: Buffers"),
            (re.sub(r"(?ms)(^### Buffers\n).*?(?=^### |^## )", r"\1 \n", original),
             "native memory topic: Buffers"),
            (original + "\n[Guide](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_native_memory_examples(self):
        path = self.root / "docs/006-native-memory.md"
        original = path.read_text(encoding="utf8")
        before, rest = original.split("### Examples\n", 1)
        _, after = rest.split("\n## ", 1)
        header = "| Case | Outcome | Retained memory after call |\n"
        separator = "| --- | --- | --- |\n"
        row = "| Live submission | `ok` | SDK frame copy |\n"
        table = header + separator + row
        path.write_text(before + "### Examples\n\n" + table + "\n## " + after, encoding="utf8")
        check(self.root)
        for examples, error in [
            ("Examples will be added later.", "example table"),
            (header + separator, "example table"),
            (table.replace("Retained memory after call", "Memory"), "example table"),
            (header + row, "example table"),
            (table.replace("| --- |", "| -- |", 1), "example table"),
            (header + separator + "| Live submission | `ok` |\n", "case and retained memory"),
            (table.replace("Live submission", " "), "case and retained memory"),
            (table.replace("SDK frame copy", " "), "case and retained memory"),
            (table.replace("`ok`", "`unknown_status`"), "example outcome"),
            (table.replace("`ok`", "ok"), "example outcome"),
            (table.replace("`ok`", "`ok` or `cancelled`"), "example outcome"),
        ]:
            with self.subTest(examples=examples):
                path.write_text(before + "### Examples\n\n" + examples + "\n## " + after,
                                encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_broken_binding_link(self):
        path = self.root / "bindings/README.md"
        path.write_text(path.read_text(encoding="utf8") + "\n[Guide](missing.md)", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "Broken link"):
            check(self.root)

    def test_error_policy(self):
        path = self.root / "docs/004-errors-and-logging.md"
        original = path.read_text(encoding="utf8")
        for old, new, error in [
            ("### Privacy", "", "error topic"),
            ("| closed |", "| unknown |", "error statuses"),
            ('"timestamp_ms":null', '"timestamp_ms":null,"text":"private"', "diagnostic example"),
            ("002-public-api.md", "missing.md", "Broken link"),
        ]:
            with self.subTest(old=old), self.assertRaisesRegex(ValueError, error):
                path.write_text(original.replace(old, new), encoding="utf8")
                check(self.root)

    def test_security_policy(self):
        path = self.root / "SECURITY.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "Private reporting"),
            (original.replace("## Supported versions", "## Versions"), "Supported versions"),
            (original.split("## Offline defaults")[0] + "## Offline defaults\n ", "Offline defaults"),
            (original + "\n[Guide](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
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

    def test_decision_numbers_and_links(self):
        docs = self.root / "docs"
        shutil.copy(docs / "011-dependencies.md", docs / "011-other.md")
        with self.assertRaisesRegex(ValueError, "Duplicate ADR 011"):
            check(self.root)
        (docs / "011-other.md").unlink()
        path = docs / "007-json-events.md"
        content = path.read_text(encoding="utf8")
        for changed, error in [
            (content.replace("ADR 007", "ADR 003"), "Expected ADR 007"),
            (content.replace("## Evidence", "## Notes"), "ADR 007 section: Evidence"),
            (content.replace("events-0.1.0.schema.json", "missing.json"), "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(changed, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_pipeline_document(self):
        path = self.root / "docs/003-offline-pipeline.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "ADR 003 section: Approval status"),
            (original.split("## Licensing")[0] + "## Licensing\n ", "ADR 003 section: Licensing"),
            (original + "\n[Evidence](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_api_document(self):
        path = self.root / "docs/002-public-api.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "Approval status"),
            (original.replace("### Defaults and limits", "### Limits"), "Defaults"),
            (original.split("### Examples")[0] + "### Examples\n\n## Evidence" +
             original.split("## Evidence")[1], "Examples"),
            (original + "\n[Review](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_api_examples(self):
        doc = (self.root / "docs/002-public-api.md").read_text(encoding="utf8")
        examples = doc.split("### Examples", 1)[1].split("## Evidence", 1)[0]
        rows = [line.strip("| ").split(" | ") for line in examples.splitlines()
                if line.startswith(("| Live ", "| Batch "))]
        for inputs, accepted, status in rows:
            self.assertIn(f"`{status}`", doc.split("### Examples")[0])
            if inputs.startswith("Live ") and "@" in inputs:
                last = 0
                frames = []
                for frame in inputs.split()[1:]:
                    name, timestamp = frame.split("@")
                    if last <= int(timestamp) < 2**63:
                        frames.append(name)
                        last = int(timestamp)
                self.assertEqual(accepted, " ".join(frames) or "none")
        self.assertIn(["Live A@40 B@39 C@40", "A C", "ok"], rows)
        self.assertIn(["Live empty", "none", "ok"], rows)
        self.assertIn(["Batch corrupt header", "none", "decode_error"], rows)
        self.assertIn(["Live cancelled before first submission", "none", "cancelled"], rows)

    def test_fixture_guide(self):
        guide = (self.root / "fixtures/README.md").read_text(encoding="utf8")
        for heading in ("Authorization and provenance", "Consent and redaction",
                        "Non-redistributable fixtures", "Coverage", "Annotation conventions"):
            self.assertIn("## " + heading, guide.splitlines())
            body = guide.split("## " + heading, 1)[1].split("\n## ", 1)[0]
            self.assertTrue(body.strip(), heading)
        example = json.loads(guide.split("```json\n", 1)[1].split("```", 1)[0])
        self.assertEqual((example["frame"], example["start_ms"], example["end_ms"]), (0, 0, 40))
        left, top, right, bottom = example["region"]
        self.assertTrue(0 <= left < right <= 1280 and 0 <= top < bottom <= 720)
        self.assertEqual(example["raw"], "Go? ")
        self.assertEqual(example["interpretation"], "unknown")
        self.assertEqual(example["confidence"], "unknown")

    def test_broken_fixture_link(self):
        (self.root / "fixtures/README.md").write_text("[missing](missing.md)")
        with self.assertRaisesRegex(ValueError, "Broken link"):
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
        for name in ("input.cpp", "input.hh"):
            with self.subTest(name=name):
                path = self.core / name
                path.write_text('#include <opencv2/videoio.hpp>')
                with self.assertRaisesRegex(ValueError, "Capture"):
                    check(self.root)
                path.unlink()

    def test_ffmpeg_evaluation(self):
        path = self.root / "docs/009-ffmpeg.md"
        original = path.read_text(encoding="utf8")
        for old, new, error in [
            ("## Licensing", "## Notes", "ADR 009 section: Licensing"),
            ("### Container and codec coverage", "### Formats", "FFmpeg topic: Container"),
            ("--disable-network", "", "FFmpeg evaluation configuration"),
            ("--disable-gpl", "--disable-gpl --enable-gpl", "FFmpeg evaluation configuration"),
            ("--disable-nonfree", "--enable-nonfree", "FFmpeg evaluation configuration"),
            ("--enable-demuxer=mov,matroska", "--enable-demuxer=mov", "FFmpeg evaluation configuration"),
            ("../tests/check_ffmpeg.py", "missing.py", "Broken link"),
        ]:
            with self.subTest(old=old):
                path.write_text(original.replace(old, new), encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)

    def test_ocr_spike_adr(self):
        path = self.root / "docs/013-ocr-models.md"
        original = path.read_text(encoding="utf8")
        path.write_text(original.replace("### Measurements", "### Results"), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "OCR models topic: Measurements"):
            check(self.root)

    def test_opencv_spike_adr(self):
        path = self.root / "docs/008-opencv-spike.md"
        original = path.read_text(encoding="utf8")
        for content, error in [
            ("", "ADR 008 section: Approval status"),
            (original.replace("### Linking", "### Builds"), "OpenCV topic: Linking"),
            (re.sub(r"(?ms)(^### Linking\n).*?(?=^### )", r"\1 \n", original),
             "OpenCV topic: Linking"),
            (original + "\n[Evidence](missing.md)", "Broken link"),
        ]:
            with self.subTest(error=error):
                path.write_text(content, encoding="utf8")
                with self.assertRaisesRegex(ValueError, error):
                    check(self.root)
