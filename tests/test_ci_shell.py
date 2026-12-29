"""Exercise the same step shell used by the GitHub-hosted jobs."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


# The Windows system bash.exe launches WSL, which cannot use Windows paths.
BASH = shutil.which("bash")
if os.name == "nt" and BASH and Path(BASH).parent.name.lower() == "system32":
    git = shutil.which("git")
    BASH = git and shutil.which("bash", path=str(Path(git).parents[1] / "bin"))


@unittest.skipUnless(BASH, "CI logging requires Bash")
class CiShellTests(unittest.TestCase):
    def test_step_output_and_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory, "run step.sh")
            log = Path(directory, "checks.log")
            expected = ""
            for command, status, output in [
                ("", 0, ""),
                ("echo started", 0, "started\n"),
                ("(echo failed >&2; exit 23) | cat\necho unreachable", 23, "failed\n"),
            ]:
                with self.subTest(command=command):
                    script.write_bytes(command.encode())
                    result = subprocess.run(
                        [BASH, "tools/ci-shell.sh", script],
                        env={**os.environ, "RUNNER_TEMP": directory},
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(result.stdout, output)
                    expected += output
                    self.assertEqual(log.read_text(encoding="utf8"), expected)
