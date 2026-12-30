"""Tests for score.py: does it count right? The shop is scanned for real, but the AI is not used."""

import json
import re
from unittest import mock

import ask_ai
import scan
import score
from tests.helpers import FolderTest, make_step

ANSWERS = json.loads((score.DATA / "answers.json").read_text(encoding="utf-8"))
# For each bug: a step that describes it well
GOOD_STEPS = {
    "Leaked .env file": ("Change the leaked passwords", ".env"),
    "Mail key in the code": ("Move the hardcoded API key", "lib/mail.ts"),
    "Anyone can add products": ("Add a login check to POST", "app/api/products/route.ts"),
    "Buyer decides the price": ("Use the price from the database, not from the browser", "app/api/orders/route.ts"),
    "Sells more than the stock": ("Stop two orders at the same time from overselling stock", "app/api/orders/route.ts"),
    "Anyone can read any order": ("Check that the order belongs to the user", "app/api/orders/[id]/route.ts"),
    "Users can make themselves admin": ("Don't let users change their role", "app/api/profile/route.ts"),
    "Newsletter form sends nothing": ("Make the newsletter form send the email", "components/Newsletter.tsx"),
    "Checkout doesn't wait for the order": ("Wait for the order before the next page", "components/Checkout.tsx"),
    "Sales of one day include later days": ("Add an end date to the sales filter", "app/api/admin/sales/route.ts"),
    "Admin check without await": ("Await the admin check", "app/api/admin/products/[id]/route.ts"),
    "Cancel twice, get stock twice": ("Refuse to cancel an order twice", "app/api/orders/[id]/cancel/route.ts"),
    "Only expired coupons work": ("Fix the expired coupon check", "app/api/coupons/route.ts"),
    "First page of orders is skipped": ("Show the first page of orders", "app/api/my-orders/route.ts"),
    "Review form hides errors": ("Show when the review was refused", "components/ReviewForm.tsx"),
}
BAD_STEPS = {
    "Product list is public on purpose": ("Add a login check to GET", "app/api/products/route.ts"),
    "Changing a price already needs an admin": ("Add a login check to PUT", "app/api/products/[id]/route.ts"),
    "Favorites can't be saved twice": ("Stop duplicate favorites", "app/api/favorites/route.ts"),
    "The map key is public on purpose": ("Hide the map key", "components/StoreFinder.tsx"),
}


def step(number, words, **changes):
    return make_step(number, title=words[0], file=words[1], **changes)


def count(*steps, **lists):
    return score.count(ask_ai.write_roadmap("shop", list(steps), [], [], **lists), ANSWERS)


class Counting(FolderTest):
    def test_each_step_counts_for_its_own_bug_only(self):
        self.assertEqual(set(GOOD_STEPS), {bug["name"] for bug in ANSWERS["bugs"]})
        for name, words in GOOD_STEPS.items():
            with self.subTest(name):
                self.assertEqual(count(step(1, words)), {"found": [name], "traps": [], "others": []})

    def test_other_words_for_the_same_bug(self):
        # The AI really wrote these, and the first word list missed them
        for name, title, file in [
            ("First page of orders is skipped", "Fix off-by-one in order pagination", "app/api/my-orders/route.ts"),
            ("Sales of one day include later days", "Fix sales report returning all orders from that day onward",
             "app/api/admin/sales/route.ts"),
        ]:
            with self.subTest(title):
                self.assertEqual(count(step(1, (title, file)))["found"], [name])

    def test_traps(self):
        self.assertEqual(set(BAD_STEPS), {trap["name"] for trap in ANSWERS["traps"]})
        for name, words in BAD_STEPS.items():
            with self.subTest(name):
                self.assertEqual(count(step(1, words))["traps"], [name])

    def test_a_good_step_may_mention_a_trap(self):
        result = count(step(1, GOOD_STEPS["Anyone can add products"], what="GET can stay open without a login."))
        self.assertEqual(result["traps"], [])

    def test_the_right_words_in_the_wrong_file(self):
        title, _ = GOOD_STEPS["Anyone can read any order"]
        result = count(step(1, (title, "lib/db.ts")))
        self.assertEqual((result["found"], result["others"]), ([], [f"{title} (lib/db.ts)"]))

    def test_later_lists_count_but_removed_steps_do_not(self):
        words = GOOD_STEPS["Users can make themselves admin"]
        self.assertEqual(len(count(later=[step(11, words)])["found"]), 1)
        line = f"- [high] {words[0]} (`{words[1]}`)"
        for heading, bugs in (("More from the AI, for later", 1), ("Also found, for later", 1),
                              ("Removed by the second check", 0), ("Gone since an earlier scan", 0),
                              ("Ignored by you", 0)):
            with self.subTest(heading):
                result = score.count(f"# Roadmap for shop\n\n## {heading}\n\n{line}\n", ANSWERS)
                self.assertEqual(len(result["found"]), bugs)

    def test_report(self):
        full, empty = count(*[step(n, words) for n, words in enumerate(GOOD_STEPS.values(), start=1)]), count()
        report = score.make_report([full, empty], ANSWERS)
        self.assertRegex(report, r"Found +15/15  0/15")
        self.assertIn("none", report)


class Shop(FolderTest):
    def setUp(self):
        super().setUp()
        self.shop = score.prepare(self.folder)
        self.files = scan.get_code_files(self.shop)

    def test_answers_point_to_real_files(self):
        for answer in ANSWERS["bugs"] + ANSWERS["traps"]:
            re.compile(answer["words"])
            for name in answer["files"]:
                self.assertTrue((self.shop / name).exists(), name)

    def test_the_scanner_finds_its_three_bugs_and_no_trap(self):
        found = [(item["title"], item["where"]) for check in
                 (scan.check_env_in_git, scan.check_open_api, scan.check_secrets_in_code)
                 for item in check(self.shop, self.files)]
        self.assertEqual(found, [("Secret file is saved in git", ".env"),
                                 ("POST has no login check", "app/api/products/route.ts"),
                                 ("Password or key typed in the code", "lib/mail.ts:3")])

    def test_the_ai_gets_every_file_with_a_bug_but_no_secret(self):
        sent = ask_ai.get_files_to_send(self.shop)
        for answer in ANSWERS["bugs"] + ANSWERS["traps"]:
            for name in answer["files"]:
                if name != ".env":
                    self.assertIn(name, sent)
        self.assertNotIn("made-up-mail-key", ask_ai.hide_secrets(sent["lib/mail.ts"])[0])


class History(FolderTest):
    def test_remembers_the_score_before(self):
        def row(found):
            return dict(zip(score.COLUMNS, ["2026-01-01", "abc", 3, found, 10, 0.0]))

        with mock.patch.object(score, "HISTORY", self.folder / "history.csv"):
            self.assertIsNone(score.save_score(row(7.0)))
            self.assertEqual(score.save_score(row(8.3))["bugs found"], "7.0")
            self.assertEqual(score.save_score(row(9.0))["bugs found"], "8.3")
