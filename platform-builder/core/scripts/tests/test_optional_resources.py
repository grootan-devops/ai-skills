"""Optional chart resources: the values and the library's entrypoint in manifest.yaml go together."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import checks_common  # noqa: E402
import library_fixtures  # noqa: E402

LIBRARY_VALUES = """
global:
  metrics:
    enabled: false
  tracing:
    enabled: false
containers:
  main: {}
persistence: {}
cronjobs: {}
jobs: {}
metrics:
  jobLabel: app
  endpoints: []
"""
METRICS = "metrics:\n  jobLabel: app\n  endpoints:\n    - port: http-metrics\n"
ACTIVE = {
    "tpl.pvc": "persistence:\n  data:\n    enabled: true\n",
    "tpl.cronjob": "cronjobs:\n  nightly:\n    schedule: '0 2 * * *'\n",
    "tpl.job": "jobs:\n  migrate:\n    enabled: true\n",
    "tpl.servicemonitor": METRICS,
}
DISABLED = {
    "tpl.pvc": "persistence:\n  data:\n    size: 10Gi\n",
    "tpl.job": "jobs:\n  migrate:\n    containers: {}\n",
    "tpl.servicemonitor": METRICS,
}


class OptionalResourceTests(unittest.TestCase):
    def parity(self, values="", *entrypoints, metrics=None):
        with tempfile.TemporaryDirectory() as td:
            chart = Path(td)
            (chart / "templates").mkdir()
            (chart / "templates" / "manifest.yaml").write_text("\n---\n".join(
                '{{- include "%s" . }}' % name for name in ("tpl.deployment", *entrypoints)), encoding="utf-8")
            given = "global:\n  partOf: app\n" + (f"  metrics:\n    enabled: {metrics}\n" if metrics else "")
            (chart / "values.yaml").write_text(given + "containers:\n  main: {}\n" + values, encoding="utf-8")
            return checks_common.check_values_parity(chart, library_fixtures.chart_library(LIBRARY_VALUES))

    def test_unused_resources_may_be_left_out(self):
        self.assertEqual(self.parity(), [])

    def test_an_active_resource_needs_its_entrypoint(self):
        for entrypoint, values in ACTIVE.items():
            with self.subTest(entrypoint):
                self.assertIn(f"Missing {entrypoint} in manifest.yaml", [f.category for f in self.parity(values, metrics="true")])
        # A helper whose name only starts the same does not count.
        self.assertIn("Missing tpl.job in manifest.yaml",
                      [f.category for f in self.parity(ACTIVE["tpl.job"], "tpl.job.spec")])

    def test_a_disabled_resource_needs_none(self):
        for entrypoint, values in DISABLED.items():
            with self.subTest(entrypoint):
                self.assertNotIn(f"Missing {entrypoint} in manifest.yaml", [f.category for f in self.parity(values)])

    def test_an_entrypoint_needs_its_values(self):
        self.assertIn("persistence", self.parity("", "tpl.pvc")[0].message)
        message = " ".join(f.message for f in self.parity("", "tpl.servicemonitor"))
        self.assertIn("global.metrics", message)
        self.assertNotIn("global.tracing", message)


if __name__ == "__main__":
    unittest.main()
