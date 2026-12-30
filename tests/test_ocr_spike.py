import json
from pathlib import Path
import tempfile
import unittest

from tools.measure_ocr import CASES, CROPS, MODELS, RUNTIMES, collect, distance, summarize


DOCS = Path(__file__).resolve().parents[1] / "docs"


class OcrSpikeTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads((DOCS / "ocr-spike-evidence.json").read_text(encoding="utf8"))
        self.run_data = self.report["records"][0]["probe"]

    def test_published_comparison(self):
        adr = (DOCS / "013-ocr-models.md").read_text(encoding="utf8")
        self.assertEqual(self.report["crops_sha256"], CROPS)
        labels = [(case["id"], case["expected"]) for case in self.report["labels"]]
        self.assertEqual(labels, list(CASES.items()))
        expected = [(target, name) for target in RUNTIMES for name in MODELS]
        self.assertEqual(len(self.report["records"]), len(expected))
        for (target, name), record in zip(expected, self.report["records"]):
            self.assertEqual(record["model_sha256"], MODELS[name][1])
            self.assertEqual(record["library_sha256"], RUNTIMES[target][1])
            run = record["probe"]
            stats = summarize(target, name, run)
            self.assertEqual(record["summary"], stats)
            row = (target, name, f"{stats['exact']}/{stats['labels']}",
                   f"{stats['edits']}/{stats['characters']}", int(stats["blank_false_positive"]),
                   run["init_ns"], run["first_ns"], stats["p50_ns"], stats["p95_ns"],
                   run["peak_bytes"], run["model_bytes"])
            self.assertIn("| " + " | ".join(map(str, row)) + " |", adr)

    def test_verbatim_scoring_and_nearest_rank(self):
        self.assertEqual(distance("HP 42", "HP42 "), 2)
        self.assertEqual(distance("勝利", "勝利！"), 1)
        self.assertEqual(distance("Go?", "go？"), 2)
        warm = [{"raw": label, "confidence": 1 if label else None, "ns": 20 - index}
                for index, label in enumerate(CASES.values())]
        run = dict(self.run_data, warm=warm)
        stats = summarize("windows-x64", "v3", run)
        self.assertEqual((stats["exact"], stats["edits"]), (19, 0))
        self.assertEqual((stats["p50_ns"], stats["p95_ns"]), (10, 19))
        self.assertFalse(stats["blank_false_positive"])
        warm[0].update(raw="", confidence=None)
        warm[-1].update(raw="?", confidence=0)
        stats = summarize("windows-x64", "v3", run)
        self.assertEqual((stats["exact"], stats["edits"]), (18, len(CASES["selection"])))
        self.assertTrue(stats["blank_false_positive"])

    def test_reject_invalid_runs(self):
        warm = self.run_data["warm"]
        for change in ({"target": "android-arm64"}, {"runtime": "1.21.0"},
                       {"candidate": "v4"}, {"model_bytes": 0}, {"init_ns": False},
                       {"first_ns": -1}, {"peak_bytes": None}, {"warm": []},
                       {"warm": warm[:-1]}, {"warm": warm + warm[:1]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize("windows-x64", "v3", {**self.run_data, **change})
        for entry in ({}, None, dict(warm[0], ns=0), dict(warm[0], raw=None),
                      dict(warm[0], raw="a" * 321), dict(warm[0], confidence=True),
                      dict(warm[0], confidence=None), dict(warm[0], confidence=float("nan")),
                      dict(warm[0], confidence=1.01), dict(warm[0], raw="")):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                summarize("windows-x64", "v3", dict(self.run_data, warm=[entry, *warm[1:]]))

    def test_reject_missing_or_unverified_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(FileNotFoundError):
                collect(root)
            (root / "onnxruntime.dll").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                collect(root)
