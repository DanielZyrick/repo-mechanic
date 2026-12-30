"""Tests for fix_bug.py: what the AI may change, when a fix is good, and what "apply" does to a project.

The AI, Vitest and npm are fake here. git is real, in a small project in a temporary folder."""

import contextlib
import io
import json
import subprocess
from collections import Counter
from unittest import mock

import fix_bug
import write_tests
from tests.helpers import FolderTest, make_step
from tests.test_write_tests import GOOD, PROJECT

ROUTE = "app/api/a/route.ts"
CODE = PROJECT[ROUTE]
FIXED = "export async function POST() { check(); }\n"


def answer(*changes, why="It had no check."):
    return f"WHY: {why}\n" + "".join(
        f"FILE: {name}\n<<<<<<< OLD\n{old}=======\n{new}>>>>>>> NEW\n" for name, old, new in changes)


def checks(verdict="not shown", types=(), tests=(True, ""), details=""):
    return {"verdict": verdict, "details": details, "types": None if types is None else Counter(types), "tests": tests}


class TheAnswer(FolderTest):
    def test_reads_every_change(self):
        why, changes = fix_bug.read_fix("Sure!\n" + answer(("a.ts", "old\n", "new\n"), ("b.ts", "x\n", "")))
        self.assertEqual(why, "It had no check.")
        self.assertEqual(changes, [("a.ts", "old\n", "new\n"), ("b.ts", "x\n", "")])

    def test_refuses_half_an_answer(self):
        for text in ("I don't know", answer(("a.ts", "x\n", "y\n")) + "FILE: b.ts\n<<<<<<< OLD\nx\n"):
            with self.subTest(text), self.assertRaises(fix_bug.BadFix):
                fix_bug.read_fix(text)

    def test_stops_when_it_is_not_possible(self):
        with self.assertRaisesRegex(SystemExit, "needs a new package"):
            fix_bug.read_fix("NOT POSSIBLE: needs a new package")


class TheChanges(FolderTest):
    def test_old_lines_must_be_there_exactly_once(self):
        files = {"a.ts": "one\ntwo\ntwo\nlast"}
        self.assertEqual(fix_bug.make_changes(files, [("a.ts", "one\n", "1\n"), ("a.ts", "last\n", "end\n")]),
                         {"a.ts": "1\ntwo\ntwo\nend"})
        self.assertEqual(files["a.ts"], "one\ntwo\ntwo\nlast")
        for name, old in (("a.ts", "two\n"), ("a.ts", "three\n"), ("a.ts", ""), ("other.ts", "one\n")):
            with self.subTest(name=name, old=old), self.assertRaises(fix_bug.BadFix):
                fix_bug.make_changes(files, [(name, old, "new\n")])

    def test_refuses_dangerous_code(self):
        before = 'import a from "zod";\nconst url = process.env.URL;\n'
        fix_bug.check_changes({"a.ts": before}, {"a.ts": before + 'import { b } from "@/lib/b";\n'
                              'import c from "zod/v4";\nimport d from "@scope/pkg/x";\n'}, ["zod", "@scope/pkg"])
        for line in ('import fs from "fs";', 'import { exec } from "node:child_process";', 'import x from "@scope/other";',
                     "process.exit();", 'eval("1");', 'fetch("https://example.com");', 'await import("fs");',
                     'const key = "[HIDDEN]";', ""):
            with self.subTest(line), self.assertRaises(fix_bug.BadFix):
                fix_bug.check_changes({"a.ts": before}, {"a.ts": before + line}, ["zod", "@scope/pkg"])


class IsItGood(FolderTest):
    def test_good(self):
        before = checks("proven", ["a.ts: old error"], (True, ""))
        self.assertIsNone(fix_bug.find_failure(before, checks(types=["a.ts: old error"])))

    def test_not_good(self):
        before = checks("proven", ["a.ts: old error"], (True, ""))
        for after in (checks("proven", ["a.ts: old error"]), checks("broken", ["a.ts: old error"]),
                      checks(types=["a.ts: old error"] * 2), checks(types=["b.ts: new error"]), checks(types=None),
                      checks(tests=(False, "oops"))):
            with self.subTest(after):
                self.assertIsNotNone(fix_bug.find_failure(before, after))

    def test_what_did_not_work_before_is_not_the_fault_of_the_fix(self):
        self.assertIsNone(fix_bug.find_failure(checks("proven", None, (False, "")), checks(types=None, tests=(False, ""))))
        self.assertIsNone(fix_bug.find_failure(checks("proven", None, None), checks(types=None, tests=None)))

    def test_says_what_was_not_checked(self):
        text = fix_bug.describe_checks(checks("proven", None, None))
        self.assertIn("TypeScript was not checked", text)
        self.assertIn("no tests of its own", text)
        self.assertIn("already failed", fix_bug.describe_checks(checks("proven", tests=(False, ""))))


class WithAProject(FolderTest):
    def setUp(self):
        super().setUp()
        self.project = self.folder / "proj"
        self.write({**PROJECT, "notes.txt": "x", ".env": "SECRET=1"}, self.project)
        (self.project / ROUTE).write_bytes(CODE.encode())  # no Windows line endings
        self.git("init", "-q", "-b", "main")
        for name, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("core.autocrlf", "false")):
            self.git("config", name, value)
        self.commit()
        for place, name in ((write_tests, "TESTS"), (write_tests, "COPIES"), (fix_bug, "FIXES")):
            self.patch(place, name, self.folder / name)
        self.patch(write_tests, "install", lambda copy: None)
        self.step = make_step(5, title="Add a check", file=ROUTE)
        self.write({write_tests.get_paths(self.project, self.step)[0]: GOOD})
        self.fix_file, _, self.branch = fix_bug.get_fix_paths(self.project, self.step)

    def patch(self, place, name, value):
        patcher = mock.patch.object(place, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def git(self, *words):
        return subprocess.run(["git", *words], cwd=self.project, check=True, capture_output=True, text=True).stdout

    def commit(self):
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "-m", "save")

    def fix(self, answers, results):
        """Run write_fix with a fake AI and fake checks. Returns the questions that the AI got."""
        real_do = write_tests.do
        with mock.patch.object(fix_bug, "ask_claude", side_effect=answers) as ai, \
                mock.patch.object(fix_bug, "check_copy", side_effect=results), \
                mock.patch.object(fix_bug, "do", lambda command, folder, **more:
                                  (True, "") if command[0] == "npx" else real_do(command, folder, **more)), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                fix_bug.write_fix(self.project, self.step)
            finally:
                self.questions = [call[0][0] for call in ai.call_args_list]

    def apply(self):
        with contextlib.redirect_stdout(io.StringIO()):
            fix_bug.apply_fix(self.project, self.step)

    def state(self):
        files = {path.relative_to(self.project).as_posix(): path.read_bytes()
                 for path in self.project.rglob("*") if path.is_file() and ".git" not in path.parts}
        return files, self.git("status", "--porcelain"), self.git("rev-parse", "--abbrev-ref", "HEAD")

    def good_fix(self):
        self.fix([answer((ROUTE, CODE, FIXED))], [checks("proven"), checks()])

    def test_writing_a_fix_does_not_change_the_project(self):
        before = self.state(), self.git("branch")
        self.good_fix()
        self.assertEqual((self.state(), self.git("branch")), before)
        self.assertEqual(json.loads(self.fix_file.read_text(encoding="utf-8"))["files"], {ROUTE: FIXED})
        self.assertNotIn("SECRET", self.questions[0])

    def test_apply_only_makes_a_branch_with_one_commit(self):
        self.good_fix()
        self.write({"notes.txt": "my open work"}, self.project)
        before = self.state()
        self.apply()
        self.assertEqual(self.state(), before)
        self.assertEqual(self.git("diff", "--name-only", "main", self.branch).split(), [ROUTE])
        self.assertEqual(self.git("show", f"{self.branch}:{ROUTE}"), FIXED)
        self.assertEqual(self.git("rev-list", "--count", f"main..{self.branch}").strip(), "1")
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        with self.assertRaisesRegex(SystemExit, "exists already"):
            self.apply()

    def test_apply_stops_after_a_new_commit(self):
        self.good_fix()
        self.write({"notes.txt": "new"}, self.project)
        self.commit()
        with self.assertRaisesRegex(SystemExit, "new commit"):
            self.apply()
        self.assertEqual(self.git("branch", "--list", self.branch), "")

    def test_a_failed_commit_leaves_nothing_behind(self):
        self.good_fix()
        self.write({".git/hooks/pre-commit": "#!/bin/sh\nexit 1\n"}, self.project)
        (self.project / ".git/hooks/pre-commit").chmod(0o755)
        with self.assertRaises(SystemExit):
            self.apply()
        self.assertEqual(self.git("branch", "--list", self.branch), "")
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_apply_needs_a_fix(self):
        with self.assertRaisesRegex(SystemExit, "no fix"):
            self.apply()

    def test_keeps_windows_line_endings(self):
        (self.project / ROUTE).write_bytes(b"// a\r\n" + CODE.replace("\n", "\r\n").encode())
        self.commit()
        self.good_fix()
        self.apply()
        saved = subprocess.run(["git", "show", f"{self.branch}:{ROUTE}"], cwd=self.project, capture_output=True).stdout
        self.assertEqual(saved, b"// a\r\n" + FIXED.replace("\n", "\r\n").encode())

    def test_the_next_try_continues_from_the_last_one(self):
        half = "export async function POST() { half(); }\n"
        self.fix([answer((ROUTE, CODE, half), why="First."), answer(("package.json", "x\n", "y\n")), answer((ROUTE, half, FIXED))],
                 [checks("proven"), checks(tests=(False, "own test: oops")), checks()])
        self.assertIn("own test: oops", self.questions[1])
        self.assertIn("half()", self.questions[1])
        self.assertIn("may not change that file", self.questions[2])
        self.assertIn(ROUTE + "\n" + half, self.questions[2])
        self.assertEqual(json.loads(self.fix_file.read_text(encoding="utf-8"))["why"],
                         "First.\nRepaired after a failed check: It had no check.")
        self.assertEqual(json.loads(self.fix_file.read_text(encoding="utf-8"))["files"], {ROUTE: FIXED})

    def test_nothing_is_saved_when_no_try_works(self):
        with self.assertRaisesRegex(SystemExit, "no fix that works"):
            self.fix([answer(("package.json", "x\n", "y\n"))] * fix_bug.TRIES, [checks("proven")])
        self.assertFalse(self.fix_file.exists())

    def test_the_test_must_fail_before_the_fix(self):
        for verdict, message in (("not shown", "nothing to fix"), ("broken", "broken")):
            with self.subTest(verdict), self.assertRaisesRegex(SystemExit, message):
                self.fix([], [checks(verdict)])
        self.assertEqual(self.questions, [])

    def test_needs_a_project_without_open_work(self):
        self.write({"notes.txt": "open work"}, self.project)
        with self.assertRaisesRegex(SystemExit, "Commit them first"):
            self.fix([], [])
