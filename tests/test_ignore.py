"""Tests for the ignore list: only you can hide a problem, and a changed problem comes back."""

import contextlib
import io
import json
import subprocess
import sys
from unittest import mock

import ask_ai
import ignore
from tests.helpers import FolderTest, make_step, numbers

LOGIN_A = {"level": "high", "title": "POST has no login check", "where": "a.ts", "why": "x"}
LOGIN_B = {"level": "high", "title": "POST has no login check", "where": "b.ts", "why": "x"}
SECRET = {"level": "high", "title": "Password or key typed in the code", "where": "a.ts:11", "why": "x"}


class IgnoreTest(FolderTest):
    def setUp(self):
        super().setUp()
        self.project = self.folder / "proj"
        self.project.mkdir()
        for place, name in ((ignore, "HERE"), (ask_ai, "HERE")):
            self.patch(place, name, self.folder)
        self.patch(ignore, "IGNORED", self.folder / "ignored.json")
        self.patch(ask_ai, "MEMORY", self.folder / "memory.json")

    def patch(self, place, name, value):
        patcher = mock.patch.object(place, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def save_scan(self, steps, findings=(), project="proj"):
        self.write({"ROADMAP.md": ask_ai.write_roadmap(project, steps, list(findings), []),
                    "findings.json": json.dumps({"project": project, "findings": list(findings), "not_checked": []})})

    def ignore(self, *words):
        """Run ignore.py. Returns what it prints."""
        screen = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(sys, "argv", ["ignore.py", str(self.project), *words]), \
                contextlib.redirect_stdout(screen):
            ignore.main()
        screen.seek(0)
        return screen.read()

    def items(self):
        return ignore.load_ignored(self.project)


class TheCommand(IgnoreTest):
    def test_add_show_and_undo(self):
        self.save_scan([make_step(1), make_step(2)])
        self.assertIn("step2", self.ignore("2", "it is\nfine"))
        self.assertEqual([(item["title"], item["reason"]) for item in self.items()], [("step2", "it is fine")])
        self.assertIn("1. step2 (a.ts)", self.ignore())
        self.assertIn("step2", self.ignore("undo", "1"))
        self.assertEqual(self.items(), [])

    def test_a_step_for_later_can_be_ignored(self):
        text = ask_ai.write_roadmap("proj", [make_step(1)], [], [], later=[make_step(2)])
        self.write({"ROADMAP.md": text})
        self.assertIn("step2", self.ignore("2", "fine"))

    def test_wrong_use_changes_nothing(self):
        self.save_scan([make_step(1)])
        for words in (["1"], ["1", "  "], ["x", "why"], ["9", "why"], ["-1", "why"], ["undo", "1"], ["1", "a", "b"]):
            with self.subTest(words), self.assertRaises(SystemExit):
                self.ignore(*words)
        self.assertEqual(self.items(), [])

    def test_not_twice(self):
        self.save_scan([make_step(1)])
        self.ignore("1", "fine")
        with self.assertRaisesRegex(SystemExit, "already"):
            self.ignore("1", "fine")

    def test_the_roadmap_of_another_project(self):
        self.save_scan([make_step(1)], project="other")
        with self.assertRaisesRegex(SystemExit, "is about other"):
            self.ignore("1", "fine")

    def test_takes_the_finding_in_the_right_file(self):
        self.save_scan([make_step(1, [2], file="b.ts")], [LOGIN_A, LOGIN_B])
        self.assertIn("b.ts", self.ignore("1", "fine"))
        self.assertTrue(ignore.is_ignored(LOGIN_B, self.items()))
        self.assertFalse(ignore.is_ignored(LOGIN_A, self.items()))

    def test_stops_when_it_cannot_tell_which_finding(self):
        self.save_scan([make_step(1, [1], file="c.ts")], [LOGIN_A, LOGIN_B])
        with self.assertRaisesRegex(SystemExit, "Can't tell"):
            self.ignore("1", "fine")
        self.assertEqual(self.items(), [])

    def test_a_changed_finding_comes_back(self):
        self.save_scan([make_step(1, [1])], [SECRET])
        self.ignore("1", "fine")
        self.assertTrue(ignore.is_ignored(SECRET, self.items()))
        for change in ({"level": "critical"}, {"where": "a.ts:12"}, {"title": "Something else"}):
            with self.subTest(change):
                self.assertFalse(ignore.is_ignored({**SECRET, **change}, self.items()))


class SkipIgnored(IgnoreTest):
    ignored = [{"title": "Hide the key", "file": "a.ts", "findings": [], "why": "w", "reason": "r"}]

    def skip(self, step, verdict=None, same_as=None):
        checks = [{"number": 1, "verdict": verdict, "same_as": same_as, "reason": "r"}] if verdict else []
        kept, skipped = ask_ai.skip_ignored([step], self.ignored, checks)
        return numbers(skipped) == [1] and not kept

    def test_what_is_skipped(self):
        self.assertTrue(self.skip(make_step(1, title="Hide the key")))
        self.assertTrue(self.skip(make_step(1, title="Other words"), "ignored", 1))

    def test_what_is_never_skipped(self):
        self.assertFalse(self.skip(make_step(1, title="Other words")))
        self.assertFalse(self.skip(make_step(1, title="Hide the key", file="b.ts")))
        self.assertFalse(self.skip(make_step(1, title="Other words", file="b.ts"), "ignored", 1))
        self.assertFalse(self.skip(make_step(1, [1], title="Hide the key"), "ignored", 1))  # a scanner fact
        for wrong in (0, 2, None, "1", [1]):
            self.assertFalse(self.skip(make_step(1, title="Other words"), "ignored", wrong))

    def test_a_refused_verdict_keeps_the_step(self):
        checks = [{"number": 1, "verdict": "ignored", "same_as": 9, "reason": "r"}]
        kept, removed = ask_ai.apply_checks([make_step(1)], checks)
        self.assertEqual((numbers(kept), removed), ([1], []))
        self.assertIn("Not double-checked", kept[0]["note"])


class WholeRun(IgnoreTest):
    def scan(self, steps, checks, findings=()):
        """Run ask_ai.py with a fake AI. Returns the roadmap and the questions it got."""
        self.write({"a.ts": "x", "b.ts": "x"}, self.project)
        for command in (["git", "init", "-q"], ["git", "add", "."]):
            subprocess.run(command, cwd=self.project, check=True, capture_output=True)
        self.write({"findings.json": json.dumps({"project": "proj", "findings": list(findings), "not_checked": []})})
        steps = [{field: value for field, value in step.items() if field != "number"} for step in steps]
        answers = [json.dumps({"steps": steps}), json.dumps({"checks": checks})]
        with mock.patch.object(ask_ai, "ask_claude", side_effect=answers) as fake_ai, \
                mock.patch.object(sys, "argv", ["ask_ai.py", str(self.project)]), \
                contextlib.redirect_stdout(io.StringIO()):
            ask_ai.main()
        return (self.folder / "ROADMAP.md").read_text(encoding="utf-8"), [c.args[0] for c in fake_ai.call_args_list]

    def keep(self, *step_numbers):
        return [{"number": number, "verdict": "keep", "reason": "ok", "needs": []} for number in step_numbers]

    def test_an_ai_step_is_ignored_and_can_come_back(self):
        first, second = make_step(1), make_step(2, file="b.ts")
        self.scan([first, second], self.keep(1, 2))
        self.ignore("2", "my secret reason")

        # The AI uses other words this time. Steps 3 and 4 come from the memory, and 4 has the ignored title.
        again = make_step(2, file="b.ts", title="Other words")
        verdicts = [{"number": 2, "verdict": "ignored", "same_as": 1, "reason": "same"},
                    {"number": 3, "verdict": "same", "same_as": 1, "reason": "same"}]
        text, questions = self.scan([first, again], self.keep(1) + verdicts)
        self.assertEqual(text.count("Found by"), 1)
        self.assertIn("## Ignored by you", text)
        self.assertIn("step2 (`b.ts`). Your reason: my secret reason (This time the AI called it: Other words)", text)
        self.assertNotIn("my secret reason", "".join(questions))

        # After undo, the memory still knows it, even when the AI forgets it
        self.ignore("undo", "1")
        text, _ = self.scan([first], self.keep(1, 2, 3))
        self.assertIn("step2", text)
        self.assertNotIn("Ignored by you", text)

    def test_a_scanner_finding_is_ignored_until_it_changes(self):
        self.scan([make_step(1, [1]), make_step(2, [2], file="b.ts")], self.keep(1, 2), [LOGIN_A, LOGIN_B])
        self.ignore("1", "fine")
        # The AI can't use the hidden finding, so the other one is now number 1
        text, questions = self.scan([make_step(1, [1], file="b.ts")], self.keep(1), [LOGIN_A, LOGIN_B])
        self.assertIn("1. [high] POST has no login check | b.ts", questions[0])
        self.assertNotIn("no login check | a.ts", questions[0])
        self.assertIn("Ignored by you", text)

        worse = {**LOGIN_A, "level": "critical"}
        text, _ = self.scan([make_step(1, [1])], self.keep(1), [worse])
        self.assertIn("scanner: POST has no login check", text)
        self.assertIn("no longer reports exactly this", text)
