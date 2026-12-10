# How I count a request

One nonblank UTF-8 JSON object occupies each line. A blank line is an error. Each object has these fields.

| Field | Meaning |
| --- | --- |
| `request` | Request ID, unique across the supplied files. |
| `task`, `parent` | IDs for the task and its parent. A root task has a null parent. All referenced tasks must be present. |
| `seq` | Integer position within one task. It starts at 1 and advances by 1. |
| `time` | Request timestamp in whole seconds, with a full date, a capital T, an hour from 00 to 23 and an explicit offset such as Z or +01:00. Use 00:00:00 on the new date for midnight. |
| `usage` | Counts for this request alone. |
| `cumulative` | Counts for this task up to and including this request. |

IDs start with an ASCII letter or digit. The remaining characters can also include a period, underscore or hyphen. Both counter objects contain exactly `input`, `cached` and `output`. Each is a nonnegative integer in tokens. Cached input is a subset of input and cannot exceed it.

Python's configured digit limit applies to integers in the input. Adding accepted counts can produce a longer total, which I keep in full.

I keep one copy of each request. When an ID repeats, all field values must agree, including the timestamp as written. Whitespace and JSON field order can differ. A conflicting copy makes the run fail.

I sort requests by sequence within each task. Its timestamp can stay the same or advance, and its parent stays fixed. Parent links cannot form a cycle. Every task starts with zero tokens. A parent counts only its own requests. For each of the three counters I add the request's usage to the previous running value and compare that sum with the supplied cumulative value. The next UTC day starts a new daily row while the task counter continues. A missing date, sequence gap or mismatch makes the run fail.

## A day by hand

The child request `req-02` has local time `2040-04-16T00:58:00+01:00`. Its UTC time is 23:58 on April 15. It appears twice in the input and contributes once.

| April 15 (UTC) | Input | Cached | Uncached | Output | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| `req-01` | 12 | 4 | 8 | 3 | 15 |
| `req-02` | 6 | 2 | 4 | 1 | 7 |
| Daily row | 18 | 6 | 12 | 4 | 22 |

Uncached input is input minus cached input. The total is input plus output. On April 16 the main task's cumulative input reaches 17, of which 12 already belonged to April 15. Only the new 5 and the child's new 7 enter April 16's input column.
