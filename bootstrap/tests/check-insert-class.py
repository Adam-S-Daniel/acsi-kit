#!/usr/bin/env python3
"""check-insert-class.py: insert-class adds a class's missing methods in one pass.

    check-insert-class.py <path to bootstrap/lib/content.py>

When the target file already holds the class, lib/content.py's
op_insert_class adds every method of the fragment's class that the file
lacks. It used to call op_insert_method once per method, and each call
parsed the whole, growing file again: 152 parses for one
`add-content.sh --items recommended`, most of that script's time. It now
builds one block and parses the result once. This checks, with no files and
no clock:

1. the result equals folding op_insert_method over the fragment's missing
   methods, on hosts with decorators, async methods, a duplicate method
   name, CRLF line ends, no final newline and a trailing comment;
2. a result that does not parse is refused (the one-line class). The loop
   refused it only when a later insert parsed the file again, so with one
   missing method it wrote the file; one parse of the result refuses both;
3. a second run changes nothing;
4. the file is parsed a fixed number of times, however many methods are
   missing.

Prints one line per case and "N of N cases pass"; exits 1 on any failure.
"""
import ast, importlib.util, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("content_under_test", sys.argv[1])
C = importlib.util.module_from_spec(spec); sys.modules[spec.name] = C; spec.loader.exec_module(C)
P, OP = Path("t.py"), {"class": "T", "file": "t.py"}
FRAG = '''class T(unittest.TestCase):
    X = 1

    def helper(self):
        return 1

    @staticmethod
    @other
    def test_a():
        pass

    async def test_b(self):
        """doc"""
        return 2

    def test_c(self): return 3
    def test_a(self):  # a second method of the same name: only the first is added
        return 4



    def test_d(self):
        x = """
multi
"""
        return x
'''
HOSTS = {
    "class in the middle, trailing comment": 'import unittest\n\nclass T(unittest.TestCase):\n    def helper(self):\n        return 1\n    # trailing comment\n\n\nclass U:\n    pass\n\nif __name__ == "__main__":\n    unittest.main()\n',
    "class last, no final newline": "import unittest\nclass T(unittest.TestCase):\n    def helper(self):\n        return 1",
    "class last": "class T:\n    def helper(self):\n        return 1\n",
    "nothing missing": "class T:\n    def helper(self): pass\n    def test_a(self): pass\n    async def test_b(self): pass\n    def test_c(self): pass\n    def test_d(self): pass\n",
    "some missing": "class T:\n    def test_c(self): pass\n\n    def test_a(self): pass\n\nx = 1\n",
    "CRLF": "class T:\r\n    def helper(self):\r\n        return 1\r\n\r\ny = 2\r\n",
    "one-line class (refused)": "class T: pass\n",
}


def fold(text):
    cls = [n for n in ast.parse(FRAG).body if isinstance(n, ast.ClassDef)][0]
    fl = FRAG.splitlines(keepends=True)
    for b in cls.body:
        if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([b.lineno] + [d.lineno for d in b.decorator_list])
            text = C.op_insert_method(text, {**OP, "method": b.name}, "".join(fl[start - 1:b.end_lineno]), P)
    ast.parse(text)
    return text


def got(f, text):
    try:
        return f(text)
    except (C.Refused, SyntaxError):
        return "REFUSED"


bad = 0
for name, host in HOSTS.items():
    want, have = got(fold, host), got(lambda t: C.op_insert_class(t, OP, FRAG, P), host)
    again = have if have == "REFUSED" else got(lambda t: C.op_insert_class(t, OP, FRAG, P), have)
    ok = want == have == again
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name)

# One missing method on the one-line class: nothing parsed the loop's last
# insert, so it wrote this file. The parse of the result refuses it.
ONE = "class T:\n    def only(self):\n        return 1\n"
ok = got(lambda t: C.op_insert_class(t, OP, ONE, P), HOSTS["one-line class (refused)"]) == "REFUSED"
bad += not ok
print(("ok   " if ok else "FAIL ") + "one-line class, one missing method (refused)")

# The parse count: the file, the fragment and the result, not one per method.
real_tree, parses = C.module_tree, []


def counting_tree(path, text):
    parses.append(len(text))
    return real_tree(path, text)


C.module_tree = counting_tree
missing = 40
many = "class T:\n    def helper(self):\n        return 1\n" + "".join(
    f"\n    def test_{i}(self):\n        return {i}\n" for i in range(missing))
out = C.op_insert_class(HOSTS["class last"], OP, many, P)
C.module_tree = real_tree
ok = len(parses) == 3 and out.count("    def test_") == missing
bad += not ok
print(("ok   " if ok else "FAIL ") + f"{missing} missing methods are added with 3 parses (got {len(parses)})")
total = len(HOSTS) + 2
print(f"{total - bad} of {total} cases pass")
sys.exit(1 if bad else 0)
