import csv
import gzip
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EVENTS = ROOT / "events.jsonl"
EXPECTED = ROOT / "expected.csv"
HEADER = ["date", "input", "cached", "uncached", "output", "total"]


def event(request, task, seq, time, usage, cumulative, parent=None):
    fields = ("input", "cached", "output")
    return {
        "request": request, "task": task, "parent": parent,
        "seq": seq, "time": time,
        "usage": dict(zip(fields, usage)),
        "cumulative": dict(zip(fields, cumulative)),
    }


class LedgerTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="ledger test ")
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name).resolve()

    def run_cli(self, *args, stdout=subprocess.PIPE, env=None):
        return subprocess.run(
            [sys.executable, str(ROOT / "count_usage.py"), *map(str, args)],
            cwd=self.dir, stdout=stdout, stderr=subprocess.PIPE, env=env,
            text=True, timeout=10,
        )

    def write_events(self, *rows):
        path = self.dir / "piece.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def report(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return list(csv.reader(io.StringIO(result.stdout)))

    def rejected(self, *args):
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.strip(), "missing diagnostic")
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr.lower()

    def expected_rows(self):
        with EXPECTED.open(encoding="utf-8", newline="") as stream:
            return list(csv.reader(stream))

    def test_worked_report(self):
        self.assertEqual(self.report(EVENTS), self.expected_rows())
        result = self.run_cli("--check", EXPECTED, EVENTS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"OK: 2 UTC days match {EXPECTED}\n")

    def test_gzip_and_overlapping_files(self):
        compressed = self.dir / "copy.jsonl.gz"
        with gzip.open(compressed, "wb") as stream:
            stream.write(EVENTS.read_bytes())
        self.assertEqual(self.report(compressed), self.expected_rows())
        self.assertEqual(self.report(compressed, EVENTS), self.expected_rows())

    def test_truncated_gzip(self):
        broken = self.dir / "truncated.jsonl.gz"
        broken.write_bytes(gzip.compress(EVENTS.read_bytes())[:-4])
        self.assertIn(broken.name, self.rejected(EVENTS, broken))

    def test_gzip_filename_without_stem(self):
        path = self.dir / ".gz"
        path.write_bytes(gzip.compress(EVENTS.read_bytes()))
        self.assertEqual(self.report(path), self.expected_rows())

    def test_deep_json(self):
        path = self.dir / "nested.jsonl"
        path.write_bytes(EVENTS.read_bytes() + b"[" * 2500 + b"0" + b"]" * 2500)
        self.assertIn("nested.jsonl:6:", self.rejected(path))

    def test_hour_outside_clock_range(self):
        row = event("r1", "one", 1, "2040-04-15T24:00:00Z", (0, 0, 0), (0, 0, 0))
        self.assertIn("piece.jsonl:1:", self.rejected(self.write_events(row)))

    def test_total_one_digit_longer_than_inputs(self):
        digits = 640
        usage = (10 ** digits - 1, 0, 1)
        row = event("r1", "one", 1, "2040-04-15T00:00:00Z", usage, usage)
        path = self.write_events(row)
        count = "9" * digits
        total = "1" + "0" * digits
        reference = self.dir / "large.csv"
        reference.write_text(",".join(HEADER) + f"\n2040-04-15,{count},0,{count},1,{total}\n",
                             encoding="utf-8")
        # Exercise the boundary with the smallest configurable integer digit limit.
        env = dict(os.environ, PYTHONINTMAXSTRDIGITS=str(digits))
        result = self.run_cli(path, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, reference.read_text(encoding="utf-8"))
        result = self.run_cli("--check", reference, path, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        next_row = event("r2", "one", 2, row["time"], (1, 0, 0), usage)
        result = self.run_cli(self.write_events(row, next_row), env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn(f"cumulative.input: expected {total}, got {count}", result.stderr)

    def test_closed_output_pipe(self):
        read_end, write_end = os.pipe()
        os.close(read_end)
        with os.fdopen(write_end, "wb") as pipe:
            result = self.run_cli(EVENTS, stdout=pipe)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("error:"), result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)

    def test_closed_stdout_descriptor(self):
        result = subprocess.run(
            ["sh", "-c", 'exec "$@" >&-', "sh", sys.executable, str(ROOT / "count_usage.py"), str(EVENTS)],
            cwd=self.dir, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "error: standard output is closed\n")

    def test_file_and_argument_errors(self):
        path = self.dir / "odd ' name [1].jsonl"
        self.assertIn(path.name, self.rejected(path))
        for content in (b"", b"\n", b"\xff"):
            path.write_bytes(content)
            self.rejected(path)
        self.rejected("--check", path, EVENTS)
        path.write_bytes(EVENTS.read_bytes())
        self.assertEqual(self.report(path), self.expected_rows())
        self.assertEqual(self.run_cli().returncode, 2)

    def test_counter_boundaries(self):
        row = event("r1", "one", 1, "2040-04-15T00:00:00Z", (0, 0, 0), (0, 0, 0))
        self.assertEqual(self.report(self.write_events(row))[1],
                         ["2040-04-15", "0", "0", "0", "0", "0"])
        for field, value in (("output", -1), ("input", False), ("cached", 1)):
            row["usage"][field] = value
            self.assertIn("usage.", self.rejected(self.write_events(row)))
            row["usage"][field] = 0

    def test_reordered_parent_child_and_utc_rollover(self):
        first = event("r1", "outer", 1, "2040-02-01T23:56:00Z", (6, 2, 1), (6, 2, 1))
        child = event("r2", "inner", 1, "2040-02-02T01:58:00+02:00", (3, 0, 2),
                      (3, 0, 2), parent="outer")
        last = event("r3", "outer", 2, "2040-02-02T00:02:00Z", (5, 1, 0), (11, 3, 1))
        self.assertEqual(self.report(self.write_events(last, child, first, first)), [
            HEADER, ["2040-02-01", "9", "2", "7", "3", "12"],
            ["2040-02-02", "5", "1", "4", "0", "5"],
        ])

    def test_conflicting_request(self):
        first = event("shared", "one", 1, "2040-02-01T00:00:00Z", (2, 1, 0), (2, 1, 0))
        self.rejected(self.write_events(first, dict(first, task="two")))

    def test_missing_time(self):
        row = event("r1", "one", 1, "2040-02-01T00:00:00Z", (1, 0, 0), (1, 0, 0))
        del row["time"]
        self.rejected(self.write_events(row))

    def test_missing_timezone(self):
        row = event("r1", "one", 1, "2040-02-01T00:00:00", (1, 0, 0), (1, 0, 0))
        self.assertIn("offset", self.rejected(self.write_events(row)))

    def test_sequence_gap(self):
        first = event("r1", "one", 1, "2040-02-01T00:00:00Z", (2, 1, 0), (2, 1, 0))
        third = event("r3", "one", 3, "2040-02-01T00:02:00Z", (1, 0, 0), (3, 1, 0))
        self.assertIn("expected seq 2", self.rejected(self.write_events(first, third)))

    def test_reset_fixture(self):
        message = self.rejected(ROOT / "examples" / "midnight-reset.jsonl")
        self.assertIn("cumulative.input: expected 10, got 2", message)

    def test_incorrect_expected_report(self):
        rows = self.expected_rows()
        rows[1][-1] = str(int(rows[1][-1]) + 1)
        path = self.dir / "changed.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(rows)
        self.rejected("--check", path, EVENTS)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LedgerTests)
    result = unittest.TestResult()
    suite.run(result)
    for test, details in result.failures + result.errors:
        print(f"{test.id()}\n{details}", file=sys.stderr)
    failures = len(result.failures) + len(result.errors)
    print(f"{result.testsRun - failures} passed, {failures} failed")
    sys.exit(0 if result.wasSuccessful() else 1)
