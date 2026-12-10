"""Reconcile synthetic request counters and write a daily UTC ledger."""

import argparse
import csv
import gzip
import json
import re
import sys
import zlib
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


COUNTERS = ("input", "cached", "output")
FIELDS = {"request", "task", "parent", "seq", "time", "usage", "cumulative"}
HEADER = ("date", "input", "cached", "uncached", "output", "total")
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def validate(row):
    if not isinstance(row, dict):
        raise ValueError("expected an event object")
    if row.keys() != FIELDS:
        missing = sorted(FIELDS - row.keys())
        extra = sorted(row.keys() - FIELDS)
        raise ValueError(f"invalid fields (missing={missing}, extra={extra})")
    for key in ("request", "task", "parent"):
        value = row[key]
        if key == "parent" and value is None:
            continue
        if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
            raise ValueError(f"invalid {key} identifier")
    if type(row["seq"]) is not int or row["seq"] < 1:
        raise ValueError("seq must be a positive integer")
    for group in ("usage", "cumulative"):
        counts = row[group]
        if not isinstance(counts, dict) or counts.keys() != set(COUNTERS):
            raise ValueError(f"{group} needs input, cached and output")
        for key in COUNTERS:
            if type(counts[key]) is not int or counts[key] < 0:
                raise ValueError(f"{group}.{key} must be a nonnegative integer")
        if counts["cached"] > counts["input"]:
            raise ValueError(f"{group}.cached exceeds {group}.input")
    stamp = row["time"]
    if not isinstance(stamp, str) or not TIMESTAMP.fullmatch(stamp):
        raise ValueError("time needs a full date, a clock time (hours 00-23) and a UTC offset")
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc)


def read_tasks(paths):
    requests = {}
    tasks = defaultdict(list)
    for path in paths:
        opener = gzip.open if path.name.endswith(".gz") else open
        try:
            with opener(path, "rt", encoding="utf-8") as lines:
                for number, line in enumerate(lines, 1):
                    where = f"{path}:{number}"
                    try:
                        row = json.loads(line, object_pairs_hook=unique_keys)
                        stamp = validate(row)
                    except RecursionError as exc:
                        raise ValueError(f"{where}: JSON nesting is too deep") from exc
                    except (ValueError, OverflowError) as exc:
                        raise ValueError(f"{where}: {exc}") from exc
                    request = row["request"]
                    if request in requests:
                        first, origin = requests[request]
                        if row != first:
                            raise ValueError(f"{where}: conflicting request {request} (first at {origin})")
                        continue
                    requests[request] = (row, where)
                    tasks[row["task"]].append((row, stamp, where))
        except (OSError, EOFError, UnicodeError, zlib.error) as exc:
            raise ValueError(f"{path}: cannot read input: {exc}") from exc
    if not tasks:
        raise ValueError("no events in input")
    return tasks


def check_parents(parents):
    checked = set()
    for task in parents:
        chain = set()
        while task is not None and task not in checked:
            if task in chain:
                raise ValueError(f"parent cycle at task {task}")
            if task not in parents:
                raise ValueError(f"missing parent task {task}")
            chain.add(task)
            task = parents[task]
        checked.update(chain)


def daily_rows(tasks):
    daily = defaultdict(lambda: dict.fromkeys(COUNTERS, 0))
    parents = {}
    for task, entries in tasks.items():
        running = dict.fromkeys(COUNTERS, 0)
        entries.sort(key=lambda entry: entry[0]["seq"])
        parents[task] = entries[0][0]["parent"]
        previous = None
        for seq, (row, stamp, where) in enumerate(entries, 1):
            if row["seq"] != seq:
                raise ValueError(f"{where}: task {task} expected seq {seq}, got {row['seq']}")
            if row["parent"] != parents[task]:
                raise ValueError(f"{where}: task {task} changed parent")
            if previous is not None and stamp < previous:
                raise ValueError(f"{where}: time went backwards in task {task}")
            previous = stamp
            bucket = daily[stamp.date()]
            for key in COUNTERS:
                running[key] += row["usage"][key]
                reported = row["cumulative"][key]
                if reported != running[key]:
                    raise ValueError(
                        f"{where}: {row['request']} cumulative.{key}: "
                        f"expected {Decimal(running[key])}, got {reported}"
                    )
                bucket[key] += row["usage"][key]
    check_parents(parents)
    rows = [HEADER]
    for day, counts in sorted(daily.items()):
        inputs, cached, outputs = (counts[key] for key in COUNTERS)
        amounts = (inputs, cached, inputs - cached, outputs, inputs + outputs)
        # A sum may need more digits than Python allows int-to-string conversion to emit.
        rows.append((day.isoformat(), *(str(Decimal(value)) for value in amounts)))
    return rows


def compare(rows, expected):
    with expected.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        for number, row in enumerate(rows, 1):
            reference = next(reader, None)
            actual = list(row)
            if actual != reference:
                raise ValueError(f"{expected}: row {number}: expected {reference!r}, computed {actual!r}")
        if next(reader, None) is not None:
            raise ValueError(f"{expected}: unexpected extra row {len(rows) + 1}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="+", help="JSONL or .gz inputs")
    parser.add_argument("--check", type=Path, metavar="CSV", help="compare the ledger with a reference CSV")
    args = parser.parse_args()
    rows = daily_rows(read_tasks(args.inputs))
    if args.check is not None:
        compare(rows, args.check)
        print(f"OK: {len(rows) - 1} UTC days match {args.check}")
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    if sys.stdout is None:
        sys.exit("error: standard output is closed")
    try:
        # Closing stdout here also catches failures from buffered writes.
        with sys.stdout:
            main()
    except (ValueError, OSError, csv.Error) as exc:
        sys.exit(f"error: {exc}")
