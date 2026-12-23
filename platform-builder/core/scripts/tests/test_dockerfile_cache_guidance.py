import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import checks_common  # noqa: E402


class DockerfileCacheGuidanceTests(unittest.TestCase):
    def findings_for(self, platform, dockerfile):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Dockerfile"
            path.write_text(dockerfile, encoding="utf-8")
            checks_common.set_platform(platform)
            return checks_common.check_dockerfile(path, "service")

    def test_github_python_remedy_uses_github_cache_and_handoff(self):
        findings = self.findings_for(
            "github",
            "FROM python:3.12\nRUN uv sync --frozen\nCOPY . /app\nUSER 10001\n",
        )
        packaging = [f for f in findings if f.category == "Dockerfile Packaging Violation"]

        self.assertEqual(len(packaging), 1)
        self.assertIn(".uv-cache", packaging[0].message)
        # Which caches reach the build is the selected library release's to say.
        self.assertIn("selected github-ci-library release documents", packaging[0].message)
        self.assertIn("Docker cache caveat", packaging[0].message)
        self.assertNotIn("same PROJECT_CACHE_KEY and cache path", packaging[0].message)

    def test_gitlab_python_remedy_uses_shared_gitlab_cache_key(self):
        findings = self.findings_for(
            "gitlab",
            "FROM python:3.12\nRUN uv sync --frozen\nCOPY . /app\nUSER 10001\n",
        )
        packaging = [f for f in findings if f.category == "Dockerfile Packaging Violation"]

        self.assertEqual(len(packaging), 1)
        self.assertIn("source=.uv,target=/tmp/.uv", packaging[0].message)
        self.assertIn("same PROJECT_CACHE_KEY and cache path", packaging[0].message)
        self.assertNotIn("github-ci-library release", packaging[0].message)

    def test_gitlab_dockerfile_bare_arg_emits_guidance(self):
        findings = self.findings_for(
            "gitlab",
            "ARG PYTHON_312_MICRO_BASE_IMAGE\nFROM ${PYTHON_312_MICRO_BASE_IMAGE}\nCOPY . /app\nUSER 10001\n",
        )
        arg_findings = [f for f in findings if f.category == "Missing Default Base Image in ARG"]
        self.assertEqual(len(arg_findings), 1)
        # The image itself is named by the CI library's Dockerfile standards, not here.
        self.assertIn("PYTHON_312_MICRO_BASE_IMAGE=grootantech/<image>:latest", arg_findings[0].message)
        self.assertIn("Dockerfile standards", arg_findings[0].message)

    def test_gitlab_dockerfile_default_enterprise_arg_passes(self):
        findings = self.findings_for(
            "gitlab",
            "ARG PYTHON_312_MICRO_BASE_IMAGE=grootantech/micro-python-3-12:latest\nFROM ${PYTHON_312_MICRO_BASE_IMAGE}\nCOPY . /app\nUSER 10001\n",
        )
        arg_findings = [f for f in findings if f.category == "Missing Default Base Image in ARG"]
        self.assertEqual(len(arg_findings), 0)

    def test_gitlab_dockerfile_proxy_prefix(self):
        body = "COPY . /app\nUSER 10001:10001\n"
        prefix = "${CI_DEPENDENCY_PROXY_GROUP_IMAGE_PREFIX}"
        for arg in ("ARG CI_DEPENDENCY_PROXY_GROUP_IMAGE_PREFIX=\n", "ARG CI_DEPENDENCY_PROXY_GROUP_IMAGE_PREFIX\n"):
            findings = self.findings_for("gitlab", f"{arg}FROM {prefix}python:3.14-slim\n{body}")
            self.assertNotIn("Unproxied External Image", [f.category for f in findings])

        findings = self.findings_for("gitlab", f"FROM python:3.14-slim\n{body}")
        unproxied = [f for f in findings if f.category == "Unproxied External Image"]
        self.assertEqual(len(unproxied), 1)
        # The library passes the prefix with a trailing slash; a second one is an invalid reference.
        self.assertIn(f"{prefix}python:3.14-slim", unproxied[0].message)


if __name__ == "__main__":
    unittest.main()
