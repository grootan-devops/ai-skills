"""Checks for the rights, the plan and the first start."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import first_start  # noqa: E402
import plan  # noqa: E402
import rights  # noqa: E402


def output_of(function, *arguments):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = function([str(argument) for argument in arguments])
    return code, out.getvalue() + err.getvalue()


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def write(self, name, content):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path


ROLE = {
    "name": "shop-dev-app", "module": "module.app", "trust": [{"Principal": {"Service": "lambda.amazonaws.com"}}], "managed_policies": [],
    "statements": [
        {"Effect": "Allow", "Action": ["s3:GetObject*", "kms:Decrypt"], "Resource": "arn:aws:s3:::a/*"},
        {"Effect": "Allow", "Action": "sns:Publish", "Resource": "*"},
        {"Effect": "Allow", "Action": "s3:DeleteObject", "Resource": "*"},
        {"Effect": "Deny", "Action": "s3:DeleteObject", "Resource": "*"},
    ],
}


class RightsTests(Folder):
    def setUp(self):
        super().setUp()
        other = {**ROLE, "name": "shop-dev-other"}
        self.report = self.write("report.json", {"environments": {"dev": {"layers": {"app": {"resources": [], "roles": [ROLE, other]}}}}})

    def ask(self, *arguments):
        return output_of(rights.main, "--report", self.report, "--environment", "dev", *arguments)

    def test_missing_rights_are_named(self):
        needs = self.write("needs.json", {"Policies": [{"Policy": {"Statement": [
            {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObjectAcl", "sqs:SendMessage"], "Resource": "*"}]}}]})
        code, text = self.ask("--role", "app", "--needs", needs, "--need", "s3:DeleteObject")
        self.assertEqual(code, 1)
        self.assertIn("MISSING  sqs:SendMessage", text)
        self.assertIn("MISSING  s3:DeleteObject", text, "a Deny wins")
        self.assertIn("ok       s3:GetObject  on arn:aws:s3:::a/*", text)
        self.assertIn("special options (ACL, tags, legal hold, versions): s3:PutObjectAcl", text)
        self.assertIn("not needed by the code that was read: sns:Publish", text)

    def test_what_the_code_must_match(self):
        layers = {"app": {"resources": [], "roles": [], "code": [{"address": "f", "handler": "a.b", "variables": ["TABLE"]}]}}
        self.report = self.write("report.json", {"environments": {"dev": {"layers": layers}}})
        code, text = self.ask("--code")
        self.assertEqual(code, 0)
        self.assertIn('handler: "a.b"', text)

    def test_everything_there_and_wrong_names(self):
        self.assertEqual(self.ask("--role", "app", "--need", "s3:GetObject")[0], 0)
        self.assertEqual(self.ask("--role", "nobody")[0], 2)
        self.assertEqual(self.ask("--role", "shop", "--need", "s3:GetObject")[0], 2)
        self.assertIn("may use: kms, s3, sns", self.ask()[1])


def change(address, kind, actions, before=None, after=None, **more):
    return {"address": address, "type": kind, "mode": "managed", "change": {"actions": actions, "before": before, "after": after, **more}}


class PlanTests(Folder):
    def explain(self, *changes):
        path = self.write("plan.json", {"terraform_version": "1.17.0", "planned_values": {}, "resource_changes": list(changes)})
        return output_of(plan.main, path)

    def test_lost_data_is_said_first(self):
        code, text = self.explain(
            change("module.a.aws_dynamodb_table.this", "aws_dynamodb_table", ["delete", "create"], {}, {}, replace_paths=[["hash_key"]]),
            change("module.b.aws_s3_bucket.this", "aws_s3_bucket", ["delete"], {}),
            change("module.c.aws_cloudwatch_metric_alarm.this", "aws_cloudwatch_metric_alarm", ["delete"], {}),
        )
        self.assertEqual(code, 1)
        self.assertIn("module.a.aws_dynamodb_table.this is deleted and made new (made again because of: hash_key)", text)
        self.assertIn("module.b.aws_s3_bucket.this is deleted", text)
        self.assertIn("0 new, 0 changed, 1 made again, 2 deleted", text)
        self.assertEqual(text.count("module.b.aws_s3_bucket.this"), 1)
        self.assertIn("deleted, without data in it\n  module.c.", text)

    def test_what_becomes_less_safe_and_what_stops(self):
        code, text = self.explain(
            change("aws_lb.a", "aws_lb", ["delete", "create"], {"deletion_protection": True}, {"deletion_protection": False}),
            change("aws_vpc_security_group_ingress_rule.a", "aws_vpc_security_group_ingress_rule", ["create"], None, {"cidr_ipv4": "0.0.0.0/0"}),
            change("aws_iam_role_policy.a", "aws_iam_role_policy", ["update"], {"policy": "{}"}, {"policy": '{"Action": "*"}'}),
        )
        self.assertEqual(code, 1)
        for part in ("deletion_protection becomes false", "everybody on the internet may connect (0.0.0.0/0)", "its policy may do everything",
                     "old one first, so there is a gap"):
            self.assertIn(part, text)

    def test_secrets_stay_out_and_a_quiet_plan_is_fine(self):
        before, after = ("hidden " + word for word in ("one", "two"))
        code, text = self.explain(
            change("aws_db_instance.a", "aws_db_instance", ["update"], {"password": before}, {"password": after}, after_sensitive={"password": True}),
            change("aws_sqs_queue.a", "aws_sqs_queue", ["create"], None, {"name": "x"}),
            change("aws_sqs_queue.b", "aws_sqs_queue", ["no-op"], {}, {}),
        )
        self.assertEqual(code, 0)
        self.assertNotIn("hidden", text)
        self.assertIn("1 new, 1 changed", text)
        self.assertIn("aws_db_instance.a: password", text, "the name of a setting is no secret")
        self.assertIn("the project itself: 1 aws_sqs_queue", text)
        self.assertIn("Nothing in it deletes data", text)

    def test_something_else_is_no_plan(self):
        self.assertEqual(output_of(plan.main, self.write("state.json", {"values": {}}))[0], 2)
        self.assertEqual(output_of(plan.main, self.base / "none.json")[0], 2)


class FirstStartTests(Folder):
    def test_commands_only_read_and_limits_add_up(self):
        self.write("project.hcl", 'locals {\n  architecture = "arm64"\n}\n')
        for name, account in (("dev", "111122223333"), ("prod", "111122223333")):
            self.write(f"envs/{name}/env.hcl", (
                f'locals {{\n  account_id = "{account}"\n  region = "us-east-1"\n  state_bucket = "state"\n'
                f'  image = "{account}.dkr.ecr.us-east-1.amazonaws.com/shop/{name}:1.0"\n'
                '  hosted_zone = {\n    id = "Z1"\n    name = "example.com"\n  }\n  zones = ["us-east-1a"]\n  model = "us.anthropic.claude-x"\n}\n'
            ))
        layer = {"roles": [], "resources": [
            {"address": 'module.a.aws_ecs_task_definition.this["web"]', "type": "aws_ecs_task_definition", "size": {"cpu": ["1024"]}},
            {"address": "module.a.aws_sesv2_email_identity.this", "type": "aws_sesv2_email_identity"},
            {"address": 'module.a.aws_appautoscaling_target.fixed["web"]', "type": "aws_appautoscaling_target", "size": {"max_capacity": [20]}},
            {"address": 'module.a.aws_eks_node_group.this["main"]', "type": "aws_eks_node_group", "size": {"max_size": [6]}},
            {"address": "module.a.aws_lakeformation_permissions.this", "type": "aws_lakeformation_permissions"},
        ]}
        report = self.write("report.json", {"environments": {name: {"layers": {"app": layer}} for name in ("dev", "prod")}})
        code, text = output_of(first_start.main, "--project", self.base, "--report", report)
        self.assertEqual(code, 0)
        self.assertIn("at least 40, and what already runs there", text)
        self.assertIn("repository-name shop/prod --image-ids imageTag=1.0", text)
        self.assertIn("none of them is use1-az3", text)
        self.assertIn("Now there is dev: 111122223333, dev: example.com", text)
        self.assertIn("ProductionAccessEnabled", text)
        self.assertIn("at least 12, and what already runs there", text)
        self.assertIn("--model-id anthropic.claude-x", text)
        self.assertIn("AWSServiceRoleForAutoScaling", text)
        self.assertIn("get-data-lake-settings", text)
        self.assertEqual(text.count("get-hosted-zone"), 1)
        commands = [line.split()[2] for line in text.splitlines() if line.startswith("   aws ")]
        self.assertTrue(commands)
        self.assertTrue(all(command.startswith(("get-", "describe-", "list-", "head-")) for command in commands), commands)
        self.assertEqual(output_of(first_start.main, "--project", self.base / "envs")[0], 1)


if __name__ == "__main__":
    unittest.main()
