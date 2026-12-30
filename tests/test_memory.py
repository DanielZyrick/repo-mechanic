"""Tests for the memory in ask_ai.py: a step from an earlier scan must never disappear silently."""

import contextlib
import io
import json
import subprocess
import sys
from unittest import mock

import ask_ai
import make_page
from tests.helpers import FolderTest, make_step, numbers


def say(number, verdict, **more):
    """One verdict of the second AI."""
    return {"number": number, "verdict": verdict, "reason": "because", "needs": [], **more}


def earlier(number, **changes):
    return make_step(number, earlier=True, **changes)


class Remember(FolderTest):
    def test_only_the_ai_steps_are_saved(self):
        saved = ask_ai.steps_to_remember([make_step(1, what="see step 3"), make_step(2, [1])])
        self.assertEqual([step["title"] for step in saved], ["step1"])
        self.assertEqual(saved[0]["what"], "see another step")  # old numbers mean nothing next time
        self.assertNotIn("number", saved[0])
        json.dumps(saved)

    def test_recall(self):
        saved = ask_ai.steps_to_remember([make_step(1), make_step(2, file="gone.ts")])
        steps, gone = ask_ai.recall_steps(saved, ["a.ts"], 11)
        self.assertEqual(numbers(steps), [11])
        self.assertTrue(steps[0]["earlier"])
        self.assertIsNone(ask_ai.find_mistake(steps[0], ["a.ts"], 0))
        self.assertEqual(gone[0]["title"], "step2")

    def test_a_damaged_file_stops_the_program(self):
        self.write({"memory.json": "{oops"})
        with mock.patch.object(ask_ai, "MEMORY", self.folder / "memory.json"):
            with self.assertRaisesRegex(SystemExit, "damaged"):
                ask_ai.load_memory()


class Join(FolderTest):
    def join(self, steps, checks):
        kept, removed = ask_ai.apply_checks(steps, checks)
        return numbers(kept), [item["title"] for item in removed], kept

    def test_the_same_problem_is_joined(self):
        checks = [say(1, "keep"), say(2, "keep", needs=[5]), say(5, "same", same_as=1)]
        kept, removed, steps = self.join([make_step(1), make_step(2), earlier(5)], checks)
        self.assertEqual((kept, removed), ([1, 2], []))
        self.assertEqual(steps[1]["needs"], [1])  # step 2 needed step 5, which is now step 1

    def test_a_new_step_cannot_be_joined(self):
        self.assertEqual(self.join([make_step(1), make_step(2)], [say(1, "same", same_as=2), say(2, "keep")])[0],
                         [1, 2])

    def test_a_wrong_number_keeps_the_step(self):
        for wrong in (5, 99, None, "1", [1]):
            with self.subTest(str(wrong)):
                self.assertEqual(self.join([make_step(1), earlier(5)],
                                           [say(1, "keep"), say(5, "same", same_as=wrong)])[0], [1, 5])

    def test_two_steps_cannot_remove_each_other(self):
        self.assertEqual(self.join([earlier(5), earlier(6)],
                                   [say(5, "same", same_as=6), say(6, "same", same_as=5)])[0], [5])

    def test_the_other_step_was_removed(self):
        kept, removed, _ = self.join([make_step(1), earlier(5)], [say(1, "remove"), say(5, "same", same_as=1)])
        self.assertEqual((kept, removed), ([5], ["step1"]))

    def test_no_answer_keeps_the_step(self):
        self.assertEqual(self.join([make_step(1), earlier(5)], [])[0], [1, 5])


class Roadmap(FolderTest):
    def test_gone_and_later_steps_are_shown(self):
        _, removed = ask_ai.apply_checks([earlier(5), make_step(6)], [say(5, "remove"), say(6, "remove")])
        text = ask_ai.write_roadmap("p", [earlier(1)], [], [], removed, [make_step(12), make_step(13, [1])])
        self.assertIn("## Gone since an earlier scan", text)
        self.assertIn("## Removed by the second check", text)
        self.assertIn("- [high] step12 (`a.ts`)", text)
        self.assertNotIn("step13", text)  # a scanner finding is already in the other list
        self.assertIn("earlier scan, **please check**", text)
        project, steps, lists = make_page.read_roadmap(text)
        page = make_page.make_page(project, steps, lists, set(), "today")
        for part in ("to double-check", "Gone since", "step12"):
            self.assertIn(part, page)


class SeveralRuns(FolderTest):
    """Runs the whole main() with a fake AI that forgets things."""

    def setUp(self):
        super().setUp()
        self.project = self.folder / "proj"
        self.write({"a.ts": "x", "b.ts": "x"}, self.project)
        for command in (["git", "init", "-q"], ["git", "add", "."]):
            subprocess.run(command, cwd=self.project, check=True, capture_output=True)
        self.write({"findings.json": json.dumps({"project": "proj", "findings": [], "not_checked": []})})
        self.memory = self.folder / "memory.json"

    def scan(self, steps, checks):
        """One run. Returns the roadmap, what is remembered, and the second question to the AI."""
        steps = [{field: value for field, value in step.items() if field != "number"} for step in steps]
        answers = [json.dumps({"steps": steps}), json.dumps({"checks": checks})]
        with mock.patch.object(ask_ai, "HERE", self.folder), mock.patch.object(ask_ai, "MEMORY", self.memory), \
                mock.patch.object(ask_ai, "ask_claude", side_effect=answers) as fake_ai, \
                mock.patch.object(sys, "argv", ["ask_ai.py", str(self.project)]), \
                contextlib.redirect_stdout(io.StringIO()):
            ask_ai.main()
        saved = json.loads(self.memory.read_text(encoding="utf-8"))[self.project.as_posix()]
        return (self.folder / "ROADMAP.md").read_text(encoding="utf-8"), saved, fake_ai.call_args.args[0]

    def test_a_forgotten_step_stays_until_it_is_fixed(self):
        first, second = make_step(1), make_step(2, file="b.ts")
        self.scan([first, second], [say(1, "keep"), say(2, "keep")])

        # The AI forgets the second step, but the memory brings it back
        text, _, question = self.scan([first], [say(1, "keep"), say(2, "same", same_as=1), say(3, "keep")])
        self.assertIn("step2", text)
        self.assertEqual(text.count("Found by"), 2)
        self.assertIn('"earlier": true', question)

        # Now it is fixed
        text, saved, _ = self.scan([first], [say(1, "keep"), say(2, "same", same_as=1), say(3, "remove")])
        self.assertIn("Gone since", text)
        self.assertEqual(len(saved), 1)

    def test_steps_after_the_tenth_are_not_lost(self):
        text, saved, _ = self.scan([make_step(n, title=f"many{n}") for n in range(1, 13)], [])
        self.assertIn("More from the AI", text)
        self.assertIn("many12", text)
        self.assertEqual(len(saved), 12)
