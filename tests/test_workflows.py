import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PINNED_ACTION = re.compile(r"uses:\s+\S+@[0-9a-f]{40}(?:\s+#.*)?$")


class WorkflowTests(unittest.TestCase):
    def test_workflows_are_pinned_and_read_only(self):
        workflows = list((ROOT / ".github/workflows").glob("*.yml"))
        self.assertTrue(workflows)
        for path in workflows:
            content = path.read_text(encoding="utf8")
            self.assertIn("permissions:\n  contents: read", content)
            for line in content.splitlines():
                if "uses:" in line:
                    self.assertRegex(line.strip(), PINNED_ACTION)

    def test_native_workflow_publishes_failure_diagnostics(self):
        content = (ROOT / ".github/workflows/native.yml").read_text(encoding="utf8")
        self.assertGreaterEqual(content.count("if: failure()"), 2)
        self.assertIn("Testing/Temporary/LastTest.log", content)
