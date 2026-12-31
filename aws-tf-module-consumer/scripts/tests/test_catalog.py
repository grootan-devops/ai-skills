"""Checks for the questions to the module catalog."""

from pathlib import Path
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog  # noqa: E402

CATALOG = {
    "schema": 1,
    "environments": {"dev": ["sandbox", "dev", "test"], "uat": ["qa", "uat"], "prod": ["prod"]},
    "layers": ["network", "data", "app"],
    "modules": {
        "network/vpc": {
            "title": "VPC", "summary": "A network.", "layer": "network", "create": "Once", "price_while_idle": "NAT",
            "required": ["name"], "outputs": {"arn": ""}, "connects_to": [], "values": {},
        },
        "security/kms": {
            "title": "KMS", "summary": "A key.", "layer": "data", "create": "One", "price_while_idle": "By the month",
            "required": ["name"], "outputs": {"arn": ""}, "connects_to": [], "values": {},
        },
        "integration/sqs": {
            "title": "Queue", "summary": "A queue for work.", "layer": "app", "create": "One", "price_while_idle": "None",
            "required": ["name"], "outputs": {"arn": "", "consumer_policy_json": ""}, "values": {"alarms.create": {"dev": "false", "uat": "true", "prod": None}},
            "connects_to": [{"input": "kms_key_arn", "from": ["security/kms.arn"], "for": "Encrypts"}],
        },
        "compute/app": {
            "title": "App", "summary": "Runs code.", "layer": "app", "create": "One", "price_while_idle": "Each copy",
            "required": ["name", "network"], "outputs": {}, "values": {},
            "connects_to": [
                {"input": "network.subnet_ids", "from": ["network/vpc.subnet_ids"], "for": "Where it runs"},
                {"input": "apps[*].policies", "from": ["integration/sqs.consumer_policy_json"], "for": "Rights"},
            ],
        },
    },
}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Path(temp.name)
        path = self.library / catalog.CATALOG
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(CATALOG))

    def ask(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = catalog.main(["--library", str(self.library), *arguments])
        return code, out.getvalue() + err.getvalue()

    def test_find_names_the_best_module_first(self):
        code, text = self.ask("find", "queue", "sqs")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("integration/sqs"))
        self.assertEqual(self.ask("find", "blockchain")[0], 1)
        self.assertTrue(self.ask("find", "queues for work")[1].startswith("integration/sqs"))

    def test_find_also_knows_the_blueprints(self):
        readme = self.library / "blueprints/worker/README.md"
        readme.parent.mkdir(parents=True)
        readme.write_text("# Worker blueprint\n\nWork in the background.\n")
        self.assertTrue(self.ask("find", "background")[1].startswith("blueprint worker: # Worker blueprint Work in"))

    def test_plan_shows_connections_and_what_is_missing(self):
        code, text = self.ask("plan", "compute/app", "integration/sqs")
        self.assertEqual(code, 0)
        self.assertIn("integration/sqs.consumer_policy_json -> compute/app.apps[*].policies", text)
        self.assertIn("compute/app.network.subnet_ids: network/vpc.subnet_ids", text)
        self.assertIn("integration/sqs.kms_key_arn: security/kms.arn", text)
        complete = self.ask("plan", "compute/app", "integration/sqs", "network/vpc", "security/kms")[1]
        self.assertIn("- nothing", complete)
        self.assertIn("security/kms.arn -> kms_key_arn of every module", complete)
        self.assertIn("- integration/sqs.consumer_policy_json\n", complete)
        self.assertLess(complete.index("layer network"), complete.index("layer app"))

    def test_values_follow_the_level_of_the_environment(self):
        self.assertIn("alarms.create = true", self.ask("values", "qa", "integration/sqs")[1])
        self.assertIn("alarms.create = false", self.ask("values", "test", "integration/sqs")[1])
        self.assertIn("no value differs", self.ask("values", "prod", "integration/sqs")[1])
        self.assertEqual(self.ask("values", "production", "integration/sqs")[0], 1)

    def with_services(self):
        changed = json.loads(json.dumps(CATALOG))
        changed["modules"]["integration/sqs"].update({"service": "SQS", "resources": ["aws_sqs_queue", "aws_sqs_queue_policy"]})
        changed["modules"]["compute/app"].update({"service": "ECS", "resources": ["aws_ecs_service", "aws_iam_role"]})
        changed["without_module"] = {
            "App Runner": {"status": "never", "why": "Closed", "use": "`compute/app`"},
            "Amazon MSK": {"status": "later", "why": "Kafka", "use": "`integration/sqs`"},
            "Ground Station": {"status": "left out", "why": "Niche", "use": "-"},
        }
        (self.library / catalog.CATALOG).write_text(json.dumps(changed))

    def test_an_aws_service_becomes_our_module(self):
        self.with_services()
        for name in ("Amazon SQS", "Amazon Simple Queue Service (SQS)", "AWS::SQS::Queue", "aws_sqs_queue", "SQS standard queue"):
            code, text = self.ask("map", name)
            self.assertEqual((code, text.rpartition(": ")[2].strip()), (0, "integration/sqs"), name)
        self.assertIn("compute/app", self.ask("map", "Amazon ECS on Fargate")[1])

    def test_a_service_without_a_module_is_never_an_option(self):
        self.with_services()
        for name, text in (("AWS App Runner", "never use it. Closed. Take compute/app"), ("Kafka", "not built yet. Kafka. Take integration/sqs"),
                           ("Ground Station", "ask DevOps"), ("Amazon Something", "Do not use another way: ask DevOps")):
            code, answer = self.ask("map", name)
            self.assertEqual(code, 1, name)
            self.assertIn(text, answer)
        self.assertEqual(self.ask("map", "Amazon SQS", "App Runner")[0], 1)

    def project(self):
        base = self.library / "project"
        source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/%s?ref=4.0.0"
        for name, text in {
            "stacks/data/main.tf": f'module "jobs" {{\n  source = "{source % "integration/sqs"}"\n}}\n',
            "stacks/data/outputs.tf": 'output "queue" {\n  value = module.jobs.arn\n}\n',
            "stacks/app/main.tf": f'module "web" {{\n  source = "{source % "compute/app"}"\n  queue  = var.queue.arn\n}}\n',
            "layers/data.hcl": "inputs = {\n}\n",
            "layers/app.hcl": 'dependency "data" {\n}\n\ninputs = {\n  queue = {\n    arn = dependency.data.outputs.queue\n  }\n}\n',
        }.items():
            (base / name).parent.mkdir(parents=True, exist_ok=True)
            (base / name).write_text(text)
        return str(base)

    def test_the_picture_of_a_project_shows_what_is_connected(self):
        code, text = self.ask("picture", "--project", self.project())
        self.assertEqual(code, 0)
        self.assertIn("subgraph app", text)
        self.assertEqual([line.strip() for line in text.splitlines() if "-->" in line], ["data_jobs -->|arn| app_web"])

    def test_the_picture_follows_loops_and_locals(self):
        project = Path(self.project())
        (project / "stacks/data/outputs.tf").write_text('output "queue" {\n  value = { for name, job in module.jobs : name => { url = job.url } }\n}\n')
        path = project / "stacks/app/main.tf"
        path.write_text(
            'locals {\n  alarms = { sns_topic_arn = var.queue.arn }\n  work = {\n    from = var.queue\n  }\n  all = local.work\n}\n\n'
            + path.read_text().replace("var.queue.arn", "local.all\n  alarms = local.alarms")
        )
        text = self.ask("picture", "--project", str(project))[1]
        self.assertEqual([line.strip() for line in text.splitlines() if "-->" in line], ["data_jobs -->|url| app_web"])

    def test_the_picture_knows_which_layer_a_label_reads(self):
        project = Path(self.project())
        path = project / "layers/app.hcl"
        path.write_text(path.read_text().replace('dependency "data" {\n', 'dependency "first" {\n  config_path = "${local.root}/envs/prod/data"\n').replace("dependency.data", "dependency.first"))
        self.assertIn("data_jobs -->|arn| app_web", self.ask("picture", "--project", str(project))[1])

    def test_the_topic_for_alarms_is_not_in_the_picture(self):
        project = Path(self.project())
        path = project / "stacks/data/main.tf"
        source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/integration/sns?ref=4.0.0"
        path.write_text(path.read_text() + "".join(f'\nmodule "{name}" {{\n  source = "{source}"\n}}\n' for name in ("alarms", "news")))
        path = project / "stacks/app/main.tf"
        path.write_text(path.read_text() + (
            f'\nmodule "other" {{\n  source = "{source.replace("integration/sns", "compute/app")}"\n  alerts = {{ sns_topic_arn = module.web.arn }}\n}}\n'))
        (project / "stacks/data/outputs.tf").write_text('output "queue" {\n  value = module.news.arn\n}\n')
        text = self.ask("picture", "--project", str(project))[1]
        self.assertIn("data_news -->|arn| app_web", text)
        self.assertNotIn("data_alarms", text)
        self.assertNotIn("--> app_other", text)

    def test_the_picture_of_modules_shows_what_can_be_connected(self):
        self.assertIn("network_network_vpc -->|subnet_ids| app_compute_app", self.ask("picture", "compute/app", "network/vpc")[1])
        self.assertEqual(self.ask("picture")[0], 1)

    def test_the_need_decides_which_blueprint_is_near(self):
        source = 'module "%s" {\n  source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/%s?ref=<version>"\n}\n'
        for blueprint, modules in (("blank", ["security/kms"]), ("worker", ["security/kms", "integration/sqs", "compute/app"]),
                                 ("account", ["integration/sqs"])):
            path = self.library / "blueprints" / blueprint
            (path / "stacks/app").mkdir(parents=True)
            (path / "project.hcl").write_text("locals {\n}\n")
            (path / "stacks/app/main.tf").write_text("".join(source % (f"m{i}", name) for i, name in enumerate(modules)))
        found = catalog.fit(str(self.library), ["integration/sqs", "compute/app"])
        self.assertEqual([name for name, *_ in found], ["worker", "blank"], "an app never starts from the blueprint of an account")
        self.assertEqual(found[0][1:], (["integration/sqs", "compute/app"], [], []))
        self.assertEqual(catalog.fit(str(self.library), ["network/vpc"])[0], ("blank", [], ["network/vpc"], []))
        self.assertEqual([(name, remove) for name, _, _, remove in catalog.fit(str(self.library), ["integration/sqs"])],
                         [("blank", []), ("worker", ["compute/app"])])
        text = self.ask("fit", "integration/sqs")[1]
        self.assertIn("take away: compute/app", text)
        self.assertIn("  blueprints/worker/stacks/app: integration/sqs", text, "blank is the nearest, and worker shows how the queue is wired")
        self.assertNotIn("wired in", self.ask("fit", "integration/sqs", "compute/app")[1])

    def test_a_blueprint_with_all_that_is_needed_is_always_shown(self):
        source = 'module "%s" {\n  source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/%s?ref=<version>"\n}\n'
        for blueprint, modules in (("a", ["one"]), ("b", ["one"]), ("c", ["one"]), ("whole", ["integration/sqs", "one", "two", "three"])):
            path = self.library / "blueprints" / blueprint
            (path / "stacks/app").mkdir(parents=True)
            (path / "project.hcl").write_text("locals {\n}\n")
            (path / "stacks/app/main.tf").write_text("".join(source % (f"m{i}", name) for i, name in enumerate(modules)))
        text = self.ask("fit", "integration/sqs")[1]
        self.assertEqual([line for line in text.splitlines() if line and not line.startswith((" ", "What"))], ["a", "b", "c", "whole"])
        self.assertNotIn("whole\n", self.ask("fit", "compute/app")[1], "nobody has it, so the three nearest are enough")

    def write_code(self):
        """A queue that a blueprint wires, and its example with one more input."""
        call = 'module "jobs" {\n  source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/integration/sqs?ref=<version>"\n\n%s}\n'
        wired = "  name        = \"jobs\"\n  kms_key_arn = module.key.arn\n\n  # How long a job may take.\n  timeout = var.timeout\n"
        files = {
            "blueprints/worker/project.hcl": "locals {\n}\n",
            "blueprints/worker/stacks/app/main.tf": "locals {\n}\n\n" + call % wired,
            "blueprints/worker/stacks/data/main.tf": call % '  name        = "other"\n  kms_key_arn = module.key.arn\n',
            "modules/aws/integration/sqs/examples/main.tf": call % '  name    = "jobs"\n  timeout = 30\n\n  redrive = {\n    count = 3\n  }\n',
            "modules/aws/integration/sqs/variables.tf": "".join(
                f'variable "{name}" {{\n  default = null\n}}\n' for name in ("name", "kms_key_arn", "timeout", "redrive", "fifo")),
        }
        for name, text in files.items():
            (self.library / name).parent.mkdir(parents=True, exist_ok=True)
            (self.library / name).write_text(text)

    def test_code_says_what_a_blueprint_and_what_only_the_example_shows(self):
        self.write_code()
        code, text = self.ask("code", "integration/sqs")
        self.assertEqual(code, 0)
        self.assertIn("  blueprints/worker/stacks/app/main.tf:4: kms_key_arn, timeout\n  and 1 more, with the same inputs", text)
        self.assertIn("example: modules/aws/integration/sqs/examples/main.tf:1\n  only there: redrive\nonly in the README: fifo", text)
        self.assertIn("nowhere. Take its example", self.ask("code", "compute/app")[1])

    def test_code_shows_the_text_of_an_input(self):
        self.write_code()
        text = self.ask("code", "integration/sqs", "--input", "timeout", "redrive", "fifo")[1]
        self.assertIn("# blueprints/worker/stacks/app/main.tf:4\n  timeout = var.timeout\n# modules/aws/integration/sqs/examples/main.tf:1\n  timeout = 30\n", text)
        self.assertIn("  redrive = {\n    count = 3\n  }\n# fifo: no blueprint and no example has it", text)
        self.assertIn("  kms_key_arn = module.key.arn\n#", self.ask("code", "integration/sqs", "--input", "kms_key_arn", "fifo")[1], "without the comment of the next input")
        self.assertEqual(self.ask("code", "integration/sqs", "--input", "color")[0], 1)

    def test_find_shows_how_a_blueprint_solves_a_need(self):
        readme = self.library / "blueprints/shop/README.md"
        readme.parent.mkdir(parents=True)
        readme.write_text("# Shop\n\nText.\n\n| # | Story | Modules |\n| --- | --- | --- |\n| 1 | **Pay:** the card is charged later | `sqs`, `app` |\n\n"
                          "| You need | Add |\n| --- | --- |\n| Many parcels | [`integration/sqs`](x). Its input `app` |\n\n| Layer | Needs |\n| --- | --- |\n| parcels | `kms` |\n")
        self.assertIn("  shop: integration/sqs, compute/app  (Pay: the card is charged later)", self.ask("find", "charge", "the", "card")[1])
        text = self.ask("find", "parcels")[1]
        self.assertIn("  shop: integration/sqs  (Many parcels)", text, "a word next to a link is an input and no module")
        self.assertNotIn("security/kms  (", text, "a table that does not say what to take")
        self.assertNotIn("A blueprint solves", self.ask("find", "card", "blue", "green", "queue")[1], "one word of four is too little")

    def test_find_reads_the_list_of_blueprints(self):
        for name, text in (("web/README.md", "# Web\n\nText.\n"), ("README.md", "| You build | Blueprint | It has |\n| --- | --- | --- |\n| Photos of guests | [`web`](web/README.md) | S3 |\n")):
            (self.library / "blueprints" / name).parent.mkdir(parents=True, exist_ok=True)
            (self.library / "blueprints" / name).write_text(text)
        self.assertIn("blueprint web:", self.ask("find", "photos")[1])

    def test_an_error_leads_to_the_readme(self):
        for name, row in (("compute/app", "| `exec format error` | Wrong processor | Build it again |"),
                          ("integration/sqs", "| `AccessDenied` on the queue | No right | Add the policy |")):
            path = self.library / "modules/aws" / name / "README.md"
            path.parent.mkdir(parents=True)
            path.write_text(f"# X\n\n| You see | Cause | Do |\n| --- | --- | --- |\n{row}\n")
        code, text = self.ask("problem", "task failed: exec format error in container")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("compute/app"))
        self.assertIn("do: Build it again", text)
        self.assertEqual(self.ask("problem", "nothing like this")[0], 1)

    def test_a_newer_release_says_what_must_change(self):
        old, new = self.library / "old", self.library
        for base, release, inputs in ((old, "4.0.0", ("name", "size")), (new, "4.1.0", ("name", "bytes"))):
            folder = base / "modules/aws/integration/sqs"
            folder.mkdir(parents=True)
            (folder / "variables.tf").write_text("".join(f'variable "{name}" {{\n  type = string\n}}\n\n' for name in inputs))
            (base / "VERSION").write_text(release)
        (new / "MIGRATION.md").write_text("## 4.1.0\n\n## 4.0.0\n")
        code, text = self.ask("changes", "integration/sqs", "--old", str(old))
        self.assertEqual(code, 1)
        for part in ("from 4.0.0 to 4.1.0", "inputs gone: size", "now required: bytes", "MIGRATION.md: 4.1.0"):
            self.assertIn(part, text)
        self.assertNotIn("MIGRATION.md: 4.0.0", text)
        self.assertEqual(self.ask("changes", "integration/sqs", "--old", "/nowhere")[0], 1)

    def test_unknown_module_and_library_without_catalog(self):
        self.assertEqual(self.ask("show", "compute/none")[0], 1)
        (self.library / catalog.CATALOG).unlink()
        code, text = self.ask("show", "compute/app")
        self.assertEqual(code, 2)
        self.assertIn("has no catalog", text)
        self.assertIn("newer release of terraform-modules", text)

    def test_a_schema_that_the_skill_does_not_know_stops_and_says_what_to_upgrade(self):
        path = self.library / catalog.CATALOG
        for schema, expected in ((None, "has no schema"), (2, "Update the Skill"), (0, "newer release of terraform-modules"), ("1", "does not know"), (True, "does not know"), (1.0, "does not know")):
            changed = {key: value for key, value in CATALOG.items() if key != "schema"}
            path.write_text(json.dumps(changed if schema is None else {**changed, "schema": schema}))
            for command in (["show", "compute/app"], ["map", "Amazon SQS"], ["fit", "compute/app"]):
                code, text = self.ask(*command)
                self.assertEqual(code, 2, (schema, command))
                self.assertIn(expected, text, (schema, command))
        for broken in ("[1]", "not json"):
            path.write_text(broken)
            code, text = self.ask("show", "compute/app")
            self.assertEqual(code, 2, broken)
            self.assertIn("is not a JSON object", text)


if __name__ == "__main__":
    unittest.main()
