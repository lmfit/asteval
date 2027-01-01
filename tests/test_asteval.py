#!/usr/bin/env python
"""
Base TestCase for asteval
"""
import ast
import contextlib
import math
import os
import textwrap
import time

from functools import partial
from io import StringIO
from sys import version_info
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

import pytest

from asteval import astutils
from asteval import asteval as asteval_mod
from asteval import Interpreter, NameFinder, make_symbol_table
from asteval.astutils import (ExceptionHolder, Empty, Group, Procedure,
                              get_ast_names, is_hashable, make_symbol_table,
                              valid_symbol_name, NameFinder)

try:
    import numpy as np
    from numpy.testing import assert_allclose
except ImportError:
    np =  None


def make_interpreter(nested_symtable=True, writer=None, **kws):
    interp = Interpreter(nested_symtable=nested_symtable, **kws)
    if writer is None:
        writer = NamedTemporaryFile('w', delete=False, prefix='astevaltest')
    interp.writer = writer
    return interp

def read_stdout(interp):
    stdout = interp.writer
    stdout.flush()
    stdout.close()
    time.sleep(0.1)
    fname = stdout.name
    with open(stdout.name) as inp:
        out = inp.read()
    interp.writer =  NamedTemporaryFile('w', delete=False, prefix='astevaltest')
    os.unlink(fname)
    return out


def isvalue(interp, sym, val):
    tval = interp.symtable.get(sym)
    if np is not None and isinstance(tval, np.ndarray):
        assert_allclose(tval, val, rtol=0.01)
    else:
        assert tval == val

def isnear(interp, expr, val):
    tval = interp(expr)
    if np is not None:
        assert_allclose(tval, val, rtol=1.e-4, atol=1.e-4)

def istrue(interp, expr):
    """assert that an expression evaluates to True"""
    val = interp(expr)
    if np is not None and isinstance(val, np.ndarray):
        val = np.all(val)
    return bool(val)

def isfalse(interp, expr):
    """assert that an expression evaluates to False"""
    val = interp(expr)
    if np is not None and isinstance(val, np.ndarray):
        val = np.all(val)
    return not bool(val)

def check_output(interp, chk_str, exact=False):
    out = read_stdout(interp).split('\n')
    if out:
        if exact:
            return chk_str == out[0]
        return chk_str in out[0]
    return False

def check_error(interp, chk_type='', chk_msg=''):
    try:
        errtype, errmsg = interp.error[0].get_error()
        assert errtype == chk_type
        if chk_msg:
            assert chk_msg in errmsg
    except IndexError:
        if chk_type:
            assert False

def test_py3():
    assert version_info.major > 2

@pytest.mark.parametrize("nested", [False, True])
def test_dict_index(nested):
    """dictionary indexing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_dict = {'a': 1, 'b': 2, 'c': 3, 'd': 4}")
    istrue(interp, "a_dict['a'] == 1")
    istrue(interp, "a_dict['d'] == 4")

@pytest.mark.parametrize("nested", [False, True])
def test_dict_set_index(nested):
    """dictionary indexing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_dict = {'a': 1, 'b': 2, 'c': 3, 'd': 4}")
    interp("a_dict['a'] = -4")
    interp("a_dict['e'] = 73")

    istrue(interp, "a_dict['a'] == -4")
    istrue(interp, "a_dict['e'] == 73")

    interp("b_dict = {}")
    interp("keyname = 'a'")
    interp("b_dict[keyname] = (1, -1, 'x')")
    istrue(interp, "b_dict[keyname] ==  (1, -1, 'x')")

@pytest.mark.parametrize("nested", [False, True])
def test_list_index(nested):
    """list indexing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_list = ['a', 'b', 'c', 'd', 'o']")
    istrue(interp, "a_list[0] == 'a'")
    istrue(interp, "a_list[1] == 'b'")
    istrue(interp, "a_list[2] == 'c'")

@pytest.mark.parametrize("nested", [False, True])
def test_tuple_index(nested):
    """tuple indexing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_tuple = (5, 'a', 'x')")
    istrue(interp, "a_tuple[0] == 5")
    istrue(interp, "a_tuple[2] == 'x'")

@pytest.mark.parametrize("nested", [False, True])
def test_string_index(nested):
    """string indexing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_string = 'hello world'")
    istrue(interp, "a_string[0] == 'h'")
    istrue(interp, "a_string[6] == 'w'")
    istrue(interp, "a_string[-1] == 'd'")
    istrue(interp, "a_string[-2] == 'l'")

@pytest.mark.parametrize("nested", [False, True])
def test_sets(nested):
    """build, use set"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a_set = {'a', 'b', 'c', 'd', 'c'}")
    istrue(interp, "len(a_set) == 4")
    istrue(interp, "'b' in a_set")

    interp("c_major7 = {'c', 'e', 'g', 'b'}")
    interp("d_minor7 = {'d', 'f', 'a', 'c'}")
    interp("e_minor7 = {'e', 'g', 'b', 'd'}")
    interp("f_major7 = {'f', 'a', 'c', 'e'}")
    interp("g_dom7 = {'g', 'b', 'd', 'f'}")
    interp("a_minor7 = {'a', 'c', 'e', 'g'}")
    interp("b_halfdim = {'b', 'd', 'f', 'a'}")
    interp("c_diatonic = {'a', 'b', 'c', 'd', 'e', 'f', 'g'}")

    interp("phrase = d_minor7 + g_dom7 + c_major7")
    check_error(interp, 'TypeError')
    istrue(interp, "c_major7 & d_minor7 == {'c'}")
    istrue(interp, "c_major7 & e_minor7 == {'b', 'g', 'e'}")
    istrue(interp, "c_major7 | d_minor7 == c_diatonic")

@pytest.mark.parametrize("nested", [False, True])
def test_basic(nested):
    """build, use set"""
    interp = make_interpreter(nested_symtable=nested)
    assert interp("4") == 4
    v = interp("'x'")
    assert v == 'x'
    v = interp("b'x'")
    assert v == b'x'
    v = interp("str(4)")
    assert v == '4'
    v = interp("repr(4)")
    assert v == '4'

    assert interp("...") == ...
    assert not interp("False")
    interp("x = 8")
    interp("x.foo = 3")
    check_error(interp, 'AttributeError')
    interp("del x")

@pytest.mark.parametrize("nested", [False, True])
def test_fstring(nested):
    "fstrings"
    interp = make_interpreter(nested_symtable=nested)
    interp("x = 2523.33/723")
    interp("s = f'{x:+.3f}'")
    istrue(interp, "s == '+3.490'")

    interp("chie = '\u03c7(E)'")
    interp("v_s = f'{chie!s}'")
    interp("v_r = f'{chie!r}'")
    interp("v_a = f'{chie!a}'")

    istrue(interp, "v_s == '\u03c7(E)'")
    istrue(interp, '''v_r == "'\u03c7(E)'"''')
    istrue(interp, '''v_a == "'\\\\u03c7(E)'"''')

@pytest.mark.parametrize("nested", [False, True])
def test_verylong_strings(nested):
    "test that long string raises an error"
    interp = make_interpreter(nested_symtable=nested)
    longstr = "statement_of_somesize" * 5000
    interp(longstr)
    check_error(interp, 'RuntimeError')

@pytest.mark.parametrize("nested", [False, True])
def test_ndarray_index(nested):
    """nd array indexing"""
    interp = make_interpreter(nested_symtable=nested)
    if np is not None:
        interp("a_ndarray = 5*arange(20)")
        assert interp("a_ndarray[2]") == 10
        assert interp("a_ndarray[4]") == 20

@pytest.mark.parametrize("nested", [False, True])
def test_ndarrayslice(nested):
    """array slicing"""
    interp = make_interpreter(nested_symtable=nested)
    interp("xlist = list(range(12))")
    istrue(interp, "xlist[::3] == [0, 3, 6, 9]")
    if np is not None:
        interp("a_ndarray = arange(200).reshape(10, 20)")
        istrue(interp, "a_ndarray[1:3,5:7] == array([[25,26], [45,46]])")
        interp("y = arange(20).reshape(4, 5)")
        istrue(interp, "y[:,3]  == array([3, 8, 13, 18])")
        istrue(interp, "y[...,1]  == array([1, 6, 11, 16])")
        istrue(interp, "y[1,:] == array([5, 6, 7, 8, 9])")
        interp("y[...,1] = array([2, 2, 2, 2])")
        istrue(interp, "y[1,:] == array([5, 2, 7, 8, 9])")
        interp("xarr = arange(12)")
        istrue(interp, "xlist[::3] == array([0, 3, 6, 9])")

@pytest.mark.parametrize("nested", [False, True])
def test_while(nested):
    """while loops"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            n=0
            while n < 8:
                n += 1
            """))
    isvalue(interp, 'n', 8)

    interp(textwrap.dedent("""
            n=0
            while n < 8:
                n += 1
                if n > 3:
                    break
            else:
                n = -1
            """))
    isvalue(interp, 'n', 4)

    interp(textwrap.dedent("""
            n=0
            while n < 8:
                n += 1
            else:
                n = -1
            """))
    isvalue(interp, 'n', -1)

    interp(textwrap.dedent("""
            n, i = 0, 0
            while n < 10:
                n += 1
                if n % 2:
                    continue
                i += 1
            print( 'finish: n, i = ', n, i)
            """))
    isvalue(interp, 'n', 10)
    isvalue(interp, 'i', 5)

    interp(textwrap.dedent("""
            n=0
            while n < 10:
                n += 1
                print( ' n = ', n)
                if n > 5:
                    break
            print( 'finish: n = ', n)
            """))
    isvalue(interp, 'n', 6)

@pytest.mark.parametrize("nested", [False, True])
def test_while_continue(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            n, i = 0, 0
            while n < 10:
                n += 1
                if n % 2:
                    continue
                i += 1
            print( 'finish: n, i = ', n, i)
            """))
    isvalue(interp, 'n', 10)
    isvalue(interp, 'i', 5)

@pytest.mark.parametrize("nested", [False, True])
def test_while_break(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            n = 0
            while n < 10:
                n += 1
                if n > 6:
                    break
            print( 'finish: n = ', n)
            """))
    isvalue(interp, 'n', 7)

@pytest.mark.parametrize("nested", [False, True])
def test_while_return(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def func_while(nmax=10):
                n = 0
                while n < nmax:
                    n += 1
                    if n > 6:
                        return 99
                return n
            o1 = func_while(3)
            o2 = func_while(12)
            """))
    isvalue(interp, 'o1', 3)
    isvalue(interp, 'o2', 99)

@pytest.mark.parametrize("nested", [False, True])
def test_for_return(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def func_for(nmax=10):
                for n in range(nmax):
                    if n > 10:
                        return -2
                return n
            o1 = func_for(7)
            o2 = func_for(99)
            """))
    isvalue(interp, 'o1', 6)
    isvalue(interp, 'o2', -2)


@pytest.mark.parametrize("nested", [False, True])
def test_with(nested):
    "test with"
    interp = make_interpreter(nested_symtable=nested)
    tmpfile = NamedTemporaryFile('w', delete=False, prefix='asteval_test')
    tmpfile.write('hello world\nline 2\nline 3\n\n')
    tmpfile.close()
    time.sleep(0.25)
    fname = tmpfile.name.replace('\\', '/')
    interp(textwrap.dedent("""
    with open('{0}', 'r') as fh:
          lines = fh.readlines()
    """.format(fname)))
    lines = interp.symtable['lines']
    fh1 = interp.symtable['fh']
    assert fh1.closed
    assert len(lines) > 2
    assert lines[1].startswith('line')


@pytest.mark.parametrize("nested", [False, True])
def test_assert(nested):
    """test assert statements"""
    interp = make_interpreter(nested_symtable=nested)
    interp.error = []
    interp('n=6')
    interp('assert n==6')
    check_error(interp, None)
    interp('assert n==7')
    check_error(interp, 'AssertionError')
    interp('assert n==7, "no match"')
    check_error(interp, 'AssertionError', 'no match')


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("message, expected", [
    ("f'n is {n}'", 'n is 6'),
    ("text", 'no match'),
    ("'no ' + 'match'", 'no match'),
])
def test_assert_message_expression(nested, message, expected):
    """Test assert messages that are not constants."""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent(f"""
        n = 6
        text = 'no match'
        try:
            assert n == 7, {message}
        except AssertionError as err:
            caught = str(err)
        assert n == 6, undefined_name
        """), raise_errors=True)
    assert interp.symtable['caught'] == expected

@pytest.mark.parametrize("nested", [False, True])
def test_for(nested):
    """for loops"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            n=0
            for i in range(10):
                n += i
            """))
    isvalue(interp, 'n', 45)

    interp(textwrap.dedent("""
            n=0
            for i in range(10):
                n += i
            else:
                n = -1
            """))
    isvalue(interp, 'n', -1)

    if np is not None:
        interp(textwrap.dedent("""
                n=0
                for i in arange(10):
                    n += i
                """))
        isvalue(interp, 'n', 45)

        interp(textwrap.dedent("""
                n=0
                for i in arange(10):
                    n += i
                else:
                    n = -1
                """))
        isvalue(interp, 'n', -1)

@pytest.mark.parametrize("nested", [False, True])
def test_for_break(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            n=0
            for i in range(10):
                n += i
                if n > 2:
                    break
            else:
                n = -1
            """))
    isvalue(interp, 'n', 3)
    if np is not None:
        interp(textwrap.dedent("""
                n=0
                for i in arange(10):
                    n += i
                    if n > 2:
                        break
                else:
                    n = -1
                """))
        isvalue(interp, 'n', 3)

@pytest.mark.parametrize("nested", [False, True])
def test_if(nested):
    """runtime errors test"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            zero = 0
            if zero == 0:
                x = 1
            if zero != 100:
                x = x+1
            if zero > 2:
                x = x + 1
            else:
                y = 33
            """))
    isvalue(interp, 'x', 2)
    isvalue(interp, 'y', 33)

@pytest.mark.parametrize("nested", [False, True])
def test_print(nested):
    """print (ints, str, ....)"""
    interp = make_interpreter(nested_symtable=nested)
    interp("print(31)")
    check_output(interp, '31\n', True)
    interp("print('%s = %.3f' % ('a', 1.2012345))")
    check_output(interp, 'a = 1.201\n', True)
    interp("print('{0:s} = {1:.2f}'.format('a', 1.2012345))")
    check_output(interp, 'a = 1.20\n', True)
    interp("print('a', 'b', 'c', sep='-')")
    assert check_output(interp, 'a-b-c', True)
    interp("print('a', 'b', end='!!!')")
    assert check_output(interp, 'a b!!!', True)

@pytest.mark.parametrize("nested", [False, True])
def test_repr(nested):
    """repr of dict, list"""
    interp = make_interpreter(nested_symtable=nested)
    interp("x = {'a': 1, 'b': 2, 'c': 3}")
    interp("y = ['a', 'b', 'c']")
    interp("rep_x = repr(x['a'])")
    interp("rep_y = repr(y)")
    interp("rep_y , rep_x")
    interp("repr(None)")
    isvalue(interp, "rep_x", "1")
    isvalue(interp, "rep_y", "['a', 'b', 'c']")

@pytest.mark.parametrize("nested", [False, True])
def test_cmp(nested):
    """numeric comparisons"""
    interp = make_interpreter(nested_symtable=nested)
    istrue(interp, "3 == 3")
    istrue(interp, "3.0 == 3")
    istrue(interp, "3.0 == 3.0")
    istrue(interp, "3 != 4")
    istrue(interp, "3.0 != 4")
    istrue(interp, "3 >= 1")
    istrue(interp, "3 >= 3")
    istrue(interp, "3 <= 3")
    istrue(interp, "3 <= 5")
    istrue(interp, "3 < 5")
    istrue(interp, "5 > 3")
    isfalse(interp, "3 == 4")
    isfalse(interp, "3 > 5")
    isfalse(interp, "5 < 3")

@pytest.mark.parametrize("nested", [False, True])
def test_comparisons_return(nested):
    """test comparisons that do not return a bool"""
    interp = make_interpreter(nested_symtable=nested)
    if np is not None:

        x = np.arange(10)/1.2
        out = x > 2.3

        interp("x = arange(10)/1.2")
        interp("out = x > 2.3")

        assert all(interp.symtable['out'] == out)
        assert interp.symtable['out'].sum() == 7

        interp("out = (x > 2.3 < 6.2)")

        xerr = interp.error.pop()
        assert xerr.exc == ValueError


@pytest.mark.parametrize("nested", [False, True])
def test_bool(nested):
    """boolean logic"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            yes = True
            no = False
            nottrue = False
            a = range(7)"""))

    istrue(interp, "yes")
    isfalse(interp, "no")
    isfalse(interp, "nottrue")
    isfalse(interp, "yes and no or nottrue")
    isfalse(interp, "yes and (no or nottrue)")
    isfalse(interp, "(yes and no) or nottrue")
    istrue(interp, "yes or no and nottrue")
    istrue(interp, "yes or (no and nottrue)")
    isfalse(interp, "(yes or no) and nottrue")
    istrue(interp, "yes or not no")
    istrue(interp, "(yes or no)")
    isfalse(interp, "not (yes or yes)")
    isfalse(interp, "not (yes or no)")
    isfalse(interp, "not (no or yes)")
    istrue(interp, "not no or yes")
    isfalse(interp, "not yes")
    istrue(interp, "not no")

@pytest.mark.parametrize("nested", [False, True])
def test_bool_coerce(nested):
    """coercion to boolean"""
    interp = make_interpreter(nested_symtable=nested)
    istrue(interp, "1")
    isfalse(interp, "0")
    istrue(interp, "'1'")
    isfalse(interp, "''")
    istrue(interp, "[1]")
    isfalse(interp, "[]")
    istrue(interp, "(1)")
    istrue(interp, "(0,)")
    isfalse(interp, "()")
    istrue(interp, "dict(y=1)")
    isfalse(interp, "{}")

@pytest.mark.parametrize("nested", [False, True])
def test_assignment(nested):
    """variables assignment"""
    interp = make_interpreter(nested_symtable=nested)
    interp('n = 5')
    isvalue(interp, "n", 5)
    interp('s1 = "a string"')
    isvalue(interp, "s1", "a string")
    interp('b = (1,2,3)')
    isvalue(interp, "b", (1, 2, 3))
    if np is not None:
        interp('a = 1.*arange(10)')
        isvalue(interp, "a", np.arange(10))
        interp('a[1:5] = 1 + 0.5 * arange(4)')
        isnear(interp, "a", np.array([0., 1., 1.5, 2., 2.5, 5., 6., 7., 8., 9.]))


@pytest.mark.parametrize("nested", [False, True])
def test_starred_unpacking(nested):
    """test starred unpacking in assignments, displays, calls, comprehensions"""
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
        x = [1, 2, 3]
        a, *b = x
        """))
    isvalue(interp, 'a', 1)
    isvalue(interp, 'b', [2, 3])

    interp('*a, b = x')
    isvalue(interp, 'a', [1, 2])
    isvalue(interp, 'b', 3)

    interp('a, *b, c = x')
    isvalue(interp, 'a', 1)
    isvalue(interp, 'b', [2])
    isvalue(interp, 'c', 3)

    interp('a, *b = [1]')
    isvalue(interp, 'a', 1)
    isvalue(interp, 'b', [])

    interp('a, (b, *c) = [1, [2, 3, 4]]')
    isvalue(interp, 'a', 1)
    isvalue(interp, 'b', 2)
    isvalue(interp, 'c', [3, 4])

    interp('[a, *b] = x')
    isvalue(interp, 'a', 1)
    isvalue(interp, 'b', [2, 3])

    interp(textwrap.dedent("""
        y = [*x, 4]
        z = (*x, 4)
        s = {*x, 4}
        """))
    isvalue(interp, 'y', [1, 2, 3, 4])
    isvalue(interp, 'z', (1, 2, 3, 4))
    isvalue(interp, 's', {1, 2, 3, 4})

    interp.symtable['add3'] = lambda a, b, c: a + b + c
    interp('total = add3(*x)')
    isvalue(interp, 'total', 6)

    interp('result = [rest for first, *rest in [(1, 2, 3), (4, 5)]]')
    isvalue(interp, 'result', [[2, 3], [5]])
    assert interp.symtable.get('first') is None
    assert interp.symtable.get('rest') is None

    interp('a, b = [1]')
    check_error(interp, 'ValueError', 'not enough values to unpack')
    interp('a, *b, c = [1]')
    check_error(interp, 'ValueError', 'not enough values to unpack')
    interp('a, b = [1, 2, 3]')
    check_error(interp, 'ValueError', 'too many values to unpack')


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("attr", ["__private__", "func_globals"])
def test_unsafe_attribute_assignment(nested, attr):
    """unsafe attribute assignment"""
    obj = SimpleNamespace()
    sym_table = make_symbol_table(nested=nested, obj=obj)
    interp = Interpreter(symtable=sym_table)
    interp(f"obj.{attr} = 1", show_errors=False)
    check_error(interp, 'AttributeError',
                f'cannot assign to unsafe attribute {attr}')
    assert not hasattr(obj, attr)


@pytest.mark.parametrize("nested", [False, True])
def test_names(nested):
    """names test"""
    interp = make_interpreter(nested_symtable=nested)
    interp('nx = 1')
    interp('nx1 = 1')
    interp('\u03bb = 1')
    interp('\u03bb1 = 1')

@pytest.mark.parametrize("nested", [False, True])
def test_syntaxerrors_1(nested):
    """assignment syntax errors test"""
    interp = make_interpreter(nested_symtable=nested)
    for expr in ('class = 1', 'for = 1', 'if = 1', 'raise = 1',
                 '1x = 1', '1.x = 1', '1_x = 1',
                 'return 3', 'return False'):
        failed = False
        # noinspection PyBroadException
        try:
            interp(expr, show_errors=False, raise_errors=True)
        except Exception:
            failed = True

        assert failed
        check_error(interp, 'SyntaxError')

@pytest.mark.parametrize("nested", [False, True])
def test_unsupportednodes(nested):
    """unsupported nodes"""
    interp = make_interpreter(nested_symtable=nested)
    for expr in ('f = lambda x: x*x', 'yield 10'):
        failed = False
        # noinspection PyBroadException
        try:
            interp(expr, show_errors=False, raise_errors=True)
        except Exception:
            failed = True
    assert failed
    check_error(interp, 'NotImplementedError')

@pytest.mark.parametrize("nested", [False, True])
def test_syntaxerrors_2(nested):
    """syntax errors test"""
    interp = make_interpreter(nested_symtable=nested)
    for expr in ('x = (1/*)', 'x = 1.A', 'x = A.2'):
        failed = False
        # noinspection PyBroadException
        try:
            interp(expr, show_errors=False, raise_errors=True)
        except Exception:
            failed = True
    assert failed
    check_error(interp, 'SyntaxError')


@pytest.mark.parametrize("nested", [False, True])
def test_runtimeerrors_1(nested):
    """runtime errors test"""
    interp = make_interpreter(nested_symtable=nested)
    interp("zero = 0")
    interp("astr ='a string'")
    interp("atup = ('a', 'b', 11021)")
    interp("arr  = range(20)")
    for expr, errname in (('x = 1/zero', 'ZeroDivisionError'),
                          ('x = zero + nonexistent', 'NameError'),
                          ('x = zero + astr', 'TypeError'),
                          ('x = zero()', 'TypeError'),
                          ('x = astr * atup', 'TypeError'),
                          ('x = arr.shapx', 'AttributeError'),
                          ('arr.shapx = 4', 'AttributeError'),
                          ('del arr.shapx', 'KeyError'),
                          ('x, y = atup', 'ValueError')):
        failed, errtype, errmsg = False, None, None
        # noinspection PyBroadException
        try:
            interp(expr, show_errors=False, raise_errors=True)
        except Exception:
            failed = True
    assert failed
    check_error(interp, errname)

@pytest.mark.parametrize("nested", [False, True])
def test_ndarrays(nested):
    """simple ndarrays"""
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp('n = array([11, 10, 9])')
        istrue(interp, "isinstance(n, ndarray)")
        istrue(interp, "len(n) == 3")
        isvalue(interp, "n", np.array([11, 10, 9]))
        interp('n = arange(20).reshape(5, 4)')
        istrue(interp, "isinstance(n, ndarray)")
        istrue(interp, "n.shape == (5, 4)")
        interp("myx = n.shape")
        interp("n.reshape((4, 5))")
        istrue(interp, "n.shape == (4, 5)")
        interp("a = arange(20)")
        interp("gg = a[1:13:3]")
        isvalue(interp, 'gg', np.array([1, 4, 7, 10]))
        interp("gg[:2] = array([0,2])")
        isvalue(interp, 'gg', np.array([0, 2, 7, 10]))
        interp('a, b, c, d = gg')
        isvalue(interp, 'c', 7)
        istrue(interp, '(a, b, d) == (0, 2, 10)')


@pytest.mark.parametrize("nested", [False, True])
def test_binop(nested):
    """test binary ops"""
    interp = make_interpreter(nested_symtable=nested)
    interp('a = 10.0')
    interp('b = 6.0')
    istrue(interp, "a+b == 16.0")
    isnear(interp, "a-b", 4.0)
    istrue(interp, "a/(b-1) == 2.0")
    istrue(interp, "a*b     == 60.0")

@pytest.mark.parametrize("nested", [False, True])
def test_unaryop(nested):
    """test binary ops"""
    interp = make_interpreter(nested_symtable=nested)
    interp('a = -10.0')
    interp('b = -6.0')
    isnear(interp, "a", -10.0)
    isnear(interp, "b", -6.0)

@pytest.mark.parametrize("nested", [False, True])
def test_del(nested):
    """test del function"""
    interp = make_interpreter(nested_symtable=nested)
    interp('a = -10.0')
    interp('b = -6.0')
    assert 'a' in interp.symtable
    assert 'b' in interp.symtable
    interp("del a")
    interp("del b")
    assert 'a' not in interp.symtable
    assert  'b' not in interp.symtable

@pytest.mark.parametrize("nested", [False, True])
def test_math1(nested):
    """builtin math functions"""
    interp = make_interpreter(nested_symtable=nested)
    interp('n = sqrt(4)')
    istrue(interp, 'n == 2')
    isnear(interp, 'sin(pi/2)', 1)
    isnear(interp, 'cos(pi/2)', 0)
    istrue(interp, 'exp(0) == 1')
    if np is not None:
        isnear(interp, 'exp(1)', np.e)

@pytest.mark.parametrize("nested", [False, True])
def test_namefinder(nested):
    """test namefinder"""
    interp = make_interpreter(nested_symtable=nested)
    p = interp.parse('x+y+cos(z)')
    nf = NameFinder()
    nf.generic_visit(p)
    assert 'x' in nf.names
    assert 'y' in nf.names
    assert 'z' in nf.names
    assert 'cos' in nf.names


@pytest.mark.parametrize("nested", [False, True])
def test_list_comprehension(nested):
    """test list comprehension"""
    interp = make_interpreter(nested_symtable=nested)
    interp('x = [i*i for i in range(4)]')
    isvalue(interp, 'x', [0, 1, 4, 9])
    interp('x = [i*i for i in range(6) if i > 1]')
    isvalue(interp, 'x', [4, 9, 16, 25])
    interp('x = [(i, j*2) for i in range(6) for j in range(2)]')
    isvalue(interp, 'x', [(0, 0), (0, 2), (1, 0), (1, 2), (2, 0), (2, 2),
                          (3, 0), (3, 2), (4, 0), (4, 2), (5, 0), (5, 2)])

    interp.readonly_symbols = set('a')
    list_in = "x = [a*2 for a in range(5)]"
    interp(list_in)
    check_error(interp, 'NameError')


@pytest.mark.parametrize("nested", [False, True])
def test_list_comprehension_more(nested):
    """more tests of list comprehension"""
    interp = make_interpreter(nested_symtable=nested)
    odd =  [1, 3, 5, 7, 9, 11, 13, 15, 17, 19]
    even = [2, 4, 6, 8, 10, 12, 14, 16, 18, 20]
    assert len(odd) == len(even)

    interp('odd = [1, 3, 5, 7, 9, 11, 13, 15, 17, 19]')
    interp('even = [2, 4, 6, 8, 10, 12, 14, 16, 18, 20]')

    for expr in  ['[2.5*x for x in range(4)]',
                '[(i, 5*i+j) for i in range(6) for j in range(3)]',
                '[(i, j*2) for i in range(6) for j in range(2) if i*j < 8]',
                '[(x, y) for (x,y) in [(1,2), (3,4)]]',
                '[(2*x, x+y) for (x,y) in [(1,3), (5,9)]]',
                '[p*2.5 for p in odd]',
                '[n for p in zip(odd, even) for n in p]',
                '[(i*i + 0.5) for i in range(4)]',
                '[i*3.2 for i in odd if i > 6 and i < 18]',
                '[i-1.0 for i in odd if i > 4 and i*2 not in (26, 34)]',
                ]:

        interp(f"out = {expr}")
        result = interp.symtable.get('out')
        assert repr(result) == repr(eval(expr))


@pytest.mark.parametrize("nested", [False, True])
def test_set_comprehension(nested):
    """test set comprehension"""
    interp = make_interpreter(nested_symtable=nested)
    set_in = "x = {(a,2*b) for a in range(5) for b in range(4)}"
    set_out = {(4, 0), (3, 4), (4, 6), (0, 2), (2, 2), (1, 0), (1, 6),
               (4, 2), (3, 0), (3, 6), (2, 4), (1, 2), (0, 4), (3, 2),
               (4, 4), (0, 0), (2, 0), (1, 4), (0, 6), (2, 6)}
    interp(set_in)
    isvalue(interp, "x", set_out)

@pytest.mark.parametrize("nested", [False, True])
def test_dict_comprehension(nested):
    """test set comprehension"""
    interp = make_interpreter(nested_symtable=nested)
    dict_in = "x = {a:2*b for a in range(5) for b in range(4)}"
    dict_out = {0: 6, 1: 6, 2: 6, 3: 6, 4: 6}
    interp(dict_in)
    isvalue(interp, 'x', dict_out)

    dict_in = "x = {a:yield for a in range(5) for yield in range(4)}"
    interp(dict_in)
    check_error(interp, 'SyntaxError')

@pytest.mark.parametrize("nested", [False, True])
def test_comprehension_tuple_unpacking(nested):
    """test comprehensions with tuple unpacking including nested tuples"""
    interp = make_interpreter(nested_symtable=nested)

    # Simple tuple unpacking
    interp(textwrap.dedent("""
            pairs = [(1, 2), (3, 4), (5, 6)]
            result = [a + b for a, b in pairs]
            """))
    isvalue(interp, 'result', [3, 7, 11])

    # Nested tuple unpacking in dict comprehension
    interp(textwrap.dedent("""
            data = enumerate(zip(range(3), 'abc'))
            d = {index: b for index, (a, b) in data}
            """))
    isvalue(interp, 'd', {0: 'a', 1: 'b', 2: 'c'})

    # Deeply nested tuple unpacking
    interp(textwrap.dedent("""
            data = [(1, (2, (3, 4))), (5, (6, (7, 8)))]
            result = [a + b + c + d for a, (b, (c, d)) in data]
            """))
    isvalue(interp, 'result', [10, 26])

@pytest.mark.parametrize("nested", [False, True])
def test_comprehension_no_leak(nested):
    """comprehension loop variables must not leak into the symbol table"""
    interp = make_interpreter(nested_symtable=nested)

    # new loop variable must not remain accessible
    interp('x = [ti for ti in range(13)]')
    isvalue(interp, 'x', list(range(13)))
    assert 'ti' not in interp.symtable

    # pre-existing symbol shadowed by comprehension must keep its value
    interp('j = 42')
    interp('y = [j*j for j in range(4)]')
    isvalue(interp, 'y', [0, 1, 4, 9])
    isvalue(interp, 'j', 42)

    # tuple-unpacking targets are also cleaned up
    interp('z = [a + b for a, b in [(1, 2), (3, 4)]]')
    isvalue(interp, 'z', [3, 7])
    assert 'a' not in interp.symtable
    assert 'b' not in interp.symtable

    # set and dict comprehensions too
    interp('s = {k for k in range(3)}')
    isvalue(interp, 's', {0, 1, 2})
    assert 'k' not in interp.symtable

    interp('d = {n: n*2 for n in range(3)}')
    isvalue(interp, 'd', {0: 0, 1: 2, 2: 4})
    assert 'n' not in interp.symtable

    # nested generators: each loop variable is cleaned up
    interp('m = [(i, j) for i in range(2) for j in range(3)]')
    isvalue(interp, 'm', [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)])
    assert 'i' not in interp.symtable
    isvalue(interp, 'j', 42)

@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("expr", ["[1/i for i in (1, 0)]",
                                  "{1/i for i in (1, 0)}",
                                  "{i: 1/i for i in (1, 0)}"])
def test_comprehension_no_leak_after_error(nested, expr):
    """Verify that loop variables do not leak if the comprehension fails."""
    interp = make_interpreter(nested_symtable=nested)
    for setup in ('', "i = 'outer'"):
        interp(textwrap.dedent(f"""
            caught = False
            {setup}
            try:
                {expr}
            except ZeroDivisionError:
                caught = True
            """))
        assert len(interp.error) == 0
        isvalue(interp, 'caught', True)
        if setup:
            isvalue(interp, 'i', 'outer')
        else:
            assert 'i' not in interp.symtable


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("expr", ["[i for i in (1, 2)]",
                                  "{i for i in (1, 2)}",
                                  "{i: i for i in (1, 2)}"])
def test_comprehension_keeps_shadowed_object(nested, expr):
    """Verify that a symbol shadowed in a comprehension stays the same object."""
    interp = make_interpreter(nested_symtable=nested)
    for value in ([1], (n for n in range(3))):  # a generator cannot be copied
        interp.symtable['i'] = value
        interp(f"x = {expr}")
        assert len(interp.error) == 0
        assert interp.symtable['i'] is value


@pytest.mark.parametrize("nested", [False, True])
def test_ifexp(nested):
    """test if expressions"""
    interp = make_interpreter(nested_symtable=nested)
    interp('x = 2')
    interp('y = 4 if x > 0 else -1')
    interp('z = 4 if x > 3 else -1')
    isvalue(interp, 'y', 4)
    isvalue(interp, 'z', -1)


@pytest.mark.parametrize("nested", [False, True])
def test_index_assignment(nested):
    """test indexing / subscripting on assignment"""
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp('x = arange(10)')
        interp('l = [1,2,3,4,5]')
        interp('l[0] = 0')
        interp('l[3] = -1')
        isvalue(interp, 'l', [0, 2, 3, -1, 5])
        interp('l[0:2] = [-1, -2]')
        isvalue(interp, 'l', [-1, -2, 3, -1, 5])
        interp('x[1] = 99')
        isvalue(interp, 'x', np.array([0, 99, 2, 3, 4, 5, 6, 7, 8, 9]))
        interp('x[0:2] = [9,-9]')
        isvalue(interp, 'x', np.array([9, -9, 2, 3, 4, 5, 6, 7, 8, 9]))

@pytest.mark.parametrize("nested", [False, True])
def test_reservedwords(nested):
    """test reserved words"""
    interp = make_interpreter(nested_symtable=nested)
    for w in ('and', 'as', 'while', 'raise', 'else',
              'class', 'del', 'def', 'import', 'None'):
        interp.error = []
        # noinspection PyBroadException
        try:
            interp("%s= 2" % w, show_errors=False, raise_errors=True)
        except Exception:
            pass

        check_error(interp, 'SyntaxError')

        for wval in ('True', 'False'):
            interp.error = []
            interp("%s= 2" % wval)
            check_error(interp, 'SyntaxError')

        for uval in ('eval', '__import__'):
            interp.error = []
            interp("%s= 2" % uval)
            check_error(interp, 'NameError')

@pytest.mark.parametrize("nested", [False, True])
def test_raise(nested):
    """test raise"""
    interp = make_interpreter(nested_symtable=nested)
    interp("raise NameError('bob')")
    check_error(interp, 'NameError', 'bob')

@pytest.mark.parametrize("nested", [False, True])
def test_finally_after_error(nested):
    """a finally block runs when no except clause handles the error"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
        out = []
        try:
            try:
                1/0
            finally:
                out.append('no handler')
        except ZeroDivisionError as exc:
            out.append(str(exc))
        try:
            try:
                1/0
            except KeyError:
                out.append('not reached')
            finally:
                out.append('other handler')
        except ZeroDivisionError as exc:
            out.append(str(exc))
        try:
            try:
                1/0
            except ZeroDivisionError:
                raise ValueError('from except')
            finally:
                out.append('error in except')
        except ValueError as exc:
            out.append(str(exc))
        try:
            try:
                1/0
            finally:
                raise ValueError('from finally')
        except ValueError as exc:
            out.append(str(exc))

        def func():
            try:
                1/0
            finally:
                return 'returned'
        out.append(func())
    """))
    assert len(interp.error) == 0
    isvalue(interp, 'out', ['no handler', 'division by zero',
                            'other handler', 'division by zero',
                            'error in except', 'from except',
                            'from finally', 'returned'])

    # without an outer try, the error is still reported
    interp(textwrap.dedent("""
        cleanup = False
        try:
            1/0
        finally:
            cleanup = True
        cleanup = 'not reached'
    """))
    isvalue(interp, 'cleanup', True)
    check_error(interp, 'ZeroDivisionError', 'division by zero')


@pytest.mark.parametrize("nested", [False, True])
def test_bare_raise(nested):
    """test raise without an exception in an except clause"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            try:
                x = 1/0
            except ZeroDivisionError:
                raise
            """))
    check_error(interp, 'ZeroDivisionError', 'division by zero')

    interp(textwrap.dedent("""
            def convert(val):
                try:
                    return int(val)
                except ValueError:
                    try:
                        {}['key']
                    except KeyError:
                        pass
                    if val == 'b':
                        raise
                    return -1

            out = []
            for val in ('1', 'a', 'b'):
                try:
                    out.append(convert(val))
                except ValueError as err:
                    out.append('invalid literal' in str(err))
            """))
    assert len(interp.error) == 0
    isvalue(interp, 'out', [1, -1, True])

    interp(textwrap.dedent("""
            try:
                try:
                    {}['key']
                except KeyError:
                    raise
            except KeyError as err:
                msg = str(err)
            """))
    assert len(interp.error) == 0
    isvalue(interp, 'msg', "'key'")

    interp("raise")
    check_error(interp, 'RuntimeError', 'No active exception to reraise')

@pytest.mark.parametrize("nested", [False, True])
def test_raise_from(nested):
    """test raise with a cause"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            try:
                x = 1/0
            except ZeroDivisionError as err:
                raise ValueError('bad x') from err
            """))
    check_error(interp, 'ValueError', 'bad x: division by zero')

@pytest.mark.parametrize("nested", [False, True])
def test_dict_unpacking(nested):
    """test "**" in a dict literal"""
    interp = make_interpreter(nested_symtable=nested)
    interp("a = {'x': 1, 'y': 2}")
    interp("b = {'y': 0, **a, 'z': 3, **{'x': 9}}")
    isvalue(interp, 'b', {'x': 9, 'y': 2, 'z': 3})

    interp("c = {**[('x', 1)]}")
    check_error(interp, 'TypeError')

@pytest.mark.parametrize("nested", [False, True])
def test_tryexcept_tuple(nested):
    """test except clause with a tuple of exception types"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            x = []
            for expr in ('1/0', '[1][5]'):
                try:
                    eval_it = 1/0 if expr == '1/0' else [1][5]
                except (IndexError, ZeroDivisionError) as err:
                    x.append(str(err))
            """))
    assert len(interp.error) == 0
    isvalue(interp, 'x', ['division by zero', 'list index out of range'])

    interp(textwrap.dedent("""
            try:
                y = 1/0
            except (KeyError, IndexError):
                y = 2
            """))
    check_error(interp, 'ZeroDivisionError')

@pytest.mark.parametrize("nested", [False, True])
def test_tryexcept(nested):
    """test try/except"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            x = 5
            try:
                x = x/0
            except ZeroDivisionError:
                print( 'Error Seen!')
                x = -999
            """))
    isvalue(interp, 'x', -999)

    interp(textwrap.dedent("""
            x = -1
            try:
                x = x/0
            except ZeroDivisionError:
                pass
            """))
    isvalue(interp, 'x', -1)

    interp(textwrap.dedent("""
            x = 15
            try:
                raise Exception()
                x = 20
            except Exception:
                pass
            """))
    isvalue(interp, 'x', 15)

@pytest.mark.parametrize("nested", [False, True])
def test_tryelsefinally(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def dotry(x, y):
                out, ok, clean = 0, False, False
                try:
                    out = x/y
                except ZeroDivisionError:
                    out = -1
                else:
                    ok = True
                finally:
                    clean = True
                return out, ok, clean
            """))
    interp("val, ok, clean = dotry(1, 2.0)")
    interp("print(ok, clean)")
    isnear(interp, "val", 0.5)
    isvalue(interp, "ok", True)
    isvalue(interp, "clean", True)

    interp("val, ok, clean = dotry(1, 0.0)")
    isvalue(interp, "val", -1)
    isvalue(interp, "ok", False)
    isvalue(interp, "clean", True)

    interp(textwrap.dedent("""
         i = 0
         y = 0
         while i == 0:
             try:
                 x = missing_variable
             except Exception:
                 i = -1
             # after exception handled
             y = 1
    """))
    isvalue(interp, "i", -1)
    isvalue(interp, "y", 1)


    interp(textwrap.dedent("""
        after_val = 0
        if after_val < 1:
            x, y = 10, 0
            out, ran_else, ran_finally = 0, False, False
            try:
                out = x/y
            except ZeroDivisionError:
                out = -1
            else:
                ran_else = True
            finally:
                ran_finally = True
            after_val = 2
    """))

    isvalue(interp, "out", -1)
    isvalue(interp, "ran_else", False)
    isvalue(interp, "ran_finally", True)
    isvalue(interp, "after_val", 2)

    interp(textwrap.dedent("""
        after_val = 0
        if after_val < 1:
            x, y = 10, 5
            out, ran_else, ran_finally = 0, False, False
            try:
                out = x/y
            except ZeroDivisionError:
                out = -1
            else:
                ran_else = True
            finally:
                ran_finally = True
            after_val = 3
    """))
    isnear(interp, "out", 2.0)
    isvalue(interp, "ran_else", True)
    isvalue(interp, "ran_finally", True)
    isvalue(interp, "after_val", 3)




@pytest.mark.parametrize("nested", [False, True])
def test_function1(nested):
    """test function definition and running"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def fcn(x, scale=2):
                'test function'
                out = sqrt(x)
                if scale > 1:
                    out = out * scale
                return out
            """))
    interp("a = fcn(4, scale=9)")
    isvalue(interp, "a", 18)
    interp("a = fcn(9, scale=0)")
    isvalue(interp, "a", 3)
    interp("print(fcn)")
    check_output(interp, '<Procedure fcn(x, scale=')
    interp("a = fcn()")
    check_error(interp, 'TypeError', 'takes at least 1 arguments, got 0')
    interp("a = fcn(3,4,5,6,7)")
    check_error(interp, 'TypeError', 'expected at most 2, got')
    interp("a = fcn(77.0, other='what?')")
    check_error(interp, 'TypeError', 'extra keyword arguments for')


@pytest.mark.parametrize("nested", [False, True])
def test_function_vararg(nested):
    """test function with var args"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def fcn(*args):
                'test varargs function'
                out = 0
                for i in args:
                    out = out + i*i
                return out
            """))
    interp("o = fcn(1,2,3)")
    isvalue(interp, 'o', 14)
    interp("print(fcn)")
    check_output(interp, '<Procedure fcn(')


@pytest.mark.parametrize("nested", [False, True])
def test_function_kwargs(nested):
    """test function with kw args, no **kws"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def fcn(x=0, y=0, z=0, t=0, square=False):
                'test kwargs function'
                out = 0
                for i in (x, y, z, t):
                    if square:
                        out = out + i*i
                    else:
                        out = out + i
                return out
            """))
    interp("print(fcn)")
    check_output(interp, '<Procedure fcn(square')
    interp("o = fcn(x=1, y=2, z=3, square=False)")
    isvalue(interp, 'o', 6)
    interp("o = fcn(x=1, y=2, z=3, square=True)")
    isvalue(interp, 'o', 14)
    interp("o = fcn(3, 4, 5)")
    isvalue(interp, 'o', 12)
    interp("o = fcn(0, -1, 1)")
    isvalue(interp, 'o', 0)
    interp("o = fcn(0, -1, 1, square=True)")
    isvalue(interp, 'o', 2)
    interp("o = fcn(1, -1, 1, 1, True)")
    isvalue(interp, 'o', 4)
    interp("o = fcn(x=1, y=2, z=3, t=-2)")
    isvalue(interp, 'o', 4)
    interp("o = fcn(x=1, y=2, z=3, t=-12, s=1)")
    check_error(interp, 'TypeError', 'extra keyword arg')
    interp("o = fcn(x=1, y=2, y=3)")
    check_error(interp, 'SyntaxError')
    interp("o = fcn(0, 1, 2, 3, 4, 5, 6, 7, True)")
    check_error(interp, 'TypeError', 'too many arguments')

@pytest.mark.parametrize("nested", [False, True])
def test_function_kwargs1(nested):
    """test function with **kws arg"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def fcn(square=False, **kws):
                'test varargs function'
                out = 0
                for i in kws.values():
                    if square:
                        out = out + i*i
                    else:
                        out = out + i
                return out
            """))
    interp("print(fcn)")
    check_output(interp, '<Procedure fcn(square')
    interp("o = fcn(x=1, y=2, z=3, square=False)")
    isvalue(interp, 'o', 6)
    interp("o = fcn(x=1, y=2, z=3, square=True)")
    isvalue(interp, 'o', 14)

@pytest.mark.parametrize("nested", [False, True])
def test_function_kwargs2(nested):
    """test function with positional and **kws args"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def fcn(x, y):
                'test function'
                return x + y**2
            """))
    interp("print(fcn)")
    check_output(interp, '<Procedure fcn(x,')
    interp("o = -1")
    interp("o = fcn(2, 1)")
    isvalue(interp, 'o', 3)
    interp("o = fcn(x=1, y=2)")
    isvalue(interp, 'o', 5)
    interp("o = fcn(y=2, x=7)")
    isvalue(interp, 'o', 11)
    interp("o = fcn(1, y=2)")
    isvalue(interp, 'o', 5)
    interp("o = fcn(1, x=2)")
    check_error(interp, 'TypeError')

@pytest.mark.parametrize("nested", [False, True])
def test_kwargx(nested):
    """test passing and chaining in **kwargs"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
    def inner(foo=None, bar=None):
        return (foo, bar)

    def outer(**kwargs):
        return inner(**kwargs)
    """))

    ret = interp("inner(foo='a', bar=2)")
    assert ret == ('a', 2)
    ret = interp("outer(foo='a', bar=7)")
    assert ret == ('a', 7)
    ret = interp("outer(**dict(foo='b', bar=3))")
    assert ret == ('b', 3)


@pytest.mark.parametrize("nested", [False, True])
def test_nested_functions(nested):
    interp = make_interpreter(nested_symtable=nested)
    setup = """
    def a(x=10):
            if x > 5:
                return 1
            return -1

    def b():
            return 2.5

    def c(x=10):
            x = a(x=x)
            y = b()
            return x + y
     """
    interp(textwrap.dedent(setup))
    interp("o1 = c()")
    interp("o2 = c(x=0)")
    isvalue(interp, 'o1', 3.5)
    isvalue(interp, 'o2', 1.5)

@pytest.mark.parametrize("nested", [False, True])
def test_lambda(nested):
    """test using lambda definitions"""
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
    my_func = lambda x: 2 + 3*x
    out = my_func(3)
    """))
    assert len(interp.error) == 0
    isvalue(interp, 'out', 11.0)


@pytest.mark.parametrize("nested", [False, True])
def test_astdump(nested):
    """test ast parsing and dumping"""
    interp = make_interpreter(nested_symtable=nested)
    astnode = interp.parse('x = 1')
    assert isinstance(astnode, ast.Module)
    assert isinstance(astnode.body[0], ast.Assign)
    assert isinstance(astnode.body[0].targets[0], ast.Name)
    assert isinstance(astnode.body[0].value, ast.Constant)
    assert astnode.body[0].targets[0].id == 'x'
    assert astnode.body[0].value.value == 1
    dumped = interp.dump(astnode.body[0])
    assert dumped.startswith('Assign')

@pytest.mark.parametrize("nested", [False, True])
def test_get_ast_names(nested):
    """test ast_names"""
    interp = make_interpreter(nested_symtable=nested)
    interp('x = 12')
    interp('y = 9.9')
    astnode = interp.parse('z = x + y/3')
    names = get_ast_names(astnode)
    assert 'x' in names
    assert 'y' in names
    assert 'z' in names


@pytest.mark.parametrize("nested", [False, True])
def test_safe_funcs(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp("'*'*(2<<17)")
    check_error(interp, None)
    interp("'*'*(1+2<<17)")
    check_error(interp, 'RuntimeError')
    interp("'*'*(2<<17) + '*'")
    check_error(interp, 'RuntimeError')
    interp("1.01**10000")
    check_error(interp, None)
    interp("1.01**10001")
    check_error(interp, 'RuntimeError')
    interp("1.5**10000")
    check_error(interp, 'OverflowError')
    interp("1<<1000")
    check_error(interp, None)
    interp("1<<1001")
    check_error(interp, 'RuntimeError')

@pytest.mark.parametrize("nested", [False, True])
def test_safe__numpyfuncs(nested):
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp("arg = linspace(0, 20000, 21)")
        interp("a = 3**arg")
        check_error(interp, 'RuntimeError')
        interp("a = 100 << arg")
        check_error(interp, 'RuntimeError')


@pytest.mark.parametrize("nested", [False, True])
def test_safe_open(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp('open("foo1", "wb")')
    check_error(interp, 'RuntimeError')
    interp('open("foo2", "rb")')
    check_error(interp, 'FileNotFoundError')
    interp('open("foo3", "rb", 2<<18)')
    check_error(interp, 'RuntimeError')

@pytest.mark.parametrize("nested", [False, True])
def test_recursionlimit(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp("""def foo(): return foo()\nfoo()""")
    check_error(interp, 'RecursionError')

@pytest.mark.parametrize("nested", [False, True])
def test_kaboom(nested):
    """ test Ned Batchelder's 'Eval really is dangerous'
    - Kaboom test (and related tests)"""
    interp = make_interpreter(nested_symtable=nested)
    interp("""(lambda fc=(lambda n: [c for c in ().__class__.__bases__[0].__subclasses__() if c.__name__ == n][0]):
    fc("function")(fc("code")(0,0,0,0,"KABOOM",(),(),(),"","",0,""),{})()
)()""")
    check_error(interp, 'AttributeError')  # Safe, unassigned lambda is not supported

    interp("""[print(c) for c in ().__class__.__bases__[0].__subclasses__()]""")  # Try a portion of the kaboom...

    check_error(interp, 'AttributeError', '__class__')  # Safe, unsafe dunders are not supported
    interp("9**9**9**9**9**9**9**9")
    check_error(interp, 'RuntimeError')  # Safe, safe_pow() catches this
    s = 'x = ' + '('*100 + '1' + ')'*100
    interp(s)
    if version_info.minor > 8:
        isvalue(interp, 'x', 1)
        check_error(interp, None)
    else:
        check_error(interp, 'RuntimeError')  # Hmmm, this is caught, but its still concerning...
    interp("compile('xxx')")
    check_error(interp, 'NameError')  # Safe, compile() is not supported

@pytest.mark.parametrize("nested", [False, True])
def test_exit_value(nested):
    """test expression eval - last exp. is returned by interpreter"""
    interp = make_interpreter(nested_symtable=nested)
    z = interp("True")
    assert z
    z = interp("x = 1\ny = 2\ny == x + x\n")
    assert z
    z = interp("x = 42\nx")
    assert  z == 42
    isvalue(interp, 'x', 42)
    z = interp("""def foo(): return 42\nfoo()""")
    assert z == 42

@pytest.mark.parametrize("nested", [False, True])
def test_interpreter_run(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp('a = 12')
    interp.run('b = a + 2')
    isvalue(interp, 'b', 14)

    node = interp.parse('c = b - 7')
    interp.eval(node)
    isvalue(interp, 'c', 7)



@pytest.mark.parametrize("nested", [False, True])
def test_removenodehandler(nested):
    interp = make_interpreter(nested_symtable=nested)
    handler = interp.remove_nodehandler('ifexp')
    interp('testval = 300')
    interp('bogus = 3 if testval > 100 else 1')
    check_error(interp, 'NotImplementedError')

    interp.set_nodehandler('ifexp', handler)
    interp('bogus = 3 if testval > 100 else 1')
    isvalue(interp, 'bogus', 3)

@pytest.mark.parametrize("nested", [False, True])
def test_set_default_nodehandler(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp.set_nodehandler('import')
    interp.set_nodehandler('importfrom')
    interp('import ast')
    check_error(interp, None)

    interp('import notavailable')
    check_error(interp, 'ImportError')

    interp('from time import ctime, strftime')
    check_error(interp, None)
    interp('from time import ctime as tclock, strftime as s')
    check_error(interp, None)
    interp('import ast as pyast')
    check_error(interp, None)
    interp('x = pyast.parse("a = 1.0  + 3.4")')
    check_error(interp, None)

    interp.remove_nodehandler('import')
    interp.remove_nodehandler('importfrom')
    interp('from time import ctime')
    check_error(interp, 'NotImplementedError')


@pytest.mark.parametrize("nested", [False, True])
def test_interpreter_opts(nested):
    i1 = Interpreter(no_ifexp=True, nested_symtable=nested)
    assert i1.node_handlers['ifexp'] == i1.unimplemented

    i1('y = 4 if x > 0 else -1')
    errtype, errmsg = i1.error[0].get_error()
    assert errtype == 'NotImplementedError'

    conf = {k: v for k, v in i1.config.items()}
    conf['ifexp'] = True

    imin = Interpreter(minimal=True, nested_symtable=nested)
    assert not imin.config['ifexp']
    assert not imin.config['importfrom']
    assert not imin.config['augassign']
    assert not imin.config['with']

    imin('import socket')
    assert len(imin.error) > 0
    imin.error = []
    imin('x = 9')
    imin('y = 4 if x > 0 else -1')
    assert len(imin.error) > 0


    ix = Interpreter(with_import=True, with_importfrom=True, nested_symtable=nested)
    assert ix.node_handlers['ifexp'] != ix.unimplemented
    assert ix.node_handlers['import'] != ix.unimplemented
    assert ix.node_handlers['importfrom'] != ix.unimplemented

    ix('import socket')
    assert len(ix.error) == 0
    ix('from pathlib import Path')
    assert len(ix.error) == 0
    ix('from pathlib import not_importable')
    assert len(ix.error) > 0

    ix.error = []
    ix('import nq77spr23as_module_not_avaiable')
    assert len(ix.error) > 0

    i2 = Interpreter(config=conf, nested_symtable=nested)
    assert i2.node_handlers['ifexp'] != i2.unimplemented
    assert i2.node_handlers['import'] == i2.unimplemented
    i2('import socket')
    assert len(i2.error) > 0
    i2.error = []
    i2('x = 9')
    i2('y = 4 if x > 0 else -1')
    assert len(i2.error) == 0


@pytest.mark.parametrize("nested", [False, True])
def test_get_user_symbols(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp("x = 1.1\ny = 2.5\nz = 788\n")
    usersyms = interp.user_defined_symbols()
    assert 'x' in usersyms
    assert 'y' in usersyms
    assert 'z' in usersyms
    assert 'foo' not in usersyms

@pytest.mark.parametrize("nested", [False, True])
def test_custom_symtable(nested):
    "test making and using a custom symbol table"
    if np is not None:
        def cosd(x):
            "cos with angle in degrees"
            return np.cos(np.radians(x))

        def sind(x):
            "sin with angle in degrees"
            return np.sin(np.radians(x))

        def tand(x):
            "tan with angle in degrees"
            return np.tan(np.radians(x))

        sym_table = make_symbol_table(cosd=cosd, sind=sind, tand=tand,
                                      nested=nested, name='mysymtable')
        aeval = Interpreter(symtable=sym_table)
        aeval("x1 = sind(30)")
        aeval("x2 = cosd(30)")
        aeval("x3 = tand(45)")

        x1 = aeval.symtable['x1']
        x2 = aeval.symtable['x2']
        x3 = aeval.symtable['x3']

        assert_allclose(x1, 0.50, rtol=0.001)
        assert_allclose(x2, 0.866025, rtol=0.001)
        assert_allclose(x3, 1.00, rtol=0.001)

        repr1 = repr(sym_table)
        if nested:
            repr2 = sym_table._repr_html_()
            assert 'Group' in repr1
            assert '<caption>Group' in repr2
        else:
            assert isinstance(repr1, str)


@pytest.mark.parametrize("nested", [False, True])
def test_numpy_renames_in_custom_symtable(nested):
    """test that numpy renamed functions are in symtable"""
    if np is not None:
        sym_table = make_symbol_table(nested=nested)
        lnfunc = sym_table.get('ln', None)
        assert lnfunc is not None

@pytest.mark.parametrize("nested", [False, True])
def test_readonly_symbols(nested):
    def foo():
        return 31

    usersyms = {
        "a": 10,
        "b": 11,
        "c": 12,
        "d": 13,
        "foo": foo,
        "bar": foo,
        "x": 5,
        "y": 7
        }

    aeval = Interpreter(usersyms=usersyms, nested_symtable=nested,
                        readonly_symbols={"a", "b", "c", "d", "foo", "bar"})

    aeval("a = 20")
    aeval("def b(): return 100")
    aeval("c += 1")
    aeval("del d")
    aeval("def foo(): return 55")
    aeval("bar = None")
    aeval("x = 21")
    aeval("y += a")

    assert aeval("a") == 10
    assert aeval("b") == 11
    assert aeval("c") == 12
    assert aeval("d") == 13
    assert aeval("foo()") == 31
    assert aeval("bar()") == 31
    assert aeval("x") == 21
    assert aeval("y") == 17

    assert aeval("abs(8)") == 8
    assert aeval("abs(-8)") == 8
    aeval("def abs(x): return x*2")
    assert aeval("abs(8)") == 16
    assert aeval("abs(-8)") == -16

    aeval2 = Interpreter(builtins_readonly=True)

    assert aeval2("abs(8)") == 8
    assert aeval2("abs(-8)") == 8
    aeval2("def abs(x): return x*2")
    assert aeval2("abs(8)") == 8
    assert aeval2("abs(-8)") == 8

@pytest.mark.parametrize("nested", [False, True])
def test_chained_compparisons(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp('a = 7')
    interp('b = 12')
    interp('c = 19')
    interp('d = 30')
    assert interp('a < b < c < d')
    assert not interp('a < b < c/88 < d')
    assert not interp('a < b < c < d/2')

@pytest.mark.parametrize("nested", [False, True])
def test_array_compparisons(nested):
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp("sarr = arange(8)")
        sarr = np.arange(8)
        ox1 = interp("sarr < 4.3")
        assert np.all(ox1 == (sarr < 4.3))
        ox1 = interp("sarr == 4")
        assert np.all(ox1 == (sarr == 4))

@pytest.mark.parametrize("nested", [False, True])
def test_minimal(nested):
    aeval = Interpreter(builtins_readonly=True, minimal=True)
    aeval("a_dict = {'a': 1, 'b': 2, 'c': 3, 'd': 4}")
    assert aeval("a_dict['a'] == 1")
    assert aeval("a_dict['c'] == 3")

@pytest.mark.parametrize("nested", [False, True])
def test_partial_exception(nested):
    sym_table = make_symbol_table(sqrt=partial(math.sqrt), nested=nested)
    aeval = Interpreter(symtable=sym_table)

    assert aeval("sqrt(4)") == 2

    # Calling sqrt(-1) should raise a ValueError. When the interpreter
    # encounters an exception, it attempts to form an error string that
    # uses the function's __name__ attribute. Partials don't have a
    # __name__ attribute, so we want to make sure that an AttributeError is
    # not raised.

    aeval("sqrt(-1)")
    errx = aeval.error.pop()
    assert errx.exc == ValueError

@pytest.mark.parametrize("nested", [False, True])
def test_inner_return(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
    def func():
         loop_cnt = 0
         for i in range(5):
             for k in range(5):
                 loop_cnt += 1
             return (i, k, loop_cnt)
    """))
    out = interp("func()")
    assert out == (0, 4, 5)

@pytest.mark.parametrize("nested", [False, True])
def test_loop_interrupts_match_python(nested):
    """break, continue and return in nested loops and in the else blocks of loops"""
    code = textwrap.dedent("""
        def return_from_inner_for():
            while True:
                for i in range(3):
                    return 'found'

        def return_none_from_inner_while():
            while True:
                while True:
                    return

        def while_test_after_continue():
            i = 0
            while i < 3:
                i += 1
                if i == 100:
                    break
                continue
            return i

        def else_after_continue():
            out = []
            for i in range(3):
                continue
            else:
                out.append('for')
            return out

        def interrupts_in_else():
            out = []
            for i in range(5):
                for j in range(2):
                    pass
                else:
                    if i == 1:
                        continue
                    if i == 3:
                        break
                out.append(i)
            return out

        results = [return_from_inner_for(), return_none_from_inner_while(),
                   while_test_after_continue(), else_after_continue(),
                   interrupts_in_else()]
    """)
    expected = {}
    exec(code, expected)
    interp = make_interpreter(nested_symtable=nested)
    interp(code)
    assert len(interp.error) == 0
    assert interp.symtable['results'] == expected['results']


@pytest.mark.parametrize("nested", [False, True])
def test_nested_break(nested):
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
    def func_w():
        for k in range(5):
            if k == 4:
                break
            something = 100
        return k
    """))
    assert 4 == interp("func_w()")

@pytest.mark.parametrize("nested", [False, True])
def test_pow(nested):
    interp = make_interpreter(nested_symtable=nested)
    assert 2**-2 == interp("2**-2")

@pytest.mark.parametrize("nested", [False, True])
def test_stringio(nested):
    """ test using stringio for output/errors """
    out = StringIO()
    err = StringIO()
    interp = make_interpreter(nested_symtable=nested,
                              writer=out, err_writer=err)
    interp("print('out')")
    assert out.getvalue() == 'out\n'

@pytest.mark.parametrize("nested", [False, True])
def test_gh129(nested):
    """ test that errors are propagated correctly, GH #129
    """
    interp = make_interpreter(nested_symtable=nested)
    interp('one, two, default  = 1, 2, 3')
    interp(textwrap.dedent("""
    try:
        output = some_var
    except NameError:
        output = None
    foo = output or default
    """))
    assert len(interp.error) == 0
    assert interp('foo') == 3

@pytest.mark.parametrize("nested", [False, True])
def test_no_duplicate_exception(nested):
    """ test that errors are not repeated GH #132
    """
    interp = make_interpreter(nested_symtable=nested)
    interp.run("print(hi)", with_raise=False)
    assert len(interp.error) == 1
    assert interp.error[0].exc == NameError

    # with plain eval too
    interp.error = []
    interp("print(hi)", raise_errors=False)
    assert len(interp.error) == 1
    assert interp.error[0].exc == NameError

@pytest.mark.parametrize("nested", [False, True])
def test_raise_errors_unknown_symbol(nested):
    """ test that raise_error raises corret error type. GH #133
    """
    interp = make_interpreter(nested_symtable=nested)
    interp.error = []
    try:
        saw_exception = False
        interp.run("unknown_value", with_raise=True)
    except NameError:
        saw_exception = True
    assert saw_exception
    assert len(interp.error) == 1
    assert interp.error[0].exc == NameError

@pytest.mark.parametrize("nested", [False, True])
def test_delete_slice(nested):
    """ test that a slice can be deleted"""

    interp = make_interpreter(nested_symtable=nested)
    interp.run("dlist = [1,3,5,7,9,11,13,15,17,19,21]")
    interp.run("del dlist[4:7]")
    assert interp("dlist") == [1, 3, 5, 7, 15, 17, 19, 21]

    if nested:
        interp.run("g = Group()")
        interp.run("g.dlist = [1,3,5,7,9,11,13,15,17,19,21]")
        interp.run("del g.dlist[4:7]")
        assert interp("g.dlist") == [1, 3, 5, 7, 15, 17, 19, 21]

@pytest.mark.parametrize("nested", [False, True])
def test_unsafe_procedure_access(nested):
    """
    addressing https://github.com/lmfit/asteval/security/advisories/GHSA-vp47-9734-prjw
    """
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            def my_func(x, y):
                return x+y

            my_func.__body__[0]  = 'something else'

     """),  raise_errors=False)

    error = interp.error[0]
    etype, fullmsg = error.get_error()
    assert 'no safe attribute' in error.msg
    assert etype == 'AttributeError'

@pytest.mark.parametrize("nested", [False, True])
def test_unsafe_format_string_access(nested):
    """
    addressing https://github.com/lmfit/asteval/security/advisories/GHSA-3wwr-3g9f-9gc7
    """
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            f"{dict:'\\x7B__fstring__.__class__.s\\x7D'}"

     """),  raise_errors=False)

    error = interp.error[0]
    etype, fullmsg = error.get_error()
    assert 'no safe attribute' in error.msg
    assert etype == 'AttributeError'

@pytest.mark.parametrize("nested", [False, True])
def test_unsafe_attr_dtypes(nested):
    """
    addressing https://github.com/lmfit/asteval/security/advisories/GHSA-3wwr-3g9f-9gc7
    """
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            '{0}'.format(dict)
     """),  raise_errors=False)

    error = interp.error[0]
    etype, fullmsg = error.get_error()
    assert 'no safe attribute' in error.msg
    assert etype == 'AttributeError'

    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            str.format('{0}', dict)
     """),  raise_errors=False)

    error = interp.error[0]
    etype, fullmsg = error.get_error()
    assert 'no safe attribute' in error.msg
    assert etype == 'AttributeError'


@pytest.mark.parametrize("nested", [False, True])
def test_naming_exceptions(nested):
    """ fixing Github issue #137"""
    interp = make_interpreter(nested_symtable=nested)
    try_with_named_error = textwrap.dedent("""
         try:
            2 + ''
         except Exception as my_error:
            print(my_error)
     """)

    interp(try_with_named_error, raise_errors=True)
    out = read_stdout(interp)
    assert 'unsupported operand' in out
    assert len(interp.error) == 0

@pytest.mark.parametrize("nested", [False, True])
def test_keyword_and_positional_only_args(nested):
    """arguments after '*' and before '/' in a function definition"""
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
    def f(a, /, b=2, *, c, d=4):
        return [a, b, c, d]
    def g(a, /, **kw):
        return [a, kw]
    def h(*args, key=None):
        return [args, key]
    r1 = f(1, c=3)
    r2 = f(1, b=5, c=3, d=6)
    r3 = g(1, a=2)
    r4 = h(1, 2, key=3)
    r5 = (lambda x, *, y=1: x + y)(1, y=2)
    """))
    check_error(interp, None)
    assert interp.symtable['r1'] == [1, 2, 3, 4]
    assert interp.symtable['r2'] == [1, 5, 3, 6]
    assert interp.symtable['r3'] == [1, {'a': 2}]
    assert interp.symtable['r4'] == [(1, 2), 3]
    assert interp.symtable['r5'] == 3

    for bad in ('f(1)', 'f(1, 2, 3)', 'f(a=1, c=3)'):
        interp.error = []
        interp(bad, show_errors=False)
        check_error(interp, 'TypeError')


@pytest.mark.parametrize("nested", [False, True])
def test_augassign(nested):
    """test augassin """
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
    x = 15
    x += 3

    y = 6.6
    y /= sqrt(4)

    t = 3.1
    t *= 8
    """))
    isnear(interp, "x", 18)
    isnear(interp, "y", 3.30)
    isnear(interp, "t", 24.8)


@pytest.mark.parametrize("nested", [False, True])
def test_augassign_inplace(nested):
    """augmented assignment changes a mutable object in place"""
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
    a = [1]
    b = a
    a += [2]
    d = {'k': [1]}
    inner = d['k']
    d['k'] *= 2
    s = {1}
    t = s
    s |= {2}
    u = (1,)
    v = u
    u += (2,)
    """))
    check_error(interp, None)
    assert interp.symtable['b'] == [1, 2]
    assert interp.symtable['inner'] == [1, 1]
    assert interp.symtable['t'] == {1, 2}
    assert interp.symtable['v'] == (1,)


@pytest.mark.parametrize("nested", [False, True])
def test_augassign_lineno(nested):
    """test lineno on augassign operation"""
    interp = make_interpreter(nested_symtable=nested)

    interp(textwrap.dedent("""
    x = 1
    x /= 0
    """))
    check_error(interp, 'ZeroDivisionError', 'x /= 0')
    assert interp.error[0].lineno == 3

@pytest.mark.parametrize("nested", [False, True])
def test_unreachable_statement_while_loop(nested):
    """unreachable statement inside while loop"""

    interp = make_interpreter(nested_symtable=nested)
    interp("""
def f():
    return "ok"

x_before = 0
x_after = 0
while True:
    x_before += 1
    _ = f()
    x_after += 1
    if x_after >= 10:
        break

result = (x_before, x_after)

xa = xb = 0
for i in range(4):
    xb += 1
    _ = f()
    xa += 1
result2 = (xb, xa)

""")

    (x, y) = interp("result")
    assert x == 10
    assert y == 10
    (x, y) = interp("result2")
    assert x == 4
    assert y == 4


@pytest.mark.parametrize("nested", [False, True])
def test_lambda_exception_cleared(nested):
    """ an exception in a function or lambda should not
        preveent the function or lambda from being used GH #148
    """
    interp = make_interpreter(nested_symtable=nested)
    func = interp('lambda x: 1.0/x')
    a4 = func(4)
    assert a4 > 0.249998
    assert a4 < 0.250002

    a1 = func(1.0)
    assert a1 > 0.999998
    assert a1 < 1.000002

    exc = None
    try:
        func(0)
    except ZeroDivisionError as e:
        exc = e
    except Exception as e:
        exc = e
    assert isinstance(exc, ZeroDivisionError)

    a2 = func(2)
    assert a2 > 0.499998
    assert a2 < 0.500002

@pytest.mark.parametrize("nested", [False, True])
def test_exiting_exceptions(nested):
    "test that SystemExit, GeneratorExit or not allowed"
    interp = make_interpreter(nested_symtable=nested)
    interp("x = 23")
    interp("raise SystemExit")
    check_error(interp, 'NameError')
    interp("x = 25")
    interp("raise GeneratorExit")
    check_error(interp, 'NameError')
    interp.parse("raise GeneratorExit")
    check_error(interp, 'NameError')

    interp("x = 30")
    interp("raise KeyboardInterrupt")
    check_error(interp, 'RuntimeError')
    interp("x = 33")
    interp("raise BaseException")
    check_error(interp, 'RuntimeError')


@pytest.mark.parametrize("nested", [False, True])
def test_unsafe_ndarray_attrs(nested):
    "test that ndarrays cannot access ctypes, dump, and tofile"
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp("arr = arange(100)/5.0")
        interp("y = arr.ctypes")
        check_error(interp, 'AttributeError')
        interp("y = 'clear'")
        interp("arr.dump('foo')")
        check_error(interp, 'AttributeError')
        interp("y = 'clear'")
        interp("arr.tofile('file.out')")
        check_error(interp, 'AttributeError')


@pytest.mark.parametrize("nested", [False, True])
def test_unsafe_ndarray_subclass_attrs(nested):
    "test that ndarray subclasses (as classes) cannot access dump and tofile"
    if np is not None:
        interp = make_interpreter(nested_symtable=nested)
        interp("arr = arange(10)/5.0")
        interp("matrix.tofile(arr, 'file.out')")
        check_error(interp, 'AttributeError')
        interp("y = 'clear'")
        interp("matrix.dump(arr, 'file.out')")
        check_error(interp, 'AttributeError')
        interp("y = 'clear'")
        interp("y = ndarray.tofile")
        check_error(interp, 'AttributeError')


@pytest.mark.parametrize("nested", [False, True])
def test_type_returns_string(nested):
    "test that 'type(x)' returns a string, not a type"
    interp = make_interpreter(nested_symtable=nested)
    interp("d1 = {'a': '3', 'b': 4, 'c': 5}")
    interp("t1 = type(d1)")
    interp("t2 = type(None)")
    tval = interp.symtable.get('t1')
    assert isinstance(tval, str)

    tval = interp.symtable.get('t2')
    assert isinstance(tval, str)


@pytest.mark.parametrize("nested", [False, True])
def test_finally_runs_on_return_and_break(nested):
    "test that finally blocks run on return and break"
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
        out = []
        def f():
            try:
                return 1.5
            finally:
                out.append('finally')
        xret = f()
        ox = []
        for i in range(7):
            try:
                break
            finally:
                ox.append('after break')
        """))
    check_error(interp, None)
    assert interp.symtable['xret'] == 1.5
    assert interp.symtable['out'] == ['finally']
    assert interp.symtable['ox'] == ['after break']
    assert interp.symtable['i'] == 0


@pytest.mark.parametrize("nested", [False, True])
def test_return_and_interrupt_in_else_and_finally(nested):
    "test return, break, and continue in the else and finally blocks"
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
        out = []
        def noop():
            return 0
        def return_in_else():
            try:
                x = 1
            except ValueError:
                pass
            else:
                return 'else'
            finally:
                noop()
            return 'end'
        def return_in_finally():
            try:
                return 'try'
            finally:
                return 'finally'
        def return_in_try():
            try:
                return 'try'
            except ValueError:
                pass
            else:
                out.append('else')
            finally:
                noop()
            return 'end'
        def break_in_finally():
            for i in range(3):
                try:
                    return 'try'
                finally:
                    break
            return 'end'
        ret = [return_in_else(), return_in_finally(), return_in_try(), break_in_finally()]
        cont, brk = [], []
        for i in range(4):
            try:
                pass
            except ValueError:
                pass
            else:
                if i == 1:
                    continue
            cont.append(i)
        for i in range(4):
            try:
                pass
            finally:
                if i == 2:
                    break
            brk.append(i)
        """))
    check_error(interp, None)
    assert interp.symtable['ret'] == ['else', 'finally', 'try', 'end']
    assert interp.symtable['out'] == []
    assert interp.symtable['cont'] == [0, 2, 3]
    assert interp.symtable['brk'] == [0, 1]


@pytest.mark.parametrize("nested", [False, True])
def test_tryexcept_raise(nested):
    """test that except catches a raise statement"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            x = []
            try:
                raise ValueError('a')
            except ValueError as err:
                x.append(str(err))
            try:
                raise KeyError
            except LookupError:
                x.append('class')
            """))
    assert len(interp.error) == 0
    isvalue(interp, 'x', ['a', 'class'])

    interp(textwrap.dedent("""
            try:
                raise ValueError('b')
            except KeyError:
                pass
            """))
    check_error(interp, 'ValueError')

@pytest.mark.parametrize("nested", [False, True])
def test_tryexcept_message_per_error(nested):
    """test that each caught exception has its own message"""
    interp = make_interpreter(nested_symtable=nested)
    interp(textwrap.dedent("""
            x = []
            for val in ('a', 'b'):
                try:
                    int(val)
                except ValueError as err:
                    x.append(str(err).split(': ')[-1])
            """))
    assert len(interp.error) == 0
    isvalue(interp, 'x', ["'a'", "'b'"])

@pytest.mark.parametrize("nested", [False, True])
def test_with_getattr(nested):
    """test that using with_getattr and with_setattr work"""

    interp = make_interpreter(nested_symtable=nested, with_getattr=True)
    interp("x = ['a', 'b', 'c']")
    interp("count_method = getattr(x, 'count')")
    interp("has_reverse = hasattr(x, 'reverse')")
    interp("x_a_count = count_method('a')")

    assert len(interp.error) == 0
    isvalue(interp, 'has_reverse', True)
    isvalue(interp, 'x_a_count', 1)

    # use Group to allow setattr
    interp = make_interpreter(nested_symtable=nested,
                              user_symbols={'group': Group},
                              with_setattr=True)

    interp('g1 = group(a = 3.0, b=7)')
    interp('setattr(g1, "c", 92)')

    assert len(interp.error) == 0
    interp('g1_c = g1.c')
    isvalue(interp, 'g1_c', 92)



@pytest.fixture(params=[True, False], ids=['nested', 'flat'])
def interp(request):
    return Interpreter(nested_symtable=request.param, writer=StringIO(),
                       err_writer=StringIO())


def errors(interp):
    return [e.get_error()[0] for e in interp.error]


def test_is_hashable():
    assert is_hashable(1)
    assert not is_hashable([1])


def test_empty():
    e = Empty()
    assert not e.__nonzero__()
    assert repr(e) == 'Empty'


def test_exception_holder_repr():
    eh = ExceptionHolder(None, exc=ValueError, msg='bad')
    assert repr(eh) == f"ExceptionHolder({ValueError}, bad)"


def test_group_behaviors():
    g = Group(name='g')
    assert g == g
    assert not (g == Group(name='g'))   # equality is identity
    with pytest.raises(SyntaxError):
        setattr(g, 'bad name', 1)
    assert g.__getattr__('missing', 5) == 5
    with pytest.raises(AttributeError):
        g.__getattr__('missing')
    with pytest.raises(SyntaxError):
        g['bad name'] = 1
    g['ok'] = 2
    assert g.ok == 2


def test_group_searchgroups_lookup():
    g = Group(name='top', searchgroups=('sub',))
    g['sub'] = Group(name='sub', val=3)
    assert g.get('val') == 3
    assert g.get('nothere') is None


@pytest.mark.skipif(np is None, reason='numpy required')
def test_symbol_table_numpy_and_name():
    st = make_symbol_table(use_numpy=True, nested=True, top=True, name='mine')
    assert st.__name__ == 'mine'
    st = make_symbol_table(use_numpy=True, nested=False)
    assert st['sqrt'] is np.sqrt
    st = make_symbol_table(use_numpy=False, nested=False)
    assert st['sqrt'] is math.sqrt


def test_symbol_table_nested_top_default_name():
    st = make_symbol_table(nested=True, top=True, use_numpy=False)
    assert st.__name__ == '_main'


def test_valid_symbol_name_encoding_and_failures():
    assert valid_symbol_name('abc')
    assert not valid_symbol_name('1abc')
    assert not valid_symbol_name('a b')
    assert not valid_symbol_name('for')


def test_name_finder_subscript():
    nf = NameFinder()
    nf.visit(ast.parse('a.b[0].c + d[1]'))
    assert 'a' in nf.names or 'd' in nf.names
    assert 'a.b[0].c' in nf.names or 'a' in nf.names
    assert get_ast_names(ast.parse('x[1] + y')) is not None


def test_unsafe_module_via_attribute(interp):
    interp('import os')
    assert interp.error
    interp.error = []
    interp('x = (1).__class__.__mro__')
    assert interp.error


def test_procedure_text_and_signature(interp):
    interp(textwrap.dedent("""
        def f(a, b=2, *, c, d=4):
            return a + b + c + d
        def g(*args, e, **kws):
            return e
        g2 = lambda x, y=1: x + y
    """))
    assert interp('f(1, c=3)') == 10
    assert interp('g(e=7)') == 7
    sig = interp.symtable['f'].__signature__()
    assert '*' in sig and 'c' in sig and 'd=4' in sig
    sig = interp.symtable['g'].__signature__()
    assert '*args' in sig and 'e' in sig and '**kws' in sig
    assert interp('g2(1)') == 2
    assert set(dir(interp.symtable['f'])) >= {'argnames', 'name'}


def test_procedure_setattr_after_init(interp):
    interp('def f(a):\n    return a')
    proc = interp.symtable['f']
    with pytest.raises(TypeError):
        proc.name = 'other'
    assert proc.name == 'f'


def test_procedure_unnamed_lambda_text(interp):
    interp('f = lambda x: x*2')
    assert interp('f(3)') == 6
    proc = interp.symtable['f']
    assert 'lambda' in proc.__text__ or 'x' in proc.__text__


def test_procedure_multiple_values_for_keyword(interp):
    interp('def f(a, b):\n    return a + b')
    interp('f(1, a=2)', raise_errors=False)
    assert 'TypeError' in errors(interp)


def test_procedure_exception_cleanup(interp):
    interp('def f(x):\n    return 1/x')
    with pytest.raises(ZeroDivisionError):
        interp('f(0)', raise_errors=True)
    assert interp._calldepth == 0
    assert interp('f(2)') == 0.5


def test_procedure_return_none_and_error_break(interp):
    interp(textwrap.dedent("""
        def f():
            return None
        def g():
            y = 1
            return y
        def h():
            x = 1
            raise ValueError('oops')
            x = 2
    """))
    assert interp('f()') is None
    assert interp('g()') == 1
    interp('h()')
    assert 'ValueError' in errors(interp)


def test_nested_symtable_searchgroups(interp):
    if not interp.config.get('nested_symtable'):
        pytest.skip('nested only')
    interp.symtable['_searchgroups'] = ('grp',)
    interp.symtable['grp'] = Group(name='grp', z=5)
    interp('def f():\n    return z')
    assert interp('f()') == 5


# ---------------------------------------------------------------- asteval
def test_syntax_error_in_parse(interp):
    interp('x = (')
    assert 'SyntaxError' in errors(interp)


@contextlib.contextmanager
def broken_parse(exc):
    """make asteval's ast.parse raise exc, for the duration of the block only"""
    real = ast.parse
    def boom(*args, **kws):
        raise exc()
    ast.parse = boom
    try:
        yield
    finally:
        ast.parse = real


def test_parse_generic_exception(interp):
    with broken_parse(ValueError):
        with pytest.raises(RuntimeError):
            interp.parse('1+1')


@pytest.mark.parametrize('exc', [KeyboardInterrupt, SystemExit])
def test_parse_system_exits(interp, exc):
    with broken_parse(exc):
        with pytest.raises(RuntimeError):
            interp.parse('1+1')


@pytest.mark.parametrize('exc', [KeyboardInterrupt, SystemExit])
def test_run_system_exits(interp, exc):
    def boom():
        raise exc()
    interp.symtable['boom'] = boom
    with pytest.raises(RuntimeError):
        interp('boom()', raise_errors=True)


def test_eval_show_errors_and_raise(interp):
    assert interp('1/0', show_errors=True, raise_errors=False) is None
    assert 'ZeroDivisionError' in errors(interp)
    with pytest.raises(ZeroDivisionError):
        interp('1/0', raise_errors=True)


def test_eval_syntax_error_show_and_raise(interp):
    interp('1 +', show_errors=True, raise_errors=False)
    assert 'SyntaxError' in interp.err_writer.getvalue() or \
        'syntax' in interp.err_writer.getvalue().lower()
    with pytest.raises(SyntaxError):
        interp('1 +', raise_errors=True)
    interp.error = []
    interp('1 +', show_errors=False, raise_errors=False)


def test_raise_exception_without_exc(interp):
    # no exception type given, and none recorded: falls back to Exception
    interp.error = [ExceptionHolder(None, exc=None, msg='')]
    with pytest.raises(Exception) as info:
        interp.raise_exception(None, msg='plain')
    assert type(info.value) is Exception
    assert interp.error == []


def test_max_string_length(interp):
    interp('s = "a" * 1000')
    interp('t = s * 10000000', raise_errors=False)
    assert errors(interp)
    interp.error = []
    interp('u = s * 10000000; u', raise_errors=False)
    assert errors(interp)


def test_max_string_length_node_run(interp, monkeypatch):
    monkeypatch.setattr(asteval_mod, 'MAX_STR_LEN', 10)
    interp('x = "a" * 20', raise_errors=False)
    assert 'RuntimeError' in errors(interp)
    interp.error = []
    interp('y = "a"\ny + "b"*20 + "c"', raise_errors=False)
    assert 'RuntimeError' in errors(interp)
    interp.error = []
    interp('"abcdefghijklmnop"', raise_errors=False)
    assert 'RuntimeError' in errors(interp)


def test_import_errors_and_alias(interp):
    imp = Interpreter(config={'import': True, 'importfrom': True},
                      nested_symtable=interp.config['nested_symtable'])
    imp('import not_a_real_module_xyz', raise_errors=False)
    assert 'ImportError' in errors(imp)
    imp.error = []
    imp('import math as m2')
    assert imp.symtable['m2'].__name__ == 'math'
    imp('from math import sqrt as sq, cos')
    assert imp('sq(4)') == 2.0
    assert imp('cos(0)') == 1.0


def test_return_none_at_toplevel_and_in_function(interp):
    interp('return 1', raise_errors=False)
    assert 'SyntaxError' in errors(interp)
    interp.error = []
    interp('def f():\n    return\n')
    assert interp('f()') is None


def test_expression_node(interp):
    # ast.Expression nodes are handled like modules
    assert interp.on_expression(ast.parse('x = 3')) is None
    assert interp.symtable['x'] == 3


def test_assign_to_attribute_load_ctx(interp):
    node = ast.parse('a.b').body[0].value
    assert node.ctx.__class__ == ast.Load
    interp.symtable['a'] = Group(name='a')
    with pytest.raises(AttributeError):
        interp.node_assign(node, 1)


def test_unhashable_subscript_assign_and_get(interp):
    interp('d = {}\nk = [1]')
    interp('d[k] = 1', raise_errors=False)
    assert 'TypeError' in errors(interp)
    interp.error = []
    interp('d[k]', raise_errors=False)
    assert 'TypeError' in errors(interp)


def test_unhashable_subscript_delete(interp):
    interp('d = {}\nk = [1]')
    interp('del d[k]', raise_errors=False)
    assert 'TypeError' in errors(interp)


def test_dict_comprehension_unhashable_key(interp):
    interp('z = {[1]: i for i in range(2)}', raise_errors=False)
    assert 'TypeError' in errors(interp)


def test_comprehension_invalid_target(interp):
    interp('z = [i for None in range(2)]', raise_errors=False)
    assert errors(interp)
    interp.error = []
    interp('z = [i for (a, *b) in [(1, 2, 3)] for i in b]')
    assert interp('z') == [2, 3]
    interp.error = []
    interp.readonly_symbols.add('ro')
    interp('z = [1 for ro in range(2)]', raise_errors=False)
    assert 'NameError' in errors(interp)


def test_comprehension_starred_target(interp):
    interp('z = [b for a, *b in [(1, 2, 3), (4, 5)]]')
    assert interp('z') == [[2, 3], [5]]


def test_delete_branches(interp):
    interp('x = 1\ny = 2\ndel x, y')
    assert 'x' not in interp.symtable and 'y' not in interp.symtable
    interp('lst = [1, 2, 3]\ndel lst[0]')
    assert interp('lst') == [2, 3]
    interp('dd = {"a": 1, "b": 2}\ndel dd["a"]')
    assert interp('dd') == {'b': 2}


def test_delete_nested_subscript(interp):
    interp('c = {"a": {"b": 1, "c": 2}}\ndel c["a"]["b"]')
    assert interp('c') == {'a': {'c': 2}}


def test_delete_readonly_name_is_ignored(interp):
    interp.readonly_symbols.add('keepme')
    interp.symtable['keepme'] = 1
    interp('del keepme')
    assert interp.symtable['keepme'] == 1


def test_delete_attribute(interp):
    interp.symtable['obj'] = Group(name='obj', val=1)
    interp('del obj.val', raise_errors=False)
    assert 'val' not in interp.symtable['obj']





def test_on_attribute_del_ctx(interp):
    class Obj:
        pass
    o = Obj()
    o.q = 1
    interp.symtable['o'] = o
    node = ast.parse('o.q').body[0].value
    node.ctx = ast.Del()
    interp.on_attribute(node)
    assert not hasattr(o, 'q')


def test_with_statement(interp):
    class CM:
        def __init__(self):
            self.log = []
        def __enter__(self):
            self.log.append('enter')
            return 7
        def __exit__(self, *a):
            self.log.append('exit')
            return False
    cm = CM()
    interp.symtable['cm'] = cm
    interp('with cm as v:\n    w = v + 1')
    assert interp('w') == 8
    interp('with cm:\n    w = 2')
    assert cm.log == ['enter', 'exit', 'enter', 'exit']
    interp('with 5:\n    pass', raise_errors=False)
    assert 'TypeError' in errors(interp)


def test_with_interrupt_breaks_body(interp):
    class CM:
        def __enter__(self): return 1
        def __exit__(self, *a): return False
    interp.symtable['cm'] = CM()
    interp(textwrap.dedent("""
        for i in range(3):
            with cm:
                if i == 1:
                    break
                a = i
    """))
    assert interp('a') == 0


def test_with_exit_protocol(interp):
    # __exit__ gets (exc_type, exc, tb), in reverse order, and may
    # suppress; generator-based managers require the three arguments
    log = []

    @contextlib.contextmanager
    def cm(name, suppress=False):
        log.append('enter' + name)
        try:
            yield name
        except ValueError:
            log.append('exit' + name)
            if not suppress:
                raise
        else:
            log.append('exit' + name)

    interp.symtable['cm'] = cm
    interp("with cm('1'), cm('2'):\n    pass")
    assert log == ['enter1', 'enter2', 'exit2', 'exit1']
    assert interp.error == []
    log.clear()
    interp("with cm('1', suppress=True):\n    raise ValueError('x')")
    assert log == ['enter1', 'exit1']
    assert interp.error == []


def test_except_handler_forms(interp):
    interp(textwrap.dedent("""
        res = []
        try:
            1/0
        except (ZeroDivisionError, ValueError) as e:
            res.append('tuple')
        try:
            int('x')
        except ValueError:
            res.append('single')
        try:
            1/0
        except:
            res.append('bare')
        try:
            1/0
        except Exception:
            res.append('base')
    """))
    assert interp('res') == ['tuple', 'single', 'bare', 'base']


def test_except_handler_node(interp):
    node = ast.parse('try:\n    pass\nexcept ValueError as e:\n    pass').body[0]
    hnd = node.handlers[0]
    interp.symtable['ValueError'] = ValueError
    res = interp.on_excepthandler(hnd)
    assert res[0] is ValueError and res[1] == 'e'


def test_call_func_not_callable(interp):
    interp('x = 3')
    interp('x()', raise_errors=False)
    assert errors(interp)


def test_call_with_starargs_kwargs_attr(interp, monkeypatch):
    # Python>=3.5 has no starargs/kwargs on Call; emulate for older AST
    node = ast.parse('f(1)').body[0].value
    node.starargs = ast.parse('[2, 3]').body[0].value
    node.kwargs = ast.parse('{"k": 4}').body[0].value
    interp.symtable['f'] = lambda *a, **k: (a, k)
    assert interp.on_call(node) == ((1, 2, 3), {'k': 4})


def test_call_bad_keyword_node(interp):
    node = ast.parse('f(1)').body[0].value
    node.keywords = ['notakeyword']
    interp.symtable['f'] = lambda *a, **k: 1
    with pytest.raises(Exception, match='keyword error'):
        interp.on_call(node)


def test_print_to_writer_and_flush(interp):
    interp('print("hello", "there", sep="-", end="!\\n", flush=True)')
    assert interp.writer.getvalue() == 'hello-there!\n'
    interp.config['print'] = False
    interp('print("nope")')
    assert 'nope' not in interp.writer.getvalue()


def test_print_flush_without_flush_attr(interp):
    class W:
        def __init__(self):
            self.buf = ''
        def write(self, s):
            self.buf += s
    interp.writer = W()
    interp('print("hi", flush=True)')
    assert interp.writer.buf == 'hi\n'


def test_decorated_procedure(interp):
    interp.symtable['deco'] = lambda f: f
    interp('@deco\ndef f():\n    return 1', raise_errors=False)
    assert errors(interp)


def test_augassign_container_types(interp):
    interp('a = [1]\nb = a\na += [2]')
    assert interp('b') == [1, 2]
    interp('s = {1}\nt = s\ns |= {2}')
    assert interp('t') == {1, 2}
    interp('d = {"a": 1}\nd |= {"b": 2}')
    assert interp('d') == {'a': 1, 'b': 2}
    interp('q = 1\nq += 2')
    assert interp('q') == 3


@pytest.mark.skipif(np is None, reason='numpy required')
def test_augassign_numpy_inplace(interp):
    interp('import numpy as np') if False else None
    interp.symtable['arr'] = np.arange(3)
    interp('b = arr\narr += 1')
    assert list(interp.symtable['b']) == [1, 2, 3]


def test_name_param_and_del_ctx(interp):
    node = ast.Name(id='abc', ctx=ast.Del())
    assert interp.on_name(node) == 'abc'
    node = ast.Name(id='abc', ctx=ast.Param()) if hasattr(ast, 'Param') else None
    if node is not None:
        assert interp.on_name(node) == 'abc'


def test_attribute_store_ctx(interp):
    node = ast.parse('a.b').body[0].value
    node.ctx = ast.Store()
    interp.symtable['a'] = Group(name='a')
    with pytest.raises(RuntimeError):
        interp.on_attribute(node)


def test_assign_to_tuple_list_and_starred(interp):
    interp('a, *b = [1, 2, 3]')
    assert interp('b') == [2, 3]
    interp('[c, d] = (4, 5)')
    assert interp('c + d') == 9


def test_interrupt_flag_in_loops(interp):
    interp(textwrap.dedent("""
        n = 0
        while True:
            n += 1
            if n > 3:
                break
        for i in range(10):
            if i == 2:
                continue
            if i == 5:
                break
    """))
    assert interp('n') == 4
    assert interp('i') == 5


def test_safe_getattr_unsafe_dunder(interp):
    interp('x = "abc".__class__', raise_errors=False)
    assert errors(interp)
    interp.error = []
    interp('"{0}".format(1)', raise_errors=False)
    assert 'AttributeError' in errors(interp)


def test_unsafe_module_attribute(interp):
    import os
    interp.symtable['mod'] = Group(name='mod', osmod=os)
    interp('mod.osmod', raise_errors=False)
    assert errors(interp)


def test_safe_getattr_unsafe_via_getattr_chain(interp):
    interp.symtable['holder'] = type('H', (), {'o': __import__('os')})()
    interp('holder.o', raise_errors=False)
    assert errors(interp)


def test_name_finder_attribute_subscript():
    names = get_ast_names(ast.parse('a.b.c[2] + z'))
    assert 'z' in names

if __name__ == '__main__':
    pytest.main(['-v', '-x', '-s'])
