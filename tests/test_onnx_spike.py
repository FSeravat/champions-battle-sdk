import json
from pathlib import Path
import tempfile
import unittest

from tools.measure_onnx import PACKAGES, collect, summarize


DOCS = Path(__file__).resolve().parents[1] / "docs"


class OnnxSpikeTests(unittest.TestCase):
    def setUp(self):
        self.records = json.loads((DOCS / "onnx-spike-evidence.json").read_text())
        self.run_data = self.records[0]["probe"]

    def test_published_measurements(self):
        report = (DOCS / "012-onnx-runtime.md").read_text(encoding="utf8")
        self.assertEqual(len(self.records), len(PACKAGES))
        for target, record in zip(PACKAGES, self.records):
            run = record["probe"]
            summary = summarize(target, run)
            self.assertEqual(record["library"], PACKAGES[target][1])
            self.assertEqual(record["archive_sha256"], PACKAGES[target][2])
            self.assertGreater(record["archive_bytes"], record["library_bytes"])
            self.assertGreater(record["library_bytes"], 0)
            for name, value in summary.items():
                self.assertEqual(record[name], value)
            row = (target, run["init_ns"], run["first_ns"], record["p50_ns"],
                   record["p95_ns"], run["peak_bytes"], record["library_bytes"])
            self.assertIn("| " + " | ".join(map(str, row)) + " |", report)

    def test_nearest_rank_preserves_sample_order(self):
        samples = list(range(50, 0, -1))
        run = dict(self.run_data, warm_ns=samples)
        self.assertEqual(summarize("windows-x64", run), {"p50_ns": 25, "p95_ns": 48})
        self.assertEqual(samples, list(range(50, 0, -1)))

    def test_reject_incomparable_runs(self):
        for change in ({"target": "android-arm64"}, {"runtime": "1.21.0"},
                       {"model_sha256": ""}, {"output": []}, {"output": [0, 0, 1]},
                       {"output": [float("nan"), *self.run_data["output"][1:]]},
                       {"init_ns": False}, {"first_ns": 0}, {"peak_bytes": None},
                       {"warm_ns": []}, {"warm_ns": [1] * 49}, {"warm_ns": [1] * 51},
                       {"warm_ns": [-1] + [1] * 49}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize("windows-x64", {**self.run_data, **change})

    def test_missing_or_wrong_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "windows.json").write_text(json.dumps(self.run_data))
            with self.assertRaises(FileNotFoundError):
                collect(root, "windows-x64")
            (root / "windows.zip").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                collect(root, "windows-x64")
