import pytest

from asteval import Interpreter


@pytest.mark.parametrize("call", [
    "f(1)",
    "f(1, 3)",
    "f(1, 3, 4)",
    "f(1, 3, 4, 5, 6)",
    "f(1, c=9)",
    "f(1, 3, 4, 5, z=0)",
])
def test_positional_arguments_fill_defaults_before_varargs(call):
    code = "def f(a, b=2, c=3, *args, **kws):\n    return (a, b, c, args, kws)\n"
    namespace = {}
    exec(code, namespace)

    aeval = Interpreter()
    aeval(code)

    assert aeval(call) == eval(call, namespace)


def test_positional_only_default_with_same_name_in_kwargs():
    code = "def f(a, b=2, /, *args, k=0, **kws):\n    return (a, b, args, k, kws)\n"
    call = "f(1, 3, 4, k=5, b=6)"
    namespace = {}
    exec(code, namespace)

    aeval = Interpreter()
    aeval(code)

    assert aeval(call) == eval(call, namespace)


@pytest.mark.parametrize("signature", ["a, b=2", "a, b=2, *args"])
def test_default_given_by_position_and_keyword_raises(signature):
    aeval = Interpreter()
    aeval(f"def f({signature}):\n    return b\n")

    aeval("f(1, 3, b=4)", show_errors=False, raise_errors=False)

    assert aeval.error[0].get_error()[0] == "TypeError"
