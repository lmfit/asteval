"""Regression tests for builtin ``pow`` in asteval.

``math.pow`` was shadowing Python's builtin ``pow`` in the symbol table, so
``pow(base, exp, mod)`` and complex results for negative bases with fractional
exponents failed. The guarded ``safe_pow`` should be used instead, while
``math.pow`` stays available as ``math.pow``.
"""

import pytest

from asteval import Interpreter


@pytest.mark.parametrize("nested", [False, True])
def test_pow_with_modulus(nested):
    interp = Interpreter(nested_symtable=nested)

    assert interp("pow(2, 10, 1000)") == 24
    assert interp("pow(3, 4, 5)") == 1
    assert not interp.error


@pytest.mark.parametrize("nested", [False, True])
def test_pow_with_negative_base_and_fractional_exponent(nested):
    interp = Interpreter(nested_symtable=nested)

    assert interp("pow(-1, 0.5)") == (-1) ** 0.5
    assert not interp.error


@pytest.mark.parametrize("nested", [False, True])
def test_pow_exponent_limit_still_enforced(nested):
    interp = Interpreter(nested_symtable=nested)

    interp("pow(2, 10001)")
    assert len(interp.error) == 1
    assert "max exponent" in interp.error[0].msg

    interp.error.clear()
    interp("pow(2, 10001, 1000)")
    assert len(interp.error) == 1
    assert "max exponent" in interp.error[0].msg


@pytest.mark.parametrize("nested", [False, True])
def test_math_pow_remains_available(nested):
    interp = Interpreter(nested_symtable=nested)

    assert interp.symtable["pow"].__name__ == "safe_pow"
    if nested:
        assert interp("math.pow(2, 10)") == 1024.0
        assert not interp.error
