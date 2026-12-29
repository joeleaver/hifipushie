"""No module reads a global name it never binds. Such a read is a NameError waiting in a body no test runs (C419:
blockin.ruler read `store` without importing it, so gnm_controls(ruler="a,b") failed on every call). A split or a
deletion that leaves a name behind fails here too."""
import ast
import builtins
import gc
import symtable
from pathlib import Path

TESTS = Path(__file__).parent
SRC = TESTS.parent / "src" / "hifipushie"
# __conditional_annotations__: Python's own name in a module with annotated module-level names
ALWAYS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__spec__", "__package__", "__conditional_annotations__"}


def trees(folder: Path, having: str = ""):
    """(path, text, syntax tree) of each file whose text holds `having`, one at a time. No collector while it runs: a
    tree has no cycles, and the collections its million nodes set off cost ten times the parse."""
    was = gc.isenabled()
    gc.disable()
    try:
        for p in sorted(folder.glob("*.py")):
            if having in (text := p.read_text()):
                yield p, text, ast.parse(text)
    finally:
        if was:
            gc.enable()


def bound(tree: ast.Module) -> set:
    """Every name the module itself binds at its top level (also inside a top-level if / try / with / for)."""
    have = set(ALWAYS)
    for node in tree.body:
        for n in ast.walk(node) if isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)) else [node]:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                have |= {(a.asname or a.name).split(".")[0] for a in n.names}
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                have.add(n.name)
            elif isinstance(n, ast.Assign):
                have |= {x.id for t in n.targets for x in ast.walk(t) if isinstance(x, ast.Name)}
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and isinstance(n.target, ast.Name):
                have.add(n.target.id)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                have.add(n.id)
    nodes = list(ast.walk(tree))
    for n in nodes if any(isinstance(x, ast.Global) for x in nodes) else []:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):  # a function that assigns a global binds it too
            g = {x for s in ast.walk(n) if isinstance(s, ast.Global) for x in s.names}
            have |= {x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id in g}
    return have


def unbound(src: str, name: str = "<module>", tree: ast.Module | None = None) -> list:
    tree = tree or ast.parse(src)
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in tree.body):
        return []  # (a star import binds names this cannot see)
    have, missing = bound(tree), set()

    def walk(tb):
        for s in (tb.lookup(n) for n in tb.get_identifiers() if n not in have):
            if not s.is_referenced():
                continue
            if tb.get_type() == "module":
                if not s.is_assigned() and not s.is_imported():
                    missing.add(s.get_name())
            # symtable calls every table NAMED "top" module scope, so a function called top shows its locals as globals
            elif s.is_declared_global() or (s.is_global() and not s.is_local()):
                missing.add(s.get_name())
        for ch in tb.get_children():
            walk(ch)
    walk(symtable.symtable(src, name, "exec"))
    return sorted(missing)


def test_the_check_sees_a_name_read_but_never_bound():
    src = "import json\n\ndef f(x):\n    def g(y):\n        return store.load(y)\n    return json.dumps(g(x))\n"
    assert unbound(src) == ["store"]
    assert unbound("from . import store\n" + src) == []
    assert unbound("def top(mask):\n    cols = mask[1:]\n    return cols\n") == []  # (the function-called-top case)


def test_no_module_reads_a_name_it_never_binds():
    bad = {p.name: names for p, s, t in trees(SRC) if (names := unbound(s, p.name, t))}
    assert not bad, f"read as globals but never bound in their module: {bad}"


def test_no_test_file_reads_a_name_it_never_binds():
    """The tests too: most slow tests never run in the fast suite, so a name a move left behind in one is only found
    when someone runs it (test_exported_squint_matches_fit read likeness_render inside a nested function whose
    import the rewrite had not added; it is skipped without its environment, so nothing ever said)."""
    bad = {p.name: names for p, s, t in trees(TESTS) if (names := unbound(s, p.name, t))}
    assert not bad, f"read as globals but never bound in their test file: {bad}"


def test_no_function_deletes_a_name_it_never_binds():
    """`del name` of a local the function does not bind is an UnboundLocalError when the line runs (onemesh_head._carried
    imported retopo and ended with `del retopo`; a caller rewrite dropped the import and kept the del)."""
    bad = []
    for p, _, tree in trees(SRC, "del "):
        for f in ast.walk(tree):
            if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            dels = [x for x in ast.walk(f) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Del)]
            if not dels:
                continue
            a = f.args
            bound = {y.arg for y in a.args + a.kwonlyargs + a.posonlyargs + [z for z in (a.vararg, a.kwarg) if z]} | \
                {x.id for x in ast.walk(f) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)} | \
                {(al.asname or al.name).split(".")[0] for x in ast.walk(f) if isinstance(x, (ast.Import, ast.ImportFrom))
                 for al in x.names} | {g for x in ast.walk(f) if isinstance(x, ast.Global) for g in x.names}
            bad += [f"{p.name}:{d.lineno} del {d.id} in {f.name}" for d in dels if d.id not in bound]
    assert not bad, bad
