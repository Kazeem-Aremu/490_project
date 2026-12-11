"""Static checks on a submission. NOTHING HERE RUNS STUDENT CODE.

ast.parse only reads the program's text into a syntax tree (the same step an editor's syntax
highlighter does); no statement in the program is executed, imported or compiled to run.

  * compile status: does Python's grammar accept the program (SyntaxError / IndentationError)?
  * prohibited actions: imports outside the allow-list, and calls such as open() or eval()
  * static requirement rules from the assignment config (e.g. "no lists", "no loops")
  * comment-line count (the router's optional MISSING_COMMENTS warning)
"""
import ast

DEFAULT_ALLOWED_IMPORTS = {"math", "random", "string", "decimal", "fractions", "statistics"}
PROHIBITED_CALLS = {"open", "exec", "eval", "compile", "__import__", "breakpoint", "globals", "locals",
                    "getattr", "setattr", "delattr", "vars"}

# forbid vocabulary for static rules -> (AST node types, builtin call names), plus a plain description
FORBID = {
    "list": ((ast.List,), {"list"}, "a list"),
    "dict": ((ast.Dict,), {"dict"}, "a dictionary"),
    "set": ((ast.Set,), {"set", "frozenset"}, "a set"),
    "tuple_call": ((), {"tuple"}, "a tuple"),
    "comprehension": ((ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp), set(), "a comprehension"),
    "loop": ((ast.For, ast.While, ast.AsyncFor), set(), "a loop"),
}


def parse(code):
    """(tree, None) or (None, {"type", "message", "line"})."""
    try:
        return ast.parse(code), None
    except SyntaxError as e:  # IndentationError and TabError are SyntaxErrors too
        return None, {"type": type(e).__name__, "message": str(e.msg), "line": e.lineno}


def prohibited(tree, allowed_imports=None):
    """Names of prohibited imports/calls found in the tree (empty list means none)."""
    allowed = set(allowed_imports) if allowed_imports is not None else DEFAULT_ALLOWED_IMPORTS
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [f"import {a.name}" for a in node.names if a.name.split(".")[0] not in allowed]
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in allowed or node.level:
                found.append(f"from {node.module or '.'} import")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in PROHIBITED_CALLS:
            found.append(f"{node.func.id}()")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr.endswith("__"):
            found.append(f".{node.attr}")
    return sorted(set(found))


def rule_violations(tree, forbid):
    """Plain descriptions of the forbidden constructs found ("a list", "sum()")."""
    found = []
    for item in forbid:
        if item.startswith("call:"):
            name = item[5:]
            if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name for n in ast.walk(tree)):
                found.append(f"{name}()")
            continue
        nodes, calls, label = FORBID[item]
        for n in ast.walk(tree):
            if (nodes and isinstance(n, nodes)) or (
                    calls and isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in calls):
                found.append(label)
                break
    return found


def comment_lines(code):
    return sum(1 for line in code.splitlines() if line.strip().startswith("#"))
