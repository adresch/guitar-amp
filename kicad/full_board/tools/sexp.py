"""Minimal S-expression reader/writer for KiCad files."""
import re

class Sym(str):
    """Unquoted atom."""
    pass

_tok = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.S)

def parse(text):
    pos = 0; stack = [[]]
    while True:
        m = _tok.match(text, pos)
        if not m:
            break
        pos = m.end()
        lp, rp, q, a = m.groups()
        if lp: stack.append([])
        elif rp:
            x = stack.pop(); stack[-1].append(x)
        elif q is not None:
            stack[-1].append(q.replace('\\"', '"').replace('\\\\', '\\'))
        elif a is not None:
            stack[-1].append(Sym(a))
    return stack[0]

def dumps(x, ind=0):
    if isinstance(x, list):
        simple = all(not isinstance(e, list) for e in x)
        if simple:
            return "(" + " ".join(dumps(e) for e in x) + ")"
        out = "(" + " ".join(dumps(e) for e in x if not isinstance(e, list))
        for e in x:
            if isinstance(e, list):
                out += "\n" + "\t" * (ind + 1) + dumps(e, ind + 1)
        return out + "\n" + "\t" * ind + ")"
    if isinstance(x, Sym):
        return str(x)
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int, float)):
        s = f"{x:.4f}".rstrip("0").rstrip(".")
        return s if s not in ("-0", "") else "0"
    s = str(x).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + s + '"'

def find(x, key):
    return [e for e in x if isinstance(e, list) and e and e[0] == key]

def find1(x, key):
    r = find(x, key)
    return r[0] if r else None
