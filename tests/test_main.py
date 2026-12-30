"""Tests for main.py: the order of the steps, and stopping when the scan fails."""

import contextlib
import io
import sys
import unittest
from unittest import mock

import main


class Main(unittest.TestCase):
    def run_main(self, scan_result=None):
        """Run main() with fake steps. Returns the names of the steps that ran."""
        ran = []

        def fake(name, error=None):
            def step():
                ran.append(name)
                if error:
                    raise error
            return step

        screen = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")  # main() changes settings of the real one
        with mock.patch.object(main.scan, "main", fake("scan", scan_result)), \
                mock.patch.object(main.ask_ai, "main", fake("ask_ai")), \
                mock.patch.object(main.make_page, "main", fake("make_page")), \
                mock.patch.object(sys, "argv", ["main.py", "."]), contextlib.redirect_stdout(screen):
            try:
                main.main()
            except SystemExit:
                ran.append("stopped")
        return ran

    def test_runs_all_steps_in_order(self):
        self.assertEqual(self.run_main(), ["scan", "ask_ai", "make_page"])

    def test_stops_before_the_ai_when_the_scan_fails(self):
        self.assertEqual(self.run_main(SystemExit("scan failed")), ["scan", "stopped"])
