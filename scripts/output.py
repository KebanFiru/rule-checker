#!/usr/bin/env python3
"""Quiet output and cost record shared by every script (standard library only).
A script prints as before; `run(main)` captures it, writes all of it to <work>/logs/<script>.txt and shows at most 10 lines: the error and
warning counts, the first errors and warnings, the last lines. --verbose (or RULE_CHECK_VERBOSE=1) shows everything.
Each call is added to progress.json["cost"][step]: calls, characters shown, characters produced."""
import io, json, os, re, sys, tempfile
from contextlib import redirect_stdout
from pathlib import Path

LIMIT = 10
# commands whose output IS what has to be read next: the summary tells to open the file
CONTENT = {("search", ""), ("graph", "blocks"), ("graph", "query"), ("graph", "measure"), ("section_inventory", "scan"), ("section_inventory", "identity"),
           ("checks", "scan"), ("checks", "status"), ("matrix", "audit-plan"), ("matrix", "depth"), ("visual_inventory", "scan"), ("visual_inventory", "status"),
           ("param_check", "scan"), ("self_rules", "scan"), ("list_compare", ""), ("code_check", "trace"), ("code_check", "reverse")}
# lines that tell what to do next stay in the summary
ACTION = re.compile(r"Read batches|next Read batches|^\s*to judge:|section blocks to read|^self-audit")
ERRORS = re.compile(r"^\s*(?:ERROR|REJECTED|VERIFICATION FAILED|✗|!!)|:\s*REJECTED|Traceback")
WARNINGS = re.compile(r"\b(?:WARNING|NOTE)\b|^\s*GAP\b")
# workflow step of SKILL.md a script (or script + subcommand) belongs to
STEPS = {"env_check": "E", "extract": "0", "compact": "0", "doc_profile": "0", "prefixes": "0", "section_inventory identity": "0", "graph": "G",
         "section_inventory": "1", "checks": "C", "id_index": "2", "xref_check": "2", "param_check": "2", "plan_reads": "3", "search": "3",
         "matrix set-bulk": "3", "matrix status": "3", "matrix skeleton": "3", "self_rules": "4", "visual_inventory": "5", "docx_to_pdf": "5",
         "matrix audit-plan": "6b", "matrix audit-record": "6b", "matrix coverage": "7", "matrix verify": "7", "model_check": "model",
         "doc_diff": "model", "impact": "model", "code_index": "code-index", "code_check trace": "code-trace", "rc prep": "rc prep", "rc candidates": "rc candidates", "rc record": "rc record", "rc finish": "rc finish", "rc read": "rc read", "code_check reverse": "code-reverse",
         "code_check": "code-trace"}


def work_dir(argv):
    """The work folder of this call: --work, else a folder with progress.json on the way up from an argument, else ./work."""
    if "--work" in argv and argv.index("--work") + 1 < len(argv):
        return Path(argv[argv.index("--work") + 1])
    for a in argv:
        if a.startswith("-") or len(a) > 300:
            continue
        for d in list(Path(a).parents)[:3]:
            if str(d) != "." and (d / "progress.json").exists():
                return d
    return Path("work") if Path("work").is_dir() else None


def summary(lines, log, read=False):
    """At most LIMIT lines. `read`: the full output has to be read (content command or failure): the first line says which file."""
    if len(lines) <= LIMIT:
        return lines
    errors = [l for l in lines if ERRORS.search(l)]
    warnings = [l for l in lines if WARNINGS.search(l) and l not in errors]
    head = f"[{len(lines)} lines; errors {len(errors)}, warnings/notes {len(warnings)}; " + (f"READ {log} before going on]" if read else f"all: {log} (--verbose shows it)]")
    pick = errors[:4] + [l for l in lines if ACTION.search(l) and l not in errors][:2]
    pick += [l for l in warnings if l not in pick][:2]
    tail = [l for l in lines if l not in pick][-(LIMIT - 1 - len(pick)):]
    return [head] + pick + tail


def count(data, **more):
    """progress.json «tools»: every tool call that is known (script calls, file reads, image reads) and the characters read."""
    tools = data.setdefault("tools", {"script_calls": 0, "file_reads": 0, "image_reads": 0, "read_chars": 0, "sent_chars": 0})
    for k, v in more.items():
        tools[k] = tools.get(k, 0) + v


def note(work, **more):
    """count() on the progress file of a work folder (what a script cannot see itself: a file read, an image read, a part sent)."""
    path = Path(work) / "progress.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        count(data, **more)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def record(work, script, command, shown, full, read):
    path = Path(work) / "progress.json"
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return
    step = STEPS.get(f"{script} {command}") or STEPS.get(script) or "other"
    c = data.setdefault("cost", {}).setdefault(step, {})
    for k, v in (("calls", 1), ("printed_chars", shown), ("read_chars", shown + (full if read else 0)), ("output_chars", full)):
        c[k] = c.get(k, 0) + v          # read_chars: what the model has to take in = the summary, plus the log it was told to read
    count(data, script_calls=1, read_chars=shown + (full if read else 0))
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def run(main):
    script = Path(sys.argv[0]).stem
    verbose = "--verbose" in sys.argv or os.environ.get("RULE_CHECK_VERBOSE") == "1"
    sys.argv = [a for a in sys.argv if a != "--verbose"]
    command = sys.argv[1] if len(sys.argv) > 1 and re.fullmatch(r"[a-z][a-z-]+", sys.argv[1]) else ""          # a subcommand comes first
    argv = sys.argv[1:]
    buffer = io.StringIO()
    failed = False
    try:
        with redirect_stdout(buffer):
            main()
    except SystemExit as e:
        failed = e.code not in (0, None)
        raise
    finally:
        full = buffer.getvalue()
        lines = full.splitlines()
        work = work_dir(argv)
        logs = (work / "logs") if work and work.is_dir() else Path(tempfile.gettempdir()) / "rule-check-logs"
        log = logs / (f"{script}-{command}.txt" if command else f"{script}.txt")
        if len(lines) > LIMIT:
            try:
                logs.mkdir(parents=True, exist_ok=True)
                log.write_text(full, encoding="utf-8")
            except OSError:
                verbose = True
        must = failed or (script, command) in CONTENT
        out = full if verbose else "".join(l + "\n" for l in summary(lines, log, must))
        sys.stdout.write(out)
        try:
            if work and not os.environ.get("RULE_CHECK_INTERNAL"):
                record(work, script, command, len(out), len(full), must and not verbose and len(lines) > LIMIT)
        except OSError:
            pass          # a read-only work folder only loses the cost record
