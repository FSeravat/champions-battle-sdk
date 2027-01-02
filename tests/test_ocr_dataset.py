"""File-only interchange from the Studio export service to the SDK benchmark."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from tools.ocr_dataset import load_inputs


TOOLS = Path(__file__).resolve().parents[1] / "tools"
EXAMPLES = TOOLS / "dataset-studio/tests"
CONFIG = TOOLS / "ocr_dataset.example.json"


def run(*args):
    return subprocess.run([sys.executable, "-I", "-B", "-S", *args], capture_output=True)


def write(path, obj):
    path.write_bytes(json.dumps(obj).encode())


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.export = folder / "export"
        result = run(EXAMPLES / "example_export.py", cls.export)
        result.check_returncode()
        cls.pins = {**json.loads(CONFIG.read_bytes()), **json.loads(result.stdout), "split": "holdout"}

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = shutil.copytree(self.export, self.folder / "moved")
        self.config = self.folder / "config.json"
        write(self.config, self.pins)
        self.manifest = self.root / "manifest.json"
        self.table = self.root / "samples.jsonl"

    def load(self, split="holdout"):
        return load_inputs(self.root, self.config, split=split)

    def repin(self, change=None):
        # Exercise semantic errors independently of the outer digest checks.
        manifest = json.loads((self.export / "manifest.json").read_bytes())
        for name in manifest["checksums"]:
            manifest["checksums"][name] = sha256((self.root / name).read_bytes()).hexdigest()
        if change:
            change(manifest)
        write(self.manifest, manifest)
        write(self.config, dict(self.pins, manifest_sha256=sha256(self.manifest.read_bytes()).hexdigest()))

    def test_real_export_holdout_relocation_and_isolated_cli(self):
        inputs = self.load()
        self.assertEqual(inputs.samples, load_inputs(self.export, self.config, split="holdout").samples)
        (sample, png), = inputs.images()
        self.assertEqual(sample.sample_id, "region")
        self.assertEqual(sample.expected, '=1,"two"\r\nthree\r')
        self.assertEqual((sample.category_id, sample.language, sample.layout_id), ("message", "mul", "wide"))
        self.assertEqual((sample.mode, sample.width, sample.height), ("RGB", 2, 2))
        self.assertEqual(png, (self.export / sample.image).read_bytes())
        self.assertEqual(sha256(png).hexdigest(), sample.sha256)

        reader = shutil.copyfile(TOOLS / "ocr_dataset.py", self.folder / "reader.py")
        args = (reader, self.root, self.config, "--split", "holdout")
        first = run(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, run(*args).stdout)
        self.assertEqual(json.loads(first.stdout), dict(config=self.pins, sample_ids=["region"]))
        (self.root / sample.image).write_bytes(b"changed after validation")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            list(inputs.images())
        (self.root / sample.image).unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            list(inputs.images())
        failure = run(*args)
        self.assertNotEqual(failure.returncode, 0)
        self.assertFalse(failure.stdout)
        self.assertIn(b"region", failure.stderr)
        self.assertNotIn(str(self.root).encode(), failure.stderr)
        self.assertNotIn(b"Traceback", failure.stderr)

    def test_grayscale_example_normalization_and_verified_blank(self):
        packages = self.folder / "examples"
        run(EXAMPLES / "example_packages.py", packages).check_returncode()
        inputs = load_inputs(packages / "local", CONFIG, split="development")
        a, b = inputs.samples
        self.assertEqual([s.sample_id for s in inputs.samples], ["label-a", "label-b"])
        self.assertEqual((a.mode, b.mode, b.language, b.expected), ("L", "L", "unknown", ""))
        self.assertEqual(inputs.config.scoring_text(a.expected), '  "はい", é ≠ é\n次 🎲 ')
        self.assertEqual(a.expected, '  "はい", e\u0301 ≠ é\n次 🎲 ')
        self.assertEqual(inputs.config.scoring_text("e\u0301"), "é")
        write(self.config, dict(self.pins, split="development", normalization="none"))
        verbatim = self.load("development")
        self.assertEqual(verbatim.config.scoring_text(a.expected), a.expected)
        self.assertEqual([s.expected for s in verbatim.samples], [a.expected, ""])

    def test_wrong_pin_or_split_never_falls_back(self):
        for change, error in ((dict(benchmark_version=2), "version"),
                              (dict(dataset_id="another"), "dataset ID"),
                              (dict(revision=True), "receipt"),
                              (dict(revision=2), "revision"),
                              (dict(manifest_sha256="0" * 64), "SHA-256"),
                              (dict(split="development"), "wrong split"),
                              (dict(normalization="NFKC"), "normalization"),
                              (dict(unicode_version="0"), "Unicode")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, error):
                write(self.config, {**self.pins, **change})
                self.load()
        write(self.config, dict(self.pins, split="validation"))
        with self.assertRaisesRegex(ValueError, "absent"):
            self.load("validation")

    def test_manifest_version_rights_grouping_and_statistics(self):
        for change, error in (
            (lambda m: m.update(manifest_version="0.2.0"), "version"),
            (lambda m: m.update(sample_version="1.0.0"), "version"),
            (lambda m: m["validation"].update(snapshot_revision=99), "validation"),
            (lambda m: m["sources"][0]["authorization"].update(status="revoked"), "grant"),
            (lambda m: m["sources"][0]["authorization"].update(expires="2000-01-01"), "grant"),
            (lambda m: m["frames"][1].update(sequence_id="sequence-a"), "crosses splits"),
            (lambda m: m["statistics"]["by_split"].update(holdout=2), "counts"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.repin(change)
                self.load()

    def test_missing_corrupt_or_extra_files_including_other_splits(self):
        for name in ("manifest.json", "README.md", "samples.csv", "samples.jsonl",
                     "images/crop-label-a.png", "images/crop-region.png"):
            path = self.root / name
            with self.subTest(name=name):
                path.unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    self.load()
                path.write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    self.load()
                shutil.copyfile(self.export / name, path)
        (self.root / "images/extra.png").touch()
        with self.assertRaisesRegex(ValueError, "unexpected images"):
            self.load()

    def test_malformed_json_and_missing_rows(self):
        data = self.table.read_bytes()
        for bad in (b"", b"\n", b"\xff\n", b'{"x":1,"x":2}\n', b'{"n":NaN}\n',
                    data.rstrip(), data.splitlines(keepends=True)[0], data + data):
            with self.subTest(length=len(bad)), self.assertRaisesRegex(ValueError, "JSONL|missing"):
                self.table.write_bytes(bad)
                self.repin()
                self.load()

    def rewrite_first(self, change):
        rows = [json.loads(line) for line in (self.export / "samples.jsonl").read_bytes().splitlines()]
        change(rows[0])
        self.table.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
        self.repin()

    def test_invalid_png_with_matching_hashes(self):
        crop = self.root / "images/crop-label-a.png"
        original = crop.read_bytes()
        for data in (b"invalid", original[:-1], original[:-1] + b"\0", original + b"extra"):
            with self.subTest(size=len(data)), self.assertRaisesRegex(ValueError, "PNG"):
                crop.write_bytes(data)
                self.rewrite_first(lambda row: row.update(sha256=sha256(data).hexdigest()))
                self.load()

    def test_unsafe_rows_even_with_matching_hashes(self):
        for change, error in (
            (lambda r: r.update(image="../private.png"), "unsafe"),
            (lambda r: r.update(split="training"), "undeclared"),
            (lambda r: r.update(split="holdout"), "crosses splits"),
            (lambda r: r["annotation"].update(type_version="0.2.0"), "version"),
            (lambda r: r["annotation"].update(review="pending"), "verified"),
            (lambda r: r["annotation"]["payload"].update(text="\ud800"), "Unicode"),
            (lambda r: r["annotation"].update(box=[0, 0, 3, 2]), "PNG"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.rewrite_first(change)
                self.load()

    def test_csv_must_match_and_hardlinks_are_not_crops(self):
        csv_path = self.root / "samples.csv"
        csv_path.write_bytes(csv_path.read_bytes().replace(b"label-a", b"label-x"))
        self.repin()
        with self.assertRaisesRegex(ValueError, "CSV"):
            self.load()
        (self.folder / "alias").hardlink_to(self.root / "images/crop-label-b.png")
        with self.assertRaisesRegex(ValueError, "links"):
            self.load()
