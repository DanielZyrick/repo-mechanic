"""Tests for write_docs.py: the facts that Python collects, and the README draft."""

import contextlib
import io
import unittest

import write_docs

FILES = {"src/app/api/a/[id]/route.ts": "export const GET = 1\nexport async function POST() {}",
         "x.tsx": "process.env.KEY process.env.NODE_ENV"}


class Facts(unittest.TestCase):
    def test_routes(self):
        self.assertEqual(write_docs.get_routes(FILES),
                         {"src/app/api/a/[id]/route.ts": ("GET, POST", "/api/a/[id]")})

    def test_setting_names(self):
        self.assertEqual(write_docs.get_setting_names(FILES), ["KEY"])

    def test_items_need_a_real_file(self):
        items = [{"text": "a|b\nc", "file": "x.tsx"}, {"text": "no", "file": "fake.tsx"}, "junk",
                 {"text": "", "file": "x.tsx"}, {"text": "u", "file": ["x"]}]
        with contextlib.redirect_stdout(io.StringIO()):  # it prints what it removes
            kept = write_docs.keep_real_items(items, FILES)
        self.assertEqual(kept, [{"text": "a/b c", "file": "x.tsx"}])
        self.assertEqual(write_docs.keep_real_items(None, FILES), [])


class Readme(unittest.TestCase):
    def test_uses_the_right_commands(self):
        words = {"about": "hi", "features": [], "unfinished": [], "routes": []}
        text = write_docs.write_readme("p", {"scripts": {"dev": "a | b"}}, "yarn", [], [], {}, False, words)
        self.assertIn("yarn run dev", text)
        self.assertIn("2. Start the app", text)
        self.assertIn("a \\| b", text)
        self.assertNotIn("prisma", text)
