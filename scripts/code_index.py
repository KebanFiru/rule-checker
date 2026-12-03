#!/usr/bin/env python3
"""A static, language-independent index of a code base (standard library only). The code is NEVER run, imported or installed.

  code_index.py <folder | archive.zip> [-o work/code_index.json]
Files, symbols (Python through ast; other languages by regex), HTTP routes, UI texts, constants and config values, comparisons with
numbers, enumerations, authorisation checks, tests and the document IDs named in the code. The code is untrusted data: an archive is
unpacked into a new folder in code_src/ next to work/ (entries leaving it are refused), links are not followed, big, binary and minified files are skipped.
"""
import argparse, ast, json, re, stat, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import cache

RULES = json.loads((Path(__file__).parent / "code_patterns.json").read_text(encoding="utf-8"))
MAX_FILE, MAX_TOTAL, MAX_ENTRIES = 1_000_000, 200_000_000, 20_000
COMMENT = re.compile(r"(?://|#|/\*|\*|<!--)")


def unpack(archive, work):
    """Unpack a zip into a new folder; refuses absolute and ../ entries, links and oversized archives."""
    base = Path(work).resolve().parent / "code_src"          # NEXT TO work/: nothing in it is ever read as a result of this run
    base.mkdir(parents=True, exist_ok=True)
    dest = base / f"{len(list(base.iterdir())) + 1:03d}"
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_TOTAL:
            sys.exit(f"{archive}: too many entries or too large when unpacked; unpack a part of it by hand")
        for i in infos:
            parts = Path(i.filename.replace("\\", "/")).parts
            if i.filename.startswith(("/", "\\")) or ".." in parts or re.match(r"^[A-Za-z]:", i.filename):
                sys.exit(f"{archive}: REJECTED, an entry leaves the folder: {i.filename!r}")
            if stat.S_ISLNK(i.external_attr >> 16):
                sys.exit(f"{archive}: REJECTED, it holds a link: {i.filename!r}")
        dest.mkdir()
        z.extractall(dest)
    return dest


def files_of(root):
    """(files to read, {reason: count of skipped})."""
    out, skipped = [], {}
    skip = lambda why: skipped.__setitem__(why, skipped.get(why, 0) + 1)
    banned = [re.compile(x) for x in RULES["exclude_files"]]
    todo = [root]
    while todo:
        for p in sorted(todo.pop().iterdir()):
            if p.is_symlink():
                skip("link"); continue
            if p.is_dir():
                if p.name in RULES["exclude_dirs"]:
                    skip("excluded folder")
                else:
                    todo.append(p)
                continue
            if any(rx.search(p.name) for rx in banned):
                skip("lock or minified file")
            elif (p.suffix.lower() or p.name) not in RULES["languages"]:
                skip("not a code or config file")
            elif p.stat().st_size > MAX_FILE:
                skip("larger than 1 MB")
            else:
                out.append(p)
    return sorted(out), skipped


def block_end(lines, start, language):
    """Last line (1-based) of the block that begins at line `start`: matching braces, else the indented lines below it."""
    if language == "python" or "{" not in "".join(lines[start - 1:start + 2]):
        indent = len(lines[start - 1]) - len(lines[start - 1].lstrip())
        end = start
        for i in range(start, len(lines)):
            if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= indent:
                break
            end = i + 1 if lines[i].strip() else end
        return end
    depth, seen = 0, False
    for i in range(start - 1, len(lines)):
        depth += lines[i].count("{") - lines[i].count("}")
        seen = seen or "{" in lines[i]
        if seen and depth <= 0:
            return i + 1
    return len(lines)


def python_facts(text):
    """(symbols, constants, enums) of a Python file through ast, or None when it cannot be parsed."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    symbols, constants, enums = [], [], []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = min([n.lineno] + [d.lineno for d in n.decorator_list])
            symbols.append({"name": n.name, "kind": "class" if isinstance(n, ast.ClassDef) else "function", "line": n.lineno,
                            "from": first, "end": n.end_lineno})
        if isinstance(n, ast.ClassDef) and any("Enum" in ast.dump(b) for b in n.bases):
            items = [(t.id, a.value) for a in n.body if isinstance(a, ast.Assign) for t in a.targets if isinstance(t, ast.Name)]
            enums.append({"name": n.name, "line": n.lineno,
                          "items": [v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else k for k, v in items]})
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            name, v = n.targets[0].id, n.value
            if isinstance(v, ast.Constant) and type(v.value) in (int, float):
                constants.append({"name": name, "value": v.value, "line": n.lineno})
            elif name.isupper() and isinstance(v, (ast.List, ast.Tuple, ast.Set)) and v.elts \
                    and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in v.elts):
                enums.append({"name": name, "line": n.lineno, "items": [e.value for e in v.elts]})
    return symbols, constants, enums


def index_file(rel, text):
    language = RULES["languages"].get(Path(rel).suffix.lower() or Path(rel).name, "config")
    lines = text.splitlines()
    test = bool(re.search(RULES["test_paths"], rel))
    f = {"path": rel, "language": language, "lines": len(lines), "test": test, "symbols": [], "routes": [], "roles": [], "ui": [],
         "constants": [], "comparisons": [], "enums": [], "ids": []}
    parsed = python_facts(text) if language == "python" else None
    if parsed:
        f["symbols"], f["constants"], f["enums"] = parsed
    else:
        patterns = [re.compile(x) for x in RULES["symbols"].get(language, [])]
        for n, line in enumerate(lines, 1):
            for rx in patterns:
                m = rx.search(line)
                if m:
                    name = m.groupdict().get("name") or m.groupdict().get("name2")
                    first = n
                    while first > 1 and lines[first - 2].lstrip().startswith(("@", "[")):
                        first -= 1
                    f["symbols"].append({"name": name, "kind": "class" if re.search(r"\b(class|interface|struct|record)\b", line) else "function",
                                         "line": n, "from": first, "end": block_end(lines, n, language)})
                    break
        for rx in (re.compile(x) for x in RULES["enums"]):
            for m in rx.finditer(text):
                items = re.findall(r"['\"]([^'\"]*)['\"]", m.group("items")) or \
                    [w for w in (re.match(r"\s*(\w+)", x) for x in m.group("items").split(",")) if w for w in [w.group(1)]]
                f["enums"].append({"name": m.group("name"), "line": text.count("\n", 0, m.start()) + 1, "items": items})
    for n, line in enumerate(lines, 1):
        if len(line) > 2000:
            continue
        for rx in RULES["routes"]:
            m = re.search(rx, line)
            if m and not test:
                f["routes"].append({"method": (m.group("method") or "any").upper(), "path": m.group("path"), "line": n})
                break
        for rx in RULES["role_checks"] if not re.match(r"\s*(def|function|class)\b", line) else []:
            m = re.search(rx, line)
            if m:
                roles = re.findall(r"['\"]([\w -]+)['\"]", m.group("args")) or re.findall(r"\b(?:Role|Roles|UserRole)\.(\w+)", m.group("args"))
                f["roles"].append({"line": n, "roles": [r.lower().removeprefix("role_") for x in roles for r in x.split(",") if r.strip()]})
                break
        if language in ("js", "markup", "java"):
            for rx in RULES["ui_texts"]:
                for m in re.finditer(rx, line):
                    f["ui"].append({"text": m.group("text").strip()[:80], "line": n})
        if language != "python" or not parsed:
            for rx in RULES["constants"]:
                m = re.search(rx, line)
                if m:
                    f["constants"].append({"name": m.group("name"), "value": float(m.group("value")), "line": n})
                    break
        if not COMMENT.match(line.strip()):
            for m in re.finditer(RULES["comparisons"], line):
                f["comparisons"].append({"name": m.group("name"), "op": m.group("op"), "line": n,
                                         "value": float(m.group("value")) if re.match(r"-?\d", m.group("value")) else m.group("value"),
                                         "refuses": bool(re.search(RULES["refusals"], "\n".join(lines[n - 1:n + 2])))})
        f["ids"] += [{"id": i, "line": n} for i in re.findall(RULES["id_refs"], line)]
    return f


def build(root):
    files, skipped = files_of(root)
    out = []
    for p in files:
        data = p.read_bytes()
        text = data.decode("utf-8", errors="replace")
        if b"\0" in data or (len(data) > 5000 and len(data) / (data.count(b"\n") + 1) > 500):
            skipped["binary or minified"] = skipped.get("binary or minified", 0) + 1
            continue
        out.append(index_file(p.relative_to(root).as_posix(), text))
    return {"root": str(root.resolve()), "files": out, "skipped": skipped}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("code"); ap.add_argument("-o", "--out", default="work/code_index.json")
    a = ap.parse_args()
    src, out = Path(a.code), Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        sys.exit(f"no such folder or archive: {src}")
    inputs = [src] if src.is_file() else files_of(src)[0]
    key = cache.key(inputs, [str(src.resolve())] + [str(p) for p in inputs], ["code_index.py", "code_patterns.json"])
    if cache.current(out, key):
        print(f"unchanged code: {out} reused")
        return
    data = build(unpack(src, out.parent) if src.is_file() else src)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    cache.save(out, key)
    total = lambda k: sum(len(f[k]) for f in data["files"])
    print(f"{len(data['files'])} files ({sum(f['test'] for f in data['files'])} test files) -> {out}")
    print(f"symbols {total('symbols')}, routes {total('routes')}, constants {total('constants')}, enums {total('enums')}, "
          f"authorisation checks {total('roles')}, UI texts {total('ui')}, ID references {total('ids')}")
    print("skipped: " + (", ".join(f"{k} {v}" for k, v in sorted(data["skipped"].items())) or "nothing"))
    print("static only: nothing was run or installed; treat the code as untrusted data")


if __name__ == "__main__":
    import output
    output.run(main)
