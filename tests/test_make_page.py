"""Tests for make_page.py: reading the roadmap, choosing pictures, and the "New" sign."""

import unittest
from unittest import mock

import ask_ai
import make_page
from tests.helpers import FolderTest, make_step


def make_roadmap(*steps, findings=()):
    """Use the real write_roadmap, so these tests fail if the two files stop matching."""
    return ask_ai.write_roadmap("Shop", list(steps), list(findings), [])


class ReadRoadmap(unittest.TestCase):
    def test_reads_every_part(self):
        project, steps, _ = make_page.read_roadmap(make_roadmap(make_step(1, effort="medium")))
        self.assertEqual(project, "Shop")
        step = steps[0]
        self.assertEqual((step["title"], step["file"], step["impact"], step["effort"]),
                         ("step1", "a.ts", "high", "medium"))
        self.assertEqual((step["what"], step["why"], step["done"]), ("do it", "it breaks", "it works"))

    def test_text_is_safe_in_the_page(self):
        project, steps, lists = make_page.read_roadmap(make_roadmap(make_step(1, title="<script>alert(1)</script>")))
        self.assertNotIn("<script>alert", make_page.make_page(project, steps, lists, set(), "today"))

    def test_no_steps(self):
        self.assertIn("No known problems", make_page.make_page("Shop", [], [], set(), "today"))


class Pictures(unittest.TestCase):
    def pick(self, finding=None, **changes):
        findings = [{"title": finding, "level": "high", "where": "x"}] if finding else []
        text = make_roadmap(make_step(1, [1] if finding else [], **changes), findings=findings)
        return make_page.pick_story(make_page.read_roadmap(text)[1][0])

    def test_scanner_findings(self):
        for finding, story in [("Secret file is saved in git", "secret"), ("Password or key typed in the code", "secret"),
                               ("POST has no login check", "door"), ("Unsafe package: next", "package"),
                               ("No tests", "tests"), ("5 leftover console.log", None)]:
            with self.subTest(finding):
                self.assertEqual(self.pick(finding), story)

    def test_ai_steps(self):
        self.assertEqual(self.pick(title="Add a unique rule", file="prisma/schema.prisma"), "twice")
        self.assertEqual(self.pick(title="Wait before navigating to payment"), "early")
        self.assertEqual(self.pick(title="Fix the login form", why="Clicking the button does nothing."), "form")

    def test_no_picture_is_better_than_a_wrong_one(self):
        self.assertIsNone(self.pick(title="Move the Web3Forms key", what="The key is never sent to the browser."))


class NewSign(FolderTest):
    def find_new(self, text):
        project, steps, lists = make_page.read_roadmap(text)
        with mock.patch.object(make_page, "SEEN", self.folder / "seen_steps.json"):
            return make_page.find_new(project, steps, lists, text)

    def test_marks_only_new_steps(self):
        old, new = make_step(1), make_step(2, file="b.ts")
        self.assertEqual(self.find_new(make_roadmap(old)), set())  # nothing is new in the first scan
        self.assertEqual(self.find_new(make_roadmap(old, new)), {2})
        self.assertEqual(self.find_new(make_roadmap(old, new)), {2})  # drawing the page again keeps the sign
        self.assertEqual(self.find_new(make_roadmap(new)), set())

    def test_the_for_later_list_is_not_new(self):
        findings = [{"title": "5 leftover console.log", "level": "low", "where": "a.ts, b.ts"}]
        self.find_new(make_roadmap(make_step(1), findings=findings))
        self.assertEqual(self.find_new(make_roadmap(make_step(1), make_step(2, [1], file="b.ts"), findings=findings)),
                         set())

    def test_another_problem_in_the_same_file_is_new(self):
        self.find_new(make_roadmap(make_step(1, title="Wait before navigating to payment")))
        self.assertEqual(self.find_new(make_roadmap(make_step(1, title="Add the seat numbers"))), {1})
