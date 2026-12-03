#!/usr/bin/env python3
"""Element-by-element comparison of a set the reference enumerates with the target's list (standard library only).

  list_compare.py --ref "passport; transcript; photo" --target "Passport; two photos" [--alias "photo=two photos"]
  -> referans [..] / hedef [..] / eksik [..] / fazla [..]     (exit 1 when something is missing or extra)
Items match when their words are equal ignoring case, punctuation, articles and a plural s; anything else needs an alias, which the
report shows. Used by checks.py (check "lists"), which also verifies that every item occurs at the cited place.
"""
import argparse, re, sys

ARTICLES = {"a", "an", "the", "bir", "and", "ve"}


def key(item):
    words = re.findall(r"\w+", str(item).replace("İ", "i").lower())
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words if w not in ARTICLES)


def compare(ref, target, aliases=None):
    """{ref, target, missing, extra}: aliases maps a reference item to the target item that means the same."""
    alias = {key(a): key(b) for a, b in (aliases or {}).items()}
    have = {key(t) for t in target}
    used = {alias.get(key(r), key(r)) for r in ref}
    return {"ref": list(ref), "target": list(target), "missing": [r for r in ref if alias.get(key(r), key(r)) not in have],
            "extra": [t for t in target if key(t) not in used]}


def line(r, aliases=None):
    show = lambda xs: "[" + ", ".join(map(str, xs)) + "]"
    text = f"referans {show(r['ref'])} / hedef {show(r['target'])} / eksik {show(r['missing'])} / fazla {show(r['extra'])}"
    return text + (" (eşdeğer sayılan: " + ", ".join(f"{a} = {b}" for a, b in aliases.items()) + ")" if aliases else "")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--ref", required=True); ap.add_argument("--target", required=True); ap.add_argument("--alias", action="append", default=[])
    a = ap.parse_args()
    split = lambda s: [x.strip() for x in s.split(";") if x.strip()]
    aliases = dict(x.split("=", 1) for x in a.alias)
    r = compare(split(a.ref), split(a.target), aliases)
    print(line(r, aliases))
    sys.exit(1 if r["missing"] or r["extra"] else 0)


if __name__ == "__main__":
    import output
    output.run(main)
