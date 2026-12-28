import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dashboard  # noqa: E402

ASSET = Path(__file__).resolve().parents[2] / "assets" / "grafana" / "python-http-service-dashboard.json"

WEB = """# TYPE http_server_requests_total counter
# TYPE http_server_request_duration_seconds histogram
# TYPE process_resident_memory_bytes gauge
# TYPE python_info gauge
"""
WORKER = """# TYPE job_runs_total counter
# TYPE app_queue_length gauge
app_queue_length{queue="mail"} 3.0
# TYPE process_resident_memory_bytes gauge
# TYPE python_info gauge
"""


def panels(board):
    for panel in board["panels"]:
        yield panel
        yield from panel.get("panels", [])


def queries(board):
    return " ".join(t["expr"] for p in panels(board) for t in p.get("targets", []))


class DashboardTest(unittest.TestCase):
    def generate(self, scrape, *args):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "metrics.prom").write_text(scrape, encoding="utf-8")
            out = Path(tmp) / "out.json"
            dashboard.main([str(Path(tmp) / "metrics.prom"), "--language", "python", "--out", str(out), *args])
            return json.loads(out.read_text(encoding="utf-8"))

    def test_shipped_reference_matches_the_generator(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.json"
            dashboard.main(["--all", "--language", "python", "--out", str(out)])
            self.assertEqual(out.read_text(encoding="utf-8"), ASSET.read_text(encoding="utf-8"),
                             "regenerate: dashboard.py --all --language python --out assets/grafana/...")
        rows = {p["title"]: p["collapsed"] for p in panels(json.loads(ASSET.read_text())) if p["type"] == "row"}
        self.assertTrue(rows["Jobs and queues"] and rows["WebSocket"])

    def test_each_role_gets_its_own_filtered_dashboard(self):
        web = self.generate(WEB, "--service", "shop", "--role", "web", "--filter", 'container="shop-web"')
        worker = self.generate(WORKER, "--service", "shop", "--role", "worker", "--filter", 'container="shop-worker"')
        self.assertEqual((web["uid"], worker["uid"]), ("shop-web", "shop-worker"))
        self.assertNotEqual(web["title"], worker["title"])
        self.assertNotIn("job_runs_total", queries(web))
        self.assertNotIn("http_server_", queries(worker))
        self.assertIn('app_queue_length{container="shop-worker", ', queries(worker))
        for variable in worker["templating"]["list"][1:]:
            self.assertIn('container="shop-worker"', variable["definition"])
        # Native histograms first, classic ones as the fallback
        self.assertIn("rate(http_server_request_duration_seconds{", queries(web))
        self.assertIn("rate(http_server_request_duration_seconds_bucket{", queries(web))


if __name__ == "__main__":
    unittest.main()
