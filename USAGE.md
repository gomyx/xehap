# Using xehap

This usage guide shows how to run xehap on email addresses and headers, from a one-off spf align check to a step in a CI job.

```sh
python -m xehap sample.email
```

From code:

```python
from main import run

code = run(["--format ndjson", "sample.email"])
raise SystemExit(code)
```

Exit codes: 0 clean, 1 findings, 2 unreadable input.

## Flags

| Option | Effect |
|---|---|
| `--write` | save a repaired copy as <input>.fixed |
| `-` | read from stdin |
| `--limit N` | inspect at most N addresss |
| `--fail-fast` | stop at the first finding |
