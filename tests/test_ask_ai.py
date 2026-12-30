"""Tests for ask_ai.py: hiding secrets, checking the AI's answers, and the order of the steps."""

import unittest

import ask_ai
from tests.helpers import make_step, numbers


class HideSecrets(unittest.TestCase):
    def test_hides_secrets(self):
        # Each pair is: a text with a made-up secret, and the part that must be gone
        for text, secret in [
            ("mongodb+srv://bob:hunter22@host/db", "hunter22"),
            ("mongodb://bob:p@ss@host/db", "p@ss"),
            ('password: "my pass word"', "my pass word"),
            ("const API_KEY = 'abc12345'", "abc12345"),
            ('NEXTAUTH_SECRET="zzz999"', "zzz999"),
            ('x = "ghp_abcdefghijklmnop1234"', "abcdefghijklmnop1234"),
            ('k("a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6")', "a1b2c3d4e5f6"),
        ]:
            with self.subTest(text):
                clean, count = ask_ai.hide_secrets(text)
                self.assertNotIn(secret, clean)
                self.assertIn("[HIDDEN]", clean)
                self.assertGreaterEqual(count, 1)

    def test_keeps_normal_code(self):
        for text in ['url = env("DATABASE_URL")', "password String // hashed",
                     'import x from "@prisma/extension-accelerate"', "https://pris.ly/d/prisma-schema"]:
            with self.subTest(text):
                self.assertEqual(ask_ai.hide_secrets(text), (text, 0))


class FindMistake(unittest.TestCase):
    def test_accepts_a_good_step(self):
        self.assertIsNone(ask_ai.find_mistake(make_step(1, [1]), ["a.ts"], 1))

    def test_refuses_a_bad_step(self):
        for bad in [{"file": "b.ts"}, {"findings": [2]}, {"findings": [0]}, {"findings": [[1]]}, {"impact": "big"},
                    {"security": "yes"}, {"done": ""}, {"needs": "1"}, {"needs": [[1]]}]:
            with self.subTest(bad):
                self.assertTrue(ask_ai.find_mistake(make_step(1, **{"findings": [1], **bad}), ["a.ts"], 1))


class SecondCheck(unittest.TestCase):
    def check(self, checks):
        return ask_ai.apply_checks([make_step(1, [1]), make_step(2), make_step(3)], checks)

    def test_remove_and_fix(self):
        kept, removed = self.check([
            {"number": 1, "verdict": "remove", "reason": "no", "needs": []},
            {"number": 2, "verdict": "remove", "reason": "fake", "needs": []},
            {"number": 3, "verdict": "fix", "reason": "bad", "what": "NEW", "why": "", "needs": [1]}])
        self.assertEqual(numbers(kept), [1, 3])
        self.assertIn("doubts", kept[0]["note"])  # step 1 is a scanner fact, so the AI can't remove it
        self.assertEqual(removed, [{"title": "step2", "reason": "fake", "earlier": False}])
        self.assertEqual((kept[1]["what"], kept[1]["why"], kept[1]["needs"]), ("NEW", "it breaks", [1]))
        text = ask_ai.write_roadmap("p", ask_ai.put_in_order(kept), [{"title": "f", "level": "low", "where": "x"}],
                                    [], removed)
        self.assertIn("## Removed by the second check", text)
        self.assertIn("step2: fake", text)
        self.assertIn("Corrected by", text)

    def test_a_junk_answer_never_loses_a_step(self):
        maybe = [{"number": n, "verdict": "maybe", "reason": ""} for n in (1, 2, 3)]
        for junk in [None, "x", [], [5, {}], [{"number": "1"}], maybe]:
            with self.subTest(str(junk)):
                kept, removed = self.check(junk)
                self.assertEqual((numbers(kept), removed), ([1, 2, 3], []))
                self.assertTrue(all("Not double-checked" in step["note"] for step in kept))

    def test_keep_changes_nothing(self):
        kept, _ = self.check([{"number": n, "verdict": "keep", "reason": "ok", "needs": "1"} for n in (1, 2, 3)])
        self.assertEqual(len(kept), 3)
        self.assertTrue(all("note" not in step and step["needs"] == [] for step in kept))


class Order(unittest.TestCase):
    def order(self, *steps):
        return numbers(ask_ai.put_in_order(list(steps)))

    def test_security_then_impact_then_effort(self):
        self.assertEqual(self.order(make_step(1, security=False), make_step(2, effort="high"), make_step(3),
                                    make_step(4, impact="low")), [3, 2, 4, 1])

    def test_needs_come_first(self):
        self.assertEqual(self.order(make_step(1, needs=[3]), make_step(2),
                                    make_step(3, security=False, impact="low")), [3, 1, 2])

    def test_circles_and_missing_needs(self):
        self.assertEqual(sorted(self.order(make_step(1, needs=[2]), make_step(2, needs=[1]))), [1, 2])
        self.assertEqual(self.order(make_step(1, needs=[1, 99])), [1])

    def test_do_first_shows_the_new_number(self):
        steps = ask_ai.put_in_order([make_step(1, needs=[3]), make_step(2), make_step(3, security=False)])
        text = ask_ai.write_roadmap("p", steps, [{"title": "f", "level": "low", "where": "x"}], [])
        self.assertEqual(text.count("Do first"), 1)
        self.assertIn("Do first:** step 1", text)

    def test_login_is_fixed_before_login_checks(self):
        findings = [{"title": "POST has no login check"}, {"title": "other"}]

        def order(login_file, needs=()):
            steps = [make_step(1, [1]), make_step(2, [2]),
                     make_step(3, file=login_file, needs=list(needs), security=False)]
            ask_ai.add_login_order(steps, findings)
            return numbers(ask_ai.put_in_order(steps))

        self.assertEqual(order("app/Login.tsx"), [3, 1, 2])
        self.assertEqual(order("app/Login.tsx", needs=[1]), [3, 1, 2])  # also when the AI had it backwards
        self.assertEqual(order("app/Header.tsx"), [1, 2, 3])


class StepNumbersInTexts(unittest.TestCase):
    def test_swaps_old_numbers(self):
        new_number = {1: 4, 2: 1, 3: 2, 4: 3}
        for old, new in [
            ("do step 3, run x", "do step 2, run x"),
            ("(step 1)", "(step 4)"),
            ("Steps 3 and 4 lock", "steps 2 and 3 lock"),
            ("steps 1, 2, and 3.", "steps 1 and 2 and 4."),
            ("steps 2-4", "steps 1 and 2 and 3"),
            ("see step 9", "see another step"),
            ("listed in findings 3, 4, 5, and 12 (x)", "listed in the scanner's findings (x)"),
            ("finding #10 says", "the scanner's findings says"),
            ("a 3 step plan, timestep 3, 2 footsteps 3", "a 3 step plan, timestep 3, 2 footsteps 3"),
            ("next@14.2.35 returns 409", "next@14.2.35 returns 409"),
        ]:
            with self.subTest(old):
                self.assertEqual(ask_ai.fix_numbers(old, new_number), new)


class EnvStep(unittest.TestCase):
    findings = [{"title": "Secret file is saved in git", "where": ".env", "level": "critical"},
                {"title": "POST has no login check", "where": "a", "level": "high"},
                {"title": "Secret file is saved in git", "where": "my app/.env", "level": "critical"}]

    def test_python_writes_the_env_step(self):
        step = ask_ai.make_env_step(self.findings)
        self.assertEqual(step["findings"], [1, 3])
        self.assertIn('git rm --cached .env "my app/.env"', step["what"])
        self.assertIsNone(ask_ai.make_env_step(self.findings[1:2]))

    def test_it_replaces_what_the_ai_wrote(self):
        steps = ask_ai.use_env_step(
            [make_step(1, [1], file=".env"), make_step(2, [1, 2]), make_step(3, file=".env"), make_step(4),
             make_step(5, [3], file=".gitignore")], ask_ai.make_env_step(self.findings))
        self.assertEqual([(step["number"], step["findings"]) for step in steps], [(0, [1, 3]), (2, [2]), (4, [])])

    def test_it_stays_first(self):
        steps = ask_ai.use_env_step([make_step(1, [2]), make_step(2, file="app/Login.tsx", why="needed by step 1")],
                                    ask_ai.make_env_step(self.findings))
        ask_ai.add_login_order(steps, self.findings)
        steps = ask_ai.put_in_order(steps)
        self.assertEqual(numbers(steps), [0, 2, 1])
        self.assertIn("needed by step 3", ask_ai.write_roadmap("p", steps, self.findings, []))
