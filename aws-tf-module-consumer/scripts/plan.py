#!/usr/bin/env python3
"""Say in plain words what a Terraform plan does, and what is dangerous in it.

A person or the pipeline makes the plan, and gives it as JSON:

    terragrunt plan -out=plan.tfplan && terragrunt show -json plan.tfplan > plan.json
    python3 plan.py plan.json [more.json ...]

It prints addresses and names of settings, and never the value of a setting that may be secret. What costs money while nobody uses it is in
the README of each module, "At a glance".
Exit 0 nothing dangerous, 1 data is lost, something becomes less safe or an outage is possible, 2 this is not a plan.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Deleting or replacing one of these deletes what people stored in it.
DATA = re.compile(
    r"^aws_(db_instance|rds_cluster|rds_cluster_instance|dynamodb_table|dynamodb_global_secondary_index|s3_bucket|s3_directory_bucket|s3_object"
    r"|s3tables_(table|table_bucket|namespace)|s3vectors_(vector_bucket|index)|efs_file_system|s3files_file_system|ebs_volume|fsx_\w+_file_system"
    r"|elasticache_(cluster|replication_group|serverless_cache)|memorydb_cluster|dax_cluster|docdb_cluster|neptune_cluster|keyspaces_(table|keyspace)"
    r"|dsql_cluster|redshift_cluster|redshiftserverless_namespace|opensearch_domain|opensearchserverless_collection|kinesis_stream|sqs_queue"
    r"|cognito_user_pool|kms_(key|replica_key|external_key)|secretsmanager_secret|ssm_parameter|cloudwatch_log_group|backup_vault"
    r"|glue_catalog_(database|table)|ecr_repository|route53_zone|bedrockagentcore_memory|bedrockagent_knowledge_base|organizations_account)$"
)
# An instance of a cluster keeps no data of its own.
NO_DATA = {"aws_rds_cluster_instance"}
# Replacing one of these stops something for a moment, or longer.
STOPS = re.compile(
    r"^aws_(rds_cluster_instance|lb|lb_listener|ecs_(service|cluster)|instance|autoscaling_group|eks_(cluster|node_group)|lambda_function"
    r"|cloudfront_distribution|apigatewayv2_(api|domain_name)|api_gateway_(rest_api|domain_name)|nat_gateway|internet_gateway|subnet|vpc|route_table"
    r"|security_group|vpc_endpoint|ec2_transit_gateway|vpn_connection|sns_topic|sfn_state_machine|batch_(job_queue|compute_environment)"
    r"|acm_certificate|wafv2_web_acl|iam_role|route53_record|cognito_user_pool_client|elasticache_subnet_group|db_subnet_group)$"
)
# Setting to the value that is less safe.
LESS_SAFE = {
    "deletion_protection": False, "deletion_protection_enabled": False, "storage_encrypted": False, "encrypted": False,
    "kms_encrypted": False, "at_rest_encryption_enabled": False, "transit_encryption_enabled": False, "block_public_acls": False,
    "block_public_policy": False, "ignore_public_acls": False, "restrict_public_buckets": False, "publicly_accessible": True,
    "skip_final_snapshot": True, "force_destroy": True, "enable_log_file_validation": False, "enable_key_rotation": False,
    "map_public_ip_on_launch": True, "assign_public_ip": True, "iam_database_authentication_enabled": False, "multi_az": False,
}
EVERYBODY = {"0.0.0.0/0", "::/0"}


def flat(value: Any, path: str = "") -> Dict[str, Any]:
    """Path to value of every setting."""
    if isinstance(value, dict):
        return {key: item for name, inner in value.items() for key, item in flat(inner, f"{path}.{name}" if path else str(name)).items()}
    if isinstance(value, list):
        return {key: item for number, inner in enumerate(value) for key, item in flat(inner, f"{path}[{number}]").items()}
    return {path: value}


def less_safe(kind: str, before: Any, after: Any, secret: Any) -> List[str]:
    """What becomes less safe. It names only switches and address ranges, never another value."""
    found = []
    old, new = flat(before or {}), flat(after or {})
    hidden = {path for path, value in flat(secret or {}).items() if value is True}
    for path, value in new.items():
        name = re.sub(r"\[\d+\]", "", path).rpartition(".")[2]
        if path in hidden or old.get(path) == value:
            continue
        # On a new resource only a door to the internet counts: everything else was decided when it was written.
        if name in LESS_SAFE and value is LESS_SAFE[name] and before is not None:
            found.append(f"{name} becomes {str(value).lower()}")
        if value in EVERYBODY and (kind == "aws_vpc_security_group_ingress_rule" or "ingress" in path):
            found.append(f"everybody on the internet may connect ({value})")
        if name in ("policy", "assume_role_policy") and isinstance(value, str) and before is not None:
            for text, pattern in (("may do everything", r'"Action":\s*(\[\s*)?"\*"'), ("lets everybody in", r'"Principal":\s*("\*"|\{"AWS":\s*"\*"\})')):
                if re.search(pattern, value) and not re.search(pattern, str(old.get(path) or "")):
                    found.append(f"its policy {text}")
    return found


def read(plan: Dict[str, Any]) -> Dict[str, List[str]]:
    """Kind of finding to its lines."""
    found: Dict[str, List[str]] = {key: [] for key in ("data", "safe", "stops", "deleted", "new", "changed", "replaced", "settings", "kinds")}
    for item in plan.get("resource_changes", []):
        change, kind, address = item.get("change", {}), item.get("type", ""), item.get("address", "")
        actions = change.get("actions", [])
        if item.get("mode") == "data" or actions in (["no-op"], ["read"], []):
            continue
        # After "removed" or in a move, Terraform forgets a resource and AWS keeps it.
        if actions == ["forget"]:
            found["changed"].append(f"{address}: Terraform forgets it, AWS keeps it")
            continue
        replace, delete = "delete" in actions and "create" in actions, actions == ["delete"]
        why = ""
        if replace:
            paths = sorted({str(path[0]) for path in change.get("replace_paths") or [] if path})
            why = f" (made again because of: {', '.join(paths)})" if paths else " (made again)"
        if replace or delete:
            holds = bool(DATA.match(kind)) and kind not in NO_DATA
            word = "is deleted" if delete else f"is deleted and made new{why}"
            if holds:
                found["data"].append(f"{address} {word}")
            elif STOPS.match(kind) and replace:
                order = "new one first" if actions == ["create", "delete"] else "old one first, so there is a gap"
                found["stops"].append(f"{address} {word}, {order}")
        found["replaced" if replace else "deleted" if delete else "new" if actions == ["create"] else "changed"].append(address)
        if actions == ["update"]:
            old, new = flat(change.get("before") or {}), flat(change.get("after") or {})
            unknown = set(flat(change.get("after_unknown") or {}))
            names = sorted({re.split(r"[.\[]", path)[0] for path in set(old) | set(new) if old.get(path) != new.get(path) and path not in unknown})
            found["settings"].append(f"{address}: {', '.join(names) or 'only values that AWS decides'}")
        if actions == ["create"]:
            found["kinds"].append(f"{address.rpartition(f'.{kind}')[0] or 'the project itself'}: {kind}")
        if not delete:
            before = None if actions == ["create"] else change.get("before")
            for text in less_safe(kind, before, change.get("after"), change.get("after_sensitive")):
                found["safe"].append(f"{address}: {text}")
    return found


def tell(name: str, found: Dict[str, List[str]]) -> Tuple[bool, List[str]]:
    count = {key: len(found[key]) for key in found}
    lines = [f"## {name}", f"{count['new']} new, {count['changed']} changed, {count['replaced']} made again, {count['deleted']} deleted"]
    for key, title in (("data", "DATA IS LOST"), ("safe", "LESS SAFE"), ("stops", "CAN STOP FOR A MOMENT")):
        if found[key]:
            lines += [title, *(f"  {line}" for line in found[key])]
    lost = {line.split(" is deleted")[0] for line in found["data"]}
    deleted = sorted(set(found["deleted"]) - lost)
    if deleted:
        lines += ["deleted, without data in it", *(f"  {address}" for address in deleted)]
    if found["settings"]:
        lines += ["changed settings", *(f"  {line}" for line in found["settings"])]
    if found["kinds"]:
        # One line for each module, such as "module.api: 2 aws_lambda_function, 1 aws_iam_role".
        modules: Dict[str, Dict[str, int]] = {}
        for line in found["kinds"]:
            module, _, kind = line.rpartition(": ")
            modules.setdefault(module, {}).setdefault(kind, 0)
            modules[module][kind] += 1
        lines += ["new", *(f"  {module}: {', '.join(f'{number} {kind}' for kind, number in kinds.items())}" for module, kinds in modules.items())]
    dangerous = bool(found["data"] or found["safe"] or found["stops"])
    if not dangerous:
        lines.append("Nothing in it deletes data, stops something or makes it less safe.")
    return dangerous, lines


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plans", nargs="+")
    dangerous = False
    for path in parser.parse_args(argv).plans:
        try:
            plan = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            plan = None
        if not isinstance(plan, dict) or "terraform_version" not in plan or "planned_values" not in plan:
            print(f"{path} is not a plan as JSON. Make it with: terragrunt show -json plan.tfplan > plan.json", file=sys.stderr)
            return 2
        if plan.get("errored"):
            print(f"{path}: the plan ended with an error, so it is not complete", file=sys.stderr)
        bad, lines = tell(path, read(plan))
        dangerous = dangerous or bad
        print("\n".join(lines))
    return 1 if dangerous else 0


if __name__ == "__main__":
    raise SystemExit(main())
