#!/usr/bin/env python3
"""Step 0: which kind of document is the TARGET? (standard library only)

  doc_profile.py work/ex/target.txt [...] [--profile name[,name]] [-o work/profile.json]

Every profile is scored by its own signals (distinct headings and ID patterns count 3, distinct keywords 1). The best one is chosen when
it reaches MIN_SCORE and beats the next one by MARGIN; otherwise the default profile is used and the report says so. --profile (what the
user said) always wins; several names are merged.
"""
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from id_index import parse_lines, doc_stem
import profiles

MIN_SCORE, MARGIN = 8, 1.4


def lower(s):
    return s.replace("İ", "i").lower()


def score(lines, detect):
    """(score, [matched signals])."""
    heads = [lower(re.sub(r"^[\d.)#\s]+", "", t.strip())) for t in lines if len(t.strip()) <= 60]
    text = lower("\n".join(lines))
    total, hits = 0, []
    for rx in detect.get("headings", []):
        found = next((h for h in heads if re.search(rx, h, re.I)), None)
        if found:
            total += 3; hits.append(f"heading «{found[:30]}»")
    for rx in detect.get("ids", []):
        found = re.findall(rx, "\n".join(lines))
        if len(found) >= 2:
            total += 3; hits.append(f"IDs like {found[0]} ×{len(found)}")
    for rx in detect.get("keywords", []):
        m = re.search(r"(?<!\w)(?:" + rx + ")", text, re.I)
        if m:
            total += 1; hits.append(f"«{m.group(0)[:30]}»")
    return total, hits


def detect(files):
    lines = [t for f in files for _, t in parse_lines(f)]
    scores = {n: score(lines, profiles.load(n).get("detect", {})) for n in profiles.available()}
    ranked = sorted(((s, n) for n, (s, _) in scores.items() if n != profiles.DEFAULT), reverse=True)
    best, name = ranked[0] if ranked else (0, profiles.DEFAULT)
    second = ranked[1][0] if len(ranked) > 1 else 0
    table = {n: s for s, n in ranked}
    if best >= MIN_SCORE and best >= MARGIN * second:
        return [name], f"detected: score {best} (next {second}); signals: {', '.join(scores[name][1][:6])}", "detected", table
    why = f"best score {best} below {MIN_SCORE}" if best < MIN_SCORE else \
        f"unclear between {name} ({best}) and {ranked[1][1]} ({second})"
    return [profiles.DEFAULT], f"type uncertain ({why}): the default profile is used", "fallback", table


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("files", nargs="+"); ap.add_argument("--profile", action="append"); ap.add_argument("-o", "--out", default="work/profile.json")
    a = ap.parse_args()
    chosen, reason, source, table = detect(a.files)
    if a.profile:
        chosen = profiles.names(override=a.profile)
        for n in chosen:
            profiles.load(n)          # unknown names stop here
        reason, source = f"named by the user; automatic detection said: {reason}", "user"
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"profiles": chosen, "source": source, "reason": reason, "scores": table, "target": [doc_stem(f) for f in a.files]},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Profile(s): {', '.join(chosen)} ({reason})")
    print("Read reference/profiles/" + ", reference/profiles/".join(f"{n}.md" for n in chosen) + f" -> {out}")


if __name__ == "__main__":
    import output
    output.run(main)
