"""Isolated subprocess entry point; accepts one JSON request on stdin."""

import ast
import contextlib
import io
import json
import reprlib
import sys
import tokenize

MAX_STEPS = 1000
MAX_OUTPUT = 4000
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
ORIGINAL_IMPORT = __import__
REPR = reprlib.Repr()
REPR.maxlist = 12
REPR.maxdict = 12
REPR.maxtuple = 12
REPR.maxset = 12
REPR.maxstring = 150
REPR.maxother = 150


class CappedOutput(io.TextIOBase):
    def __init__(self):
        self.parts = []
        self.size = 0

    def write(self, text):
        remaining = MAX_OUTPUT - self.size
        if remaining > 0:
            piece = text[:remaining]
            self.parts.append(piece)
            self.size += len(piece)
        return len(text)

    def getvalue(self):
        value = "".join(self.parts)
        return value + ("\n... output truncated ..." if self.size >= MAX_OUTPUT else "")


class SafeModule:
    __slots__ = ("_name", "_module")

    def __init__(self, name, module):
        self._name = name
        self._module = module

    def __getattr__(self, name):
        if name not in SAFE_MODULE_ATTRIBUTES[self._name]:
            raise AttributeError(f"{name} is unavailable in the tracing sandbox")
        return getattr(self._module, name)

    def __repr__(self):
        return f"<module '{self._name}' (sandboxed)>"

    __str__ = __repr__


def _safe_value(value):
    try:
        rendered = REPR.repr(value)
    except Exception:
        rendered = "<unavailable>"
    if len(rendered) > 180:
        rendered = rendered[:177] + "..."
    result = {"value": rendered, "type": type(value).__name__}
    if isinstance(value, (list, dict, set, tuple)):
        result["object_id"] = id(value)
    return result


def _limits():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
    except (ImportError, OSError, ValueError):
        pass


def _validate(source):
    tree = ast.parse(source, filename="<student>")
    denied = (
        ast.ClassDef, ast.With, ast.AsyncWith, ast.AsyncFunctionDef, ast.Lambda,
        ast.GeneratorExp, ast.Yield, ast.YieldFrom, ast.Await,
    )
    denied_calls = {
        "open", "exec", "eval", "compile", "type", "__import__", "getattr", "setattr",
        "delattr", "globals", "locals", "vars", "breakpoint", "help",
    }
    imported_modules = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in SAFE_IMPORTS:
                    raise ValueError(
                        "Only math, random, copy, collections, and itertools imports are available"
                    )
                imported_modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module not in SAFE_IMPORTS or node.level:
                raise ValueError(
                    "Only math, random, copy, collections, and itertools imports are available"
                )
            if any(alias.name not in SAFE_MODULE_ATTRIBUTES[module] for alias in node.names):
                raise ValueError(f"Only documented names from {module} are available")

    for node in ast.walk(tree):
        if isinstance(node, denied):
            if isinstance(node, ast.ClassDef):
                raise ValueError("ClassDef is not available in the tracing sandbox")
            raise ValueError(f"{type(node).__name__} is not available in the tracing sandbox")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise ValueError("Private attributes are not available in the tracing sandbox")
            if isinstance(node.value, ast.Name) and node.value.id in imported_modules:
                module = imported_modules[node.value.id]
                if node.attr not in SAFE_MODULE_ATTRIBUTES[module]:
                    raise ValueError(f"{node.attr} is not available from {module} in the tracing sandbox")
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
                raise ValueError("This attribute access is not available in the tracing sandbox")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ValueError("Dunder names are not available in the tracing sandbox")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in denied_calls:
                raise ValueError(f"{node.func.id}() is not available in the tracing sandbox")
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and abs(node.value) > 1000000:
            raise ValueError("Numeric values larger than 1,000,000 are not available in the tracing sandbox")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range":
            if any(
                isinstance(arg, ast.Constant) and isinstance(arg.value, int) and abs(arg.value) > 100000
                for arg in node.args
            ):
                raise ValueError("Ranges larger than 100,000 values are not available")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            raise ValueError("The ** exponentiation operator is disabled in the tracing sandbox")


def _expand_top_level_semicolons(source):
    """Split module-level one-line statements into separate traceable lines."""
    lines = source.splitlines()
    try:
        semicolons = {}
        colons = {}
        bracket_depth = 0
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.OP:
                if token.string in "([{":
                    bracket_depth += 1
                elif token.string in ")]}":
                    bracket_depth -= 1
                elif token.string == ";" and bracket_depth == 0:
                    semicolons.setdefault(token.start[0], []).append(token.start[1])
                elif token.string == ":" and bracket_depth == 0:
                    colons.setdefault(token.start[0], []).append(token.start[1])
        tree = ast.parse(source)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return source, list(range(1, len(lines) + 1))

    statement_lines = {
        node.lineno for node in tree.body
        if getattr(node, "col_offset", 0) == 0
        and getattr(node, "end_lineno", node.lineno) == node.lineno
    }
    expanded = []
    line_map = []
    for line_number, line in enumerate(lines, start=1):
        positions = semicolons.get(line_number, []) if line_number in statement_lines else []
        if positions and any(
            position < positions[0] for position in colons.get(line_number, [])
        ):
            positions = []
        if not positions:
            expanded.append(line)
            line_map.append(line_number)
            continue
        start = 0
        for position in positions:
            expanded.append(line[start:position].rstrip())
            line_map.append(line_number)
            start = position + 1
            while start < len(line) and line[start].isspace():
                start += 1
        if start < len(line):
            expanded.append(line[start:])
            line_map.append(line_number)
    return "\n".join(expanded), line_map


def main():
    _limits()
    request = json.loads(sys.stdin.read() or "{}")
    original_source = request.get("code", "")
    source, source_lines = _expand_top_level_semicolons(original_source)
    input_values = request.get("input_values", [])
    if not isinstance(input_values, list):
        input_values = []
    output = CappedOutput()
    events = []
    error = None
    inputs_used = []

    try:
        _validate(original_source)
        safe_builtins = {
            "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
            "enumerate": enumerate, "filter": filter, "float": float, "input": None,
            "int": int, "len": len, "list": list, "map": map, "max": max, "min": min,
            "print": print, "range": range, "repr": repr, "reversed": reversed,
            "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
            "tuple": tuple, "zip": zip, "ValueError": ValueError, "TypeError": TypeError,
            "IndexError": IndexError, "KeyError": KeyError, "ZeroDivisionError": ZeroDivisionError,
            "Exception": Exception, "True": True, "False": False, "None": None,
        }

        def safe_input(prompt=""):
            if prompt:
                output.write(str(prompt))
            position = len(inputs_used)
            value = input_values[position] if position < len(input_values) else ""
            value = str(value)[:500]
            inputs_used.append(value)
            return value

        def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            if level or name not in SAFE_IMPORTS:
                raise ImportError("module is not available in the tracing sandbox")
            module = ORIGINAL_IMPORT(name, globals, locals, fromlist, level)
            return SafeModule(name, module)

        safe_builtins["input"] = safe_input
        safe_builtins["__import__"] = safe_import
        namespace = {"__builtins__": safe_builtins}

        def trace(frame, event, arg):
            if frame.f_code.co_filename != "<student>":
                return trace
            if event not in {"line", "call", "return", "exception"}:
                return trace
            if len(events) >= MAX_STEPS:
                raise RuntimeError("Trace stopped after 1,000 steps.")
            local_values = {
                key: _safe_value(value) for key, value in frame.f_locals.items()
                if not key.startswith("__")
            }
            global_values = {
                key: _safe_value(value) for key, value in frame.f_globals.items()
                if not key.startswith("__") and key != "__builtins__"
            }
            if event in {"call", "line"} and not local_values and not global_values:
                return trace
            ids = {}
            scopes = (("local", frame.f_locals),) if frame.f_locals is frame.f_globals else (
                ("local", frame.f_locals), ("global", frame.f_globals)
            )
            for scope, values in scopes:
                for key, value in values.items():
                    if isinstance(value, (list, dict, set, tuple)):
                        ids.setdefault(id(value), []).append(f"{scope}.{key}")
            aliases = [names for names in ids.values() if len(names) > 1]
            line_no = frame.f_lineno
            if line_no <= len(source_lines):
                line_no = source_lines[line_no - 1]
            events.append({
                "step": len(events) + 1, "line_no": line_no, "event": event,
                "function": frame.f_code.co_name, "locals": local_values,
                "globals": global_values, "stdout": output.getvalue(),
                "aliases": aliases, "inputs": inputs_used[:],
            })
            return trace

        with contextlib.redirect_stdout(output):
            sys.settrace(trace)
            try:
                exec(compile(source, "<student>", "exec"), namespace, namespace)
            finally:
                sys.settrace(None)
    except BaseException as exc:
        error = str(exc)[:240] or type(exc).__name__
        if len(events) < MAX_STEPS:
            events.append({
                "step": len(events) + 1, "line_no": getattr(exc, "lineno", None),
                "event": "error", "function": "sandbox", "locals": {}, "globals": {},
                "stdout": output.getvalue(), "aliases": [], "inputs": inputs_used[:],
            })
    print(json.dumps({
        "steps": events, "stdout": output.getvalue(), "error": error, "inputs": inputs_used,
    }))


if __name__ == "__main__":
    main()
