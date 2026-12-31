#!/usr/bin/env python3
"""First step of every use of this Skill: bring it up to date, and find the library that fits the project.

    python3 start.py [--project <folder>] [--library <folder>]
    python3 start.py --release <release or newest>      only the path of the library at one release

Two repositories, and each has its own releases:

- ai-skills has this Skill. A copied folder brings itself to the newest ai-skills release, and keeps a copy of the
  folder as it was. When a write fails, it puts the old files back. A git checkout or submodule of ai-skills holds all
  skills and is pinned on purpose: there the update is only reported, with the command. Offline, nothing changes.
- terraform-modules is the library. It is read from the first of these that is given: --library,
  $TERRAFORM_MODULES_REPO, the release that the project pins, the latest release tag.

Downloads are kept in ~/.cache/aws-tf-module-consumer. It also says which tools are missing, and if the Agent Toolkit
for AWS is set up on this computer.

Exit 0 ready, 1 a tool or the library is missing, 3 the Skill has changed (read SKILL.md again), or an update stopped
halfway (the output names the copy of the folder).
Nothing here calls AWS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_check  # noqa: E402  the check that every skill ships: latest release and kind of install

SKILLS_REPOSITORY = update_check.REPOSITORY
LIBRARY_REPOSITORY = "https://github.com/grootan-devops/terraform-modules"
NAME = "aws-tf-module-consumer"
SKILL = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("XDG_CACHE_HOME", "~/.cache")).expanduser() / NAME
# The whole ref of a module source, also when another part of the query stands before it.
PINNED = re.compile(r"terraform-modules(?:\.git)?//[^\"\s?]+\?(?:[^\"\s]*?&)?ref=([^\"&\s]+)")
COMMENTS = re.compile(r"(?ms)^[ \t]*/\*.*?\*/|^[ \t]*(?:#|//)[^\n]*$")
# Which release of the Skill is installed, and what its files were. Not part of a release.
RECORD = ".release.json"
TOOLS = {
    "git": "to get releases",
    "terraform": "to check a project",
    "terragrunt": "to check a project",
    "tflint": "to check a project",
    "trivy": "to check a project",
    "uvx": "for the AWS toolkit, and to read the rights that an app needs from its code: https://docs.astral.sh/uv/",
}
TOOLKIT_FILES = (
    "~/.claude/plugins/installed_plugins.json", "~/.claude.json", "~/.claude/settings.json", "~/.codex/config.toml",
    "~/.cursor/mcp.json", "~/.kiro/settings/mcp.json", "~/.kiro/powers/installed.json", "~/.fx/mcp.json", ".mcp.json", ".cursor/mcp.json",
)
TOOLKIT = re.compile(r"aws-core@|aws-mcp|mcp-proxy-for-aws")
OVERRIDES = "Give a copy that has it with --library <folder>, or set $TERRAFORM_MODULES_REPO"


def git(*args: str, seconds: int = 180) -> bool:
    """Run a git command. It never waits for a password."""
    try:
        done = subprocess.run(["git", *args], capture_output=True, timeout=seconds, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def number(release: Optional[str]) -> Tuple[int, ...]:
    return update_check.release_key(release) or ()


def newest(refs: Optional[Dict[str, str]]) -> Optional[str]:
    """The highest release tag, or None when the repository cannot be reached or has none."""
    return update_check.latest_release(refs) if refs is not None else None


def clone_at(release: str, repository: str, target: Path, marker: str) -> Optional[Path]:
    """A copy of one release in target, or None when it cannot be downloaded or written. A release never changes, so one
    download is enough."""
    if not number(release):
        return None
    draft = None
    try:
        if (target / marker).exists():
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        draft = Path(tempfile.mkdtemp(dir=target.parent, prefix="draft-"))
        done = git("clone", "--quiet", "--depth", "1", "--branch", release, repository, str(draft / "copy"))
        if not done or not (draft / "copy" / marker).exists():
            return None
        if not target.exists():
            (draft / "copy").rename(target)
        return target
    except OSError:
        return None
    finally:
        if draft:
            shutil.rmtree(draft, ignore_errors=True)


# The Skill, from ai-skills.


def is_draft(path: Path) -> bool:
    """A file that an update was writing when it was stopped."""
    return path.name.startswith(".") and path.name.endswith(".new")


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def files_of(folder: Path) -> Dict[str, str]:
    """Path to checksum of every file of the Skill."""
    return {
        path.relative_to(folder).as_posix(): checksum(path)
        for path in sorted(folder.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and path.name not in (RECORD, ".DS_Store") and not is_draft(path)
    }


def own_checkout(skill: Path) -> bool:
    """update_check finds a checkout of ai-skills, and this folder is one of the skills at its top. A project that only
    has "ai-skills" in its address, with a copy of this folder somewhere inside, is not one."""
    found = update_check.checkout(skill)
    return found is not None and Path(str(found["path"])).resolve() == skill.parent.resolve()


def in_checkout(skill: Path) -> bool:
    """If the folder is part of a git checkout or submodule of ai-skills, and not a copy of this Skill alone.
    A fork or a mirror has another address, but the same layout: VERSION and .git next to the folder."""
    return own_checkout(skill) or ((skill.parent / ".git").exists() and (skill.parent / "VERSION").is_file())


def report_checkout(skill: Path, refs: Optional[Dict[str, str]]) -> List[str]:
    """What a checkout has and what is there. It changes nothing."""
    if refs is None:
        return ["skill: a git checkout. ai-skills cannot be reached, so it goes on as it is"]
    if not own_checkout(skill):
        return [f"skill: in the git checkout {skill.parent}, so it is not updated by itself. Latest ai-skills release: {newest(refs)}",
                "  >> Tell the user, and ask before any git command."]
    found = update_check.check(skill, refs)
    installed = found.get("tag") or found.get("installed") or str(found.get("commit") or "")[:12] or "unknown"
    if found["status"] == "current":
        return [f"skill: a git checkout, up to date ({installed}, latest {found.get('latest')})"]
    return [f"skill: an update is available: installed {installed}, latest {found.get('latest')}",
            *(f"  {note}" for note in found.get("notes", [])),
            f"  update with: {found['update']}",
            "  >> A checkout holds all skills and is pinned on purpose. Ask the user whether to update. Never run it without a yes."]


def put(source: Path, target: Path) -> None:
    """Write one file in one step."""
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_name(f".{target.name}.new")
    shutil.copy2(source, draft)
    os.replace(draft, target)


def clean_drafts(folder: Path) -> None:
    for path in folder.rglob(".*.new"):
        try:
            if path.is_file():
                path.unlink()
        except OSError:
            pass


def read_record(skill: Path) -> Dict:
    """What the last update wrote down. Anything else than that counts as nothing."""
    try:
        known = json.loads((skill / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return known if isinstance(known, dict) and isinstance(known.get("release"), str) else {}


def write_record(skill: Path, release: str, files: Dict[str, str]) -> None:
    draft = skill / f".{RECORD}.new"
    draft.write_text(json.dumps({"release": release, "files": files}, indent=1), encoding="utf-8")
    os.replace(draft, skill / RECORD)


def read_only(skill: Path) -> Optional[Path]:
    """The first folder of the Skill that cannot be written."""
    folders = [skill, *sorted(path for path in skill.rglob("*") if path.is_dir() and "__pycache__" not in path.parts)]
    return next((folder for folder in folders if not os.access(folder, os.W_OK | os.X_OK)), None)


def keep(skill: Path, cache: Path) -> Path:
    """A copy of the folder as it is, in a new folder of the cache."""
    (cache / "previous").mkdir(parents=True, exist_ok=True)
    kept = Path(tempfile.mkdtemp(dir=cache / "previous", prefix=time.strftime("%Y%m%d-%H%M%S-")))
    try:
        shutil.copytree(skill, kept, symlinks=True, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".*.new"))
    except OSError:
        shutil.rmtree(kept, ignore_errors=True)
        raise
    return kept


def restore(kept: Path, skill: Path, before: Dict[str, str], wanted: Dict[str, str]) -> None:
    """Put the folder back as it was: the files of before from the copy, and none that the update added."""
    clean_drafts(skill)
    for name in set(wanted) - set(before):
        path = skill / name
        if path.is_file():
            path.unlink()
            for folder in path.parents:  # and the folders that the update made for it
                if folder == skill or (kept / folder.relative_to(skill)).is_dir() or any(folder.iterdir()):
                    break
                folder.rmdir()
    for name, expected in before.items():
        path = skill / name
        if not path.is_file() or checksum(path) != expected:
            put(kept / name, path)


def update_copy(skill: Path, latest: Optional[str], repository: str, cache: Path) -> Tuple[bool, str]:
    """Bring a copied folder to the release latest of ai-skills: (files changed, what happened)."""
    if not latest:
        return False, "ai-skills cannot be reached or has no release, so the Skill goes on as it is"
    clean_drafts(skill)
    known = read_record(skill)
    if number(known.get("release")) >= number(latest):
        return False, f"release {known['release']} is the newest"
    copy = clone_at(latest, repository, cache / "skills" / latest, ".git")
    if not copy:
        return False, f"release {latest} could not be downloaded to {cache}, so the Skill goes on as it is"
    new = copy / NAME
    if not (new / "SKILL.md").is_file():
        return False, f"release {latest} of ai-skills does not have this Skill, so it stays as it is"
    now, wanted = files_of(skill), files_of(new)
    if now == wanted:
        try:
            write_record(skill, latest, wanted)
        except OSError:
            pass  # the next start compares the files again
        return False, f"release {latest} is the newest"
    locked = read_only(skill)
    if locked:
        return False, f"not updated to {latest}: {locked} cannot be written, so the Skill stays as it is"
    try:
        kept = keep(skill, cache)
    except OSError as error:
        return False, f"not updated to {latest}: no copy of the folder can be written ({error}), so the Skill stays as it is"
    try:
        for name in wanted:
            put(new / name, skill / name)
        for name in set(now) - set(wanted):
            (skill / name).unlink(missing_ok=True)
        write_record(skill, latest, wanted)
    except OSError as error:
        try:
            restore(kept, skill, now, wanted)
        except OSError as second:
            return True, (f"the update to {latest} stopped halfway: writing failed ({error}), and so did putting the old files back ({second})\n"
                          f"  >> The folder as it was is in {kept}. Tell the user to copy it back, or to install the Skill again.")
        return False, f"not updated to {latest}: writing failed ({error}), so the old files are back. A copy is in {kept}"
    return True, f"updated to {latest}. The files before are in {kept}"


# The library, from terraform-modules.


def pins_of(project: Path) -> List[str]:
    """The refs of the modules that a project uses, the highest release last. Comment lines do not count."""
    found = set()
    for path in list(project.rglob("*.tf")) + list(project.rglob("*.hcl")):
        if {".terraform", ".terragrunt-cache"} & set(path.parts):
            continue
        try:
            if path.is_file():  # not a folder, and not a lock file of an editor that links to nothing
                found |= set(PINNED.findall(COMMENTS.sub("", path.read_text(encoding="utf-8", errors="ignore"))))
        except OSError:
            pass
    return sorted(found, key=lambda ref: (number(ref), ref))


def is_release(ref: str, refs: Optional[Dict[str, str]]) -> bool:
    """x.y.z, or with a v in front when the library has a tag of that name."""
    match = re.fullmatch(r"(v?)\d+\.\d+\.\d+", ref)
    return bool(match) and (not match.group(1) or refs is None or f"refs/tags/{ref}" in refs)


def library_at(release: str, repository: str, cache: Path) -> Optional[Path]:
    return clone_at(release, repository, cache / "library" / release, "modules")


def version_of(library: Path) -> Optional[str]:
    path = library / "VERSION"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


def find_library(requested: Optional[str], pinned: Optional[str], refs: Optional[Dict[str, str]],
                 repository: str, cache: Path, odd: Tuple[str, ...] = ()) -> Tuple[Optional[Path], str]:
    """(folder of the library, where it comes from), or (None, why there is none).
    The first source that is given wins. When it does not work, no later one takes its place."""
    for source, value in (("--library", requested), ("$TERRAFORM_MODULES_REPO", os.environ.get("TERRAFORM_MODULES_REPO"))):
        if value:
            folder = Path(value).expanduser().resolve()
            if (folder / "modules").is_dir():
                return folder, source
            return None, f"{source} is {value}, which is not a copy of terraform-modules: it has no folder modules"
    if odd:
        return None, f"the project uses the ref {', '.join(odd)}, which is no release of the library. {OVERRIDES}"
    if pinned:
        found = library_at(pinned, repository, cache)
        if found:
            return found, "the release that the project pins"
        why = ("the library repository cannot be reached" if refs is None
               else "it is not published" if f"refs/tags/{pinned}" not in refs else "the download did not work")
        return None, f"the project pins release {pinned}, which cannot be fetched: {why}. {OVERRIDES}"
    latest = newest(refs)
    found = library_at(latest, repository, cache) if latest else None
    if found:
        return found, "the latest release"
    why = f"release {latest} could not be downloaded to {cache}" if latest else "the library repository cannot be reached or has no release"
    return None, f"{why}. {OVERRIDES}"


def library_lines(library: Path, source: str, pinned: Optional[str], latest: Optional[str], odd: Tuple[str, ...] = ()) -> List[str]:
    release = version_of(library)
    lines = [f"library: {library} (release {release or 'unknown'}, from {source})"]
    if odd or pinned and number(release) != number(pinned):
        lines.append(f"  >> The project pins {', '.join(odd) or pinned} and this copy is {release or 'unknown'}. Tell the user, and do not mix them.")
    missing = [what for what, path in (("catalog", "modules/aws/catalog.json"), ("page docs/change-a-project.md", "docs/change-a-project.md"))
               if not (library / path).is_file()]
    if missing:
        behind = latest and number(release) and number(release) < number(latest)
        lines.append(f"  >> This release has no {' and no '.join(missing)}: read the README documentation index row for consuming modules"
                     " and the module READMEs" + (f", and offer release {latest}." if behind else "."))
    return lines


def toolkit_files(folder: Path) -> List[str]:
    """Files of AI tools on this computer that name the AWS toolkit. Only the names are used."""
    paths = [Path(name).expanduser() if name.startswith("~") else folder / name for name in TOOLKIT_FILES]
    found = []
    for path in paths:
        try:
            if path.is_file() and TOOLKIT.search(path.read_text(encoding="utf-8", errors="ignore")):
                found.append(str(path))
        except OSError:
            pass
    return found


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=".", help="folder of the project, when there is one")
    parser.add_argument("--library", help="copy of terraform-modules that the request names")
    parser.add_argument("--release", help="only print the path of the library at this release, or at the newest one")
    args = parser.parse_args(argv)
    if args.release:
        release = newest(update_check.remote_refs(LIBRARY_REPOSITORY)) if args.release == "newest" else args.release
        found = library_at(release, LIBRARY_REPOSITORY, CACHE) if release else None
        print(found or f"release {release or args.release} of the library cannot be fetched. {OVERRIDES}",
              file=sys.stdout if found else sys.stderr)
        return 0 if found else 1
    project = Path(args.project).expanduser().resolve()

    skill_refs = update_check.remote_refs(SKILLS_REPOSITORY)
    changed = False
    if in_checkout(SKILL):
        print("\n".join(report_checkout(SKILL, skill_refs)))
    else:
        try:
            changed, message = update_copy(SKILL, newest(skill_refs), SKILLS_REPOSITORY, CACHE)
        except OSError as error:
            message = f"the update did not work ({error}), the Skill goes on as it is"
        print(f"skill: {message}")
    if changed:
        print("  >> SKILL.md has changed. Read it again before you go on.")

    refs = update_check.remote_refs(LIBRARY_REPOSITORY)
    latest = newest(refs)
    pins = pins_of(project) if project.is_dir() else []
    odd = tuple(ref for ref in pins if not is_release(ref, refs))
    pinned = pins[-1] if pins and not odd else None
    if odd:
        print(f"project: uses {', '.join(pins)}. No release of the library: {', '.join(odd)}")
    elif pinned:
        unpublished = refs is not None and f"refs/tags/{pinned}" not in refs
        print("project: uses " + (f"releases {', '.join(pins)}; the highest is {pinned}" if len(pins) > 1 else f"release {pinned}")
              + (", which is NOT PUBLISHED: nobody else can fetch it" if unpublished else "")
              + (f", and {latest} is there" if latest and number(pinned) < number(latest) else ""))
    else:
        print("project: none that uses the modules")
    library, source = find_library(args.library, pinned, refs, LIBRARY_REPOSITORY, CACHE, odd)
    print("\n".join(library_lines(library, source, pinned, latest, odd)) if library else f"library: not found: {source}")

    missing = [tool for tool in TOOLS if not shutil.which(tool)]
    for tool in missing:
        print(f"missing: {tool}, {TOOLS[tool]}")
    found = toolkit_files(project)
    print("aws toolkit: set up in " + ", ".join(found) if found else
          "aws toolkit: not found on this computer. Recommend it once and go on. It is needed only for an estimate with usage and for errors in the account")
    if changed:
        return 3
    return 1 if missing or not library else 0


if __name__ == "__main__":
    raise SystemExit(main())
