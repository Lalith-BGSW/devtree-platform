"""Guards against 'UnboundLocalError: local variable referenced before assignment' caused by an import (or assignment of a module alias) made inside an
`if` / `try` branch of a function and used on another branch.  Found on a real project (Iveco B1: the USB tool used _gf on a path where the branch that
imported it had not run).  Scans backend/app and backend/tool."""
import ast, glob, os, sys
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
bad = []

def scope_nodes(fn):
    """every node of fn's own scope (does not descend into nested functions / lambdas / classes)."""
    stack = list(fn.body)
    while stack:
        n = stack.pop()
        yield n
        for c in ast.iter_child_nodes(n):
            if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
                stack.append(c)

def blocks_of(fn):
    """(block_owner_node, statement) pairs: which compound statement directly holds each statement."""
    out = []
    for n in [fn] + [x for x in scope_nodes(fn)]:
        for f in ("body", "orelse", "finalbody", "handlers"):
            seq = getattr(n, f, None)
            if isinstance(seq, list):
                out += [(n, st) for st in seq]
    return out

for path in glob.glob(os.path.join(ROOT, "app", "**", "*.py"), recursive=True) + glob.glob(os.path.join(ROOT, "tool", "*.py")):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        pairs = blocks_of(fn)
        imports = {}          # name -> [(owner block node, import node)]
        for owner, st in pairs:
            if isinstance(st, (ast.Import, ast.ImportFrom)):
                for a in st.names:
                    imports.setdefault((a.asname or a.name).split(".")[0], []).append((owner, st))
        for name, lst in imports.items():
            if any(owner is fn for owner, _ in lst):
                continue                                  # imported at the top of the function: always bound
            for u in [n for n in scope_nodes(fn) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load)]:
                if not any(any(t is u for t in ast.walk(owner)) and imp.lineno < u.lineno for owner, imp in lst):
                    bad.append(f"{os.path.relpath(path, ROOT)}:{u.lineno} {fn.name}(): '{name}' is only imported inside a branch that does not contain this use")
                    break
for b in bad: print("FAIL " + b)
print("FAIL conditional imports" if bad else "PASS no function uses a name that only one branch imports")
sys.exit(1 if bad else 0)
