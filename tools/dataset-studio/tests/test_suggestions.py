"""Synthetic replay and the boundary between a suggestion and human review."""

from unittest import TestCase
from unittest.mock import Mock, patch

from dataset_studio.domain.project import WorkspaceError
from dataset_studio.services.annotations import save_region, save_transcription, verify
from dataset_studio.services.provenance import record, require_use
from measure_suggestions import Trial, compare, read_fixture
from test_extraction import ExtractionFixture


class ReplayTests(TestCase):
    def test_published_windows_replay(self):
        report = read_fixture()
        results = [compare(report["labels"], r["probe"]) for r in report["records"]
                   if r["probe"]["target"] == "windows-x64"]
        self.assertEqual(results, [
            dict(candidate="v3", manual=172, accepted=11, rejected=7, no_offer=2,
                 retype=63, confident_errors=["health", "level"], warm_total_ns=390106300),
            dict(candidate="v4", manual=172, accepted=10, rejected=8, no_offer=2,
                 retype=96, confident_errors=["preview", "level", "mixed", "selection-low-contrast"],
                 warm_total_ns=552663100),
        ])

    def test_unreviewed_input_rejected_before_scoring(self):
        with patch("measure_suggestions.EVIDENCE") as evidence:
            evidence.read_bytes.return_value = b'{"labels": [], "records": []}'
            with self.assertRaisesRegex(ValueError, "FCT-57"):
                read_fixture()


class DraftTests(ExtractionFixture):
    def setUp(self):
        super().setUp()
        self.frame = self.extract(timestamps_ms=[0])[0]["frame_id"]
        snapshot = self.workspace.open()["snapshot"]
        data = record(self.workspace, snapshot["project_id"], snapshot["revision"], self.key,
                      status="granted", reviewer="test", evidence="synthetic", expires="never",
                      scope=["capture", "retain", "annotate", "evaluate"], labels=["evaluate"])
        require_use(data, self.key, "evaluate")
        self.data = save_region(self.workspace, data, self.frame, None, (0, 0, 4, 2))
        self.keywords = self.data["progress"]

    def save(self, trial):
        save_transcription(self.workspace, self.data, **self.keywords, text=trial.draft,
                           category_id="unknown", language="unknown", layout_id="unknown", notes="")
        saved = self.workspace.open()
        row, = saved["snapshot"]["annotations"]
        self.assertEqual(row["payload"], {"text": trial.draft})
        self.assertEqual(row["review"], "pending")
        return saved

    def test_accept_requires_save_and_separate_verification(self):
        trial = Trial()
        trial.request(lambda: "Victory")
        self.assertIsNone(trial.draft)
        trial.accept()
        self.assertEqual(trial.draft, "Victory")
        self.assertIsNone(trial.suggestion)
        self.assertEqual(self.workspace.open(), self.data)
        with self.assertRaises(WorkspaceError):
            verify(self.workspace, self.data, **self.keywords)
        saved = self.save(trial)
        reviewed = verify(self.workspace, saved, **self.keywords)
        self.assertEqual(reviewed["snapshot"]["annotations"][0]["review"], "verified")

    def test_correct_omitted_space_without_saving_raw_prediction(self):
        trial = Trial()
        trial.request(lambda: "HP128/160")
        trial.edit("HP 128/160")
        self.assertIsNone(trial.suggestion)
        self.assertNotIn("HP128/160", str(self.save(trial)))

    def test_reject_missing_model_and_empty_output_preserve_manual_draft(self):
        trial = Trial()
        trial.edit(" e\u0301\n")
        trial.request(lambda: "wrong")
        trial.reject()
        self.assertIsNone(trial.suggestion)
        for recognize in (Mock(side_effect=FileNotFoundError), lambda: ""):
            trial.request(lambda: "stale")
            trial.request(recognize)
            with self.assertRaises(ValueError):
                trial.accept()
            self.assertEqual(trial.draft, " e\u0301\n")
        self.assertEqual(self.workspace.open(), self.data)
        self.save(trial)

    def test_manual_only_can_still_save_explicit_empty_text(self):
        trial = Trial()
        self.assertIsNone(trial.suggestion)
        trial.edit("")
        self.assertIsNone(self.save(trial)["snapshot"]["annotations"][0]["reason"])
