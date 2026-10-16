"""Parser unit tests."""
from race.parsers.python_parser import parse_python_source


def test_extracts_functions_classes_imports_calls():
    src = (
        'import os\nfrom x import y\n\n'
        'class Foo:\n    """Doc."""\n    def method(self, a):\n        return print(a)\n\n'
        'def bar(x, y):\n    """Add."""\n    return foo(x)\n'
    )
    res = parse_python_source(src)
    assert res.error is None
    kinds = {(s.name, s.kind) for s in res.symbols}
    assert ("Foo", "class") in kinds
    assert ("bar", "function") in kinds
    assert ("method", "method") in kinds
    bar = next(s for s in res.symbols if s.name == "bar")
    assert "foo" in bar.calls
    assert "os" in res.imports


def test_syntax_error_does_not_crash_and_records():
    res = parse_python_source("def broken(:\n    pass\n")
    assert res.error is not None
    assert "SyntaxError" in res.error


def test_signatures_and_docstrings():
    res = parse_python_source('def f(a, b):\n    """Hello."""\n    pass\n')
    f = next(s for s in res.symbols if s.name == "f")
    assert "a" in f.signature and "b" in f.signature
    assert f.docstring == "Hello."
