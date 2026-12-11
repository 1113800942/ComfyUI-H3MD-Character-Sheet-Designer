"""0.17 regression check: with every slot left at its default, the whole graph of every test sheet must be the same as
the previous release (every node, every input) - 0.17 changes how models are found, not what is drawn.
    python tools/graph_equal.py            -> builds 19 sheets with the main branch (previous release) and this tree
Nothing runs on the GPU: the graphs are only built (the scenarios of tools/graph_compare.py)."""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = os.path.join(os.path.dirname(HERE), "_main_wt")
sys.path.insert(0, os.path.join(HERE, "tools"))
import graph_compare as GC  # noqa: E402


def full(graph):
    """The whole graph, with the two things that must differ made equal: the folder the package sits in (library
    pictures) and the version number written into the sheet's settings / report."""
    import re
    from csd.version import VERSION
    text = json.dumps(graph, sort_keys=True, default=str)
    # the package folder, however deeply the path is escaped (it also sits inside JSON strings of node inputs)
    text = re.sub(r"[A-Za-z]:(?:\\\\+|/)(?:[^\"']*?)(?:_main_wt|ComfyUI-H3MD-Character-Sheet-Designer)(?=\\\\|/)", "<ROOT>", text)
    # the version only where it is written as a version (node ids such as .0.16.12 stay untouched)
    for pat in (f"v{VERSION}", f'\\"version\\": \\"{VERSION}\\"', f'"version": "{VERSION}"'):
        text = text.replace(pat, pat.replace(VERSION, "<VERSION>"))
    return json.loads(text)


def run(root):
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "dump", root], capture_output=True,
                       text=True, encoding="utf-8")
    line = next((l for l in p.stdout.splitlines() if l.startswith("@@JSON@@")), None)
    if line is None:
        print(p.stdout[-3000:], p.stderr[-3000:])
        raise SystemExit(f"FAIL: no result from {root}")
    return json.loads(line[8:])


def _why(a, b):
    """The first inputs that differ between two versions of one node, short."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return f"{str(a)[:80]} -> {str(b)[:80]}"
    out = []
    for k in sorted(set(a.get("inputs", {})) | set(b.get("inputs", {}))):
        x, y = a.get("inputs", {}).get(k), b.get("inputs", {}).get(k)
        if x != y:
            xs, ys = str(x), str(y)
            i = next((j for j in range(min(len(xs), len(ys))) if xs[j] != ys[j]), min(len(xs), len(ys)))
            out.append(f"{a.get('class_type')}.{k}: ...{xs[max(0, i - 40):i + 60]} -> ...{ys[max(0, i - 40):i + 60]}")
    return " | ".join(out) or f"{a.get('class_type')} -> {b.get('class_type')}"


def main():
    old, new = run(MAIN), run(HERE)
    fails = []
    for k in old:
        if old[k] != new.get(k):
            a, b = old[k], new.get(k)
            if isinstance(a, dict) and isinstance(b, dict) and "error" not in a and "error" not in b:
                diff = [n for n in set(a) | set(b) if a.get(n) != b.get(n)]
                fails.append(f"{k}: {len(diff)} nodes differ: " + "; ".join(_why(a.get(n), b.get(n)) for n in diff[:3]))
            else:
                fails.append(f"{k}: {str(a)[:200]} -> {str(b)[:200]}")
    n_nodes = sum(len(v) for v in new.values() if isinstance(v, dict) and "error" not in v)
    errs = [k for k, v in new.items() if isinstance(v, dict) and "error" in v]
    for f in fails:
        print("[FAIL]", f)
    print(f"{'PASS' if not fails else 'FAIL'}: {len(old)} sheets, {n_nodes} graph nodes compared, {len(fails)} differ"
          + (f" (both versions stop the same way on: {', '.join(errs)})" if errs else ""))
    return 1 if fails else 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "dump":
        GC.summarise = full
        GC.dump(sys.argv[2])
    else:
        sys.exit(main())
