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

    def test_check_output_survives_temporary_build_cleanup(self):
        for workflow, names in (("native", ("windows", "android", "quality")),
                                ("structure", ("structure",))):
            content = (ROOT / f".github/workflows/{workflow}.yml").read_text(encoding="utf8")
            for name in names:
                with self.subTest(job=name):
                    job = re.split(r"^  \w+:$", content.split(f"\n  {name}:\n")[1],
                                   maxsplit=1, flags=re.M)[0]
                    failure = job.split("if: failure()")[1]
                    self.assertIn("path: ${{ runner.temp }}/checks.log", failure)
                    lines = re.sub(r"(?<=\|)\n +", " ", job.replace("\\\n", " "))
                    commands = re.findall(r"\bpython3? .+", lines)
                    self.assertTrue(commands)
                    if name == "windows":
                        capture = '2>&1 | Tee-Object -FilePath "$env:RUNNER_TEMP/checks.log" -Append'
                    else:
                        # Explicit bash enables pipefail on GitHub Actions.
                        self.assertIn("shell: bash", job)
                        capture = '2>&1 | tee -a "$RUNNER_TEMP/checks.log"'
                    for command in commands:
                        self.assertIn(capture, command)
