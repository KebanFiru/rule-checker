#!/usr/bin/env python3
"""Document-type profiles (standard library only). A profile is reference/profiles/<name>.md; its first ```json block holds the data the
scripts use: detection signals, ID patterns, units, concepts, visual kinds, self-rule prefixes, term lists and extra checks. No script
names a profile: they take the data of whatever is selected in work/profile.json (written by doc_profile.py), several profiles are merged.
"""
import json, re
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "reference" / "profiles"
DEFAULT = "generic"


def available():
    return sorted(p.stem for p in DIR.glob("*.md"))


def load(name):
    p = DIR / f"{name}.md"
    if not p.exists():
        raise SystemExit(f"unknown profile {name!r}; available: {', '.join(available())}")
    m = re.search(r"^```json\n(.*?)^```", p.read_text(encoding="utf-8"), re.S | re.M)
    if not m:
        raise SystemExit(f"profile {name}: no ```json data block")
    return json.loads(m.group(1))


def selection(work):
    """The content of work/profile.json, or None."""
    p = Path(work) / "profile.json" if work is not None else None
    return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None


def names(work=None, override=None):
    """Selected profile names: the command line first, else work/profile.json, else the default."""
    if override:
        return [n.strip() for item in ([override] if isinstance(override, str) else override) for n in item.split(",") if n.strip()]
    data = selection(work)
    return list(data["profiles"]) if data else [DEFAULT]


def merged(selected):
    """Union of the data of the selected profiles."""
    out = {"names": list(selected), "patterns": [], "units": [], "concepts": {}, "visual": {"kinds": [], "captions": [], "image_default": ""},
           "self_rules": {"known_prefixes": [], "titles": []}, "groups": [], "member_headings": [], "vague": [], "attribution": [], "checks": [],
           "graph": {"node_types": [], "edge_types": [], "actor_headings": [], "actor_types": [], "id_types": {}}}
    for name in selected:
        d = load(name)
        have = {p["name"] for p in out["patterns"]}
        out["patterns"] += [p for p in d.get("patterns", []) if p["name"] not in have]
        out["units"] += [u for u in d.get("units", []) if u not in out["units"]]
        for k, v in d.get("concepts", {}).items():
            out["concepts"][k] = sorted(set(out["concepts"].get(k, [])) | set(v))
        vis = d.get("visual", {})
        out["visual"]["kinds"] += [k for k in vis.get("kinds", []) if k not in out["visual"]["kinds"]]
        if vis.get("captions"): out["visual"]["captions"].append(vis["captions"])
        out["visual"]["image_default"] = out["visual"]["image_default"] or vis.get("image_default", "")
        for key in ("known_prefixes", "titles"):
            out["self_rules"][key] += [x for x in d.get("self_rules", {}).get(key, []) if x not in out["self_rules"][key]]
        for key in ("groups", "member_headings", "vague", "attribution"):
            out[key] += [x for x in d.get(key, []) if x not in out[key]]
        graph = d.get("graph", {})
        for key in ("node_types", "edge_types", "actor_headings", "actor_types"):
            out["graph"][key] += [x for x in graph.get(key, []) if x not in out["graph"][key]]
        out["graph"]["id_types"].update(graph.get("id_types", {}))
        out["checks"] += [{**c, "profile": name} for c in d.get("checks", []) if c["name"] not in {x["name"] for x in out["checks"]}]
    return out


def active(work=None, override=None):
    return merged(names(work, override))
