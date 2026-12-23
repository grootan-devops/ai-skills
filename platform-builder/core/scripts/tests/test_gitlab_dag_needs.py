"""A project that splits its build or tests lists the parts in the `needs:` of the jobs that wait for them."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_PLATFORM_DIR = Path(__file__).resolve().parents[3] / "platforms" / "gitlab"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import library_fixtures  # noqa: E402

spec = importlib.util.spec_from_file_location("gitlab_ci_checks", _PLATFORM_DIR / "ci_checks.py")
gitlab_ci_checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gitlab_ci_checks)

_RAW = "https://raw.githubusercontent.com/grootan-devops/gitlab-ci-library/1.2.0"


def _pipeline(module: str, jobs: dict, needs=()) -> str:
    text = f"""
variables:
  PROJECT_CACHE_KEY: node
include:
  - remote: '{_RAW}/common/.gitlab-ci.yml'
  - remote: '{_RAW}/{module}'
"""
    for name, template in jobs.items():
        text += f"{name}:\n  extends: [.Node:24, {template}]\n"
    if needs:
        text += "Sonarqube:\n  needs:\n" + "".join(
            f"    - job: {job}\n      artifacts: true\n      optional: true\n" for job in ("Common:Init", *needs))
    return text


class GitlabDagNeedsTests(unittest.TestCase):
    TESTS = {"Project:Unit:Test:Frontend": ".Node:Test:Unit", "Project:Unit:Test:Backend": ".Node:Test:Unit"}
    BUILDS = {"Project:Build:Frontend": ".Node:Build", "Project:Build:Backend": ".Node:Build"}

    def findings(self, pipeline: str) -> dict:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".gitlab-ci.yml"
            path.write_text(pipeline, encoding="utf-8")
            found, _ = gitlab_ci_checks.check_gitlab_ci(path, library_fixtures.gitlab_map())
            return {f.category: f.message for f in found if "DAG Needs" in f.category}

    def test_sonarqube_waits_for_every_test_job(self):
        sonar = "sonarqube/.gitlab-ci.yml"
        found = self.findings(_pipeline(sonar, self.TESTS))
        self.assertIn("Project:Unit:Test:Backend", found["Missing SonarQube DAG Needs Override"])
        found = self.findings(_pipeline(sonar, self.TESTS, ["Project:Unit:Test:Frontend"]))
        self.assertIn("Project:Unit:Test:Backend", found["Incomplete SonarQube DAG Needs"])
        self.assertEqual(self.findings(_pipeline(sonar, self.TESTS, self.TESTS)), {})

    def test_the_image_waits_for_every_build_job(self):
        found = self.findings(_pipeline("image/.docker.gitlab-ci.yml", self.BUILDS))
        self.assertIn("Project:Build:Frontend", found["Missing Image:Build DAG Needs Override"])


if __name__ == "__main__":
    unittest.main()
