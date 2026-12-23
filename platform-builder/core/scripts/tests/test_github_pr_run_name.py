import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_PLATFORM_DIR = Path(__file__).resolve().parents[3] / "platforms" / "github"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import library_fixtures  # noqa: E402

spec = importlib.util.spec_from_file_location("github_ci_checks", _PLATFORM_DIR / "ci_checks.py")
github_ci_checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(github_ci_checks)

PULL_REQUEST, PUSH = "pull_request: {branches: [main]}", "push: {tags: ['v*']}"
GENERIC = 'run-name: "CI · ${{ github.event_name }} · ${{ github.sha }}"'
DIRECTIONAL = """run-name: >-
  ${{ github.event_name == 'pull_request'
      && format('PR #{0}: {1} -> {2} ({3})', github.event.pull_request.number, github.head_ref, github.base_ref, github.sha)
      || format('Verify · {0}', github.ref_name) }}"""


class GitHubPRRunNameTests(unittest.TestCase):
    def test_run_names(self):
        for trigger, run_name, expected in ((PULL_REQUEST, "", {"No run name"}),
                                            (PULL_REQUEST, GENERIC, {"Non-directional PR run-name"}),
                                            (PULL_REQUEST, DIRECTIONAL, set()),
                                            (PUSH, GENERIC, set())):
            with self.subTest(trigger=trigger, run_name=run_name), tempfile.TemporaryDirectory() as td:
                workflows = Path(td) / ".github" / "workflows"
                workflows.mkdir(parents=True)
                (workflows / "pr.yml").write_text(
                    f"name: CI\n{run_name}\non:\n  {trigger}\njobs:\n  test:\n    runs-on: ubuntu-latest\n"
                    "    steps:\n      - run: echo hello\n", encoding="utf-8")
                found, _ = github_ci_checks.ci_checks(Path(td), library_root=library_fixtures.GITHUB_LIBRARY)
                self.assertEqual({f.category for f in found if "run" in f.category.lower() and "name" in f.category}, expected)


if __name__ == "__main__":
    unittest.main()
