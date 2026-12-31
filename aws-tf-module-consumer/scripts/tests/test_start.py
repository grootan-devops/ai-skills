"""Checks for the first step: the update of the Skill from ai-skills, and the library. No network: both are local folders."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import start  # noqa: E402

NAME = start.NAME
# Permissions mean nothing to root.
ROOT = getattr(os, "geteuid", lambda: 1)() == 0
PIN = 'source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/x?ref=%s"'


def run_git(*arguments, cwd):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
         "-c", "protocol.file.allow=always", *map(str, arguments)],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


class Remotes(unittest.TestCase):
    """A fake ai-skills and a fake terraform-modules, a cache of its own, and no override from this computer."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.skills, self.library, self.cache = self.base / "ai-skills", self.base / "terraform-modules", self.base / "cache"
        for repository in (self.skills, self.library):
            run_git("init", "--quiet", "--initial-branch=main", repository, cwd=self.base)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("TERRAFORM_MODULES_REPO", None)

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, repository, tag):
        run_git("add", "-A", cwd=repository)
        run_git("commit", "--quiet", "--allow-empty", "-m", tag, cwd=repository)
        run_git("tag", tag, cwd=repository)

    def skill_release(self, release, text):
        for name, content in {"VERSION": release, f"{NAME}/SKILL.md": text, f"{NAME}/scripts/a.py": text}.items():
            self.write(self.skills / name, content)
        self.commit(self.skills, release)

    def library_release(self, release, catalog=True):
        self.write(self.library / "modules/x/main.tf", "")
        self.write(self.library / "VERSION", release + "\n")
        if catalog:
            self.write(self.library / "modules/aws/catalog.json", '{"schema": 1}')
            self.write(self.library / "docs/change-a-project.md", "# Change a project\n")
        self.commit(self.library, release)

    def copied(self, folder="skills", text="one"):
        skill = self.base / folder / NAME
        self.write(skill / "SKILL.md", text)
        self.write(skill / "scripts/old.py", "gone in the new one")
        return skill

    def start(self, skill, *arguments, skills=None, library=None):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(start, "SKILL", skill), patch.object(start, "CACHE", self.cache), \
                patch.object(start, "SKILLS_REPOSITORY", str(skills or self.skills)), \
                patch.object(start, "LIBRARY_REPOSITORY", str(library or self.library)), \
                patch.object(start.shutil, "which", return_value="/bin/tool"), redirect_stdout(out), redirect_stderr(err):
            code = start.main([str(argument) for argument in arguments])
        return code, out.getvalue() + err.getvalue()


class SkillUpdateTests(Remotes):
    def test_only_release_tags_count(self):
        for release in ("1.0.0", "2.0.0", "10.0.0"):
            self.skill_release(release, release)
        run_git("tag", "v99", cwd=self.skills)
        run_git("tag", "11.0.0-rc1", cwd=self.skills)
        self.assertEqual(start.newest(start.update_check.remote_refs(str(self.skills))), "10.0.0")
        self.assertIsNone(start.newest(start.update_check.remote_refs(str(self.base / "nothing"))))

    def test_a_copied_folder_goes_to_the_newest_release(self):
        skill = self.copied()
        self.skill_release("2.0.0", "two")
        changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertTrue(changed)
        self.assertEqual((skill / "SKILL.md").read_text(), "two")
        self.assertFalse((skill / "scripts/old.py").exists())
        self.assertFalse((skill / "VERSION").exists(), "only the folder of this skill is copied")
        self.assertIn("The files before are in", message)
        self.assertEqual(len(list(self.cache.glob("previous/*/scripts/old.py"))), 1)
        self.assertTrue((skill / start.RECORD).is_file())
        self.assertEqual(list(skill.rglob(".*.new")), [], "each file is replaced in one step")
        self.assertEqual(start.update_copy(skill, "2.0.0", str(self.skills), self.cache), (False, "release 2.0.0 is the newest"))
        # The files of the release itself need no copy.
        self.skill_release("3.0.0", "three")
        changed, message = start.update_copy(skill, "3.0.0", str(self.skills), self.cache)
        self.assertTrue(changed)
        self.assertIn("updated to 3.0.0. The files before are in", message)
        copies = sorted(path.read_text() for path in self.cache.glob("previous/*/SKILL.md"))
        self.assertEqual(copies, ["one", "two"], "a copy before each write, also when nobody changed a file")
        self.assertFalse(start.update_copy(skill, "2.0.0", str(self.skills), self.cache)[0], "never back to an older one")

    def test_the_first_step_updates_a_copy_and_ends_with_3(self):
        self.skill_release("2.0.0", "two")
        self.library_release("1.0.0")
        skill = self.copied()
        code, text = self.start(skill, "--project", self.base / "none")
        self.assertEqual(code, 3)
        self.assertIn("SKILL.md has changed", text)
        self.assertIn("release 1.0.0, from the latest release", text)
        self.assertEqual(self.start(skill, "--project", self.base / "none")[0], 0)

    def test_a_copy_inside_the_repository_of_a_project_is_still_a_copy(self):
        self.skill_release("2.0.0", "two")
        project = self.base / "shop"
        run_git("init", "--quiet", project, cwd=self.base)
        skill = self.copied("shop/.claude/skills")
        run_git("remote", "add", "origin", "https://example.com/team/shop.git", cwd=project)
        self.assertFalse(start.in_checkout(skill))

    def test_a_copy_never_touches_files_when_offline(self):
        self.skill_release("2.0.0", "two")
        skill = self.copied()
        before = start.files_of(skill)
        code, text = self.start(skill, "--project", self.base / "none", skills=self.base / "nothing", library=self.base / "nothing")
        self.assertEqual(code, 1, "no library either")
        self.assertIn("cannot be reached", text)
        self.assertIn("--library", text)
        self.assertEqual(start.files_of(skill), before)
        self.assertFalse((skill / start.RECORD).exists())
        self.assertFalse(self.cache.exists())

    def test_a_release_without_the_skill_changes_nothing(self):
        self.write(self.skills / "other/SKILL.md", "x")
        self.commit(self.skills, "2.0.0")
        skill = self.copied()
        changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertFalse(changed)
        self.assertIn("does not have this Skill", message)
        self.assertEqual((skill / "SKILL.md").read_text(), "one")

    def release_with_references(self):
        self.write(self.skills / NAME / "references/a.md", "two")
        self.skill_release("2.0.0", "two")

    def test_what_a_stopped_update_left_is_cleaned_and_is_no_file_of_the_user(self):
        self.skill_release("2.0.0", "two")
        skill = self.copied()
        self.write(skill / ".SKILL.md.new", "half")
        self.write(skill / "scripts/.gone.py.new", "half")
        self.assertNotIn(".SKILL.md.new", start.files_of(skill))
        changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertTrue(changed)
        self.assertIn("updated to 2.0.0", message)
        self.assertEqual(list(skill.rglob(".*.new")), [])
        self.assertEqual(list(self.cache.glob("previous/*/.SKILL.md.new")), [])

    def test_a_write_that_fails_puts_the_old_files_back(self):
        self.release_with_references()
        skill = self.copied()
        self.write(skill / "references", "a file of the user where the release has a folder")
        before = start.files_of(skill)
        changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertFalse(changed)
        self.assertIn("not updated to 2.0.0", message)
        self.assertIn("the old files are back", message)
        self.assertEqual(start.files_of(skill), before)
        self.assertFalse((skill / start.RECORD).exists())
        self.assertEqual(list(skill.rglob(".*.new")), [])

    def test_a_write_that_fails_later_also_takes_away_what_was_added(self):
        self.release_with_references()
        skill = self.copied()
        before, real = start.files_of(skill), os.replace
        calls = []

        def once(source, target):
            calls.append(target)
            if len(calls) == 3:
                raise OSError("disk full")
            real(source, target)

        with patch.object(start.os, "replace", once):
            changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertFalse(changed)
        self.assertIn("disk full", message)
        self.assertEqual(start.files_of(skill), before)
        self.assertFalse((skill / "references").exists(), "also the folder that was made")

    def test_an_update_that_cannot_be_taken_back_ends_with_3_and_names_the_copy(self):
        self.skill_release("2.0.0", "two")
        self.library_release("1.0.0")
        skill = self.copied()
        real, calls = os.replace, []

        def only_once(source, target):
            calls.append(target)
            if len(calls) > 1:
                raise OSError("disk full")
            real(source, target)

        with patch.object(start.os, "replace", only_once):
            code, text = self.start(skill, "--project", self.base / "none")
        self.assertEqual(code, 3)
        self.assertIn("stopped halfway", text)
        kept = list(self.cache.glob("previous/*"))
        self.assertEqual(len(kept), 1)
        self.assertIn(str(kept[0]), text)
        self.assertEqual((kept[0] / "SKILL.md").read_text(), "one")

    @unittest.skipIf(ROOT, "root may write everywhere")
    def test_a_folder_that_cannot_be_written_is_left_alone_without_copies(self):
        self.skill_release("2.0.0", "two")
        skill = self.copied()
        os.chmod(skill / "scripts", 0o500)
        self.addCleanup(os.chmod, skill / "scripts", 0o700)
        before = start.files_of(skill)
        for _ in range(2):
            changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
            self.assertFalse(changed)
            self.assertIn("cannot be written", message)
        self.assertEqual(start.files_of(skill), before)
        self.assertEqual(list(self.cache.glob("previous/*")), [])

    def test_a_cache_that_cannot_be_written_is_said_and_is_no_crash(self):
        self.skill_release("2.0.0", "two")
        self.library_release("1.0.0")
        skill = self.copied()
        self.write(self.cache, "a file where the cache folder should be")
        code, text = self.start(skill, "--project", self.base / "none")
        self.assertEqual(code, 1)
        self.assertIn("release 2.0.0 could not be downloaded", text)
        self.assertIn("library: not found: release 1.0.0 could not be downloaded", text)
        self.assertIn("--library", text)
        self.assertEqual(self.start(skill, "--release", "newest")[0], 1)
        self.assertEqual((skill / "SKILL.md").read_text(), "one")

    def test_without_a_place_for_the_copy_nothing_is_written(self):
        self.skill_release("2.0.0", "two")
        skill = self.copied()
        self.write(self.cache / "previous", "a file")
        changed, message = start.update_copy(skill, "2.0.0", str(self.skills), self.cache)
        self.assertFalse(changed)
        self.assertIn("no copy of the folder can be written", message)
        self.assertEqual((skill / "SKILL.md").read_text(), "one")

    def test_a_record_that_is_something_else_counts_as_none(self):
        self.skill_release("2.0.0", "two")
        for number, record in enumerate(("[1]", '"2.0.0"', '{"release": 5}', "not json")):
            skill = self.copied(f"skills{number}")
            self.write(skill / start.RECORD, record)
            self.assertTrue(start.update_copy(skill, "2.0.0", str(self.skills), self.cache)[0], record)

    def test_an_error_of_the_update_is_said_and_the_skill_goes_on(self):
        self.library_release("1.0.0")
        with patch.object(start, "update_copy", side_effect=OSError("no way")):
            code, text = self.start(self.copied(), "--project", self.base / "none")
        self.assertEqual(code, 0)
        self.assertIn("the update did not work (no way)", text)

    def test_a_missing_tool_is_named_and_ends_with_1(self):
        self.library_release("1.0.0")
        skill = self.copied()
        with patch.object(start, "SKILL", skill), patch.object(start, "CACHE", self.cache), \
                patch.object(start, "SKILLS_REPOSITORY", str(self.skills)), patch.object(start, "LIBRARY_REPOSITORY", str(self.library)), \
                patch.object(start.shutil, "which", side_effect=lambda tool: None if tool == "trivy" else "/bin/tool"), \
                redirect_stdout(io.StringIO()) as out:
            code = start.main(["--project", str(self.base / "none")])
        self.assertEqual(code, 1)
        self.assertIn("missing: trivy", out.getvalue())
        self.assertNotIn("missing: git", out.getvalue())

    def test_a_project_that_only_has_ai_skills_in_its_address_is_no_checkout(self):
        project = self.base / "shop"
        run_git("init", "--quiet", project, cwd=self.base)
        run_git("remote", "add", "origin", "https://example.com/team/ai-skills-demo.git", cwd=project)
        skill = self.copied("shop/.claude/skills")
        self.assertFalse(start.own_checkout(skill))
        self.assertFalse(start.in_checkout(skill))
        self.assertIn("not updated by itself", "\n".join(start.report_checkout(skill, {"refs/tags/2.0.0": "x"})))

    def test_a_checkout_is_never_changed(self):
        self.skill_release("1.0.0", "one")
        clone = self.base / "work/ai-skills"
        run_git("clone", "--quiet", self.skills, clone, cwd=self.base)
        self.skill_release("2.0.0", "two")
        head = run_git("rev-parse", "HEAD", cwd=clone)

        def unchanged():
            code, text = self.start(clone / NAME, "--project", self.base / "none")
            self.assertEqual(run_git("rev-parse", "HEAD", cwd=clone), head)
            self.assertEqual((clone / NAME / "SKILL.md").read_text(), "one")
            self.assertFalse((clone / NAME / start.RECORD).exists())
            self.assertNotEqual(code, 3)
            return text

        text = unchanged()  # on main, behind the remote
        self.assertIn("an update is available: installed 1.0.0, latest 2.0.0", text)
        self.assertIn("pull --ff-only", text)
        self.assertIn("Never run it without a yes", text)
        run_git("checkout", "--quiet", "1.0.0", cwd=clone)  # pinned on a release
        self.assertIn("checkout 2.0.0", unchanged())

    def test_a_submodule_and_a_checkout_of_a_mirror_are_checkouts(self):
        self.skill_release("1.0.0", "one")
        project = self.base / "shop"
        run_git("init", "--quiet", project, cwd=self.base)
        run_git("submodule", "add", "--quiet", self.skills, ".ai-skills", cwd=project)
        self.assertTrue(start.in_checkout(project / ".ai-skills" / NAME))
        mirror = self.base / "tools"
        run_git("clone", "--quiet", self.skills, mirror, cwd=self.base)
        run_git("remote", "set-url", "origin", "https://example.com/team/tools.git", cwd=mirror)
        self.assertTrue(start.in_checkout(mirror / NAME))
        text = "\n".join(start.report_checkout(mirror / NAME, {"refs/tags/2.0.0": "x"}))
        self.assertIn("not updated by itself", text)


class LibraryTests(Remotes):
    def setUp(self):
        super().setUp()
        self.library_release("1.0.0")
        self.library_release("2.0.0")
        self.project = self.base / "p"
        self.write(self.project / "stacks/app/main.tf", PIN % "1.0.0")
        self.write(self.project / ".terragrunt-cache/a.tf", PIN % "9.0.0")

    def find(self, requested=None, pinned=None, repository=None):
        repository = str(repository or self.library)
        refs = start.update_check.remote_refs(repository)
        return start.find_library(requested, pinned, refs, repository, self.cache)

    def own(self, name, release):
        self.write(self.base / name / "modules/x/main.tf", "")
        self.write(self.base / name / "VERSION", release)
        return self.base / name

    def test_the_order_of_the_sources(self):
        asked, named = self.own("asked", "3.0.0"), self.own("named", "4.0.0")
        self.assertEqual(start.pins_of(self.project), ["1.0.0"])
        os.environ["TERRAFORM_MODULES_REPO"] = str(named)
        self.assertEqual(self.find(str(asked), "1.0.0"), (asked, "--library"))
        self.assertEqual(self.find(None, "1.0.0"), (named, "$TERRAFORM_MODULES_REPO"))
        del os.environ["TERRAFORM_MODULES_REPO"]
        folder, source = self.find(None, "1.0.0")
        self.assertEqual((start.version_of(folder), source), ("1.0.0", "the release that the project pins"))
        folder, source = self.find()
        self.assertEqual((start.version_of(folder), source), ("2.0.0", "the latest release"))
        self.assertEqual(sorted(path.name for path in (self.cache / "library").iterdir()), ["1.0.0", "2.0.0"])
        # A release never changes, so the copy works without the repository.
        self.assertEqual(self.find(None, "1.0.0", self.base / "nothing")[1], "the release that the project pins")

    def test_a_source_that_does_not_work_has_no_substitute(self):
        folder, why = self.find(str(self.base / "nothing"), "1.0.0")
        self.assertIsNone(folder)
        self.assertIn("not a copy of terraform-modules", why)
        folder, why = self.find(None, "5.0.0")
        self.assertIsNone(folder)
        for part in ("pins release 5.0.0", "it is not published", "--library", "$TERRAFORM_MODULES_REPO"):
            self.assertIn(part, why)
        self.assertIn("cannot be reached", self.find(None, "5.0.0", self.base / "nothing")[1])
        self.assertIsNone(start.library_at("main", str(self.library), self.cache))

    def test_the_first_step_names_the_library_of_the_project(self):
        skill = self.copied()
        code, text = self.start(skill, "--project", self.project)
        self.assertEqual(code, 0)
        self.assertIn("project: uses release 1.0.0, and 2.0.0 is there", text)
        self.assertIn("release 1.0.0, from the release that the project pins", text)
        self.assertNotIn("This release has no", text)
        code, text = self.start(skill, "--project", self.project, "--library", self.own("asked", "3.0.0"))
        self.assertIn("from --library", text)
        self.assertIn("do not mix them", text)
        self.assertIn("has no catalog and no page docs/change-a-project.md", text)
        self.assertNotIn("offer release", text, "the copy is ahead of the newest release")
        older = "\n".join(start.library_lines(self.own("older", "1.5.0"), "--library", None, "2.0.0"))
        self.assertIn("and offer release 2.0.0", older)
        for release, latest in (("2.0.0", "2.0.0"), ("2.0.0", None), ("main", "2.0.0")):
            self.assertNotIn("offer", "\n".join(start.library_lines(self.own("same", release), "--library", None, latest)))
        self.write(self.project / "stacks/app/main.tf", PIN % "5.0.0")
        code, text = self.start(skill, "--project", self.project)
        self.assertEqual(code, 1)
        self.assertIn("which is NOT PUBLISHED", text)
        self.assertIn("library: not found", text)

    def pins(self, text):
        self.write(self.project / "stacks/app/main.tf", text)
        return start.pins_of(self.project)

    def test_the_whole_ref_is_read_and_comments_are_not(self):
        deep = 'source = "git::https://github.com/grootan-devops/terraform-modules.git//modules/aws/x?depth=1&ref=2.0.0"'
        self.assertEqual(self.pins(deep), ["2.0.0"])
        self.assertEqual(self.pins(f"# {PIN % '9.0.0'}\n  // {PIN % '8.0.0'}\n/*\n{PIN % '7.0.0'}\n*/\n{PIN % '1.0.0'}\n"), ["1.0.0"])
        self.assertEqual(self.pins(f'a = "arn/*"\n{PIN % "1.0.0"}\nb = "*/x"\n'), ["1.0.0"], "a star in a string is no comment")
        for ref in ("4.0.0-rc1", "main", "1a2b3c4"):
            self.assertEqual(self.pins(PIN % ref), [ref])

    def test_a_ref_that_is_no_release_stops_and_never_takes_the_latest(self):
        skill = self.copied()
        for ref in ("2.0.0-rc1", "main", "1a2b3c4", "v2.0.0"):
            self.pins(PIN % ref)
            code, text = self.start(skill, "--project", self.project)
            self.assertEqual(code, 1, ref)
            self.assertIn(f"No release of the library: {ref}", text)
            self.assertIn("library: not found", text)
            self.assertIn("--library", text)
            self.assertNotIn("from the latest release", text)
        code, text = self.start(skill, "--project", self.project, "--library", self.own("asked", "2.0.0"))
        self.assertIn("from --library", text)
        self.assertIn("do not mix them", text)

    def test_a_v_in_front_counts_when_the_library_has_that_tag(self):
        run_git("tag", "v3.0.0", cwd=self.library)
        self.pins(PIN % "v3.0.0")
        code, text = self.start(self.copied(), "--project", self.project)
        self.assertEqual(code, 0)
        self.assertIn("from the release that the project pins", text)

    def test_several_releases_are_all_named_and_the_highest_is_taken(self):
        self.pins(PIN % "2.0.0" + "\n" + PIN % "1.0.0")
        code, text = self.start(self.copied(), "--project", self.project)
        self.assertIn("uses releases 1.0.0, 2.0.0; the highest is 2.0.0", text)
        self.assertIn("release 2.0.0, from the release that the project pins", text)

    def test_a_broken_link_or_a_folder_named_like_a_file_is_passed_over(self):
        (self.project / "stacks/app/.#main.tf").symlink_to("nobody@nowhere")
        (self.project / "stacks/app/odd.tf").mkdir()
        self.assertEqual(start.pins_of(self.project), ["1.0.0"])

    @unittest.skipIf(ROOT, "root may read everything")
    def test_a_file_that_cannot_be_read_is_passed_over(self):
        locked = self.project / "stacks/app/locked.tf"
        self.write(locked, PIN % "2.0.0")
        os.chmod(locked, 0)
        self.assertEqual(start.pins_of(self.project), ["1.0.0"])

    def test_one_release_by_name(self):
        skill = self.copied()
        code, text = self.start(skill, "--release", "newest")
        self.assertEqual((code, Path(text.strip()).name), (0, "2.0.0"))
        self.assertEqual(self.start(skill, "--release", "5.0.0")[0], 1)
        self.assertEqual((skill / "SKILL.md").read_text(), "one", "only the path of the library")

    def test_the_toolkit_is_found_in_the_settings(self):
        self.assertFalse([path for path in start.toolkit_files(self.base) if path.startswith(str(self.base))])
        self.write(self.base / ".mcp.json", '{"mcpServers": {"aws-mcp": {"command": "uvx"}}}')
        self.assertIn(str(self.base / ".mcp.json"), start.toolkit_files(self.base))


if __name__ == "__main__":
    unittest.main()
