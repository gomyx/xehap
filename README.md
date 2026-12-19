# xehap

Small Python command for spf align across email addresses and headers, written so the output can be committed and diffed.

xehap - spf align for email addresses and headers, in Python


## Documentation

- [Usage guide](./USAGE.md): commands, flags and exit codes
- [Design notes](./DESIGN.md): scope and the decisions behind the output format
- [FAQ](./FAQ.md): common questions about spf align
- [Changelog](./CHANGELOG.md): what changed in each release
- [Examples](./EXAMPLES.md): sample inputs and the reports they produce
- [Releases](https://github.com/gomyx/xehap/releases) and [wiki](https://github.com/gomyx/xehap/wiki)

## Motivation

The short version: header lines must be folded under 998 characters. Also, internationalized addresses need SMTPUTF8 support end to end.

SPF alignment is the part of DMARC that compares two domains: the one in the visible `From` header and the one in the envelope sender, which ends up in the `Return-Path` header. An SPF pass on a different domain does not help the message. xehap reads saved header blocks and tells you, for each message, whether those two domains line up.

## Getting it

```sh
pip install git+https://github.com/gomyx/xehap
```

Single file, standard library only. Works on Python 3.10 or newer. Without installing, run the file from a checkout:

```sh
python3 src/main.py messages.txt
```

## Running it

```sh
python -m xehap sample.email
```

The input is a text file of header blocks. Messages are separated by a blank line, a header continues on the next line when that line starts with a space or tab, and only the headers matter. Messages are numbered from 1. Take this `messages.txt`:

```
From: Ann <ann@example.com>
Return-Path: <bounce@example.com>
Subject: strict

From: Bob <Bob@example.com>
Return-Path: <b@mail.example.com>

From: Doe, Jo <jo+news@example.com>
Return-Path: <x@other.org>

From: Zoë <zoe@bücher.example>
Return-Path: <>

From: carol@example.com
```

```sh
python3 src/main.py messages.txt
```

```
xehap [pass] address #1: SPF aligned (strict): example.com; syntax only, mailbox existence is not checked
xehap [note] address #2: the local part is case-sensitive by spec but almost never in practice
xehap [note] address #2: relaxed alignment only: mail.example.com and example.com share example.com, strict DMARC alignment fails
xehap [repair] address #3: display names with commas must be quoted
xehap [note] address #3: plus addressing (user+tag) is supported by many providers but not all
xehap [note] address #3: not aligned: Return-Path domain other.org does not match From domain example.com
xehap [repair] address #4: internationalized domain needs SMTPUTF8 end to end; punycode is xn--bcher-kva.example
xehap [pass] address #4: null sender (bounce message); alignment does not apply
xehap [note] address #5: no Return-Path header, so SPF alignment cannot be checked
```

A message can produce several lines, one for each finding, and a message with no findings gets one `pass` line. The exit status is 1.

Exit codes: 0 clean, 1 findings, 2 unreadable input.

## What it catches

| Label | Finding |
|---|---|
| `pass` | the domains of `From` and `Return-Path` are identical, or the sender is null (`<>`) |
| `note` | relaxed alignment only: the domains differ but share an organizational domain, so strict DMARC alignment fails |
| `note` | not aligned: the domains are unrelated |
| `note` | no `Return-Path` header, so nothing can be compared |
| `note` | plus addressing (user+tag) is supported by many providers but not all |
| `note` | the local part has upper-case letters: it is case-sensitive by spec but almost never in practice |
| `note` | an internationalized local part, which needs SMTPUTF8 support end to end |
| `repair` | an internationalized domain, which can be written in punycode |
| `repair` | a display name with a comma that is not quoted |
| `repair` | a header line longer than 998 characters, which `--write` folds |
| `note` | a `From` address that has no `@` or whose domain has no dot |

A valid syntax says nothing about whether the mailbox exists, and xehap does not look it up: it never touches the network.

### Organizational domains

Relaxed alignment compares the organizational domain, which xehap approximates without a public suffix list: the last two labels, or the last three when the second-to-last is `co`, `com`, `org`, `net`, `gov` or `ac` and the final label is two letters. So `mail.example.co.uk` and `example.co.uk` share `example.co.uk`, and `a.b.example.com` and `example.com` share `example.com`. Domains under other multi-label suffixes may be misjudged.

## Flags

| Option | Effect |
|---|---|
| `--write` | save a repaired copy as <input>.fixed |
| `-` | read from stdin |
| `--limit N` | inspect at most N addresss |
| `--fail-fast` | stop at the first finding |
| `--format ndjson` | one JSON object per finding |

### Writing a repaired copy

```sh
python3 src/main.py --write messages.txt
cat messages.txt.fixed
```

```
From: Ann <ann@example.com>
Return-Path: <bounce@example.com>
Subject: strict

From: Bob <Bob@example.com>
Return-Path: <b@mail.example.com>

From: "Doe, Jo" <jo+news@example.com>
Return-Path: <x@other.org>

From: Zoë <zoe@xn--bcher-kva.example>
Return-Path: <>

From: carol@example.com
```

`--write` quotes display names, converts internationalized domains to punycode, and folds header lines that are too long. Folded headers are put back into the file with a continuation line, and all other headers are rewritten as `Name: value` on one line. The input is never modified. With `-` the result goes to standard output after the report.

### Limiting, failing fast and JSON

`--limit N` looks at the first N messages. `--fail-fast` stops after the first message that has a finding, and still prints every finding of that message.

```sh
python3 src/main.py --format ndjson --limit 2 messages.txt
```

```
{"address": 1, "status": "pass", "note": "SPF aligned (strict): example.com; syntax only, mailbox existence is not checked"}
{"address": 2, "status": "note", "note": "the local part is case-sensitive by spec but almost never in practice"}
{"address": 2, "status": "note", "note": "relaxed alignment only: mail.example.com and example.com share example.com, strict DMARC alignment fails"}
```

## From code

```python
import sys
sys.path.insert(0, "src")
from main import run, inspect

code = run(["--format", "ndjson", "sample.email"])
raise SystemExit(code)

findings = inspect([("From", "ann@example.com"), ("Return-Path", "<b@other.org>")])
print(findings[0][1])
```

`inspect(headers)` takes a list of `(name, value)` pairs and returns `(status, note, fixed_header)` tuples. `run(argv)` returns the exit code and never calls `sys.exit`. Each flag is its own list item.

## In pipelines

Check one message at a time from a mail archive:

```sh
printf 'From: ann@example.com\nReturn-Path: <a@example.com>\n' | python3 src/main.py -
```

```
xehap [pass] address #1: SPF aligned (strict): example.com; syntax only, mailbox existence is not checked
```

The exit status is 0 here, so the command can gate a script. Use `--format ndjson` when another tool consumes the findings.

## Known gaps

Only the common dialects are covered; exotic ones are reported as unknown. SPF records themselves are not fetched or evaluated, so xehap judges alignment only and not whether SPF passed. Comments in addresses and group syntax are not parsed.

## Troubleshooting

**`usage: xehap FILE`.** No input was named. Give a path or `-`.

**`cannot read`.** The path is missing, a directory, or not UTF-8.

**Everything says no Return-Path.** The saved headers did not include it. Many mail clients drop it when saving; export the raw message from the server instead.

## Helping out

Patches with a fixture are easy to merge.

## Notes on email addresses and headers

Header lines must be folded under 998 characters. Internationalized addresses need SMTPUTF8 support end to end. A valid syntax says nothing about whether the mailbox exists. Plus addressing (user+tag) is supported by many providers but not all. The local part is case-sensitive by spec but almost never in practice. Display names with commas must be quoted.

## Tests

The tests are doctests in `src/main.py`:

```sh
python3 -m doctest src/main.py
```

No output means every example passed.

## Choices made

Output is ordered and reproducible. Strict by default, with flags to loosen. Flags only, no config file.

## History

- v0.1.0: initial tagged release.

## Scope

xehap only handles spf align for email addresses and headers. Anything outside that, such as converting formats or fixing unrelated problems, is left to other tools so the output stays small and predictable.
