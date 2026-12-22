"""Focused positive and negative tests for each misconception signal."""

from django.test import SimpleTestCase

from explainer.features import SIGNALS, extract_features, find_overwritten_swap


CASES = {
    "assignment_alias_of_list": (
        "items = []\nalias = items\nalias.append(1)",
        "nums = [2, 1]\nnums.sort()",
        "",
    ),
    "shallow_copy_nested": (
        "outer = [[1]]\nshallow = outer.copy()\nshallow[0].append(2)",
        "import copy\nouter = [[1]]\ndeep = copy.deepcopy(outer)\ndeep[0].append(2)",
        "",
    ),
    "mutable_default_arg": (
        "def collect(values=[]):\n    values.append(1)",
        "def collect(values=None):\n    if values is None:\n        values = []",
        "",
    ),
    "is_used_for_value_compare": ("if value is 1:\n    pass", "if value == 1:\n    pass", ""),
    "parameter_reassigned": (
        "def change(value):\n    value = 2",
        "def change(value):\n    value += 2",
        "",
    ),
    "param_modified_not_returned": (
        "def change(value):\n    value += 2",
        "def change(value):\n    value = 2\n    return value",
        "",
    ),
    "global_missing": (
        "count = 0\ndef change():\n    count = 1",
        "count = 0\ndef change():\n    global count\n    count = 1",
        "",
    ),
    "return_value_ignored": (
        "def value():\n    return 3\nvalue()",
        "def value():\n    return 3\nanswer = value()",
        "",
    ),
    "range_end_exclusive": (
        "for i in range(3):\n    print(i)",
        "for i in range(3):\n    print(i)",
        "I expected the range stop to be inclusive.",
    ),
    "range_len_index_error": (
        "for i in range(len(items)):\n    print(items[i + 1])",
        "for i in range(len(items)):\n    print(items[i])",
        "",
    ),
    "list_modified_while_iterating": (
        "items = [1]\nfor item in items:\n    items.remove(item)",
        "items = [1]\nfor item in items:\n    print(item)",
        "",
    ),
    "while_no_update": (
        "i = 0\nwhile i < 3:\n    print(i)",
        "i = 0\nwhile i < 3:\n    i += 1",
        "",
    ),
    "int_division_confusion": (
        "answer = 4 / 2",
        "answer = 4 / 2",
        "I expected integer division.",
    ),
    "input_not_converted": (
        "age = input()\nnext_age = age + 1",
        "age = int(input())\nnext_age = age + 1",
        "",
    ),
    "assign_vs_compare": ("if value = 1:\n    pass", "if value == 1:\n    pass", ""),
    "string_item_assignment": (
        "names = 'Ada'\nnames[0] = 'z'",
        "numbers = [1]\nnumbers[0] = 2",
        "",
    ),
    "float_equality": (
        "answer = 0.1 + 0.2 == 0.3",
        "answer = 0.1 + 0.2",
        "",
    ),
    "print_instead_of_return": (
        "def result():\n    print(1)\nanswer = result()",
        "def result():\n    return 1\nanswer = result()",
        "",
    ),
    "print_returns_none": (
        "def result():\n    print(1)\nanswer = result()",
        "def result():\n    return 1\nanswer = result()",
        "",
    ),
    "return_inside_loop": (
        "def first(items):\n    for item in items:\n        return item",
        "def first(items):\n    for item in items:\n        print(item)\n    return None",
        "I expected return to happen after the loop.",
    ),
}


class IndividualSignalTests(SimpleTestCase):
    def test_every_signal_has_positive_and_negative_evidence(self):
        self.assertEqual(set(CASES), set(SIGNALS))
        for signal, (positive, negative, note) in CASES.items():
            with self.subTest(signal=signal, polarity="positive"):
                self.assertTrue(extract_features(positive, note)[signal])
            with self.subTest(signal=signal, polarity="negative"):
                self.assertFalse(extract_features(negative)[signal])

    def test_reported_false_positive_examples(self):
        self.assertFalse(extract_features("nums = [3, 1]\nnums.sort()")["assignment_alias_of_list"])
        self.assertFalse(extract_features("names = ['a']\nnames[0] = 'z'")["string_item_assignment"])
        self.assertFalse(extract_features("for i in range(3):\n    print(i)")["range_end_exclusive"])

    def test_overwritten_swap_requires_two_reversed_sequential_assignments(self):
        self.assertEqual(
            find_overwritten_swap("left = right\nright = left"),
            ("left", "right"),
        )
        self.assertIsNone(find_overwritten_swap("left, right = right, left"))
        self.assertIsNone(find_overwritten_swap("left = right\nprint(left)\nright = left"))
        self.assertIsNone(find_overwritten_swap("if left = right:\n    right = left"))
