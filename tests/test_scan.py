"""Tests for scan.py: the unsafe packages that your own packages use."""

import json

import scan
from tests.helpers import FolderTest


def unsafe(level, place, fix=True):
    """What npm audit says about one package."""
    return {"severity": level, "nodes": [place], "fixAvailable": fix}


class HiddenPackages(FolderTest):
    def describe(self, lock, hidden):
        self.write({"package-lock.json": json.dumps(lock)})
        return scan.describe_hidden_packages(self.folder, hidden)

    def test_shows_real_levels_and_live_packages(self):
        result = self.describe({"packages": {"a": {"dev": True}, "b": {}}},
                               {"A": unsafe("critical", "a"), "B": unsafe("low", "b")})
        self.assertEqual(result["level"], "critical")
        self.assertIn("1 critical, 1 low", result["title"])
        self.assertIn("live app: B (low).", result["why"])
        self.assertIn("The others are only used while developing", result["why"])

    def test_no_live_packages_and_no_fix(self):
        result = self.describe({"packages": {"a": {"dev": True}}}, {"A": unsafe("high", "a", fix=False)})
        self.assertIn("live app: none", result["why"])
        self.assertNotIn("audit fix", result["why"])

    def test_old_lock_file_makes_no_claim(self):
        result = self.describe({"dependencies": {}}, {"A": unsafe("moderate", "a")})
        self.assertNotIn("live app", result["why"])
