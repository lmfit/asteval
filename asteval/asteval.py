"""
Safe(ish) evaluation of minimal Python code using Python's ast module.

This module provides an Interpreter class that compiles a restricted set of
Python expressions and statements to Python's AST representation, and then
executes that representation using values held in a symbol table.

The symbol table is a simple dictionary, giving a flat namespace.  This comes
pre-loaded with many functions from Python's builtin and math module.  If numpy
is installed, many numpy functions are also included.  Additional symbols can
be added when an Interpreter is created, but the user of that interpreter will
not be able to import additional modules.

Expressions, including loops, conditionals, and function definitions can be
compiled into ast node and then evaluated later, using the current values
in the symbol table.

The result is a restricted, simplified version of Python meant for numerical
calculations that is somewhat safer than 'eval' because many unsafe operations
(such as 'eval') are simply not allowed, and others (such as 'import') are
disabled by default, but can be explicitly enabled.

Many parts of Python syntax are supported, including:
     for loops, while loops, if-then-elif-else conditionals, with,
     try-except-finally
     function definitions with def
     advanced slicing:    a[::-1], array[-3:, :, ::2]
     if-expressions:      out = one_thing if TEST else other
     list, dict, and set comprehension

The following Python syntax elements are not supported:
     Import, Exec, Lambda, Class, Global, Generators,
     Yield, Decorators

In addition, while many builtin functions are supported, several builtin
functions that are considered unsafe are missing ('eval', 'exec', and
'getattr' for example) are missing.
"""
import ast
import copy
import inspect
import operator
import sys
import time
from sys import exc_info, stderr, stdout

from .astutils import (numpy, ExceptionHolder, ReturnedNone, Empty,
                       make_symbol_table, op2func, safe_getattr, safe_setattr,
                       safe_format, valid_symbol_name, is_hashable, Procedure,
                       MAX_STR_LEN, MINIMAL_CONFIG, DEFAULT_CONFIG)

# augmented assignments that change a mutable value in place.  '**=' and '<<='
# are not listed: they keep the size limits of the safe operators.
INPLACE_OPERATORS = {ast.Add: operator.iadd, ast.Sub: operator.isub,
                     ast.Mult: operator.imul, ast.MatMult: operator.imatmul,
                     ast.Div: operator.itruediv,
                     ast.FloorDiv: operator.ifloordiv,
                     ast.Mod: operator.imod, ast.RShift: operator.irshift,
                     ast.BitAnd: operator.iand, ast.BitOr: operator.ior,
                     ast.BitXor: operator.ixor}

ALL_NODES = ['arg', 'assert', 'assign', 'attribute', 'augassign',
             'binop', 'boolop', 'break', 'call', 'compare',
             'constant', 'continue', 'delete', 'dict', 'dictcomp',
             'excepthandler', 'expr', 'for',
             'functiondef', 'if', 'ifexp', 'import', 'importfrom',
             'interrupt', 'lambda', 'list', 'listcomp',
             'module', 'name', 'pass', 'raise',  'return',
             'set', 'setcomp', 'slice', 'subscript', 'try', 'tuple',
             'unaryop', 'while', 'with', 'formattedvalue',
             'joinedstr']


NORAISE = 'asteval will not raise'

class Interpreter:
    """create an asteval Interpreter: a restricted, simplified interpreter
    of mathematical expressions using Python syntax.

    Parameters
    ----------
    symtable : dict or `None`
        dictionary or SymbolTable to use as symbol table (if `None`, one will be created).
    nested_symtable : bool, optional
        whether to use a new-style nested symbol table instead of a plain dict [False]
    user_symbols : dict or `None`
        dictionary of user-defined symbols to add to symbol table.
    writer : file-like or `None`
        callable file-like object where standard output will be sent.
    err_writer : file-like or `None`
        callable file-like object where standard error will be sent.
    use_numpy : bool
        whether to use functions from numpy.
    max_statement_length : int
        maximum length of expression allowed [50,000 characters]
    readonly_symbols : iterable or `None`
        symbols that the user can not assign to
    builtins_readonly : bool
        whether to blacklist all symbols that are in the initial symtable
    minimal : bool
        create a minimal interpreter: disable many nodes (see Note 1).
    config : dict
        dictionary listing which nodes to support (see note 2))

    Notes
    -----
    1. setting `minimal=True` is equivalent to setting a config with the following
       nodes disabled: ('import', 'importfrom', 'if', 'for', 'while', 'try', 'with',
       'functiondef', 'ifexp', 'lambda', 'listcomp', 'dictcomp', 'setcomp', 'augassign',
       'assert', 'delete', 'raise', 'print')
    2. by default 'import' and 'importfrom' are disabled, though they can be enabled.
    """
    def __init__(self, symtable=None, nested_symtable=False,
                 user_symbols=None, writer=None, err_writer=None,
                 use_numpy=True, max_statement_length=50000,
                 minimal=False, readonly_symbols=None,
                 builtins_readonly=False, config=None, **kws):

        self.config = copy.copy(MINIMAL_CONFIG if minimal else DEFAULT_CONFIG)
        if config is not None:
            self.config.update(config)
        self.config['nested_symtable'] = nested_symtable

        if user_symbols is None:
            user_symbols = {}
            if 'usersyms' in kws:
                user_symbols = kws.pop('usersyms') # back compat, changed July, 2023, v 0.9.4

        if len(kws) > 0:
            for key, val in kws.items():
                if key.startswith('no_'):
                    node = key[3:]
                    if node in ALL_NODES + ['getattr', 'setattr']:
                        self.config[node] = not val
                elif key.startswith('with_'):
                    node = key[5:]
                    if node in ALL_NODES + ['getattr', 'setattr']:
                        self.config[node] = val

        self.writer = writer or stdout
        self.err_writer = err_writer or stderr
        self.max_statement_length = max(1, min(1.e8, max_statement_length))

        self.use_numpy = numpy is not None and use_numpy
        if symtable is None:
            symtable = make_symbol_table(nested=nested_symtable,
                                         config=self.config,
                                         use_numpy=self.use_numpy,
                                         **user_symbols)

        symtable['print'] = self._printer
        self.symtable = symtable
        self._interrupt = None
        self._handled = []  # exceptions being handled by except clauses
        self.error = []
        self.error_msg = None
        self.expr = None
        self.retval = None
        self._calldepth = 0
        self.lineno = 0
        self.code_text = []
        self.start_time = time.time()
        self.node_handlers = {}
        for node in ALL_NODES:
            handler = self.unimplemented
            if self.config.get(node, True):
                handler = getattr(self, f"on_{node}", self.unimplemented)
            self.node_handlers[node] = handler

        self.allow_unsafe_modules = self.config.get('import', False)

        # to rationalize try/except try/finally
        if 'try' in self.node_handlers:
            self.node_handlers['tryexcept'] = self.node_handlers['try']
            self.node_handlers['tryfinally'] = self.node_handlers['try']

        if readonly_symbols is None:
            self.readonly_symbols = set()
        else:
            self.readonly_symbols = set(readonly_symbols)

        if builtins_readonly:
            self.readonly_symbols |= set(self.symtable)

        self.no_deepcopy = [key for key, val in symtable.items()
                            if (callable(val)
                                or inspect.ismodule(val)
                                or 'numpy.lib.index_tricks' in repr(type(val)))]

    def remove_nodehandler(self, node):
        """remove support for a node
        returns current node handler, so that it
        might be re-added with add_nodehandler()
        """
        out = None
        if node in self.node_handlers:
            out = self.node_handlers.pop(node)
        if node == 'import':
            self.allow_unsafe_modules = False
        return out

    def set_nodehandler(self, node, handler=None):
        """set node handler or use current built-in default"""
        if handler is None:
            handler = getattr(self, f"on_{node}", self.unimplemented)
        self.node_handlers[node] = handler
        if node == 'import':
            self.allow_unsafe_modules = True
        return handler

    def user_defined_symbols(self):
        """Return a set of symbols that have been added to symtable after
        construction.

        I.e., the symbols from self.symtable that are not in
        self.no_deepcopy.

        Returns
        -------
        unique_symbols : set
            symbols in symtable that are not in self.no_deepcopy

        """
        sym_in_current = set(self.symtable.keys())
        sym_from_construction = set(self.no_deepcopy)
        unique_symbols = sym_in_current.difference(sym_from_construction)
        return unique_symbols

    def unimplemented(self, node):
        """Unimplemented nodes."""
        msg = f"{node.__class__.__name__} not supported"
        self.raise_exception(node, exc=NotImplementedError, msg=msg)

    def raise_exception(self, node, exc=None, msg='', expr=None, lineno=None):
        """Add an exception."""
        if expr is not None:
            self.expr = expr

        msg = str(msg)
        text = self.expr
        if len(self.code_text) > 0:
            text = self.code_text[-1]
        err = ExceptionHolder(node, exc=exc, msg=msg, expr=self.expr,
                              text=text, lineno=lineno)
        self._interrupt = ast.Raise()

        self.error.append(err)
        if self.error_msg is None:
            self.error_msg = msg
        elif len(msg) > 0:
            pass
        if exc is None:
            exc = self.error[-1].exc
            if exc is None and len(self.error) > 0:
                while exc is None and len(self.error) > 0:
                    err = self.error.pop()
                    exc = err.exc

        if exc is None:
            exc = Exception
        if len(err.msg) == 0 and len(self.error_msg) == 0 and len(self.error) > 1:
            err = self.error.pop(-1)
            raise err.exc(err.msg)
        else:
            if len(err.msg) == 0:
                err.msg = self.error_msg
            raise exc(self.error_msg)

    # main entry point for Ast node evaluation
    #  parse:  text of statements -> ast
    #  run:    ast -> result
    #  eval:   string statement -> result = run(parse(statement))
    def parse(self, text):
        """Parse statement/expression to Ast representation."""
        if len(text) > self.max_statement_length:
            msg = f'length of text exceeds {self.max_statement_length:d} characters'
            self.raise_exception(None, exc=RuntimeError, expr=msg)
        self.expr = text
        try:
            out = ast.parse(text)
        except SyntaxError:
            self.raise_exception(None, exc=SyntaxError, expr=text)
        except Exception:
            self.raise_exception(None, exc=RuntimeError, expr=text)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            self.raise_exception(None, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")

        out = ast.fix_missing_locations(out)
        return out

    def run(self, node, expr=None, lineno=None, with_raise=True):
        """Execute parsed Ast representation for an expression."""
        # Note: keep the 'node is None' test: internal code here may run
        #    run(None) and expect a None in return.
        if isinstance(node, str):
            return self.eval(node, raise_errors=with_raise)
        out = None
        if len(self.error) > 0:
            return out
        if self.retval is not None:
            return self.retval
        if isinstance(self._interrupt, (ast.Break, ast.Continue)):
            return self._interrupt
        if node is None:
            return out

        if lineno is not None:
            self.lineno = lineno
        if expr is not None:
            self.expr = expr
            self.code_text.append(expr)

        # get handler for this node:
        #   on_xxx with handle nodes of type 'xxx', etc
        try:
            handler = self.node_handlers[node.__class__.__name__.lower()]
        except KeyError:
            self.raise_exception(None, exc=NotImplementedError, expr=self.expr)
        # run the handler:  this will likely generate
        # recursive calls into this run method.
        try:
            ret = handler(node)
            if (isinstance(ret, (str, bytes)) and len(ret) > MAX_STR_LEN):
                raise RuntimeError(f"max string length of {MAX_STR_LEN} exceeded.")
            if isinstance(ret, enumerate):
                ret = list(ret)
            return ret
        except Exception:
            if with_raise and self.expr is not None:
                self.raise_exception(node, expr=self.expr)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            self.raise_exception(node, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")
        # avoid too many repeated error messages (yes, this needs to be "2")
        if len(self.error) > 2:
            self._remove_duplicate_errors()

    def _remove_duplicate_errors(self):
        """remove duplicate exceptions"""
        error = [self.error[0]]
        for err in self.error[1:]:
            lerr = error[-1]
            if ((err.exc != lerr.exc or err.expr != lerr.expr or err.msg !=  lerr.msg) and
                (isinstance(err.msg, str) and len(err.msg) > 0)):
                error.append(err)
        self.error = error

    def __call__(self, expr, **kw):
        """Call class instance as function."""
        return self.eval(expr, **kw)

    def eval(self, expr, lineno=0, show_errors=True, raise_errors=False):
        """Evaluate a single statement."""
        self.lineno = lineno
        self.error = []
        self.error_msg = None
        self.start_time = time.time()
        if isinstance(expr, str):
            try:
                node = self.parse(expr)
            except Exception:
                errmsg = exc_info()[1]
                if len(self.error) > 0:
                    lerr = self.error[-1]
                    errmsg = lerr.get_error()[1]
                    if raise_errors:
                        raise lerr.exc(errmsg)
                if show_errors:
                    print(errmsg, file=self.err_writer)
                return
            except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
                self.raise_exception(node, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")

        else:
            node = expr
        try:
            return self.run(node, expr=expr, lineno=lineno, with_raise=raise_errors)
        except Exception:
            if show_errors and not raise_errors:
                errmsg = exc_info()[1]
                if len(self.error) > 0:
                    errmsg = self.error[-1].get_error()[1]
                print(errmsg, file=self.err_writer)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            self.raise_exception(node, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")

        if raise_errors and len(self.error) > 0:
            self._remove_duplicate_errors()
            err = self.error[-1]
            raise err.exc(err.get_error()[1])

    @staticmethod
    def dump(node, **kw):
        """Simple ast dumper."""
        return ast.dump(node, **kw)

    # handlers for ast components
    def on_expr(self, node):
        """Expression."""
        return self.run(node.value)  # ('value',)

    # imports
    def on_import(self, node):    # ('names',)
        "simple import"
        for tnode in node.names:
            self.import_module(tnode.name, tnode.asname)

    def on_importfrom(self, node):    # ('module', 'names', 'level')
        "import/from"
        fromlist, asname = [], []
        for tnode in node.names:
            fromlist.append(tnode.name)
            asname.append(tnode.asname)
        self.import_module(node.module, asname, fromlist=fromlist)

    def import_module(self, name, asname, fromlist=None):
        """import a python module, installing it into the symbol table.
        options:
          name       name of module to import 'foo' in 'import foo'
          asname     alias for imported name(s)
                          'bar' in 'import foo as bar'
                       or
                          ['s','t'] in 'from foo import x as s, y as t'
          fromlist   list of symbols to import with 'from-import'
                         ['x','y'] in 'from foo import x, y'
        """
        # find module in sys.modules or import to it
        if name in sys.modules:
            thismod = sys.modules[name]
        else:
            try:
                __import__(name)
                thismod = sys.modules[name]
            except Exception:
                self.raise_exception(None, exc=ImportError, msg='Import Error')
            except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
                self.raise_exception(None, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")

        if fromlist is None:
            if asname is not None:
                self.symtable[asname] = sys.modules[name]
            else:
                mparts = []
                parts = name.split('.')
                while len(parts) > 0:
                    mparts.append(parts.pop(0))
                    modname = '.'.join(mparts)
                    inname = name if (len(parts) == 0) else modname
                    self.symtable[inname] = sys.modules[modname]
        else: #  import-from construct
            if asname is None:
                asname = [None]*len(fromlist)
            for sym, alias in zip(fromlist, asname):
                if alias is None:
                    alias = sym
                self.symtable[alias] = getattr(thismod, sym)

    def on_return(self, node):  # ('value',)
        """Return statement: look for None, return special sentinel."""
        if self._calldepth == 0:
            raise SyntaxError('cannot return at top level')
        self.retval = self.run(node.value)
        if self.retval is None:
            self.retval = ReturnedNone
        self._interrupt = node

    def on_module(self, node):    # ():('body',)
        """Module def."""
        out = None
        for tnode in node.body:
            out = self.run(tnode)
        return out

    def on_expression(self, node):
        "basic expression"
        return self.on_module(node)  # ():('body',)

    def on_pass(self, node):
        """Pass statement."""
        return

    # for break and continue: set the instance variable _interrupt
    def on_interrupt(self, node):    # ()
        """Interrupt handler."""
        self._interrupt = node
        return node

    def on_break(self, node):
        """Break."""
        return self.on_interrupt(node)

    def on_continue(self, node):
        """Continue."""
        return self.on_interrupt(node)

    def on_assert(self, node):    # ('test', 'msg')
        """Assert statement."""
        if not self.run(node.test):
            msg = self.run(node.msg) if node.msg else ""
            self.raise_exception(node, exc=AssertionError, msg=msg)
        return True

    def _run_elts(self, elts):
        """Evaluate display/call elements, expanding starred elements."""
        out = []
        for elt in elts:
            if elt.__class__ == ast.Starred:
                out.extend(self.run(elt.value))
            else:
                out.append(self.run(elt))
        return out

    def on_list(self, node):  # ('elt', 'ctx')
        """List."""
        return self._run_elts(node.elts)

    def on_tuple(self, node):    # ('elts', 'ctx')
        """Tuple."""
        return tuple(self.on_list(node))

    def on_set(self, node):    # ('elts')
        """Set."""
        return set(self._run_elts(node.elts))

    def on_dict(self, node):    # ('keys', 'values')
        """Dictionary."""
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:  # "**mapping"
                out = {**out, **self.run(v)}
            else:
                out[self.run(k)] = self.run(v)
        return out

    def on_constant(self, node):   # ('value', 'kind')
        """Return constant value."""
        return node.value

    def on_joinedstr(self, node):  # ('values',)
        "join strings, used in f-strings"
        return ''.join([self.run(k) for k in node.values])

    def on_formattedvalue(self, node): # ('value', 'conversion', 'format_spec')
        "formatting used in f-strings"
        val = self.run(node.value)
        fstring_converters = {115: str, 114: repr, 97: ascii}
        if node.conversion in fstring_converters:
            val = fstring_converters[node.conversion](val)
        fmt = '{__fstring__}'
        if node.format_spec is not None:
            fmt = f'{{__fstring__:{self.run(node.format_spec)}}}'
        return safe_format(fmt, self.raise_exception, node, __fstring__=val)

    def _getsym(self, node):
        val = self.symtable.get(node.id, ReturnedNone)
        if isinstance(val, Empty):
            msg = f"name '{node.id}' is not defined"
            self.raise_exception(node, exc=NameError, msg=msg)
        return val

    def on_name(self, node):    # ('id', 'ctx')
        """Name node."""
        ctx = node.ctx.__class__
        if ctx in (ast.Param, ast.Del):
            return str(node.id)
        return self._getsym(node)

    def node_assign(self, node, val):
        """Assign a value (not the node.value object) to a node.

        This is used by on_assign, but also by for, list comprehension,
        etc.

        """
        if node.__class__ == ast.Name:
            if (not valid_symbol_name(node.id) or
                    node.id in self.readonly_symbols):
                errmsg = f"invalid symbol name (reserved word?) {node.id}"
                self.raise_exception(node, exc=NameError, msg=errmsg)
            self.symtable[node.id] = val
            if node.id in self.no_deepcopy:
                self.no_deepcopy.remove(node.id)

        elif node.__class__ == ast.Attribute:
            if node.ctx.__class__ == ast.Load:
                msg = f"cannot assign to attribute {node.attr}"
                self.raise_exception(node, exc=AttributeError, msg=msg)

            safe_setattr(self.run(node.value), node.attr, val,
                         self.raise_exception, node)

        elif node.__class__ == ast.Subscript:
            nslice = self.run(node.slice)
            if is_hashable(nslice) or isinstance(nslice, slice):
                self.run(node.value)[nslice] = val
            else:
                errmsg = f"unhashable type {type(nslice)}"
                self.raise_exception(node.slice, exc=TypeError,
                                     msg=errmsg)


        elif node.__class__ == ast.Starred:
            self.node_assign(node.value, val)
        elif node.__class__ in (ast.Tuple, ast.List):
            values = list(val)
            starred = [i for i, elt in enumerate(node.elts)
                       if elt.__class__ == ast.Starred]
            if not starred:
                if len(values) > len(node.elts):
                    raise ValueError('too many values to unpack')
                if len(values) < len(node.elts):
                    raise ValueError('not enough values to unpack')
                for telem, tval in zip(node.elts, values):
                    self.node_assign(telem, tval)
            else:
                index = starred[0]
                if len(values) < len(node.elts) - 1:
                    raise ValueError('not enough values to unpack')
                for telem, tval in zip(node.elts[:index], values[:index]):
                    self.node_assign(telem, tval)
                stop = len(values) - (len(node.elts) - index - 1)
                self.node_assign(node.elts[index], values[index:stop])
                for telem, tval in zip(node.elts[index + 1:], values[stop:]):
                    self.node_assign(telem, tval)

    def on_attribute(self, node):    # ('value', 'attr', 'ctx')
        """Extract attribute."""

        ctx = node.ctx.__class__
        if ctx == ast.Store:
            msg = "attribute for storage: shouldn't be here!"
            self.raise_exception(node, exc=RuntimeError, msg=msg)

        sym = self.run(node.value)
        if ctx == ast.Del:
            return delattr(sym, node.attr)
        return safe_getattr(sym, node.attr, self.raise_exception, node,
                            allow_unsafe_modules=self.allow_unsafe_modules)


    def on_assign(self, node):    # ('targets', 'value')
        """Simple assignment."""
        val = self.run(node.value)
        for tnode in node.targets:
            self.node_assign(tnode, val)

    def on_augassign(self, node):    # ('target', 'op', 'value')
        """Augmented assign.

        The target is evaluated only once: for a subscript or attribute
        target, the container/object (and the subscript key) is kept
        from the load and reused for the store, as in Python.
        """
        target_node = node.target
        container = None
        key = None
        obj = None
        if target_node.__class__ == ast.Subscript:
            container = self.run(target_node.value)
            key = self.run(target_node.slice)
            if not (is_hashable(key) or isinstance(key, slice)):
                errmsg = f"unhashable type {type(key)}"
                self.raise_exception(target_node.slice, exc=TypeError,
                                     msg=errmsg)
            target = container[key]
        elif target_node.__class__ == ast.Attribute:
            obj = self.run(target_node.value)
            target = safe_getattr(obj, target_node.attr,
                                  self.raise_exception, target_node,
                                  allow_unsafe_modules=self.allow_unsafe_modules)
        else:
            target = self.run(target_node)
        value = self.run(node.value)
        mutable = (list, dict, set, bytearray)
        if numpy is not None:
            mutable += (numpy.ndarray,)
        op = None
        if isinstance(target, mutable):
            op = INPLACE_OPERATORS.get(node.op.__class__)
        if op is None:
            op = op2func(node.op)
        result = op(target, value)
        if target_node.__class__ == ast.Subscript:
            container[key] = result
        elif target_node.__class__ == ast.Attribute:
            safe_setattr(obj, target_node.attr, result,
                         self.raise_exception, target_node)
        else:
            self.node_assign(target_node, result)


    def on_slice(self, node):    # ():('lower', 'upper', 'step')
        """Simple slice."""
        return slice(self.run(node.lower),
                     self.run(node.upper),
                     self.run(node.step))


    def on_subscript(self, node): # ('value', 'slice', 'ctx')
        """Subscript handling"""
        mkey = self.run(node.slice)
        if is_hashable(mkey) or isinstance(mkey, slice):
            return self.run(node.value)[mkey]
        else:
            errmsg = f"unhashable type {type(mkey)}"
            self.raise_exception(node.slice, exc=TypeError, msg=errmsg)


    def on_delete(self, node):    # ('targets',)
        """Delete statement."""
        for tnode in node.targets:
            if tnode.ctx.__class__ != ast.Del:
                break
            # find the name at the root of the target, to protect readonly symbols
            root = tnode
            while root.__class__ in (ast.Attribute, ast.Subscript):
                root = root.value
            if root.__class__ == ast.Name and root.id in self.readonly_symbols:
                continue

            if tnode.__class__ == ast.Name:
                self.symtable.pop(tnode.id)
            elif tnode.__class__ == ast.Attribute:
                obj = self.run(tnode.value)
                if isinstance(obj, dict) and tnode.attr in obj:
                    del obj[tnode.attr]
                else:
                    delattr(obj, tnode.attr)
            elif tnode.__class__ == ast.Subscript:
                nslice = self.run(tnode.slice)
                if not (is_hashable(nslice) or isinstance(nslice, slice)):
                    errmsg = f"unhashable type {type(nslice)}"
                    self.raise_exception(tnode.slice, exc=TypeError,
                                         msg=errmsg)
                del self.run(tnode.value)[nslice]

    def on_unaryop(self, node):    # ('op', 'operand')
        """Unary operator."""
        return op2func(node.op)(self.run(node.operand))

    def on_binop(self, node):    # ('left', 'op', 'right')
        """Binary operator."""
        ret = op2func(node.op)(self.run(node.left), self.run(node.right))
        if (isinstance(ret, (str, bytes)) and len(ret) > MAX_STR_LEN):
            raise RuntimeError(f"max string length of {MAX_STR_LEN} exceeded.")
        return ret

    def on_boolop(self, node):    # ('op', 'values')
        """Boolean operator."""
        val = self.run(node.values[0])
        is_and = ast.And == node.op.__class__
        if (is_and and val) or (not is_and and not val):
            for nodeval in node.values[1:]:
                val = op2func(node.op)(val, self.run(nodeval))
                if (is_and and not val) or (not is_and and val):
                    break
        return val

    def on_compare(self, node):  # ('left', 'ops', 'comparators')
        """comparison operators, including chained comparisons (a<b<c)"""
        lval = self.run(node.left)
        results = []
        multi = len(node.ops) > 1
        for oper, rnode in zip(node.ops, node.comparators):
            rval = self.run(rnode)
            ret = op2func(oper)(lval, rval)
            if multi:
                results.append(ret)
                if not all(results):
                    return False
                lval = rval
        if multi:
            ret = all(results)
        return ret

    def _printer(self, *out, **kws):
        """Generic print function."""
        if self.config.get('print', True):
            flush = kws.pop('flush', True)
            fileh = kws.pop('file', self.writer)
            sep = kws.pop('sep', ' ')
            end = kws.pop('end', '\n')
            print(*out, file=fileh, sep=sep, end=end)
            if flush and hasattr(fileh, 'flush'):
                fileh.flush()

    def on_if(self, node):    # ('test', 'body', 'orelse')
        """Regular if-then-else statement."""
        block = node.body
        if not self.run(node.test):
            block = node.orelse
        for tnode in block:
            self.run(tnode)

    def on_ifexp(self, node):    # ('test', 'body', 'orelse')
        """If expressions."""
        expr = node.orelse
        if self.run(node.test):
            expr = node.body
        return self.run(expr)

    def _run_loop_body(self, node):
        """Run the body of a loop once. Return False if it ended the loop."""
        self._interrupt = None
        for tnode in node.body:
            self.run(tnode)
            if self._interrupt is not None:
                break
        ended = isinstance(self._interrupt, (ast.Break, ast.Return))
        # "break" and "continue" are done, "return" also ends the outer loops
        if not isinstance(self._interrupt, ast.Return):
            self._interrupt = None
        return not ended

    def _run_loop_else(self, node):
        """Run the else block of a loop. "break" and "continue" in it are kept,
        as they are for the outer loop."""
        self._interrupt = None
        for tnode in node.orelse:
            self.run(tnode)
            if self._interrupt is not None:
                break

    def on_while(self, node):    # ('test', 'body', 'orelse')
        """While blocks."""
        while self.run(node.test):
            if not self._run_loop_body(node):
                break
        else:
            self._run_loop_else(node)

    def on_for(self, node):    # ('target', 'iter', 'body', 'orelse')
        """For blocks."""
        for val in self.run(node.iter):
            self.node_assign(node.target, val)
            if not self._run_loop_body(node):
                break
        else:
            self._run_loop_else(node)

    def on_with(self, node):    # ('items', 'body', 'type_comment')
        """with blocks."""
        contexts = []
        for item in node.items:
            ctx = self.run(item.context_expr)
            contexts.append(ctx)
            if hasattr(ctx, '__enter__'):
                result = ctx.__enter__()
                if item.optional_vars is not None:
                    self.node_assign(item.optional_vars, result)
            else:
                msg = "object does not support the context manager protocol"
                raise TypeError(f"'{type(ctx)}' {msg}")
        for bnode in node.body:
            self.run(bnode)
            if self._interrupt is not None:
                break
        for ctx in contexts:
            if hasattr(ctx, '__exit__'):
                ctx.__exit__()

    def _extract_names_from_target(self, target):
        """Recursively extract all Name nodes from a target (Name or Tuple)"""
        names = []
        if target.__class__ == ast.Name:
            names.append(target.id)
        elif target.__class__ in (ast.Tuple, ast.List):
            for elt in target.elts:
                names.extend(self._extract_names_from_target(elt))
        elif target.__class__ == ast.Starred:
            names.extend(self._extract_names_from_target(target.value))
        return names

    def _comp_save_syms(self, node):
        """find and save symbols that will be used in a comprehension"""
        saved_syms = {}
        delete_syms = set()
        for tnode in node.generators:
            # Extract all names from the target (handles nested tuples)
            names = self._extract_names_from_target(tnode.target)
            for name in names:
                if not valid_symbol_name(name) or name in self.readonly_symbols:
                    errmsg = f"invalid symbol name (reserved word?) {name}"
                    self.raise_exception(tnode.target, exc=NameError, msg=errmsg)
                if name in self.symtable:
                    saved_syms[name] = self.symtable[name]
                else:
                    delete_syms.add(name)
        return saved_syms, delete_syms


    def do_generator(self, gnodes, node, out):
        """general purpose generator """
        gnode = gnodes[0]
        # Validate target names
        target_names = self._extract_names_from_target(gnode.target)
        for name in target_names:
            if not valid_symbol_name(name) or name in self.readonly_symbols:
                errmsg = f"invalid symbol name (reserved word?) {name}"
                self.raise_exception(gnode.target, exc=NameError, msg=errmsg)


        for val in self.run(gnode.iter):
            self.node_assign(gnode.target, val)

            add = True
            for cond in gnode.ifs:
                add = add and self.run(cond)
                if not add:
                    break
            if add:
                if len(gnodes) > 1:
                    self.do_generator(gnodes[1:], node, out)
                elif isinstance(out, list):
                    out.append(self.run(node.elt))
                elif isinstance(out, dict):
                    mkey = self.run(node.key)
                    if is_hashable(mkey) or isinstance(mkey, slice):
                        out[mkey] = self.run(node.value)
                    else:
                        errmsg = f"unhashable type {type(mkey)}"
                        self.raise_exception(node.key, exc=TypeError,
                                             msg=errmsg)

    def _run_comprehension(self, node, out):
        """Fill out, then restore the symbols used in a comprehension."""
        saved_syms, delete_syms = self._comp_save_syms(node)
        try:
            self.do_generator(node.generators, node, out)
        finally:
            for name, val in saved_syms.items():
                self.symtable[name] = val
            for name in delete_syms:
                self.symtable.pop(name, None)
        return out

    def on_listcomp(self, node):
        """List comprehension v2"""
        return self._run_comprehension(node, [])

    def on_setcomp(self, node):
        """Set comprehension"""
        return set(self.on_listcomp(node))

    def on_dictcomp(self, node):
        """Dict comprehension v2"""
        return self._run_comprehension(node, {})

    def on_excepthandler(self, node):  # ('type', 'name', 'body')
        """Exception handler..."""
        return (self.run(node.type), node.name, node.body)

    def on_try(self, node):    # ('body', 'handlers', 'orelse', 'finalbody')
        """Try/except/else/finally blocks."""
        pending = None
        try:
            self._run_try_except_else(node)
        except Exception as exc:  # raised in an except or else block
            pending = exc
        if len(node.finalbody) > 0:
            # save errors and interrupt/return so that the finally block can run
            saved = self.error, self.error_msg, self.retval, self._interrupt
            self.error, self.error_msg = [], None
            self.retval = self._interrupt = None
            for tnode in node.finalbody:
                self.run(tnode)
            # an error or return/break/continue in the finally block
            # replaces the saved one
            if (len(self.error) > 0 or self.retval is not None or
                self._interrupt is not None):
                return
            self.error, self.error_msg, self.retval, self._interrupt = saved
        if pending is not None:
            raise pending

    def _run_try_except_else(self, node):
        """run the try block, and the except or else block that follows it"""
        no_errors = True
        for tnode in node.body:
            out = self.run(tnode, with_raise=False)
            no_errors = no_errors and len(self.error) == 0
            if len(self.error) > 0:
                e_type, e_value, _ = self.error[-1].exc_info
                if e_type is None:  # a "raise" statement: nothing is in flight
                    e_type = self.error[-1].exc
                    e_value = e_type(self.error[-1].msg)
                for hnd in node.handlers:
                    htype = None
                    if hnd.type is not None:
                        # one type, or a tuple of types
                        htypes = [__builtins__.get(n.id, None)
                                  for n in getattr(hnd.type, 'elts', [hnd.type])]
                        if None not in htypes:
                            htype = tuple(htypes)
                    if htype is None or issubclass(e_type, htype):
                        self.error = []
                        self.error_msg = None
                        self._interrupt = None
                        if hnd.name is not None:
                            self.symtable[hnd.name] = e_value
                        self._handled.append(e_value)
                        try:
                            for tline in hnd.body:
                                self.run(tline)
                        finally:
                            self._handled.pop()
                        break
                break
        if no_errors and hasattr(node, 'orelse'):
            for tnode in node.orelse:
                self.run(tnode)

    def on_raise(self, node):    # ('type', 'inst', 'tback')
        """Raise statement: note difference for python 2 and 3."""
        excnode = node.exc
        msgnode = node.cause
        if excnode is not None:
            out = self.run(excnode)
        elif len(self._handled) > 0:  # bare "raise" in an except clause
            out = self._handled[-1]
            self.error_msg = None  # use the message of this exception
        else:
            self.raise_exception(node, exc=RuntimeError,
                                 msg='No active exception to reraise')
        if isinstance(out, type) and issubclass(out, Exception):
            out = out()  # "raise ValueError" is "raise ValueError()"
        try:
            msg = ' '.join(out.args)
        except TypeError:
            msg = str(out)
        msg2 = self.run(msgnode)
        if msg2 not in (None, 'None'):
            msg = f"{msg}: {msg2}"
        # Prevent KeyboardInterrupt, SystemExit, GeneratorExit from escaping the sandbox
        if issubclass(out.__class__, Exception):
            self.raise_exception(None, exc=out.__class__, msg=msg, expr='')
        else:
            self.raise_exception(node, exc=RuntimeError, msg=f"{NORAISE} {out.__name__}")

    def on_call(self, node):
        """Function execution."""
        func = self.run(node.func)
        if not callable(func) and not isinstance(func, type):
            msg = f"'{func}' is not callable!!"
            self.raise_exception(node, exc=TypeError, msg=msg)
        args = self._run_elts(node.args)
        starargs = getattr(node, 'starargs', None)
        if starargs is not None:
            args = args + self.run(starargs)

        keywords = {}
        if func == print:
            keywords['file'] = self.writer
        for key in node.keywords:
            if not isinstance(key, ast.keyword):
                msg = f"keyword error in function call '{func}'"
                self.raise_exception(node, msg=msg)
            if key.arg is None:
                keywords.update(self.run(key.value))
            elif key.arg in keywords:
                self.raise_exception(node, exc=SyntaxError,
                                     msg=f"keyword argument repeated: {key.arg}")
            else:
                keywords[key.arg] = self.run(key.value)

        kwargs = getattr(node, 'kwargs', None)
        if kwargs is not None:
            keywords.update(self.run(kwargs))

        if isinstance(func, Procedure):
            self._calldepth += 1
        try:
            if callable(func):
                out = func(*args, **keywords)
            else:
                self.raise_exception(node, exc=RuntimeError,
                                     msg=f"non-callable {func}")
        except Exception as ex:
            out = None
            func_name = getattr(func, '__name__', str(func))
            msg = f"Error running function '{func_name}' with args '{args}'"
            msg = f"{msg} and kwargs {keywords}: {ex}"
            self.raise_exception(node, msg=msg)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as exc:
            self.raise_exception(node, exc=RuntimeError, msg=f"{NORAISE} {type(exc).__name__}")
        finally:
            if isinstance(func, Procedure):
                self._calldepth -= 1
        return out

    def on_arg(self, node):    # ('test', 'msg')
        """Arg for function definitions."""
        return node.arg

    def on_functiondef(self, node, is_lambda=False):
        """Define procedures."""
        # ('name', 'args', 'body', 'decorator_list')
        if is_lambda:
            name = 'lambda'
            body = [node.body]
        else:
            name = node.name
            body = node.body

            if node.decorator_list:
                raise Warning("decorated procedures not supported!")
            if (not valid_symbol_name(name) or
                name in self.readonly_symbols):
                errmsg = f"invalid function name (reserved word?) {name}"
                self.raise_exception(node, exc=NameError, msg=errmsg)

        kwargs = []
        positional = node.args.posonlyargs + node.args.args
        offset = len(positional) - len(node.args.defaults)
        for idef, defnode in enumerate(node.args.defaults):
            defval = self.run(defnode)
            keyval = self.run(positional[idef+offset])
            kwargs.append((keyval, defval))

        args = [tnode.arg for tnode in positional[:offset]]
        posonly = [tnode.arg for tnode in node.args.posonlyargs]
        kwonly = [tnode.arg for tnode in node.args.kwonlyargs]
        kwdefaults = {tnode.arg: self.run(defnode) for tnode, defnode in
                      zip(node.args.kwonlyargs, node.args.kw_defaults)
                      if defnode is not None}
        doc = None
        nb0 = body[0]
        if isinstance(nb0, ast.Expr) and isinstance(nb0.value, ast.Constant):
            doc = nb0.value
        varkws = node.args.kwarg
        vararg = node.args.vararg
        if isinstance(vararg, ast.arg):
            vararg = vararg.arg
        if isinstance(varkws, ast.arg):
            varkws = varkws.arg

        proc = Procedure(name, self, doc=doc, lineno=self.lineno,
                         body=body, text=ast.unparse(node),
                         args=args, kwargs=kwargs, vararg=vararg,
                         varkws=varkws, is_lambda=is_lambda,
                         posonly=posonly, kwonly=kwonly,
                         kwdefaults=kwdefaults)

        if is_lambda:
            return proc
        else:
            self.symtable[name] = proc
            if name in self.no_deepcopy:
                self.no_deepcopy.remove(name)

    def on_lambda(self, node):
        """Lambda."""
        return self.on_functiondef(node, is_lambda=True)
