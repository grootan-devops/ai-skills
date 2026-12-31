#!/usr/bin/env python3
"""What to look at in AWS before the first apply of a project, as commands that only read.

    python3 first_start.py --project <project> [--report report.json]

It writes the commands and what they should show. It runs none of them: the developer does, or the AWS toolkit after a yes.
With the report of tests/verify_blueprints.py it also adds up what the project needs of the limits of the account.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

IMAGE = re.compile(r"^(\d{12})\.dkr\.ecr\.([\w-]+)\.amazonaws\.com(?:\.cn)?/([\w./-]+?)(?::([\w.-]+)|@(sha256:[0-9a-f]+))?$")


# Values of the blueprints that a real project must not have any more.
PLACEHOLDERS = ("example.com", "111122223333", "Z0123456789ABCDEFGHIJ", "0123456789abcdef")


def value_of(text: str, name: str) -> Optional[str]:
    match = re.search(rf'(?m)^\s*{name}\s*=\s*"([^"]*)"', text)
    return match.group(1) if match else None


def environments(project: Path) -> Dict[str, str]:
    return {path.parent.name: path.read_text(encoding="utf-8") for path in sorted((project / "envs").glob("*/env.hcl"))}


def sum_of(resources: List[Dict[str, Any]], kind: str, key: str) -> float:
    return sum(float(value) for item in resources if item["type"] == kind for value in item.get("size", {}).get(key, [])[:1])


def needs_of(resources: List[Dict[str, Any]]) -> Dict[Tuple[str, str], float]:
    """(service code of Service Quotas, what) to how much one environment needs at most."""
    found: Dict[Tuple[str, str], float] = {}
    tasks = {re.search(r'\["?([^"\]]+)', item["address"].rpartition("aws_ecs_task_definition")[2]).group(1): item.get("size", {})
             for item in resources if item["type"] == "aws_ecs_task_definition" and "[" in item["address"]}
    limits = {re.search(r'\["?([^"\]]+)', item["address"].rpartition("aws_appautoscaling_target")[2]).group(1): item.get("size", {})
              for item in resources if item["type"] == "aws_appautoscaling_target" and "[" in item["address"]}
    vcpus = 0.0
    for name, size in tasks.items():
        copies = float((limits.get(name, {}).get("max_capacity") or [1])[0])
        vcpus += float((size.get("cpu") or [0])[0]) / 1024 * copies
    vcpus += sum_of(resources, "aws_batch_compute_environment", "max_vcpus")
    if vcpus:
        found[("fargate", "vCPUs of containers at the same time (On-Demand and Spot count apart)")] = vcpus
    servers = sum_of(resources, "aws_eks_node_group", "max_size") + sum_of(resources, "aws_autoscaling_group", "max_size")
    if servers:
        found[("ec2", "servers at the same time. The limit counts vCPUs, so multiply with those of your type")] = servers
    count = {kind: sum(1 for item in resources if item["type"] == kind) for kind in {item["type"] for item in resources}}
    # Only limits that a normal project reaches. Others are in the README of each module.
    for kind, code, what in (
        ("aws_vpc", "vpc", "VPCs"), ("aws_eip", "ec2", "Elastic IP addresses"), ("aws_lambda_function", "lambda", "concurrent runs of all functions"),
    ):
        if count.get(kind):
            found[(code, what)] = count[kind]
    return found


def checks(project: Path, report: Optional[Dict[str, Any]] = None) -> List[Tuple[str, str, str]]:
    """(what, command, what you want to see). The same question for two environments is there once."""
    found: List[Tuple[str, str, str]] = []

    def add(what: str, command: str, wanted: str) -> None:
        if (what, command, wanted) not in found:
            found.append((what, command, wanted))

    left = sorted({f"{path.parent.name}: {word}" for path in (project / "envs").glob("*/env.hcl")
                   for word in PLACEHOLDERS if word in path.read_text(encoding="utf-8")})
    if left:
        add("Placeholders are gone", f"grep -rn -e {' -e '.join(PLACEHOLDERS)} {project / 'envs'}", f"nothing. Now there is {', '.join(left)}")
    needs: Dict[Tuple[str, str, str, str], float] = {}
    places: Dict[str, List[str]] = {}
    settings = (project / "project.hcl").read_text(encoding="utf-8") if (project / "project.hcl").is_file() else ""
    for name, text in environments(project).items():
        account, region = value_of(text, "account_id") or "", value_of(text, "region") or ""
        add(f"You are in the account {account}", "aws sts get-caller-identity --query Account --output text", account)
        bucket, home = value_of(text, "state_bucket"), value_of(text, "state_region") or region
        if bucket:
            add("The bucket for the state", f"aws s3api head-bucket --bucket {bucket} --region {home}",
                "404 before the first start, then no error. 403 is a problem: the name belongs to somebody else")
        zone = re.search(r'(?s)hosted_zone\s*=\s*\{(.*?)\}', text)
        if zone:
            add(f"The zone {value_of(zone.group(1), 'name')} is in this account",
                f"aws route53 get-hosted-zone --id {value_of(zone.group(1), 'id')} --query HostedZone.Name --output text",
                f"{value_of(zone.group(1), 'name')}.")
        for image in sorted(set(re.findall(r'"(\d{12}\.dkr\.ecr\.[^"]+)"', text))):
            match = IMAGE.match(image)
            if match:
                registry, place, repository, tag, digest = match.groups()
                version = f"imageDigest={digest}" if digest else f"imageTag={tag or 'latest'}"
                add(f"The image {repository}:{tag or digest or 'latest'} is in {place}",
                    f"aws ecr describe-images --registry-id {registry} --repository-name {repository} --image-ids {version} --region {place}"
                    " --query 'imageDetails[0].imagePushedAt' --output text", "a date")
        zones = re.search(r"(?m)^\s*zones\s*=\s*\[(.*?)\]", text)
        for zone_name in re.findall(r'"([^"]+)"', zones.group(1)) if zones else ():
            if zone_name not in places.setdefault(region, []):
                places[region].append(zone_name)
        kinds = {item["type"] for layer in ((report or {}).get("environments", {}).get(name, {})).get("layers", {}).values() for item in layer["resources"]}
        if "aws_sesv2_email_identity" in kinds:
            add(f"Mail in {region} may go to everybody", f"aws sesv2 get-account --region {region} --query ProductionAccessEnabled --output text",
                "True. False means the sandbox of SES: mail goes only to addresses that you verified. Ask AWS for access, that can take days")
        if kinds & {"aws_eks_node_group", "aws_autoscaling_group"}:
            add("The Auto Scaling role of AWS is there, for servers with your key",
                "aws iam get-role --role-name AWSServiceRoleForAutoScaling --query Role.Arn --output text",
                "an ARN. NoSuchEntity in a new account: a person makes it once with"
                " aws iam create-service-linked-role --aws-service-name autoscaling.amazonaws.com")
        model = value_of(text, "model")
        if model:
            add(f"This account may use the model {model} in {region}",
                "aws bedrock get-foundation-model-availability"
                f" --model-id {re.sub(r'^(eu|us|us-gov|apac|jp|au|global)[.]', '', model)} --region {region}"
                " --query '[authorizationStatus,entitlementAvailability,regionAvailability]' --output text",
                "AUTHORIZED AVAILABLE AVAILABLE. If not, a person asks for access in the Bedrock console")
        if "aws_lakeformation_permissions" in kinds:
            add(f"Terraform may give rights on tables in {region}",
                f"aws lakeformation get-data-lake-settings --region {region} --query 'DataLakeSettings.DataLakeAdmins[].DataLakePrincipalIdentifier' --output text",
                "the role that runs Terraform: lake_admin_arns in the project of the account")
        layers = ((report or {}).get("environments", {}).get(name, {})).get("layers", {})
        for (code, what), amount in needs_of([item for layer in layers.values() for item in layer["resources"]]).items():
            key = (account, region, code, what)
            needs[key] = needs.get(key, 0) + amount
    for region, names in places.items():
        arm = region == "us-east-1" and value_of(settings, "architecture") == "arm64"
        add(f"The zones of {region} are there", f"aws ec2 describe-availability-zones --region {region}"
            " --query 'AvailabilityZones[?State==`available`].[ZoneName,ZoneId]' --output text",
            ", ".join(sorted(names)) + (", and none of them is use1-az3, which has no ARM containers" if arm else ""))
    for (account, region, code, what), amount in sorted(needs.items()):
        if code == "lambda":
            wanted = "enough for your busiest minute. A new account may have a low number"
        else:
            wanted = f"at least {amount:g}, and what already runs there"
        add(f"Limit of {account} in {region}: {what}",
            f"aws service-quotas list-service-quotas --service-code {code} --region {region} --query 'Quotas[].[QuotaName,Value]' --output text", wanted)
    return found


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--report", help="file of verify_blueprints.py --report, for the limits")
    args = parser.parse_args(argv)
    project = Path(args.project).expanduser()
    if not environments(project):
        print(f"{project} has no envs/*/env.hcl", file=sys.stderr)
        return 1
    report = json.loads(Path(args.report).read_text(encoding="utf-8")) if args.report else None
    for number, (what, command, wanted) in enumerate(checks(project, report), 1):
        print(f"{number}. {what}\n   {command}\n   you want to see: {wanted}")
    if not report:
        print("\nThe limits of the account are missing here: give the report of verify_blueprints.py with --report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
