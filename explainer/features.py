"""Specific AST and note signals for introductory Python misconceptions."""

import ast
import re
from collections import defaultdict

from explainer.preprocess import clean_note

SIGNALS = (
    "assignment_alias_of_list", "shallow_copy_nested", "mutable_default_arg",
    "is_used_for_value_compare", "parameter_reassigned",
    "param_modified_not_returned", "global_missing",
    "return_value_ignored", "range_end_exclusive", "range_len_index_error",
    "list_modified_while_iterating", "while_no_update", "int_division_confusion",
    "input_not_converted", "assign_vs_compare", "string_item_assignment",
    "float_equality", "print_instead_of_return", "print_returns_none",
    "return_inside_loop",
)

MUTATING_METHODS = {"append", "extend", "insert", "pop", "remove", "clear", "reverse", "sort"}
RANGE_INCLUSION_TERMS = (
    "include", "inclusive", "last number", "last value", "stop is included",
    "range stop is inclusive", "range includes",
)


def _call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _targets(statement):
    if isinstance(statement, ast.Assign):
        return statement.targets
    if isinstance(statement, (ast.AnnAssign, ast.AugAssign)):
        return [statement.target]
    return []


def _names(target):
    return {item.id for item in ast.walk(target) if isinstance(item, ast.Name)}


def _bound_names(target):
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        return {name for item in target.elts for name in _bound_names(item)}
    return set()


def _nested_list(value):
    return isinstance(value, (ast.List, ast.Tuple)) and any(
        isinstance(item, (ast.List, ast.Tuple)) for item in value.elts
    )


def find_overwritten_swap(code):
    """Find adjacent assignments that overwrite one side of a variable swap."""
    try:
        tree = ast.parse(code or "")
    except SyntaxError:
        return None

    def find_in_block(statements):
        for first, second in zip(statements, statements[1:]):
            if not all(
                isinstance(statement, ast.Assign)
                and len(statement.targets) == 1
                and isinstance(statement.targets[0], ast.Name)
                and isinstance(statement.value, ast.Name)
                for statement in (first, second)
            ):
                continue
            left = first.targets[0].id
            right = first.value.id
            if (
                left != right
                and second.targets[0].id == right
                and second.value.id == left
            ):
                return left, right

        for statement in statements:
            for field in ("body", "orelse", "finalbody"):
                nested = getattr(statement, field, None)
                if isinstance(nested, list):
                    result = find_in_block(nested)
                    if result:
                        return result
        return None

    return find_in_block(tree.body)


def _contains_input(node):
    return any(
        isinstance(child, ast.Call) and _call_name(child.func) == "input"
        for child in ast.walk(node)
    )


def extract_features(code, note="", expected_output=""):
    """Return one boolean per catalogue signal; malformed code has no AST signals."""
    result = {key: False for key in SIGNALS}
    try:
        tree = ast.parse(code or "")
    except SyntaxError:
        tree = None

    text = clean_note(f"{note or ''} {expected_output or ''}")
    if tree is None:
        if re.search(r"\b(if|while)\s+[^:\n]*[^=!<>]=[^=][^:\n]*:", code or ""):
            result["assign_vs_compare"] = True
        return result

    list_names = set()
    string_names = set()
    input_names = set()
    nested_names = set()
    function_nodes = {}
    module_names = set()

    for statement in tree.body:
        for target in _targets(statement):
            module_names.update(_names(target))

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            function_nodes[node.name] = node
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        targets = _targets(node)
        if isinstance(value, (ast.List, ast.Dict, ast.Set)):
            list_names.update(name for target in targets for name in _bound_names(target))
        if isinstance(value, (ast.List, ast.Tuple)) and _nested_list(value):
            nested_names.update(name for target in targets for name in _bound_names(target))
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            string_names.update(name for target in targets for name in _bound_names(target))
        converted_input = (
            isinstance(value, ast.Call)
            and _call_name(value.func) in {"int", "float"}
            and _contains_input(value)
        )
        if (_contains_input(value) and not converted_input) or (
            isinstance(value, ast.Call) and _call_name(value.func) == "str"
        ):
            string_names.update(name for target in targets for name in _bound_names(target))
        if _contains_input(value) and not converted_input:
            input_names.update(name for target in targets for name in _bound_names(target))

    aliases = defaultdict(set)
    shallow_copies = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Name):
            source = node.value.id
            if source in list_names:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        aliases[source].add(target.id)
                        aliases[target.id].add(source)
                        if source in nested_names:
                            nested_names.add(target.id)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            source = None
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute):
                if value.func.attr == "copy" and isinstance(value.func.value, ast.Name):
                    source = value.func.value.id
            elif isinstance(value, ast.Call) and _call_name(value.func) == "copy" and value.args:
                if isinstance(value.args[0], ast.Name):
                    source = value.args[0].id
            elif isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name):
                if isinstance(value.slice, ast.Slice):
                    source = value.value.id
            if source in nested_names:
                shallow_copies.update(
                    name for target in _targets(node) for name in _bound_names(target)
                )

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            if (
                node.func.attr in MUTATING_METHODS
                and isinstance(receiver, ast.Subscript)
                and isinstance(receiver.value, ast.Name)
                and receiver.value.id in shallow_copies
            ):
                result["shallow_copy_nested"] = True
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Subscript) and isinstance(node.value.value, ast.Name):
                if node.value.value.id in shallow_copies:
                    result["shallow_copy_nested"] = True

    def alias_group(name):
        found = {name}
        pending = [name]
        while pending:
            current = pending.pop()
            for other in aliases[current] - found:
                found.add(other)
                pending.append(other)
        return found

    has_alias = any(aliases.values())
    if has_alias:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                receiver = node.func.value
                if (isinstance(receiver, ast.Name) and receiver.id in list_names
                        and node.func.attr in MUTATING_METHODS):
                    if aliases[receiver.id]:
                        result["assignment_alias_of_list"] = True
                if (isinstance(receiver, ast.Name) and node.func.attr in MUTATING_METHODS
                        and any(receiver.id in alias_group(name) for name in aliases)):
                    result["assignment_alias_of_list"] = True
            if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
                if isinstance(node.value, ast.Name) and any(
                    node.value.id in alias_group(name) for name in aliases
                ):
                    result["assignment_alias_of_list"] = True

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            defaults = node.args.defaults + [d for d in node.args.kw_defaults if d is not None]
            if any(isinstance(d, (ast.List, ast.Dict, ast.Set)) for d in defaults):
                result["mutable_default_arg"] = True

            parameters = {arg.arg for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs}
            assigned = set()
            reassigned = set()
            augmented = set()
            for child in ast.walk(node):
                if isinstance(child, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
                    for target in _targets(child):
                        assigned.update(_bound_names(target))
                        if isinstance(child, (ast.Assign, ast.AnnAssign)):
                            reassigned.update(_bound_names(target))
                        if isinstance(child, ast.AugAssign):
                            augmented.update(_bound_names(target))
            returned = {
                name for child in ast.walk(node) if isinstance(child, ast.Return)
                for name in _names(child.value) if child.value is not None
            }
            parameter_reassignment = parameters & reassigned
            if parameter_reassignment and not (parameters & returned):
                result["parameter_reassigned"] = True
            self_updates = {
                name for child in ast.walk(node)
                if isinstance(child, (ast.Assign, ast.AnnAssign))
                for target in _targets(child) for name in _bound_names(target)
                if name in parameters and name in _names(child.value)
            }
            if (parameters & augmented or self_updates) and not (parameters & returned):
                result["param_modified_not_returned"] = True

            globals_declared = {
                name for child in ast.walk(node) if isinstance(child, ast.Global)
                for name in child.names
            }
            if (assigned - globals_declared) & module_names:
                result["global_missing"] = True
            loop_return = any(
                isinstance(loop, (ast.For, ast.While))
                and any(isinstance(child, ast.Return) for child in ast.walk(loop))
                for loop in ast.walk(node)
            )
            if loop_return and any(
                phrase in text for phrase in (
                    "after loop", "after the loop", "loop ke baad",
                    "first iteration", "only first", "before returning",
                )
            ):
                result["return_inside_loop"] = True

        if isinstance(node, ast.Compare) and any(isinstance(op, ast.Is) for op in node.ops):
            if any(isinstance(part, ast.Constant) for part in [node.left] + node.comparators):
                result["is_used_for_value_compare"] = True

        if isinstance(node, ast.Call) and _call_name(node.func) == "range":
            if node.args and any(term in text for term in RANGE_INCLUSION_TERMS):
                result["range_end_exclusive"] = True

        if isinstance(node, ast.For) and isinstance(node.iter, ast.Call) and _call_name(node.iter.func) == "range":
            range_args = node.iter.args
            if range_args and isinstance(range_args[0], ast.Call) and _call_name(range_args[0].func) == "len":
                iterated_names = {
                    item.id for item in ast.walk(range_args[0]) if isinstance(item, ast.Name)
                }
                target_names = _names(node.target)
                for child in ast.walk(node):
                    if isinstance(child, ast.Subscript) and isinstance(child.ctx, ast.Load):
                        if not isinstance(child.value, ast.Name) or child.value.id not in iterated_names:
                            continue
                        if any(
                            isinstance(index, ast.BinOp)
                            and isinstance(index.op, (ast.Add, ast.Sub))
                            and bool(_names(index) & target_names)
                            for index in ast.walk(child.slice)
                        ):
                            result["range_len_index_error"] = True

        if isinstance(node, ast.For) and isinstance(node.iter, ast.Name):
            iterable = node.iter.id
            if any(
                isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id == iterable and child.func.attr in MUTATING_METHODS
                for child in ast.walk(node)
            ):
                result["list_modified_while_iterating"] = True

        if isinstance(node, ast.While):
            condition_names = _names(node.test)
            updates = set()
            for child in ast.walk(node):
                if isinstance(child, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    for target in _targets(child):
                        updates.update(_names(target))
            if condition_names and not condition_names.intersection(updates):
                result["while_no_update"] = True

        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv)):
            if re.search(r"\b(int|whole|integer|number)\b", text):
                result["int_division_confusion"] = True

        if isinstance(node, ast.BinOp):
            operands = [node.left, node.right]
            has_input = any(_contains_input(part) or _names(part) & input_names for part in operands)
            has_number = any(
                isinstance(item, ast.Constant) and isinstance(item.value, (int, float))
                for part in operands for item in ast.walk(part)
            )
            if has_input and has_number:
                result["input_not_converted"] = True
        if isinstance(node, ast.Compare):
            operands = [node.left] + node.comparators
            has_input = any(_contains_input(part) or _names(part) & input_names for part in operands)
            has_number = any(
                isinstance(item, ast.Constant) and isinstance(item.value, (int, float))
                for part in operands for item in ast.walk(part)
            )
            if has_input and has_number:
                result["input_not_converted"] = True

        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Name) and node.value.id in string_names:
                result["string_item_assignment"] = True

        if isinstance(node, ast.Compare) and any(isinstance(op, ast.Eq) for op in node.ops):
            values = [node.left] + node.comparators
            if any(
                isinstance(value, ast.Constant) and isinstance(value.value, float)
                for value in values
            ):
                result["float_equality"] = True

    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            if isinstance(node.value.func, ast.Name) and node.value.func.id in function_nodes:
                function = function_nodes[node.value.func.id]
                if any(isinstance(item, ast.Return) for item in ast.walk(function)):
                    result["return_value_ignored"] = True

    print_only_functions = set()
    for name, function in function_nodes.items():
        has_print = any(
            isinstance(item, ast.Call) and _call_name(item.func) == "print"
            for item in ast.walk(function)
        )
        has_return = any(isinstance(item, ast.Return) for item in ast.walk(function))
        if has_print and not has_return:
            print_only_functions.add(name)
    if print_only_functions:
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                    if value.func.id in print_only_functions:
                        result["print_returns_none"] = True
                        result["print_instead_of_return"] = True

    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Compare):
            if any(isinstance(operator, ast.Eq) for operator in node.value.ops):
                result["assign_vs_compare"] = True

    if re.search(r"\b(if|while)\s+[^:\n]*[^=!<>]=[^=][^:\n]*:", code or ""):
        result["assign_vs_compare"] = True
    if re.search(r"\b\w+\s*=\s*print\s*\(", code or ""):
        result["print_returns_none"] = True
    return result
