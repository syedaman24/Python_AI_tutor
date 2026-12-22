"""Run student snippets in a constrained, disposable Python subprocess."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from explainer.preprocess import clean_code

MAX_STEPS = 1000
TIMEOUT_SECONDS = 5
SAFE_IMPORTS = {"math", "random", "copy", "collections", "itertools"}
SAFE_MODULE_ATTRIBUTES = {
    "math": {"ceil", "floor", "sqrt", "sin", "cos", "tan", "pi", "e", "factorial"},
    "random": {"randint", "randrange", "choice", "choices", "shuffle", "seed"},
    "copy": {"copy", "deepcopy"},
    "collections": {"Counter", "defaultdict", "deque"},
    "itertools": {"chain", "count", "cycle", "islice", "product", "repeat"},
}
SAFE_VALUE_METHODS = {
    "append", "clear", "copy", "count", "extend", "index", "insert", "items",
    "keys", "pop", "remove", "reverse", "sort", "values", "capitalize",
    "endswith", "find", "lower", "replace", "split", "startswith", "strip",
    "upper", "join",
}


def _sandbox_check(code):
    """Reject syntax and obvious resource bombs before starting the subprocess."""
    import ast
    try:
        tree = ast.parse(code, filename="<student>")
    except SyntaxError as exc:
        return f"Syntax error on line {exc.lineno}: {exc.msg}"
    denied = (
        ast.ClassDef, ast.With, ast.AsyncWith, ast.AsyncFunctionDef, ast.Lambda,
        ast.GeneratorExp, ast.Yield, ast.YieldFrom, ast.Await,
    )
    denied_calls = {"open", "exec", "eval", "compile", "type", "__import__",
                    "getattr", "setattr", "delattr", "globals", "locals", "vars",
                    "breakpoint", "help"}
    imported_modules = {}
    imported_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in SAFE_IMPORTS:
                    return "Only math, random, copy, collections, and itertools imports are available."
                imported_modules[alias.asname or alias.name] = alias.name
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module not in SAFE_IMPORTS or node.level:
                return "Only math, random, copy, collections, and itertools imports are available."
            allowed = SAFE_MODULE_ATTRIBUTES[module]
            if any(alias.name not in allowed for alias in node.names):
                return f"Only documented names from {module} are available."
            imported_names.update(alias.asname or alias.name for alias in node.names)
    for node in ast.walk(tree):
        if isinstance(node, denied):
            if isinstance(node, ast.ClassDef):
                return "ClassDef is not available in the tracing sandbox."
            return f"{type(node).__name__} is not available in the tracing sandbox."
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return "Private attributes are not available in the tracing sandbox."
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in imported_modules:
                module = imported_modules[node.value.id]
                if node.attr not in SAFE_MODULE_ATTRIBUTES[module]:
                    return f"{node.attr} is not available from {module} in the tracing sandbox."
            elif not (
                (
                    isinstance(node.value, ast.Name)
                    and node.value.id not in imported_modules
                    or isinstance(node.value, ast.Subscript)
                    or (
                        isinstance(node.value, ast.Call)
                        and isinstance(node.value.func, ast.Name)
                        and node.value.func.id == "input"
                    )
                )
                and node.attr in SAFE_VALUE_METHODS
            ):
                return "This attribute access is not available in the tracing sandbox."
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            return "Dunder names are not available in the tracing sandbox."
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in denied_calls:
            return f"{node.func.id}() is not available in the tracing sandbox."
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in imported_names and node.func.id.startswith("_"):
                return "Private imported names are not available in the tracing sandbox."
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and abs(node.value) > 1000000:
            return "Numeric values larger than 1,000,000 are not available in the tracing sandbox."
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            return "The ** exponentiation operator is disabled in the tracing sandbox."
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range":
            if any(isinstance(arg, ast.Constant) and isinstance(arg.value, int) and abs(arg.value) > 100000
                   for arg in node.args):
                return "Ranges larger than 100,000 values are not available in the tracing sandbox."
    return None


def run_trace(code, timeout=TIMEOUT_SECONDS, input_values=None):
    """Return bounded trace data; student code is never executed in this process."""
    source = clean_code(code or "")
    if not source.strip():
        return {"steps": [], "stdout": "", "error": "Add some Python code to see a trace."}
    issue = _sandbox_check(source)
    if issue:
        return {"steps": [], "stdout": "", "error": issue}

    runner = Path(__file__).with_name("trace_runner.py")
    env = {
        key: value for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    }
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        with tempfile.TemporaryDirectory(prefix="misconception-trace-") as workdir:
            completed = subprocess.run(
                [sys.executable, "-I", str(runner)],
                input=json.dumps({"code": source, "input_values": input_values or []}),
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=timeout,
                cwd=workdir,
                env=env,
                check=False,
            )
        if completed.returncode != 0:
            return {"steps": [], "stdout": "", "error": "The trace process stopped safely before completing."}
        data = json.loads(completed.stdout)
        data["steps"] = data.get("steps", [])[:MAX_STEPS]
        data["stdout"] = str(data.get("stdout", ""))[:4000]
        return data
    except subprocess.TimeoutExpired:
        return {"steps": [], "stdout": "", "error": "The code took too long; tracing stopped after five seconds."}
    except (OSError, ValueError, json.JSONDecodeError):
        return {"steps": [], "stdout": "", "error": "The trace could not be started. You can still read the explanation."}
