"""Small helpers that more than one test file uses."""

import tempfile
import unittest
from pathlib import Path


def make_step(number, findings=(), **changes):
    """A correct step. Pass only the parts that matter for your test."""
    step = {"number": number, "title": f"step{number}", "what": "do it", "why": "it breaks", "done": "it works",
            "file": "a.ts", "findings": list(findings), "needs": [],
            "security": True, "impact": "high", "effort": "low"}
    return {**step, **changes}


def numbers(steps):
    return [step["number"] for step in steps]


class FolderTest(unittest.TestCase):
    """Gives every test its own empty folder, and deletes it afterwards."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def write(self, files, folder=None):
        """files = {path: text}"""
        for name, text in files.items():
            path = (folder or self.folder) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
