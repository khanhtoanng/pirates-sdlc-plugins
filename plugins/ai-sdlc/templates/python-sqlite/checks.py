"""Offline contract and behavior checks for the single-module booking service."""
import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier
from typing import get_type_hints
import unittest

from booking import reserve


class Contract(unittest.TestCase):
    def test_format(self):
        source = Path("booking.py").read_text()
        self.assertTrue(source.endswith("\n"))
        for line in source.splitlines():
            self.assertEqual(line, line.rstrip())
            self.assertNotIn("\t", line)
            self.assertLessEqual(len(line), 100)

    def test_types(self):
        self.assertEqual(get_type_hints(reserve),
                         {"database": str, "slot": str, "visitor": str, "return": str})

    def test_imports(self):
        allowed = {"contextlib", "sqlite3", "sys"}
        for node in ast.walk(ast.parse(Path("booking.py").read_text())):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertIn(node.module, allowed)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name, allowed)


class Booking(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = str(Path(temp.name) / "store.db")

    def test_conflict(self):
        self.assertEqual(reserve(self.database, "nine", "An"), "confirmed")
        self.assertEqual(reserve(self.database, "nine", "Binh"), "conflict")

    def test_missing_slot(self):
        reserve(self.database, "nine", "An")
        output = subprocess.check_output([sys.executable, "booking.py", self.database, "ten"], text=True)
        self.assertEqual(output.strip(), "available")

    def test_race_and_reload(self):
        start = Barrier(2, timeout=10)

        def submit(visitor):
            start.wait()
            return reserve(self.database, "nine", visitor), visitor

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(pool.map(submit, ["An", "Binh"]))
        self.assertCountEqual(results, ["confirmed", "conflict"])
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM bookings").fetchone(), (1,))
        reload = subprocess.check_output([sys.executable, "booking.py", self.database, "nine"], text=True)
        self.assertEqual(reload.strip(), results["confirmed"])
