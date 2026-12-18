"""xehap: spf align.

Reads messages as header blocks separated by blank lines and checks whether
the envelope sender (Return-Path) aligns with the From address, plus a few
address and header traps.

>>> addr("Ann <ann@Example.com>")
'ann@example.com'
>>> org("mail.example.co.uk"), org("a.b.example.com")
('example.co.uk', 'example.com')
>>> inspect([("From", "ann@example.com"), ("Return-Path", "<bounce@example.com>")])[0][:2]
('pass', 'SPF aligned (strict): example.com; syntax only, mailbox existence is not checked')
>>> inspect([("From", "ann@example.com"), ("Return-Path", "<b@mail.example.com>")])[0][0]
'note'
>>> inspect([("From", "ann@example.com"), ("Return-Path", "<b@other.org>")])[0][1]
'not aligned: Return-Path domain other.org does not match From domain example.com'
>>> inspect([("From", "Doe, Jo <jo+x@example.com>"), ("Return-Path", "<>")])[0][2]
'From: "Doe, Jo" <jo+x@example.com>'
>>> run([])
2
"""
import json
import re
import sys

VERSION = "0.3.6"


def addr(v):
    m = re.search(r"<([^<>]*)>", v)
    a = (m.group(1) if m else v).strip()
    local, _, dom = a.rpartition("@")
    return "%s@%s" % (local, dom.lower()) if local else a


def org(domain):
    p = domain.lower().split(".")
    if len(p) >= 3 and p[-2] in ("co", "com", "org", "net", "gov", "ac") and len(p[-1]) == 2:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def fold(name, value):
    """Fold a header at spaces so no physical line exceeds 900 characters."""
    line, out = "%s: %s" % (name, value), []
    while len(line) > 900:
        cut = line.rfind(" ", 0, 900)
        out.append(line[:cut])
        line = " " + line[cut + 1:]
    return "\n".join(out + [line])


def inspect(headers):
    """Return [(status, note, fixed_header_text_or_None)] findings for one message."""
    h = {k.lower(): v for k, v in headers}
    res = []
    frm = h.get("from", "")
    if not frm:
        return [("note", "no From header", None)]
    a = addr(frm)
    local, _, dom = a.rpartition("@")
    if not local or "." not in dom:
        res.append(("note", "From address %r is not a valid mailbox" % a, None))
    name = re.match(r"\s*([^<\"]*?)\s*<", frm)
    if name and "," in name.group(1):
        res.append(("repair", "display names with commas must be quoted", 'From: "%s" <%s>' % (name.group(1), a)))
    if any(ord(c) > 127 for c in local):
        res.append(("note", "internationalized local part needs SMTPUTF8 support end to end", None))
    if any(ord(c) > 127 for c in dom):
        res.append(("repair", "internationalized domain needs SMTPUTF8 end to end; punycode is %s" % dom.encode("idna").decode(), "From: " + frm.replace(dom, dom.encode("idna").decode())))
    if "+" in local:
        res.append(("note", "plus addressing (user+tag) is supported by many providers but not all", None))
    if local != local.lower():
        res.append(("note", "the local part is case-sensitive by spec but almost never in practice", None))
    for k, v in headers:
        if len(k) + len(v) + 2 > 998:
            res.append(("repair", "header lines must be folded under 998 characters: %s is %d" % (k, len(k) + len(v) + 2), fold(k, v)))
    rp = h.get("return-path")
    if rp is None:
        res.append(("note", "no Return-Path header, so SPF alignment cannot be checked", None))
    elif addr(rp) in ("", "<>"):
        res.append(("pass", "null sender (bounce message); alignment does not apply", None))
    else:
        rdom = addr(rp).rpartition("@")[2]
        if rdom.lower() == dom.lower():
            pass
        elif org(rdom) == org(dom):
            res.append(("note", "relaxed alignment only: %s and %s share %s, strict DMARC alignment fails" % (rdom, dom, org(dom)), None))
        else:
            res.append(("note", "not aligned: Return-Path domain %s does not match From domain %s" % (rdom, dom), None))
    return res or [("pass", "SPF aligned (strict): %s; syntax only, mailbox existence is not checked" % dom.lower(), None)]


def parse(block):
    headers = []
    for line in block.split("\n"):
        if line[:1] in " \t" and headers:
            headers[-1][1] += " " + line.strip()
        elif ":" in line:
            k, _, v = line.partition(":")
            headers.append([k.strip(), v.strip()])
    return [tuple(x) for x in headers]


def run(argv):
    """Check the inputs named in argv and return an exit code."""
    limit, fail_fast, stdin, write, nd = None, False, False, False, False
    files, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--limit":
            i += 1
            if i >= len(argv) or not argv[i].isdigit() or int(argv[i]) < 1:
                print("xehap: --limit needs a positive integer", file=sys.stderr)
                return 2
            limit = int(argv[i])
        elif a == "--fail-fast":
            fail_fast = True
        elif a == "--write":
            write = True
        elif a == "-":
            stdin = True
        elif a == "--format":
            i += 1
            if i >= len(argv) or argv[i] != "ndjson":
                print("xehap: --format only supports ndjson", file=sys.stderr)
                return 2
            nd = True
        elif a.startswith("--"):
            print("xehap: unknown option " + a, file=sys.stderr)
            return 2
        else:
            files.append(a)
        i += 1
    if not files and not stdin:
        print("usage: xehap FILE", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if stdin else open(files[0], encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        print("xehap: cannot read " + ("stdin" if stdin else files[0]), file=sys.stderr)
        return 2
    blocks = [b for b in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()) if b.strip()]
    found, out = 0, []
    for n, block in enumerate(blocks[:limit], 1):
        hs = parse(block)
        res = inspect(hs)
        fixes = {r[2].split(":")[0].lower(): r[2] for r in res if r[2]}
        out.append("\n".join(fixes.get(k.lower(), "%s: %s" % (k, v)) for k, v in hs))
        for status, note, _ in res:
            found += status != "pass"
            print(json.dumps({"address": n, "status": status, "note": note}) if nd
                  else "xehap [%s] address #%d: %s" % (status, n, note))
        if fail_fast and any(r[0] != "pass" for r in res):
            break
    if write:
        data = "\n\n".join(out) + "\n"
        if stdin:
            sys.stdout.write(data)
        else:
            with open(files[0] + ".fixed", "w", encoding="utf-8") as f:
                f.write(data)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
