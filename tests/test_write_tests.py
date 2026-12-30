"""Tests for write_tests.py: which AI tests may run, what goes in the copy, and the verdict.

Vitest and the database don't run here, because they need a big download."""

import contextlib
import io
import json
import subprocess
from unittest import mock

import write_tests
from tests.helpers import FolderTest, make_step

GOOD = """import { expect, it } from "vitest";
import { callRoute, db } from "./setup";
it("works: a normal booking", async () => {
  expect((await callRoute("app/api/a/route.ts", "POST")).status).toBe(200);
});
it("bug: no login", async () => {
  expect((await callRoute("app/api/a/route.ts", "POST")).status).toBeGreaterThanOrEqual(400);
});
"""
SCHEMA = 'datasource db {\n  provider = "mongodb"\n  url = env("MONGO_URL")\n}\n'
PROJECT = {"package.json": '{"dependencies": {"next": "14.1.0"}}', "package-lock.json": "{}",
           "prisma/schema.prisma": SCHEMA, "app/api/a/route.ts": "export async function POST() {}\n"}


def result(title, *messages, status=None):
    return {"title": title, "status": status or ("failed" if messages else "passed"),
            "failureMessages": list(messages)}


def report(*tests, message=""):
    return {"testResults": [{"assertionResults": list(tests), "message": message}]}


class MayItRun(FolderTest):
    def test_a_good_test_may_run(self):
        self.assertIsNone(write_tests.find_problem(GOOD))

    def test_refuses_everything_else(self):
        for line in ('import fs from "node:fs";', "import fs from 'fs';", 'import "./other";',
                     'export * from "node:fs";', 'const fs = await import("node:fs");', 'require("fs");',
                     "process.exit();", "globalThis.x = 1;", 'eval("1");', 'fetch("https://example.com");',
                     'vi.mock("./setup");', "it.skip('x', () => {});", "it.only('x', () => {});",
                     r"pro\u0063ess.exit();"):
            with self.subTest(line):
                self.assertIsNotNone(write_tests.find_problem(GOOD + line + "\n"))

    def test_needs_both_kinds_of_tests_and_a_route(self):
        for word in ("works: ", "bug: ", "callRoute("):
            with self.subTest(word):
                self.assertIsNotNone(write_tests.find_problem(GOOD.replace(word, "x(" if "(" in word else "x ")))


class ReadTheAnswer(FolderTest):
    def test_takes_the_code_block(self):
        self.assertEqual(write_tests.read_test(f"Here it is:\n```ts\n{GOOD}```\nDone"), GOOD)

    def test_stops_when_it_is_not_possible(self):
        with self.assertRaisesRegex(SystemExit, "the bug is on a page"):
            write_tests.read_test("NOT POSSIBLE: the bug is on a page")
        with self.assertRaises(SystemExit):
            write_tests.read_test("I don't know")


class TheVerdict(FolderTest):
    def verdict(self, *tests, **more):
        return write_tests.judge(report(*tests, **more))[0]

    def test_proven_only_when_an_expect_fails(self):
        works = result("works: a")
        self.assertEqual(self.verdict(works, result("bug: b", "AssertionError: 200")), "proven")
        self.assertEqual(self.verdict(works, result("bug: b", "TypeError: x")), "broken")
        self.assertEqual(self.verdict(works, result("bug: b", "AssertionError: 200"),
                                      result("bug: c", "TypeError: x")), "broken")

    def test_not_shown_when_all_pass(self):
        self.assertEqual(self.verdict(result("works: a"), result("bug: b")), "not shown")

    def test_broken_when_the_setup_fails(self):
        bug = result("bug: b", "AssertionError: 200")
        self.assertEqual(self.verdict(result("works: a", "AssertionError: 500"), bug), "broken")
        self.assertEqual(self.verdict(bug), "broken")
        self.assertEqual(self.verdict(result("works: a", status="skipped"), result("bug: b", status="skipped")), "broken")
        self.assertEqual(write_tests.judge(report(message="no database")), ("broken", "no database"))
        self.assertEqual(write_tests.judge({})[0], "broken")


class WithAProject(FolderTest):
    def setUp(self):
        super().setUp()
        self.project = self.folder / "proj"
        self.write(PROJECT, self.project)
        for name in ("TESTS", "COPIES"):
            patcher = mock.patch.object(write_tests, name, self.folder / name)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.step = make_step(5, title="Add a login check!")
        self.test_file, self.result_file = write_tests.get_paths(self.project, self.step)

    def ask(self, answer):
        """Run write_test with a fake AI. Returns the question that the AI got."""
        with mock.patch.object(write_tests, "ask_claude", return_value=answer) as ai, \
                contextlib.redirect_stdout(io.StringIO()):
            write_tests.write_test(self.project, self.step)
        return ai.call_args[0][0]

    def test_saves_the_test_but_does_not_run_it(self):
        with mock.patch.object(write_tests, "do") as do:
            self.ask(f"```ts\n{GOOD}```")
        do.assert_not_called()
        self.assertEqual(self.test_file.name, "add-a-login-check.test.ts")
        self.assertEqual(self.test_file.read_text(encoding="utf-8"), GOOD)

    def test_a_refused_test_is_not_saved(self):
        with self.assertRaisesRegex(SystemExit, "refused"):
            self.ask(f"```ts\n{GOOD}process.exit();\n```")
        self.assertFalse(self.test_file.exists())

    def test_a_changed_test_is_checked_again_before_it_runs(self):
        self.write({self.test_file: GOOD + "process.exit();\n"})
        with mock.patch.object(write_tests, "copy_project") as copy, self.assertRaisesRegex(SystemExit, "process"):
            write_tests.run_test(self.project, self.step)
        copy.assert_not_called()

    def test_only_a_broken_test_is_replaced(self):
        self.write({self.test_file: "old test"})
        for verdict in (None, "proven", "not shown"):
            if verdict:
                self.write({self.result_file: json.dumps({"verdict": verdict, "details": ""})})
            with self.subTest(verdict), self.assertRaisesRegex(SystemExit, "already"):
                self.ask(f"```ts\n{GOOD}```")
        self.write({self.result_file: json.dumps({"verdict": "broken", "details": "TypeError: oops"})})
        question = self.ask(f"```ts\n{GOOD}```")
        self.assertIn("old test", question)
        self.assertIn("TypeError: oops", question)
        self.assertEqual(self.test_file.read_text(encoding="utf-8"), GOOD)
        self.assertFalse(self.result_file.exists())

    def test_secrets_are_hidden_from_the_ai(self):
        self.write({"app/api/a/route.ts": 'const url = "mongodb://me:hunter2pass@host/db";\n'
                                          "export async function POST() {}\n"}, self.project)
        question = self.ask(f"```ts\n{GOOD}```")
        self.assertIn("app/api/a/route.ts", question)
        self.assertNotIn("hunter2pass", question)

    def test_the_copy_has_no_env_files(self):
        self.write({".gitignore": "private.txt\n", "private.txt": "x", ".env": "A=1", ".env.local": "A=1",
                    "config/.ENV.production": "A=1", "é.ts": "x"}, self.project)
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        subprocess.run(["git", "add", "-f", ".env"], cwd=self.project, check=True, capture_output=True)
        copy = self.folder / "copy"
        self.write({"old.ts": "x", "old/a.ts": "x", "node_modules/a.js": "x"}, copy)
        write_tests.copy_project(self.project, copy)
        files = {path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()}
        self.assertEqual(files, {*PROJECT, ".gitignore", "é.ts", "node_modules/a.js"})

    def test_setup_uses_the_settings_of_the_project(self):
        self.write({"tsconfig.json": '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}, self.project)
        write_tests.write_setup(self.project, self.folder / "out")
        self.assertIn('of ["MONGO_URL"])', (self.folder / "out/setup.ts").read_text(encoding="utf-8"))
        self.assertIn('path.resolve("./src/")', (self.folder / "out/vitest.config.mts").read_text(encoding="utf-8"))

    def test_stops_when_the_project_does_not_fit(self):
        for name, text in (("package.json", "{}"), ("prisma/schema.prisma", SCHEMA.replace("mongodb", "mysql"))):
            self.write({name: text}, self.project)
            with self.subTest(name), self.assertRaises(SystemExit):
                write_tests.check_project(self.project)
            self.write(PROJECT, self.project)
        (self.project / "package-lock.json").unlink()
        with self.assertRaisesRegex(SystemExit, "npm"):
            write_tests.check_project(self.project)
