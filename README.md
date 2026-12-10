# Agent usage ledger

English · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md)

I use this tool to catch mistakes that a daily total can hide, such as a task counter resetting at midnight. It checks each request against its task's running counters, then prints daily totals in UTC. The event format and sample data are synthetic.

## Run it

I tested the commands below with Python 3.9 and 3.14 on macOS. They use the standard library. Run them from the repository root.

```sh
python3 count_usage.py events.jsonl
```

The five lines in the input describe four distinct requests. Removing the duplicate and assigning each request to its UTC date gives these two rows.

```csv
date,input,cached,uncached,output,total
2040-04-15,18,6,12,4,22
2040-04-16,12,5,7,5,17
```

I keep those hand-calculated rows in `expected.csv`. This command compares the report with them.

```sh
python3 count_usage.py --check expected.csv events.jsonl
```

It prints `OK: 2 UTC days match expected.csv`. I can pass multiple inputs in one run. A filename ending in `.gz` selects gzip decompression. I describe the fields and arithmetic in [the accounting rules](accounting.md).

## Reproduce a counting error

```sh
python3 count_usage.py examples/midnight-reset.jsonl
```

The task used 8 input tokens before midnight and 2 after midnight. On the second request its lifetime counter says 2. The command exits with status 1 and identifies the field on line 2.

```text
error: examples/midnight-reset.jsonl:2: reset-02 cumulative.input: expected 10, got 2
```

The error goes to standard error. The program emits a daily table only after every request passes.

## Tests and limits

```sh
tests/run.sh
```

The offline tests use a POSIX shell and Python. I can set `PYTHON` to choose another interpreter.

I use this for complete task histories that fit in memory. The check can detect a reset or a missing sequence number. If both supplied counts agree on the same mistake, it can pass. I have only tested synthetic data.
