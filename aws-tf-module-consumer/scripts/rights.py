#!/usr/bin/env python3
"""Compare what an app needs in AWS with what its role may do.

The needs come from the code of the app: `uvx iam-policy-autopilot@latest generate-policies ...` of AWS reads it and writes a policy.
The rights come from the check of the project, which never calls AWS:

    python3 <library>/tests/verify_blueprints.py --project <project> --report report.json

    python3 rights.py --report report.json --environment dev                       every role, and which services it may use
    python3 rights.py --report report.json --environment dev --role ecs-app --needs policy.json
    python3 rights.py --report report.json --environment dev --role ecs-app --need s3:PutObject sqs:SendMessage
    python3 rights.py --report report.json --environment dev --code                what the code must match: handler, variables, ports, routes

The names of tables, buckets and queues in the report are invented. It proves which rights a role has, and not on which of two tables.

Exit 0 the role has everything, 1 something is missing, 2 no such role or environment.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set


# iam-policy-autopilot names every right that a call can need. These are only for special options of the call.
SPECIAL = re.compile(
    r"^(s3-object-lambda:.*|s3express:.*|s3:(Put|Get)Object(Version)?(Acl|LegalHold|Retention|Tagging)|s3:(Get|Delete)ObjectVersion|s3:BypassGovernanceRetention"
    r"|dynamodb:ReadDataForReplication|lambda:InvokeAsync)$", re.I
)


def as_list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def actions_of(value: Any) -> Set[str]:
    """Every allowed action in a policy, or in any JSON that has policies inside."""
    found: Set[str] = set()
    if isinstance(value, dict):
        if "Action" in value and value.get("Effect", "Allow") == "Allow":
            found |= {str(action) for action in as_list(value["Action"])}
        for item in value.values():
            found |= actions_of(item)
    elif isinstance(value, list):
        for item in value:
            found |= actions_of(item)
    return found


def covers(pattern: str, action: str) -> bool:
    return fnmatch.fnmatchcase(action.lower(), pattern.lower())


def resources_for(role: Dict[str, Any], action: str) -> List[str]:
    """On which resources the role may do this."""
    return sorted({
        str(resource) for statement in role["statements"]
        if statement.get("Effect") == "Allow" and any(covers(str(pattern), action) for pattern in as_list(statement.get("Action")))
        for resource in as_list(statement.get("Resource"))
    })


def denied(role: Dict[str, Any], action: str) -> bool:
    """A Deny without a condition. With a condition somebody must read it."""
    return any(
        statement.get("Effect") == "Deny" and not statement.get("Condition")
        and any(covers(str(pattern), action) for pattern in as_list(statement.get("Action")))
        for statement in role["statements"]
    )


def compare(role: Dict[str, Any], needs: Set[str]) -> Dict[str, Any]:
    has = {str(action) for statement in role["statements"] if statement.get("Effect") == "Allow" for action in as_list(statement.get("Action"))}
    granted = {action: resources_for(role, action) for action in sorted(needs)}
    # A need with a star, such as s3:Get*, is covered only by the same or a wider one.
    missing = [action for action, resources in granted.items() if not resources or denied(role, action)]
    # Keys, logs, traces, images and the shell are the business of the module, and the code never names them.
    services = {action.partition(":")[0].lower() for action in needs} | {"kms", "logs", "xray", "ecr", "ssmmessages"}
    extra = sorted(action for action in has if action.partition(":")[0].lower() not in services)
    maybe = [action for action in missing if SPECIAL.match(action)]
    missing = [action for action in missing if action not in maybe]
    return {"missing": missing, "maybe": maybe, "granted": {key: value for key, value in granted.items() if key not in missing + maybe}, "unused": extra}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--role", help="part of the name of the role")
    parser.add_argument("--needs", help="policy as JSON, from iam-policy-autopilot")
    parser.add_argument("--need", nargs="+", action="extend", default=[], help="actions, such as s3:PutObject")
    parser.add_argument("--code", action="store_true", help="show what the code of the app must match")
    args = parser.parse_args(argv)
    environments = json.loads(Path(args.report).read_text(encoding="utf-8"))["environments"]
    if args.environment not in environments:
        print(f"no environment {args.environment}. There are: {', '.join(environments)}", file=sys.stderr)
        return 2
    if args.code:
        for content in environments[args.environment]["layers"].values():
            for item in content.get("code", []):
                details = {key: value for key, value in item.items() if key != "address"}
                print(f"{item['address']}\n  " + "\n  ".join(f"{key}: {json.dumps(value)}" for key, value in details.items()))
        return 0
    roles = [
        {**role, "layer": layer} for layer, content in environments[args.environment]["layers"].items() for role in content["roles"]
        if not args.role or args.role in role["name"]
    ]
    if not roles:
        print(f"no role with {args.role} in its name", file=sys.stderr)
        return 2
    if not args.needs and not args.need:
        for role in roles:
            who = sorted({str(name) for item in role["trust"] for name in as_list((item.get("Principal") or {}).get("Service"))}) \
                if all(isinstance(item.get("Principal"), dict) for item in role["trust"]) else []
            services = sorted({action.partition(":")[0] for action in actions_of(role["statements"])})
            print(f"{role['name']}  ({role['layer']}, for {', '.join(who) or 'people or accounts'})\n  may use: {', '.join(services) or 'nothing'}"
                  + (f"\n  and: {', '.join(role['managed_policies'])}" if role["managed_policies"] else ""))
        return 0
    if len(roles) > 1:
        print("several roles fit, name one: " + ", ".join(role["name"] for role in roles), file=sys.stderr)
        return 2
    needs = set(args.need) | (actions_of(json.loads(Path(args.needs).read_text(encoding="utf-8"))) if args.needs else set())
    role = roles[0]
    result = compare(role, needs)
    print(f"role {role['name']}")
    for action in result["missing"]:
        print(f"MISSING  {action}")
    for action, resources in result["granted"].items():
        print(f"ok       {action}  on {', '.join(resources[:3])}" + (" ..." if len(resources) > 3 else ""))
    if result["maybe"]:
        print("only when the code uses special options (ACL, tags, legal hold, versions): " + ", ".join(result["maybe"]))
    if result["unused"]:
        print("not needed by the code that was read: " + ", ".join(result["unused"]))
    if role["managed_policies"]:
        print("the role also has policies of AWS, which this does not read: " + ", ".join(role["managed_policies"]))
    return 1 if result["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
