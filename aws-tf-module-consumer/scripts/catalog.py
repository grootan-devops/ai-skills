#!/usr/bin/env python3
"""Ask the module catalog of terraform-modules, in place of reading every README.

The library writes modules/aws/catalog.json from its READMEs: what each module is for, what it
connects to, what it costs while nobody uses it, and which values fit which environment.

    python3 catalog.py --library <path> find queue worker      modules whose text has a word, and how a blueprint solves such a need
    python3 catalog.py --library <path> show compute/ecs       one or more modules in short
    python3 catalog.py --library <path> plan network/vpc compute/ecs database/rds/aurora
                                                               how these fit together, what is missing
    python3 catalog.py --library <path> values qa compute/ecs  values for one environment
    python3 catalog.py --library <path> map "Amazon ECS" AWS::SQS::Queue "App Runner"
                                                               the module of an AWS service, or what to take in its place
    python3 catalog.py --library <path> fit compute/lambda integration/sqs
                                                               the blueprint that is the nearest start, what to add and what to take away
    python3 catalog.py --library <path> code compute/lambda [--input network failures]
                                                               where a blueprint wires a module, what only its example shows, and the text of an input
    python3 catalog.py --library <path> picture network/vpc compute/ecs
    python3 catalog.py --library <path> picture --project .    a Mermaid diagram of modules, or of a project
    python3 catalog.py --library <path> problem "exec format error" [--project .]
                                                               what the READMEs say about an error
    python3 catalog.py --library <new> changes --old <old> --project .
                                                               what a newer release changes for the modules of a project

Exit 0 found, 1 something is unknown or has no module, 2 the library has no catalog, or one with a schema that this
Skill does not read. changes also exits 1 when the project must change.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

CATALOG = "modules/aws/catalog.json"
# The values of "schema" in the catalog that this Skill reads.
SUPPORTED_SCHEMAS = (1,)
# What to do when the catalog cannot be used.
BY_HAND = "Until then read the README documentation index row for consuming modules, and the module READMEs."
NEWER_LIBRARY = "scripts/start.py says if there is a newer release of terraform-modules."


class CatalogError(Exception):
    """The library has no catalog that this Skill can read."""


def load(library: str) -> Dict:
    path = Path(library).expanduser() / CATALOG
    if not path.is_file():
        raise CatalogError(f"{path} does not exist: this release of terraform-modules has no catalog. {NEWER_LIBRARY} {BY_HAND}")
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
        schema = catalog.get("schema")
    except (ValueError, AttributeError) as error:
        raise CatalogError(f"{path} is not a JSON object ({error}). {BY_HAND}") from error
    if type(schema) is int and schema in SUPPORTED_SCHEMAS:  # true is not 1
        return catalog
    known = ", ".join(map(str, SUPPORTED_SCHEMAS))
    if schema is None:
        raise CatalogError(f"{path} has no schema: this release of terraform-modules is older than the Skill reads. {NEWER_LIBRARY} {BY_HAND}")
    if isinstance(schema, int) and schema > max(SUPPORTED_SCHEMAS):
        update = "Update the Skill to the latest ai-skills release (scripts/start.py says how)."
    else:
        update = f"{NEWER_LIBRARY} If this one is the newest, update the Skill."
    raise CatalogError(f"{path} has schema {schema!r}, which this Skill does not know (it reads {known}). {update} {BY_HAND}")


def top(path: str) -> str:
    """Input of a path such as services[*].image."""
    return re.split(r"[.\[]", path)[0]


# They are in every sentence and say nothing about the need.
SMALL_WORDS = set("a an and are as at be by can do every for from has have i in into is it its me my need needs of on one or our so that the their them they this to us want we when who with you your".split())


def stems_of(phrases: List[str]) -> List[str]:
    """The words that say something. "photos" also finds "photo", and "uploads" finds "upload"."""
    words = [word for phrase in phrases for word in re.findall(r"[a-z0-9]+", phrase.lower())]
    words = [word for word in dict.fromkeys(words) if word not in SMALL_WORDS] or words
    return [word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words]


def find(catalog: Dict, phrases: List[str], blueprints: Optional[Dict[str, str]] = None) -> List[str]:
    """Modules and blueprints with most of the words first. A phrase in quotes is several words."""
    texts = {f"blueprint {name}": text.lower() for name, text in (blueprints or {}).items()}
    for name, module in catalog["modules"].items():
        uses = " ".join(row["for"] for row in module.get("connects_to", []))
        texts[name] = f"{name} {module.get('title', '')} {module.get('summary', '')} {module.get('create', '')} {uses}".lower()
    stems = stems_of(phrases)
    scores = []
    for name, text in texts.items():
        hits = [min(3, text.count(stem)) + 3 * (stem in name) for stem in stems]
        if any(hits):
            scores.append((-sum(1 for hit in hits if hit), -sum(hits), name))
    return [name for _, _, name in sorted(scores)]


def blueprint_texts(library: str) -> Dict[str, str]:
    """Name of each blueprint to its title, the first text of its README, and its line in the list of all."""
    folder = Path(library).expanduser() / "blueprints"
    listed = (folder / "README.md").read_text(encoding="utf-8") if (folder / "README.md").is_file() else ""
    texts = {}
    for path in sorted(folder.glob("*/README.md")):
        parts = path.read_text(encoding="utf-8").split("\n\n")
        line = re.search(rf"(?m)^\| (.*) \| \[`{path.parent.name}`\]\([^)]*\) \| (.*) \|$", listed)
        texts[path.parent.name] = " ".join(" ".join([*parts[:2], *(line.groups() if line else ())]).split())
    return texts


def full_name(catalog: Dict, short: str) -> Optional[str]:
    """Path of a module that a README names in short, such as aurora or s3/table."""
    found = [name for name in catalog["modules"] if name == short or name.endswith(f"/{short}")]
    # sns is the topic, and not the settings of the account for it.
    found = [name for name in found if not name.startswith("account-settings/")] or found
    return found[0] if len(found) == 1 else None


def needs(catalog: Dict, library: str) -> List[Tuple[str, str, List[str]]]:
    """(blueprint, need, its modules) from each table of a blueprint that says what to take for a need."""
    found = []
    for path in sorted((Path(library).expanduser() / "blueprints").glob("*/README.md")):
        for table in re.findall(r"(?m)(?:^\|.*\|$\n?)+", path.read_text(encoding="utf-8")):
            rows = [[cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip()[1:-1])] for line in table.splitlines()]
            column = next((place for place, title in enumerate(rows[0]) if title in ("Modules", "Take", "Add")), None)
            for row in rows[2:] if column else ():
                # A cell with links names its modules there. Other words in backticks are inputs then.
                shorts = re.findall(r"\[`([\w/-]+)`\]\(", row[column]) or re.findall(r"`([\w/-]+)`", row[column])
                names = [full_name(catalog, short) for short in shorts]
                names = [name for name in dict.fromkeys(names) if name]
                if names:
                    text = " ".join(cell for cell in row[:column] if not cell.isdigit() and "](" not in cell)
                    found.append((path.parent.name, text.replace("**", ""), names))
    return found


def solved(catalog: Dict, library: str, phrases: List[str]) -> List[Tuple[str, str, List[str]]]:
    """The needs of the blueprints that are most like this one. At least half of the words must be there."""
    stems = stems_of(phrases)
    scores = []
    for place, (blueprint, text, names) in enumerate(needs(catalog, library)):
        hits = sum(1 for stem in stems if re.search(rf"\b{re.escape(stem)}", text.lower()))
        if hits and 2 * hits >= len(stems):
            scores.append((-hits, place, (blueprint, text, names)))
    return [row for _, _, row in sorted(scores)]


def level(catalog: Dict, environment: str) -> Optional[str]:
    return next((key for key, names in catalog["environments"].items() if environment in names), None)


def show(catalog: Dict, name: str) -> List[str]:
    module = catalog["modules"][name]
    lines = [
        f"## {name}",
        module.get("summary", ""),
        f"layer: {module.get('layer')} | create: {module.get('create')}",
        f"price while idle: {module.get('price_while_idle')}",
        f"required: {', '.join(module['required'])}",
    ]
    for row in module.get("connects_to", []):
        lines.append(f"  {row['input']} <- {', '.join(row['from'])}  ({row['for']})")
    return lines


def wires(catalog: Dict, chosen: List[str]) -> List[str]:
    """Connections between the chosen modules. Keys and alarm topics go to all of them: one line in plan()."""
    found = []
    for name in chosen:
        for row in catalog["modules"][name].get("connects_to", []):
            for source in row["from"]:
                module, _, output = source.rpartition(".")
                shared = row["input"].endswith(("kms_key_arn", "sns_topic_arn"))
                if module in chosen and module != name and not shared:
                    found.append(f"{module}.{output} -> {name}.{row['input']}")
    return found


def missing(catalog: Dict, chosen: List[str]) -> List[str]:
    """Required inputs that another module can fill, and none of the chosen ones does. The key counts
    as required: a module encrypts with yours unless you say otherwise."""
    found = []
    for name in chosen:
        module = catalog["modules"][name]
        for row in module.get("connects_to", []):
            sources = [source.rpartition(".")[0] for source in row["from"]]
            # A field of one entry, such as routes[*].private.arn, is one choice of several.
            needed = top(row["input"]) in module["required"] and "[*]" not in row["input"]
            needed = needed or row["input"] == "kms_key_arn"
            if needed and not set(sources) & set(chosen):
                found.append(f"{name}.{row['input']}: {', '.join(row['from'])}")
    return found


def rights(catalog: Dict, chosen: List[str]) -> List[str]:
    """Rights that a role can get. They fit every compute module, also where its README does not name them."""
    return [
        f"{name}.{output}"
        for name in chosen for output in catalog["modules"][name]["outputs"]
        if output.endswith(("_policy_json", "_policies_json", "_policy_jsons"))
    ]


def plan(catalog: Dict, chosen: List[str]) -> List[str]:
    lines = []
    for layer in catalog["layers"]:
        members = [name for name in chosen if catalog["modules"][name].get("layer") == layer]
        if members:
            lines.append(f"## layer {layer}")
            for name in members:
                module = catalog["modules"][name]
                lines.append(f"- {name}: idle: {module.get('price_while_idle')} | {module.get('create')}")
    lines.append("## connections")
    lines += [f"- {wire}" for wire in wires(catalog, chosen)] or ["- none"]
    if "security/kms" in chosen:
        lines.append("- security/kms.arn -> kms_key_arn of every module: one key for each layer")
    if "integration/sns" in chosen:
        lines.append("- integration/sns.arn -> alarms.sns_topic_arn and alerts[*].sns_topic_arn of every module")
    lines.append("## rights, for inline_policies of the role that needs them")
    lines += [f"- {right}" for right in rights(catalog, chosen)] or ["- none"]
    lines.append("## required, and no chosen module gives it")
    lines += [f"- {gap}" for gap in missing(catalog, chosen)] or ["- nothing"]
    return lines


# Long names of services that AWS mostly calls by their short name.
LONG_NAMES = {
    "simple queue service": "sqs", "simple notification service": "sns", "simple storage service": "s3", "simple email service": "ses",
    "elastic container service": "ecs", "elastic container registry": "ecr", "elastic kubernetes service": "eks", "fargate": "ecs",
    "elastic compute cloud": "ec2", "relational database service": "rds", "key management service": "kms", "certificate manager": "acm",
    "virtual private cloud": "vpc", "elastic file system": "efs", "web application firewall": "waf", "systems manager": "ssm",
    "elastic load balancing": "load balancer", "application load balancer": "load balancer", "network load balancer": "load balancer",
    "alb": "load balancer", "nlb": "load balancer", "nat gateway": "vpc", "cloudwatch logs": "cloudwatch log group", "cdn": "cloudfront",
    "identity and access management": "iam role", "dns": "route53 zone", "route 53": "route53 zone", "quicksight": "amazon quick",
    "privatelink": "vpc endpoint", "organizations": "organization", "valkey": "elasticache", "redis": "elasticache", "memcached": "elasticache",
    "postgresql": "rds", "mysql": "rds", "mariadb": "rds", "oracle": "rds instance", "sql server": "rds instance", "cloudwatch alarms": "cloudwatch alarm",
    "cloudwatch dashboards": "cloudwatch dashboard", "cloudwatch synthetics": "website monitoring", "cloudwatch rum": "website monitoring",
    "msk": "amazon msk", "kafka": "amazon msk", "airflow": "managed workflows for apache airflow", "emr": "amazon emr",
}
# Things that are a part of a module, and no module of their own.
PARTS = {
    "x-ray": "the input `tracing` of compute/lambda and other modules, and account-settings/cloudwatch for the account",
    "elastic ip": "made by network/vpc for NAT gateways, and by compute/ec2 and network/load-balancer when you ask for a fixed address",
    "eip": "made by network/vpc for NAT gateways, and by compute/ec2 and network/load-balancer when you ask for a fixed address",
    "auto scaling": "inputs `scaling` and `copies` of compute/ecs, compute/ec2 and the databases",
    "ebs": "inputs of compute/ec2, compute/ecs and compute/eks",
}
# Kinds of resources that many modules make for themselves. They say nothing about what a module is for.
HELPERS = re.compile(r"^aws_(iam_|cloudwatch_(metric|event|log)|kms_|appautoscaling_|sns_topic_sub|lambda_permission|security_group|vpc_security)")


def words_of(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", re.sub(r"\b(amazon|aws|the|for|on|with|and|service|module)\b", " ", text.lower()))


def by_resource(catalog: Dict, kind: str) -> List[str]:
    """Modules that make a resource. The ones that make few other kinds come first."""
    kind = kind.lower()
    cloudformation = re.match(r"^aws::(\w+)::(\w+)$", kind)
    if cloudformation:
        first, second = cloudformation.groups()
        first = {"elasticloadbalancingv2": "lb", "certificatemanager": "acm", "logs": "cloudwatch"}.get(first, first)
        same = {
            name: {item for item in module.get("resources", []) if item.replace("_", "") in (f"aws{first}{second}", f"aws{second}")
                   or first == "lb" and second == "loadbalancer" and item == "aws_lb"}
            for name, module in catalog["modules"].items()
        }
        exact = [name for name, kinds in same.items() if kinds]
        return exact or by_name(catalog, cloudformation.group(1))
    return sorted(
        (name for name, module in catalog["modules"].items() if kind in module.get("resources", [])),
        key=lambda name: len(catalog["modules"][name]["resources"]),
    )


def by_name(catalog: Dict, name: str) -> List[str]:
    """Modules whose path, AWS service or title has every word of the name."""
    wanted = set(words_of(name))
    found = []
    for module, entry in catalog["modules"].items():
        path = set(words_of(module.replace("/", " ").replace("-", " ")))
        last = set(words_of(module.rpartition("/")[2].replace("-", " ")))
        service = set(words_of(entry.get("service", "")))
        title = set(words_of(entry.get("title", ""))) | path
        if wanted and any(wanted <= text for text in (path, service, title)):
            rank = 0 if wanted == last else 1 if wanted in (path, service) or wanted <= path else 2
            rank = max(rank, 1) + 1 if module.startswith("account-settings/") else rank
            found.append((rank, len(title - wanted), module))
    # With a direct hit, a module that only has the word somewhere is noise.
    direct = any(rank == 0 for rank, _, _ in found)
    return [module for rank, _, module in sorted(found) if not direct or rank < 2]


def without(catalog: Dict, name: str) -> Optional[str]:
    """The entry of an AWS service that has no module on purpose."""
    wanted = words_of(name)
    entries = catalog.get("without_module", {})
    exact = [entry for entry in entries if words_of(entry) == wanted]
    # "Amazon SageMaker" is also "SageMaker AI".
    near = [entry for entry in entries if wanted and len(wanted) == 1 and words_of(entry)[:1] == wanted and not by_name(catalog, name)]
    return (exact or near or [None])[0]


def map_service(catalog: Dict, asked: str) -> Tuple[bool, str]:
    """The module for an AWS service, as the AWS toolkit or a document names it."""
    name = asked.strip()
    low = re.sub(r"^(amazon|aws)\s+", "", re.sub(r"\s*\(.*?\)", "", name.lower()))
    if low in PARTS:
        return True, f"{asked}: {PARTS[low]}"
    entry = without(catalog, name) or without(catalog, LONG_NAMES.get(low, low))
    if entry:
        item = catalog["without_module"][entry]
        use = item["use"].replace("`", "")
        why = {"later": "not built yet", "never": "never use it"}.get(item["status"], "left out on purpose")
        return False, f"{asked}: no module, {why}. {item['why']}. " + (f"Take {use}" if use != "-" else "Nothing takes its place: ask DevOps")
    if re.match(r"^(aws_\w+|aws::\w+::\w+)$", name.lower()):
        found = by_resource(catalog, name)
        if HELPERS.match(name.lower()) and len(found) > 3:
            found = by_name(catalog, name[4:].replace("_", " ")) or found[:3]
    else:
        found = by_name(catalog, LONG_NAMES.get(low, low))
        # "Aurora PostgreSQL Serverless v2" says more than a module does: the first words that fit decide.
        parts = low.split()
        while not found and len(parts) > 1:
            parts = parts[:-1]
            found = by_name(catalog, LONG_NAMES.get(" ".join(parts), " ".join(parts)))
        found = found or by_name(catalog, low.split()[-1] if low.split() else "")
    if not found:
        return False, f"{asked}: no module, and nobody decided about it yet. Do not use another way: ask DevOps for a module"
    groups = sorted({name.partition("/")[0] for name in found[:5] if not name.startswith("account-settings/")})
    which = f"  (which one: modules/aws/{groups[0]}/README.md)" if len(found) > 1 and len(groups) == 1 else ""
    return True, f"{asked}: {', '.join(found[:5])}{which}"


def modules_of(project: str) -> Dict[str, List[str]]:
    """Layer to the modules of a project, from its stacks."""
    found: Dict[str, List[str]] = {}
    for path in sorted(Path(project).expanduser().glob("stacks/*/*.tf")):
        for name in re.findall(r"terraform-modules(?:\.git)?//modules/aws/([\w/-]+)\?ref=", path.read_text(encoding="utf-8")):
            if name not in found.setdefault(path.parent.name, []):
                found[path.parent.name].append(name)
    return found


def node(text: str) -> str:
    return re.sub(r"\W", "_", text)


def drawing(layers: Dict[str, List[Tuple[str, str]]], arrows: Dict[Tuple[str, str], List[str]]) -> List[str]:
    lines = ["flowchart LR"]
    for layer, items in layers.items():
        lines.append(f"  subgraph {layer}")
        lines += [f'    {node(f"{layer}_{name}")}["{label}"]' for name, label in items]
        lines.append("  end")
    for (giver, taker), outputs in arrows.items():
        label = ", ".join(sorted(outputs, key=lambda name: "_polic" not in name)[:3])
        lines.append(f"  {giver} -->|{label}| {taker}")
    return lines


# Keys and the topic for alarms go to nearly every module, and a log bucket is no part of what the system does.
NO_ARROW = ("security/kms",)
LOGS = re.compile(r"^(flow_logs|logs|access_logs|artifact_bucket)|sns_topic_arn$")
ALARMS = re.compile(r"(?m)^.*(sns_topic_arn|alarm).*$")


def picture(catalog: Dict, chosen: List[str]) -> List[str]:
    """A Mermaid diagram of modules before there is a project: what usually goes from one to the other."""
    layers: Dict[str, List[Tuple[str, str]]] = {}
    for layer in catalog["layers"]:
        names = [name for name in chosen if catalog["modules"][name].get("layer") == layer]
        if names:
            layers[layer] = [(name, f"{catalog['modules'][name].get('service') or name.rpartition('/')[2]}<br/>{name}") for name in names]
    home = {name: node(f"{layer}_{name}") for layer, items in layers.items() for name, _ in items}
    arrows: Dict[Tuple[str, str], List[str]] = {}
    for name in chosen:
        for row in catalog["modules"][name].get("connects_to", []):
            for source in row["from"]:
                giver, _, output = source.rpartition(".")
                if giver in home and giver != name and giver not in NO_ARROW and not LOGS.match(row["input"]):
                    arrow = arrows.setdefault((home[giver], home[name]), [])
                    if output not in arrow:
                        arrow.append(output)
    return drawing(layers, arrows)


def calls_in(text: str) -> Dict[str, Tuple[str, str]]:
    """Module calls of a stack: name to (module, body)."""
    found = {}
    for name, body in re.findall(r'(?ms)^module "([\w-]+)" \{\n(.*?)^\}', text):
        source = re.search(r"terraform-modules(?:\.git)?//modules/aws/([\w/-]+)\?ref=", body)
        if source:
            found[name] = (source.group(1), body)
    return found


def given_by(text: str) -> List[Tuple[str, str]]:
    """(call, output) for each output of a module that the text takes, also in a loop: for name, table in module.table : table.arn."""
    found = re.findall(r"module\.([\w-]+)(?:\[[^\]]*\])?\.(\w+)", text)
    for item, call in re.findall(r"\bfor\s+(?:\w+\s*,\s*)?(\w+)\s+in\s+module\.([\w-]+)", text):
        found += [(call, output) for output in re.findall(rf"(?<![\w.]){item}\.(\w+)", text)]
    return found


def spelled_out(body: str, shared: Dict[str, str], seen: Tuple[str, ...] = ()) -> str:
    """The text of a call, with that of each local that it uses. Without the lines about alarms."""
    names = [name for name in dict.fromkeys(re.findall(r"\blocal\.(\w+)", body)) if name in shared and name not in seen]
    return "\n".join([ALARMS.sub("", body), *(spelled_out(shared[name], shared, (*seen, *names)) for name in names)])


def locals_of(folder: Path) -> Dict[str, str]:
    """Name to the text of each local of a stack."""
    text = "\n".join(path.read_text(encoding="utf-8") for path in sorted(folder.glob("*.tf")))
    return {
        name: value for block in re.findall(r"(?ms)^locals \{\n(.*?)^\}", text)
        for name, value in re.findall(r"(?ms)^  (\w+)\s*=\s*([\[{(]\n.*?^  [\]})]|\w+\(\n.*?^  \)|[^\n]*)", block)
    }


def project_picture(catalog: Dict, project: str) -> List[str]:
    """A Mermaid diagram of a project, read from its stacks and layers: only what is really connected."""
    base = Path(project).expanduser()
    calls = {
        folder.name: calls_in("\n".join(path.read_text(encoding="utf-8") for path in sorted(folder.glob("*.tf"))))
        for folder in sorted((base / "stacks").glob("*")) if folder.is_dir()
    }
    given: Dict[str, Dict[str, List[Tuple[str, str]]]] = {}
    for layer in calls:
        path = base / "stacks" / layer / "outputs.tf"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        given[layer] = {
            output: given_by(body)
            for output, body in re.findall(r'(?ms)^output "(\w+)" \{\n(.*?)^\}', text)
        }
    arrows: Dict[Tuple[str, str], List[str]] = {}
    for layer, items in calls.items():
        path = base / "layers" / f"{layer}.hcl"
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        wired = text.partition("\ninputs = {")[2]
        # A label may differ from the layer that it reads: first is the layer database of another place.
        home = dict(re.findall(r'(?ms)^dependency "(\w+)" \{\n(?:(?!^\}).)*?^  config_path\s*=\s*"[^"\n]*/([\w-]+)"', text))
        inputs: Dict[str, List[Tuple[str, str]]] = {}
        # An input is a line, or a block such as database = { endpoint = dependency.data.outputs.x }.
        for name, value in re.findall(r"(?ms)^  (\w+)\s*=\s*(\{\n.*?^  \}|[^\n]*)", wired):
            inputs[name] = [(home.get(label, label), output) for label, output in re.findall(r"dependency\.(\w+)\.outputs\.(\w+)", value)]
        shared = locals_of(base / "stacks" / layer)
        for name, (_, body) in items.items():
            body = spelled_out(body, shared)
            sources = [(layer, call, output) for call, output in given_by(body)]
            for variable in re.findall(r"\bvar\.(\w+)", body):
                for other, output in inputs.get(variable, []):
                    sources += [(other, call, real) for call, real in given.get(other, {}).get(output, [])]
            for other, call, output in sources:
                module = calls.get(other, {}).get(call, ("",))[0]
                if module and module not in NO_ARROW and (other, call) != (layer, name):
                    arrow = arrows.setdefault((node(f"{other}_{call}"), node(f"{layer}_{name}")), [])
                    if output not in arrow:
                        arrow.append(output)
    used = {end for arrow in arrows for end in arrow}
    layers = {
        layer: [
            (name, f"{name}<br/>{module}") for name, (module, _) in items.items()
            # A topic without an arrow is the one for alarms.
            if module not in NO_ARROW and (module != "integration/sns" or node(f"{layer}_{name}") in used)
        ]
        for layer, items in calls.items()
    }
    return drawing(layers, arrows)


# They are made once for an account or a company, so an app never starts from them.
NO_START = ("account", "central-firewall", "many-accounts")
# Every project has them.
BASE = {"security/kms", "integration/sns"}


def fit(library: str, wanted: List[str]) -> List[Tuple[str, List[str], List[str], List[str]]]:
    """(blueprint, what it has of the wanted modules, what to add, what to take away), the least work first.

    Taking away weighs more than adding: a part that nobody needs costs money and must be looked after.
    """
    found = []
    need = [name for name in dict.fromkeys(wanted) if name not in BASE]
    for folder in sorted((Path(library).expanduser() / "blueprints").glob("*/project.hcl")):
        if folder.parent.name in NO_START:
            continue
        there = list(dict.fromkeys(name for names in modules_of(str(folder.parent)).values() for name in names if name not in BASE))
        add, remove = [name for name in need if name not in there], [name for name in there if name not in need]
        found.append((2 * len(remove) + len(add), folder.parent.name, [name for name in need if name in there], add, remove))
    return [(name, has, add, remove) for _, name, has, add, remove in sorted(found)]


def wired_in(library: str, wanted: List[str]) -> Dict[str, List[str]]:
    """Stack of a blueprint to the wanted modules that are wired there, so that nobody writes them from nothing. The blueprint with the most of them first."""
    blueprints = {
        folder.parent.name: modules_of(str(folder.parent))
        for folder in sorted((Path(library).expanduser() / "blueprints").glob("*/project.hcl"))
    }
    order = sorted(blueprints, key=lambda name: (name in NO_START, -len({module for modules in blueprints[name].values() for module in modules} & set(wanted)), name))
    found: Dict[str, List[str]] = {}
    for module in wanted:
        place = next((f"blueprints/{name}/stacks/{layer}" for name in order for layer, modules in blueprints[name].items() if module in modules), None)
        if place:
            found.setdefault(place, []).append(module)
    return found


def arguments(body: str) -> Dict[str, str]:
    """Input to its text in a module call. terraform fmt puts each one at two spaces."""
    marks = list(re.finditer(r"(?m)^  (\w+)\s*=", body))
    ends = [mark.start() for mark in marks[1:]] + [len(body)]
    return {mark.group(1): re.sub(r"(\n\s*#[^\n]*)+$", "", body[mark.start():end].rstrip()) for mark, end in zip(marks, ends)}


def calls_of(library: str, module: str) -> Tuple[List[Tuple[str, Dict[str, str]]], List[Tuple[str, Dict[str, str]]]]:
    """(calls in blueprints, calls in the example of the module), each as (file:line, inputs). The smallest blueprint first."""
    base = Path(library).expanduser()

    def read(path: Path) -> List[Tuple[str, Dict[str, str]]]:
        text = path.read_text(encoding="utf-8")
        known = inputs_of(library, module) or {}

        def place(label: str) -> str:
            line = text.count("\n", 0, text.index(f'module "{label}" {{')) + 1
            return f"{path.relative_to(base).as_posix()}:{line}"

        return [
            (place(label), {name: value for name, value in arguments(body).items() if name in known})
            for label, (name, body) in calls_in(text).items() if name == module
        ]

    folders = [path.parent for path in (base / "blueprints").glob("*/project.hcl")]
    size = {folder: len({name for names in modules_of(str(folder)).values() for name in names}) for folder in folders}
    order = sorted(folders, key=lambda folder: (folder.name in NO_START, size[folder], folder.name))
    example = base / "modules/aws" / module / "examples/main.tf"
    return ([call for folder in order for path in sorted(folder.glob("stacks/*/*.tf")) for call in read(path)],
            read(example) if example.is_file() else [])


# Every call has them, so they tell nothing.
EVERYWHERE = {"application", "environment", "name", "tags"}


def code(library: str, module: str, wanted: Optional[List[str]] = None) -> List[str]:
    """Where to copy a module from: its wiring from a blueprint, a feature from its example. With wanted: the text of these inputs."""
    wired, shown = calls_of(library, module)
    if wanted:
        lines = [f"## {module}"]
        for name in wanted:
            for calls in (wired, shown):
                # The longest text shows the most of it.
                place, text = max(((place, values[name]) for place, values in calls if name in values), key=lambda call: len(call[1]), default=("", ""))
                lines += [f"# {place}", text] if place else []
            if not any(name in values for _, values in (*wired, *shown)):
                lines.append(f"# {name}: no blueprint and no example has it. Read the README")
        return lines
    used = {name for _, values in wired for name in values}
    only = sorted({name for _, values in shown for name in values} - used - EVERYWHERE)
    rest = sorted(set(inputs_of(library, module) or {}) - used - {name for _, values in shown for name in values} - EVERYWHERE)
    lines = [f"## {module}", "wired in a blueprint:" if wired else "wired in a blueprint: nowhere. Take its example, and \"Connects to\" of its README"]
    seen, more = set(), 0
    for place, values in wired:
        names = [name for name in values if name not in EVERYWHERE]
        if seen and set(names) <= seen:
            more += 1
            continue
        seen.update(names)
        lines.append(f"  {place}: {', '.join(names)}")
    lines += [f"  and {more} more, with the same inputs"] if more else []
    lines.append(f"example: {shown[0][0] if shown else 'none'}")
    lines += [f"  only there: {', '.join(only)}"] if only else []
    return lines + ([f"only in the README: {', '.join(rest)}"] if rest else [])


TROUBLE = {"you see", "what you see", "problem", "error", "symptom"}


def problems(library: str, message: str, modules: Optional[List[str]] = None) -> List[Tuple[str, List[str]]]:
    """Rows of the tables "You see / Cause / Do" that fit an error message, the best first."""
    text = " ".join(re.findall(r"[a-z0-9_:.-]+", message.lower()))
    words = {word.strip(".:-") for word in text.split() if len(word.strip(".:-")) > 3}
    scores = []
    base = Path(library).expanduser() / "modules/aws"
    for readme in sorted(base.rglob("README.md")):
        module = readme.parent.relative_to(base).as_posix()
        if modules and module not in modules:
            continue
        for block in re.findall(r"(?m)(?:^\|.*\n)+", readme.read_text(encoding="utf-8")):
            rows = [[cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]] for line in block.splitlines()]
            if len(rows) < 3 or rows[0][0].lower() not in TROUBLE:
                continue
            for row in rows[2:]:
                quoted = [part.lower() for part in re.findall(r"`([^`]+)`", row[0])]
                seen = {word.strip(".:-") for word in re.findall(r"[a-z0-9_:.-]+", row[0].lower()) if len(word.strip(".:-")) > 3}
                score = 5 * sum(1 for part in quoted if len(part) > 5 and part in message.lower()) + len(seen & words) / (1 + len(seen) / 8)
                if score >= 1.5:
                    scores.append((-score, module, row))
    return [(module, row) for _, module, row in sorted(scores, key=lambda item: (item[0], item[1]))]


def inputs_of(library: str, module: str) -> Optional[Dict[str, bool]]:
    """Input to if it is required, read from the code, so that it works for every release."""
    folder = Path(library).expanduser() / "modules/aws" / module
    if not folder.is_dir():
        return None
    text = "\n".join(path.read_text(encoding="utf-8") for path in sorted(folder.glob("*.tf")))
    return {
        name: not re.search(r"(?m)^  default\s*=", body)
        for name, body in re.findall(r'(?ms)^variable "(\w+)" \{\n(.*?)^\}', text)
    }


def outputs_of(library: str, module: str) -> List[str]:
    folder = Path(library).expanduser() / "modules/aws" / module
    return [name for path in sorted(folder.glob("*.tf")) for name in re.findall(r'(?m)^output "(\w+)"', path.read_text(encoding="utf-8"))]


def sections(library: str, name: str, old: str, new: str) -> List[str]:
    """Headings of a changelog or migration guide that are after one release and up to another."""
    path = Path(library).expanduser() / name
    if not path.is_file():
        return []

    def number(text: str) -> Tuple[int, ...]:
        return tuple(int(part) for part in text.split("."))

    return [
        f"{name}: {heading.strip()}" for heading, release in re.findall(r"(?m)^##\s+(.*?(\d+\.\d+\.\d+).*)$", path.read_text(encoding="utf-8"))
        if number(old) < number(release) <= number(new)
    ]


def changes(old: str, new: str, modules: List[str]) -> Tuple[bool, List[str]]:
    """What another release changes for these modules: (must the project change, lines)."""
    must, lines = False, []
    for module in modules:
        before, after = inputs_of(old, module), inputs_of(new, module)
        if after is None:
            must = True
            lines.append(f"- {module}: is gone. See MIGRATION.md")
            continue
        gone = sorted(set(before or {}) - set(after))
        needed = sorted(name for name, required in after.items() if required and not (before or {}).get(name))
        lost = sorted(set(outputs_of(old, module)) - set(outputs_of(new, module)))
        more = sorted(name for name in set(after) - set(before or {}) if not after[name])
        for text, names, breaks in (("inputs gone", gone, True), ("now required", needed, True), ("outputs gone", lost, True),
                                    ("new, optional", more, False)):
            if names and before is not None:
                must = must or breaks
                lines.append(f"- {module}: {text}: {', '.join(names)}")
        if before is None:
            lines.append(f"- {module}: is new")
    return must, lines or ["- no input or output of these modules changes"]


def release_in(library: str) -> str:
    path = Path(library).expanduser() / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "0.0.0"


def values(catalog: Dict, environment: str, name: str) -> List[str]:
    key = level(catalog, environment)
    rows = catalog["modules"][name].get("values", {})
    lines = [f"## {name} in {environment} (level {key})"]
    lines += [f"{path} = {row[key]}" for path, row in rows.items() if row.get(key) is not None]
    return lines if len(lines) > 1 else [*lines, "no value differs from the default"]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--library", required=True, help="checkout of terraform-modules at the release you use")
    commands = parser.add_subparsers(dest="command", required=True)
    for command, argument in (("find", "words"), ("show", "modules"), ("plan", "modules"), ("fit", "modules")):
        commands.add_parser(command).add_argument(argument, nargs="+")
    of_values = commands.add_parser("values")
    of_values.add_argument("environment")
    of_values.add_argument("modules", nargs="+")
    of_code = commands.add_parser("code")
    of_code.add_argument("modules", nargs="+")
    of_code.add_argument("--input", nargs="+", default=[], help="show the text of these inputs")
    commands.add_parser("map").add_argument("services", nargs="+")
    of_picture = commands.add_parser("picture")
    of_picture.add_argument("modules", nargs="*")
    of_picture.add_argument("--project")
    of_problem = commands.add_parser("problem")
    of_problem.add_argument("message")
    of_problem.add_argument("--project")
    of_changes = commands.add_parser("changes")
    of_changes.add_argument("modules", nargs="*")
    of_changes.add_argument("--old", required=True, help="copy of the release that the project uses now")
    of_changes.add_argument("--project")
    args = parser.parse_args(argv)
    of_project = modules_of(args.project) if getattr(args, "project", None) else {}

    if args.command == "problem":
        found = problems(args.library, args.message, sorted({name for names in of_project.values() for name in names}))
        for module, row in found[:5]:
            print(f"{module}: {row[0]}\n  cause: {row[1] if len(row) > 1 else ''}\n  do: {row[2] if len(row) > 2 else ''}")
        if not found:
            print("no README knows this error", file=sys.stderr)
        return 0 if found else 1
    if args.command == "changes":
        names = args.modules or sorted({name for names in of_project.values() for name in names})
        if not (Path(args.old).expanduser() / "modules/aws").is_dir():
            print(f"{args.old} is not a copy of terraform-modules", file=sys.stderr)
            return 1
        first, last = release_in(args.old), release_in(args.library)
        must, lines = changes(args.old, args.library, names)
        print(f"## from {first} to {last}\n" + "\n".join(lines))
        print("## read these\n" + "\n".join(f"- {line}" for name in ("MIGRATION.md", "CHANGELOG.md") for line in sections(args.library, name, first, last)))
        return 1 if must else 0

    try:
        catalog = load(args.library)
    except CatalogError as error:
        print(error, file=sys.stderr)
        return 2

    if args.command == "find":
        texts = blueprint_texts(args.library)
        names = find(catalog, args.words, texts)
        for name in names[:12]:
            text = texts[name.partition(" ")[2]] if name.startswith("blueprint ") else catalog["modules"][name].get("summary", "")
            print(f"{name}: {text[:240]}")
        rows = solved(catalog, args.library, args.words)
        if rows:
            print("\nA blueprint solves something like this with:")
            print("\n".join(f"  {blueprint}: {', '.join(modules)}  ({text})" for blueprint, text, modules in rows[:4]))
        if not names and not rows:
            print("no module or blueprint has these words. Try others, such as the name of the AWS service", file=sys.stderr)
        return 0 if names or rows else 1

    if args.command == "map":
        answers = [map_service(catalog, service) for service in args.services]
        print("\n".join(text for _, text in answers))
        return 0 if all(good for good, _ in answers) else 1
    if args.command == "picture" and not args.modules and not of_project:
        print("picture needs modules, or --project with stacks", file=sys.stderr)
        return 1

    unknown = [name for name in args.modules if name not in catalog["modules"]]
    if unknown:
        print(f"unknown module: {', '.join(unknown)}", file=sys.stderr)
        return 1
    if args.command == "values" and level(catalog, args.environment) is None:
        print(f"unknown environment: {args.environment}", file=sys.stderr)
        return 1
    if args.command == "picture":
        print("\n".join(project_picture(catalog, args.project) if of_project else picture(catalog, args.modules)))
        return 0
    if args.command == "fit":
        starts = fit(args.library, args.modules)
        # The one with the most of the wanted modules is worth a look, also when much must go from it.
        most = max(starts, key=lambda start: len(start[1]), default=None)
        shown = starts[:3] + ([most] if most and most[1] and all(len(start[1]) < len(most[1]) for start in starts[:3]) else [])
        for name, has, add, remove in shown:
            print(f"{name}\n  has: {', '.join(has) or 'only keys and alarms'}\n  add: {', '.join(add) or 'nothing'}\n  take away: {', '.join(remove) or 'nothing'}")
        places = wired_in(args.library, starts[0][2]) if starts else {}
        if places:
            print(f"\nWhat {starts[0][0]} does not have is wired in these places. Copy the block from there, with its variables, outputs and key policy:")
            print("\n".join(f"  {place}: {', '.join(modules)}" for place, modules in places.items()))
        return 0 if starts else 1
    if args.command == "code":
        wrong = [name for name in args.input if not any(name in (inputs_of(args.library, module) or {}) for module in args.modules)]
        if wrong:
            print(f"no such input: {', '.join(wrong)}", file=sys.stderr)
            return 1
        for module in args.modules:
            own = [name for name in args.input if name in (inputs_of(args.library, module) or {})]
            if own or not args.input:
                print("\n".join([*code(args.library, module, own), ""]))
        return 0
    if args.command == "plan":
        print("\n".join(plan(catalog, args.modules)))
    for name in args.modules if args.command in ("show", "values") else ():
        lines = show(catalog, name) if args.command == "show" else values(catalog, args.environment, name)
        print("\n".join([*lines, ""]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
