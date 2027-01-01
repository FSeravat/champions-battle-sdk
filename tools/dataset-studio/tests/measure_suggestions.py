"""Offline FCT-294 replay. No image, workspace or model input."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "docs/ocr-spike-evidence.json"
# FCT-57 revision 1, including the ordered labels and raw observations.
EVIDENCE_SHA256 = "b73be097590e2bb4dbf4314914ac8f076c58bb06dfd6c57d85539c1461072f1f"


def read_fixture():
    data = EVIDENCE.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != EVIDENCE_SHA256:
        raise ValueError("Expected the reviewed FCT-57 synthetic report")
    return json.loads(data)


class Trial:
    """One disposable text field. Only an explicit action changes the draft."""

    def __init__(self, draft=None):
        self.draft = draft
        self.suggestion = None

    def request(self, recognize):
        try:
            self.suggestion = recognize() or None
        except FileNotFoundError:
            self.suggestion = None

    def accept(self):
        if self.suggestion is None:
            raise ValueError("No suggestion to accept")
        self.edit(self.suggestion)

    def edit(self, text):
        self.draft = text
        self.reject()

    def reject(self):
        self.suggestion = None


def compare(labels, run):
    """Simulate perfect error detection, never write or verify an annotation."""
    manual = retype = exact = wrong = missing = wait_ns = 0
    confident_errors = []
    for label, observation in zip(labels, run["warm"], strict=True):
        expected = label["expected"]
        trial = Trial()
        trial.request(lambda: observation["raw"])
        wait_ns += observation["ns"]
        manual += len(expected)
        if trial.suggestion == expected:
            trial.accept()
            exact += 1
            continue
        if trial.suggestion is None:
            missing += 1
        else:
            wrong += 1
            if observation["confidence"] >= 0.95:
                confident_errors.append(label["id"])
            trial.reject()
        trial.edit(expected)
        retype += len(trial.draft)
    return dict(candidate=run["candidate"], manual=manual, accepted=exact,
                rejected=wrong, no_offer=missing, retype=retype,
                confident_errors=confident_errors, warm_total_ns=wait_ns)


if __name__ == "__main__":
    report = read_fixture()
    for record in report["records"]:
        probe = record["probe"]
        if probe["target"] == "windows-x64":
            print(json.dumps(compare(report["labels"], probe)))
