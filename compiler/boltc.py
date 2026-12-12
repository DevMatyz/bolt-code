#!/usr/bin/env python3
"""boltc - the Bolt compiler.

Pipeline:  Bolt source -> tokens -> AST -> type-checked C11 (GNU) -> native code (clang/gcc -O3).
"""
import os
import itertools
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.6.0"


# =============================================================================
# Errors
# =============================================================================
class BoltError(Exception):
    def __init__(self, msg, file=None, line=0, col=0):
        super().__init__(msg)
        self.msg, self.file, self.line, self.col = msg, file, line, col

    def render(self):
        loc = f"{self.file}:{self.line}:{self.col}" if self.file else "bolt"
        out = f"{loc}: error: {self.msg}"
        if self.file and self.line and os.path.exists(self.file):
            try:
                with open(self.file, encoding="utf-8") as f:
                    src = f.read().split("\n")
                text = src[self.line - 1]
                out += f"\n {self.line:4} | {text}\n      | {' ' * (self.col - 1)}^"
            except (OSError, IndexError):
                pass
        return out


def err(node, msg):
    raise BoltError(msg, getattr(node, "file", None), getattr(node, "line", 0), getattr(node, "col", 0))


# =============================================================================
# Lexer
# =============================================================================
KEYWORDS = {
    "fn", "let", "var", "const", "struct", "if", "else", "while", "for", "in", "loop",
    "return", "break", "continue", "true", "false", "as", "extern", "import", "par",
    "enum", "match", "spawn",
}
SYMBOLS = sorted("""..= <<= >>= -> => == != <= >= && || << >> += -= *= /= %= &= |= ^= ..
+ - * / % = < > ! & | ^ ~ ( ) { } [ ] , : ; .""".split(), key=len, reverse=True)
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "'": "'"}


class Tok:
    __slots__ = ("kind", "value", "line", "col", "file", "nl")

    def __init__(self, kind, value, line, col, file, nl):
        self.kind, self.value, self.line, self.col, self.file, self.nl = kind, value, line, col, file, nl

    def __repr__(self):
        return f"Tok({self.kind},{self.value!r})"


def lex_escape(src, j, fail):
    """Decode the escape starting at src[j] == '\\'. Returns (text, next index)."""
    e = src[j + 1] if j + 1 < len(src) else ""
    if e == "x":
        return chr(int(src[j + 2:j + 4], 16)), j + 4
    if e not in ESCAPES:
        fail(f"unknown escape '\\{e}'")
    return ESCAPES[e], j + 2


def lex_fstring(src, j, line, col, file):
    """Lex the body of f"..." starting after the quote. Returns ([("lit", text) | ("expr", code, spec,
    line, col)], index after the closing quote). `{{` and `}}` are literal braces."""
    n, parts, buf, start_col = len(src), [], [], col - j

    def fail(msg, at=None):
        raise BoltError(msg, file, line, start_col + (j if at is None else at))

    while True:
        if j >= n or src[j] == "\n":
            fail("unterminated f-string")
        ch = src[j]
        if ch == '"':
            break
        if ch == "\\":
            t, j = lex_escape(src, j, fail)
            buf.append(t)
            continue
        if ch == "{" and src.startswith("{{", j):
            buf.append("{"); j += 2
            continue
        if ch == "}" and src.startswith("}}", j):
            buf.append("}"); j += 2
            continue
        if ch == "}":
            fail("a single '}' in an f-string: write '}}' for a literal brace")
        if ch == "{":
            if buf:
                parts.append(("lit", "".join(buf)))
                buf = []
            k, depth, spec_at = j + 1, 0, None
            while True:
                if k >= n or src[k] == "\n":
                    fail("unterminated '{' in f-string", k)
                c2 = src[k]
                if c2 in "\"'":                      # skip a nested string or char literal
                    q, k = c2, k + 1
                    while k < n and src[k] != q and src[k] != "\n":
                        k += 2 if src[k] == "\\" else 1
                elif c2 in "([{":
                    depth += 1
                elif c2 in ")]":
                    depth -= 1
                elif c2 == "}":
                    if depth == 0:
                        break
                    depth -= 1
                elif c2 == ":" and depth == 0 and spec_at is None:
                    spec_at = k
                k += 1
            code = src[j + 1:spec_at if spec_at is not None else k]
            spec = src[spec_at + 1:k] if spec_at is not None else ""
            if not code.strip():
                fail("empty '{}' in f-string: put an expression inside, or write '{{' for a brace")
            parts.append(("expr", code, spec, line, start_col + j + 1))
            j = k + 1
            continue
        buf.append(ch); j += 1
    if buf or not parts:
        parts.append(("lit", "".join(buf)))
    return parts, j + 1


def lex(src, file):
    toks, i, line, col, n, nl = [], 0, 1, 1, len(src), True

    def fail(msg):
        raise BoltError(msg, file, line, col)

    while i < n:
        c = src[i]
        if c == "\n":
            i += 1; line += 1; col = 1; nl = True
            continue
        if c in " \t\r":
            i += 1; col += 1
            continue
        if src.startswith("//", i):
            while i < n and src[i] != "\n":
                i += 1
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                fail("unterminated block comment")
            chunk = src[i:j + 2]
            line += chunk.count("\n")
            col = (len(chunk) - chunk.rfind("\n")) if "\n" in chunk else col + len(chunk)
            nl = nl or "\n" in chunk
            i = j + 2
            continue
        sl, sc = line, col
        if c == "f" and src.startswith('f"', i):
            parts, j = lex_fstring(src, i + 2, line, col + 2, file)
            toks.append(Tok("fstr", parts, sl, sc, file, nl))
            col += j - i; i = j; nl = False
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(Tok("kw" if word in KEYWORDS else "id", word, sl, sc, file, nl))
            col += j - i; i = j; nl = False
            continue
        if c.isdigit():
            j = i
            is_float = False
            if src.startswith(("0x", "0X"), i):
                j = i + 2
                while j < n and (src[j] in "0123456789abcdefABCDEF_"):
                    j += 1
                val = int(src[i + 2:j].replace("_", ""), 16)
            elif src.startswith(("0b", "0B"), i):
                j = i + 2
                while j < n and src[j] in "01_":
                    j += 1
                val = int(src[i + 2:j].replace("_", ""), 2)
            else:
                while j < n and (src[j].isdigit() or src[j] == "_"):
                    j += 1
                if j + 1 < n and src[j] == "." and src[j + 1].isdigit():
                    is_float = True
                    j += 1
                    while j < n and (src[j].isdigit() or src[j] == "_"):
                        j += 1
                if j < n and src[j] in "eE" and (j + 1 < n and (src[j + 1].isdigit() or
                                                                (src[j + 1] in "+-" and j + 2 < n and src[j + 2].isdigit()))):
                    is_float = True
                    j += 2
                    while j < n and src[j].isdigit():
                        j += 1
                text = src[i:j].replace("_", "")
                val = float(text) if is_float else int(text)
            toks.append(Tok("float" if is_float else "int", val, sl, sc, file, nl))
            col += j - i; i = j; nl = False
            continue
        if c == '"':
            j, buf = i + 1, []
            while True:
                if j >= n or src[j] == "\n":
                    fail("unterminated string literal")
                ch = src[j]
                if ch == '"':
                    break
                if ch == "\\":
                    e = src[j + 1] if j + 1 < n else ""
                    if e == "x":
                        buf.append(chr(int(src[j + 2:j + 4], 16))); j += 4
                        continue
                    if e not in ESCAPES:
                        fail(f"unknown escape '\\{e}'")
                    buf.append(ESCAPES[e]); j += 2
                    continue
                buf.append(ch); j += 1
            toks.append(Tok("str", "".join(buf), sl, sc, file, nl))
            col += j + 1 - i; i = j + 1; nl = False
            continue
        if c == "'":
            j = i + 1
            if j < n and src[j] == "\\":
                e = src[j + 1] if j + 1 < n else ""
                if e not in ESCAPES:
                    fail(f"unknown escape '\\{e}'")
                ch, j = ESCAPES[e], j + 2
            else:
                ch, j = src[j] if j < n else "", j + 1
            if j >= n or src[j] != "'":
                fail("character literal must be a single character, like 'a'")
            b = ch.encode("utf-8")
            if len(b) != 1:
                fail("character literal must be a single byte (ASCII)")
            toks.append(Tok("int", b[0], sl, sc, file, nl))
            toks[-1].kind = "char"
            col += j + 1 - i; i = j + 1; nl = False
            continue
        for s in SYMBOLS:
            if src.startswith(s, i):
                toks.append(Tok("sym", s, sl, sc, file, nl))
                i += len(s); col += len(s); nl = False
                break
        else:
            fail(f"unexpected character {c!r}")
    toks.append(Tok("eof", None, line, col, file, True))
    return toks


# =============================================================================
# AST
# =============================================================================
class N:
    def __init__(self, kind, tok, **kw):
        self.kind, self.line, self.col, self.file = kind, tok.line, tok.col, tok.file
        self.__dict__.update(kw)

    def __repr__(self):
        return f"N({self.kind})"


# Types: primitive names are strings ("i64", "str", ...), struct names are strings,
# arrays are ("arr", T), maps are ("map", K, V).
def tstr(t):
    if isinstance(t, tuple):
        if t[0] == "arr":
            return f"[{tstr(t[1])}]"
        if t[0] == "chan":
            return f"chan[{tstr(t[1])}]"
        if t[0] == "thread":
            return "thread" if t[1] == "void" else f"thread[{tstr(t[1])}]"
        return f"{{{tstr(t[1])}: {tstr(t[2])}}}"
    return {"ilit": "integer", "flit": "float", "earr": "empty array", "emap": "empty map"}.get(t, t)


# =============================================================================
# Parser
# =============================================================================
ASSIGN_OPS = {"=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="}
BINPREC = [
    ["||"], ["&&"], ["==", "!=", "<", "<=", ">", ">="], ["|"], ["^"], ["&"], ["<<", ">>"], ["+", "-"], ["*", "/", "%"],
]


class Parser:
    def __init__(self, toks):
        self.t, self.p, self.no_struct = toks, 0, False

    @property
    def cur(self):
        return self.t[self.p]

    def peek(self, k=1):
        return self.t[min(self.p + k, len(self.t) - 1)]

    def at(self, kind, value=None):
        t = self.cur
        return t.kind == kind and (value is None or t.value == value)

    def at_sym(self, v):
        return self.cur.kind == "sym" and self.cur.value == v

    def at_kw(self, v):
        return self.cur.kind == "kw" and self.cur.value == v

    def next(self):
        t = self.cur
        self.p += 1
        return t

    def fail(self, msg, tok=None):
        tok = tok or self.cur
        raise BoltError(msg, tok.file, tok.line, tok.col)

    def describe(self, t):
        if t.kind == "eof":
            return "end of file"
        return f"'{t.value}'"

    def expect_sym(self, v):
        if not self.at_sym(v):
            self.fail(f"expected '{v}' but found {self.describe(self.cur)}")
        return self.next()

    def expect_kw(self, v):
        if not self.at_kw(v):
            self.fail(f"expected '{v}' but found {self.describe(self.cur)}")
        return self.next()

    def expect_id(self, what="identifier"):
        if self.cur.kind != "id":
            self.fail(f"expected {what} but found {self.describe(self.cur)}")
        return self.next()

    def skip_semis(self):
        while self.at_sym(";"):
            self.next()

    # ---- types
    def parse_type(self):
        t = self.cur
        if self.at_sym("["):
            self.next()
            inner = self.parse_type()
            self.expect_sym("]")
            return ("arr", inner)
        if self.at_sym("{"):
            self.next()
            k = self.parse_type()
            self.expect_sym(":")
            v = self.parse_type()
            self.expect_sym("}")
            return ("map", k, v)
        if t.kind == "id":
            self.next()
            if t.value in ("chan", "thread"):
                if self.at_sym("[") and not self.cur.nl:
                    self.next()
                    inner = self.parse_type()
                    self.expect_sym("]")
                    return (t.value, inner)
                if t.value == "thread":
                    return ("thread", "void")
                self.fail("a channel type names what it carries: chan[i64], chan[str], ...")
            return t.value
        self.fail(f"expected a type but found {self.describe(t)}")

    # ---- top level
    def parse_program(self):
        decls = []
        while True:
            self.skip_semis()
            if self.at("eof"):
                return decls
            decls.append(self.parse_decl())

    def parse_decl(self):
        t = self.cur
        if self.at_kw("import"):
            self.next()
            if self.cur.kind != "str":
                self.fail('expected a file path string after import, e.g. import "math.bt"')
            return N("import", t, path=self.next().value)
        if self.at_kw("struct"):
            self.next()
            name = self.expect_id("struct name").value
            self.expect_sym("{")
            fields = []
            while not self.at_sym("}"):
                ft = self.expect_id("field name")
                self.expect_sym(":")
                fields.append((ft.value, self.parse_type(), ft))
                if self.at_sym(",") or self.at_sym(";"):
                    self.next()
            self.next()
            return N("struct", t, name=name, fields=fields)
        if self.at_kw("enum"):
            self.next()
            name = self.expect_id("enum name").value
            self.expect_sym("{")
            variants = []
            while True:
                self.skip_semis()
                if self.at_sym("}"):
                    break
                vt = self.expect_id("variant name")
                types = []
                if self.at_sym("("):
                    self.next()
                    while not self.at_sym(")"):
                        types.append(self.parse_type())
                        if not self.at_sym(")"):
                            self.expect_sym(",")
                    self.next()
                variants.append((vt.value, types, vt))
                if self.at_sym(","):
                    self.next()
            self.next()
            return N("enum", t, name=name, variants=variants)
        if self.at_kw("const"):
            self.next()
            name = self.expect_id("constant name").value
            ty = None
            if self.at_sym(":"):
                self.next()
                ty = self.parse_type()
            self.expect_sym("=")
            return N("const", t, name=name, ty=ty, value=self.parse_expr())
        if self.at_kw("extern"):
            self.next()
            self.expect_kw("fn")
            name = self.expect_id("function name").value
            params = self.parse_params()
            ret = "void"
            if self.at_sym("->"):
                self.next()
                ret = self.parse_type()
            return N("extern", t, name=name, params=params, ret=ret)
        if self.at_kw("fn"):
            self.next()
            name = self.expect_id("function name").value
            params = self.parse_params()
            ret = "void"
            if self.at_sym("->"):
                self.next()
                ret = self.parse_type()
            body = self.parse_block()
            return N("fn", t, name=name, params=params, ret=ret, body=body)
        self.fail(f"expected a declaration (fn, struct, enum, const, extern, import) but found {self.describe(t)}")

    def parse_params(self):
        self.expect_sym("(")
        params = []
        while not self.at_sym(")"):
            mut = False
            if self.at_kw("var"):
                self.next()
                mut = True
            pt = self.expect_id("parameter name")
            self.expect_sym(":")
            params.append((pt.value, self.parse_type(), mut))
            if not self.at_sym(")"):
                self.expect_sym(",")
        self.next()
        return params

    # ---- statements
    def parse_block(self):
        t = self.expect_sym("{")
        stmts = []
        while True:
            self.skip_semis()
            if self.at_sym("}"):
                self.next()
                return N("block", t, stmts=stmts)
            if self.at("eof"):
                self.fail("unexpected end of file: missing '}'", t)
            stmts.append(self.parse_stmt())

    def parse_cond(self):
        old, self.no_struct = self.no_struct, True
        e = self.parse_expr()
        self.no_struct = old
        return e

    def parse_stmt(self):
        t = self.cur
        if self.at_kw("let") or self.at_kw("var"):
            mut = self.next().value == "var"
            name = self.expect_id("variable name").value
            ty = init = None
            if self.at_sym(":"):
                self.next()
                ty = self.parse_type()
            if self.at_sym("="):
                self.next()
                init = self.parse_expr()
            if init is None and not mut:
                self.fail("'let' needs a value; use 'var' for a variable you assign later", t)
            if init is None and ty is None:
                self.fail("variable needs a type or a value", t)
            return N("let", t, name=name, ty=ty, init=init, mut=mut)
        if self.at_kw("if"):
            return self.parse_if()
        if self.at_kw("while"):
            self.next()
            cond = self.parse_cond()
            return N("while", t, cond=cond, body=self.parse_block())
        if self.at_kw("loop"):
            self.next()
            return N("loop", t, body=self.parse_block())
        if self.at_kw("match"):
            return self.parse_match(stmt=True)
        if self.at_kw("par"):
            pt = self.next()
            if not self.at_kw("for"):
                self.fail("expected 'for' after 'par' (par for i in 0..n { ... })")
            f = self.parse_stmt()
            if f.kind != "for_range":
                self.fail("par for needs an integer range: par for i in 0..n { ... }", pt)
            if f.step is not None:
                self.fail("par for does not support 'step'", pt)
            f.kind = "par_for"
            return f
        if self.at_kw("for"):
            self.next()
            a = self.expect_id("loop variable").value
            b = None
            if self.at_sym(","):
                self.next()
                b = self.expect_id("loop variable").value
            self.expect_kw("in")
            old, self.no_struct = self.no_struct, True
            start = self.parse_expr()
            if self.at_sym("..") or self.at_sym("..="):
                incl = self.next().value == "..="
                end = self.parse_expr()
                step = None
                if self.cur.kind == "id" and self.cur.value == "step":
                    self.next()
                    step = self.parse_expr()
                self.no_struct = old
                if b is not None:
                    self.fail("a range loop takes one variable: for i in 0..n", t)
                return N("for_range", t, var=a, start=start, end=end, incl=incl, step=step, body=self.parse_block())
            self.no_struct = old
            return N("for_each", t, a=a, b=b, iter=start, body=self.parse_block())
        if self.at_kw("return"):
            self.next()
            val = None
            if not self.at_sym("}") and not self.at_sym(";") and not self.cur.nl:
                val = self.parse_expr()
            return N("return", t, value=val)
        if self.at_kw("break"):
            self.next()
            return N("break", t)
        if self.at_kw("continue"):
            self.next()
            return N("continue", t)
        if self.at_sym("{"):
            return self.parse_block()
        e = self.parse_expr()
        if self.cur.kind == "sym" and self.cur.value in ASSIGN_OPS:
            op = self.next().value
            return N("assign", t, target=e, op=op, value=self.parse_expr())
        return N("expr_stmt", t, expr=e)

    # ---- match and patterns
    def parse_match(self, stmt):
        t = self.expect_kw("match")
        subject = self.parse_cond()
        self.expect_sym("{")
        old, self.no_struct = self.no_struct, False
        arms = []
        while True:
            self.skip_semis()
            if self.at_sym("}"):
                break
            if self.at("eof"):
                self.fail("unexpected end of file: missing '}' after match arms", t)
            at = self.cur
            pat = self.parse_pattern()
            guard = None
            if self.at_kw("if"):
                self.next()
                guard = self.parse_cond()
            self.expect_sym("=>")
            if stmt:
                body = self.parse_stmt()
            else:
                body = self.parse_blockx() if self.at_sym("{") else self.parse_expr()
            arms.append(N("arm", at, pat=pat, guard=guard, body=body))
            if self.at_sym(","):
                self.next()
            elif not self.at_sym("}") and not self.cur.nl and not self.at_sym(";"):
                self.fail(f"expected ',' or a new line after a match arm but found {self.describe(self.cur)}")
        self.next()
        self.no_struct = old
        if not arms:
            self.fail("a match needs at least one arm", t)
        return N("match" if stmt else "matchx", t, subject=subject, arms=arms)

    def parse_blockx(self):
        """{ statements... value }: a block used as a value; its last line is the value."""
        t = self.expect_sym("{")
        old, self.no_struct = self.no_struct, False
        stmts = []
        while True:
            self.skip_semis()
            if self.at_sym("}"):
                break
            if self.at("eof"):
                self.fail("unexpected end of file: missing '}'", t)
            stmts.append(self.parse_stmt())
        self.next()
        self.no_struct = old
        value = self.as_value(stmts.pop()) if stmts else None
        if value is None:
            self.fail("a block used as a value must end with that value (an expression)", t)
        return N("blockx", t, stmts=stmts, value=value) if stmts else value

    def as_value(self, st):
        """The value form of a statement that ends a value block: an expression, or a match / if /
        block whose branches all end in values. None if it has no value."""
        if st.kind == "expr_stmt":
            return st.expr
        if st.kind == "block":
            if not st.stmts:
                return None
            v = self.as_value(st.stmts[-1])
            if v is None:
                return None
            return N("blockx", st, stmts=st.stmts[:-1], value=v) if len(st.stmts) > 1 else v
        if st.kind == "match":
            arms = []
            for a in st.arms:
                v = self.as_value(a.body)
                if v is None:
                    return None
                arms.append(N("arm", a, pat=a.pat, guard=a.guard, body=v))
            return N("matchx", st, subject=st.subject, arms=arms)
        if st.kind == "if" and st.els is not None:
            a, b = self.as_value(st.then), self.as_value(st.els)
            if a is None or b is None:
                return None
            return N("ifx", st, cond=st.cond, a=a, b=b)
        return None

    def parse_pattern(self):
        t = self.cur
        alts = [self.parse_pattern1()]
        while self.at_sym("|"):
            self.next()
            alts.append(self.parse_pattern1())
        return alts[0] if len(alts) == 1 else N("por", t, alts=alts)

    def parse_pattern1(self):
        t = self.cur
        if t.kind == "id" and t.value == "_":
            self.next()
            return N("pwild", t)
        if t.kind in ("int", "char", "float", "str") or (t.kind == "kw" and t.value in ("true", "false")) or \
                (self.at_sym("-") and self.peek().kind in ("int", "float")):
            lo = self.parse_unary()
            if self.at_sym("..") or self.at_sym("..="):
                incl = self.next().value == "..="
                return N("prange", t, lo=lo, hi=self.parse_unary(), incl=incl)
            return N("plit", t, value=lo)
        if t.kind == "id":
            self.next()
            qual, name = None, t.value
            if self.at_sym("."):
                self.next()
                qual, name = name, self.expect_id("variant name").value
            if self.at_sym("(") and not self.cur.nl:
                self.next()
                subs = []
                while not self.at_sym(")"):
                    subs.append(self.parse_pattern())
                    if not self.at_sym(")"):
                        self.expect_sym(",")
                self.next()
                return N("pvariant", t, qual=qual, name=name, subs=subs)
            if qual is not None:
                return N("pvariant", t, qual=qual, name=name, subs=None)
            return N("pname", t, name=name)
        self.fail(f"expected a pattern (a value, a range like 1..=5, a variant like Some(x), a name, or _) "
                  f"but found {self.describe(t)}")

    def parse_if(self):
        t = self.expect_kw("if")
        cond = self.parse_cond()
        then = self.parse_block()
        els = None
        if self.at_kw("else"):
            self.next()
            if self.at_kw("if"):
                inner = self.parse_if()
                els = N("block", inner, stmts=[inner])
            else:
                els = self.parse_block()
        return N("if", t, cond=cond, then=then, els=els)

    # ---- expressions
    def parse_expr(self, level=0):
        if level == len(BINPREC):
            return self.parse_unary()
        left = self.parse_expr(level + 1)
        while self.cur.kind == "sym" and self.cur.value in BINPREC[level]:
            op = self.next()
            right = self.parse_expr(level + 1)
            left = N("bin", op, op=op.value, l=left, r=right)
        return left

    def parse_unary(self):
        t = self.cur
        if self.at_kw("spawn"):
            self.next()
            call = self.parse_postfix()
            if call.kind != "call" or getattr(call, "method", False):
                self.fail("spawn starts a function call on a new thread: spawn worker(x)", t)
            return N("spawn", t, call=call)
        if t.kind == "sym" and t.value in ("-", "!", "~"):
            self.next()
            return N("un", t, op=t.value, e=self.parse_unary())
        return self.parse_cast()

    def parse_cast(self):
        e = self.parse_postfix()
        while self.at_kw("as"):
            t = self.next()
            e = N("cast", t, e=e, ty=self.parse_type())
        return e

    def parse_postfix(self):
        e = self.parse_primary()
        while True:
            t = self.cur
            if t.kind == "sym" and t.value == "(" and not t.nl:
                if e.kind != "name":
                    self.fail("only named functions can be called", t)
                args = self.parse_args()
                e = N("call", e, name=e.name, args=args)
            elif t.kind == "sym" and t.value == "[" and not t.nl:
                self.next()
                idx = self.parse_expr()
                self.expect_sym("]")
                e = N("index", t, base=e, idx=idx)
            elif t.kind == "sym" and t.value == ".":
                self.next()
                f = self.expect_id("field or method name")
                if self.at_sym("(") and not self.cur.nl:
                    args = self.parse_args()
                    e = N("call", f, name=f.value, args=[e] + args, method=True)
                else:
                    e = N("field", f, base=e, name=f.value)
            else:
                return e

    def parse_args(self):
        self.expect_sym("(")
        old, self.no_struct = self.no_struct, False
        args = []
        while not self.at_sym(")"):
            args.append(self.parse_expr())
            if not self.at_sym(")"):
                self.expect_sym(",")
        self.next()
        self.no_struct = old
        return args

    def parse_primary(self):
        t = self.cur
        if t.kind == "fstr":
            self.next()
            parts = []
            for p in t.value:
                if p[0] == "lit":
                    parts.append(("lit", p[1], None))
                    continue
                _, code, spec, line, col = p
                toks = lex(code, t.file)
                for tk in toks:
                    if tk.line == 1:
                        tk.col += col - 1
                    tk.line += line - 1
                sub = Parser(toks)
                e = sub.parse_expr()
                if not sub.at("eof"):
                    sub.fail(f"unexpected {sub.describe(sub.cur)} inside {{...}} in f-string")
                parts.append(("expr", e, spec))
            return N("fstr", t, parts=parts)
        if self.at_kw("match"):
            return self.parse_match(stmt=False)
        if self.at_kw("if"):
            self.next()
            cond = self.parse_cond()
            a = self.parse_blockx()
            if not self.at_kw("else"):
                self.fail("an 'if' used as a value needs an 'else': if c { a } else { b }")
            self.next()
            b = self.parse_primary() if self.at_kw("if") else self.parse_blockx()
            return N("ifx", t, cond=cond, a=a, b=b)
        if t.kind == "int":
            self.next()
            return N("int", t, value=t.value)
        if t.kind == "char":
            self.next()
            return N("char", t, value=t.value)
        if t.kind == "float":
            self.next()
            return N("float", t, value=t.value)
        if t.kind == "str":
            self.next()
            return N("str", t, value=t.value)
        if t.kind == "kw" and t.value in ("true", "false"):
            self.next()
            return N("bool", t, value=t.value == "true")
        if t.kind == "id":
            self.next()
            if (self.at_sym("{") and not self.no_struct and
                    (self.peek().kind == "sym" and self.peek().value == "}" or
                     self.peek().kind == "id" and self.peek(2).kind == "sym" and self.peek(2).value == ":")):
                self.next()
                fields = []
                while not self.at_sym("}"):
                    ft = self.expect_id("field name")
                    self.expect_sym(":")
                    old, self.no_struct = self.no_struct, False
                    fields.append((ft.value, self.parse_expr(), ft))
                    self.no_struct = old
                    if not self.at_sym("}"):
                        self.expect_sym(",")
                self.next()
                return N("struct_lit", t, name=t.value, fields=fields)
            return N("name", t, name=t.value)
        if self.at_sym("("):
            self.next()
            old, self.no_struct = self.no_struct, False
            e = self.parse_expr()
            self.no_struct = old
            self.expect_sym(")")
            return e
        if self.at_sym("["):
            self.next()
            old, self.no_struct = self.no_struct, False
            if self.at_sym("]"):
                self.next()
                self.no_struct = old
                return N("arr_lit", t, elems=[])
            first = self.parse_expr()
            if self.at_sym(";"):
                self.next()
                count = self.parse_expr()
                self.expect_sym("]")
                self.no_struct = old
                return N("arr_fill", t, value=first, count=count)
            elems = [first]
            while self.at_sym(","):
                self.next()
                if self.at_sym("]"):
                    break
                elems.append(self.parse_expr())
            self.expect_sym("]")
            self.no_struct = old
            return N("arr_lit", t, elems=elems)
        if self.at_sym("{"):
            self.next()
            old, self.no_struct = self.no_struct, False
            pairs = []
            while not self.at_sym("}"):
                k = self.parse_expr()
                self.expect_sym(":")
                pairs.append((k, self.parse_expr()))
                if not self.at_sym("}"):
                    self.expect_sym(",")
            self.next()
            self.no_struct = old
            return N("map_lit", t, pairs=pairs)
        self.fail(f"expected an expression but found {self.describe(t)}")


def load_program(path, seen=None, decls=None):
    seen = set() if seen is None else seen
    decls = [] if decls is None else decls
    real = os.path.realpath(path)
    if real in seen:
        return decls
    seen.add(real)
    try:
        with open(path, encoding="utf-8") as f:
            src = f.read()
    except OSError as e:
        raise BoltError(f"cannot read '{path}': {e.strerror}")
    for d in Parser(lex(src, path)).parse_program():
        if d.kind == "import":
            target = d.path
            if not target.endswith(".bt"):
                target += ".bt"
            cand = os.path.join(os.path.dirname(path), target)
            if not os.path.exists(cand):
                cand = os.path.join(HERE, "..", "lib", target)
            if not os.path.exists(cand):
                err(d, f"cannot find import '{d.path}'")
            load_program(cand, seen, decls)
        else:
            decls.append(d)
    return decls


# =============================================================================
# Type checker + C code generator
# =============================================================================
INTS = {"i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64"}
SIGNED = {"i8", "i16", "i32", "i64"}
FLOATS = {"f32", "f64"}
NUMS = INTS | FLOATS
NARROW = {"i8", "i16", "u8", "u16"}  # C promotes these to int: re-truncate after arithmetic
PRIM_C = {
    "i8": "int8_t", "i16": "int16_t", "i32": "int32_t", "i64": "int64_t",
    "u8": "uint8_t", "u16": "uint16_t", "u32": "uint32_t", "u64": "uint64_t",
    "f32": "float", "f64": "double", "bool": "bool", "str": "bt_str", "void": "void", "mutex": "bt_mtx",
}
INT_RANGE = {
    "i8": (-2**7, 2**7 - 1), "i16": (-2**15, 2**15 - 1), "i32": (-2**31, 2**31 - 1), "i64": (-2**63, 2**63 - 1),
    "u8": (0, 2**8 - 1), "u16": (0, 2**16 - 1), "u32": (0, 2**32 - 1), "u64": (0, 2**64 - 1),
}
MATH1 = {"sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log", "log2", "log10", "floor", "ceil",
         "round", "trunc"}


class NoOpt(Exception):
    """A loop optimization does not apply; the loop is compiled the ordinary way."""


# Integer polynomials over loop-invariant "atoms" (variables, array lengths), used by the dependence
# test of unroll-and-jam: {monomial: coefficient}, where a monomial is a sorted tuple of atoms.
def P(c=0):
    return {(): c} if c else {}


def p_atom(a):
    return {(a,): 1}


def p_add(a, b, sign=1):
    r = dict(a)
    for m, c in b.items():
        r[m] = r.get(m, 0) + sign * c
        if not r[m]:
            del r[m]
    return r


def p_mul(a, b):
    r = {}
    for m1, c1 in a.items():
        for m2, c2 in b.items():
            m = tuple(sorted(m1 + m2))
            r[m] = r.get(m, 0) + c1 * c2
            if not r[m]:
                del r[m]
    return r


def p_nonneg(p, pos):
    """Provably >= 0. `pos` maps each atom known to be >= 0 to its known lower bound (0 or 1); an atom
    known >= 1 is written as 1 + a' with a' >= 0 before the coefficients are checked."""
    for a, lo in pos.items():
        if lo:
            q = {}
            for m, c in p.items():
                term = {(): c}
                for x in m:
                    term = p_mul(term, {(x,): 1, (): 1} if x == a else {(x,): 1})
                q = p_add(q, term)
            p = q
    return all(c >= 0 and all(a in pos for a in m) for m, c in p.items())


def p_abs(p, pos):
    if p_nonneg(p, pos):
        return p
    q = p_mul(p, P(-1))
    return q if p_nonneg(q, pos) else None


def p_gt(a, b, pos):
    return p_nonneg(p_add(p_add(a, b, -1), P(-1)), pos)


def is_arr(t):
    return isinstance(t, tuple) and t[0] == "arr"


def is_map(t):
    return isinstance(t, tuple) and t[0] == "map"


def is_chan(t):
    return isinstance(t, tuple) and t[0] == "chan"


def is_thread(t):
    return isinstance(t, tuple) and t[0] == "thread"


def c_str_lit(s):
    b = s.encode("utf-8")
    out = []
    for ch in b:
        if ch in (34, 92):
            out.append("\\" + chr(ch))
        elif ch == 63:
            out.append("\\?")
        elif 32 <= ch < 127:
            out.append(chr(ch))
        else:
            out.append("\\%03o" % ch)
    return '"' + "".join(out) + '"', len(b)


class Var:
    __slots__ = ("ty", "mut", "c", "cap", "red", "klen", "kval", "packed", "noalias")

    def __init__(self, ty, mut, c):
        self.ty, self.mut, self.c = ty, mut, c
        self.cap = False   # captured by a `par for` body (shared between threads)
        self.red = None    # reduction kind if this is a `par for` reduction variable
        self.klen = None   # array length known at compile time (see klen_analysis)
        self.kval = None   # integer value known at compile time (immutable let of a constant)
        self.packed = False  # [bool] stored as bits (see klen_analysis)
        self.noalias = False  # a freshly made array no other variable can refer to (see klen_analysis)


class Gen:
    def __init__(self, decls, checked=False, test=False):
        self.decls, self.checked, self.test = decls, checked, test
        self.structs, self.funcs, self.externs, self.consts = {}, {}, {}, {}
        self.enums, self.enum_nodes = {}, {}
        self.gen_types, self.gen_type_set = [], set()
        self.print_types, self.print_set = [], set()
        self.sort_types = set()
        self.scopes, self.body, self.ind, self.tmpn = [], [], 1, 0
        self.cur_fn, self.loop_depth, self.const_stack = None, 0, []
        self.struct_nodes, self.protos = {}, []
        self.need_args = self.need_split = self.need_join = False
        self.par_fns, self.par_ok = [], False
        self.spawn_fns = []      # record type and entry function of each `spawn` site
        self.unchecked = set()   # ids of index nodes proven in-bounds (safe-mode check hoisting)
        self.let_klen, self.param_klen, self.inline_fns = {}, {}, set()
        self.pack_lets, self.pack_params = set(), set()
        self.noalias_lets = set()
        self.map_hits = []           # (map var, key var, C slot index) inside `if has(m, k)` blocks
        self.cat_parts = {}          # C text of a fused string concatenation -> its parts
        self.rptr = {}           # array C name -> restrict data pointer, inside an unroll-and-jammed nest

    # ------------------------------------------------------------- types
    def ctype(self, t):
        if isinstance(t, tuple):
            return "bt_" + self.mangle(t)
        if t in PRIM_C:
            return PRIM_C[t]
        if t in ("ilit",):
            return "int64_t"
        if t in ("flit",):
            return "double"
        return "bt_S_" + t

    def mangle(self, t):
        if isinstance(t, tuple):
            if t[0] in ("arr", "chan", "thread"):
                return t[0] + "_" + self.mangle(t[1])
            return "map_" + self.mangle(t[1]) + "__" + self.mangle(t[2])
        return t

    def resolve_type(self, t, node):
        """Validate a written type and register any generated containers."""
        if isinstance(t, tuple):
            if t[0] == "arr":
                self.resolve_type(t[1], node)
                if t[1] == "void":
                    err(node, "array of void is not allowed")
            elif t[0] == "chan":
                self.resolve_type(t[1], node)
                if t[1] == "void":
                    err(node, "a channel must carry values: chan[i64], chan[str], ...")
            elif t[0] == "thread":
                self.resolve_type(t[1], node)
            else:
                self.resolve_type(t[1], node)
                self.resolve_type(t[2], node)
                if not (t[1] in INTS or t[1] == "str" or t[1] == "bool"):
                    err(node, f"map keys must be integers, bool or str, not {tstr(t[1])}")
            self.register(t)
            return t
        if t in PRIM_C or t in self.structs or t in self.enums:
            return t
        err(node, f"unknown type '{t}'")

    def register(self, t):
        if not isinstance(t, tuple) or t in self.gen_type_set:
            return
        for sub in t[1:]:
            self.register(sub)
        self.gen_type_set.add(t)
        self.gen_types.append(t)

    def need_print(self, t):
        if t in self.print_set or not (isinstance(t, tuple) or t in self.structs or t in self.enums):
            return
        self.print_set.add(t)
        self.print_types.append(t)
        if isinstance(t, tuple):
            for sub in t[1:]:
                self.need_print(sub)
        elif t in self.enums:
            for _, types in self.enums[t]:
                for ft in types:
                    self.need_print(ft)
        else:
            for _, ft in self.structs[t]:
                self.need_print(ft)

    def has_ptr(self, t):
        """Can a value of this type hold a pointer to a collected block? Blocks of values that can't are never
        scanned by the garbage collector."""
        if t in NUMS or t in ("bool", "ilit", "flit", "void"):
            return False
        if t in self.structs:
            return any(self.has_ptr(ft) for _, ft in self.structs[t])
        if t in self.enums:
            return any(self.has_ptr(ft) for _, types in self.enums[t] for ft in types)
        return True

    @staticmethod
    def concrete(t):
        return {"ilit": "i64", "flit": "f64"}.get(t, t)

    def assignable(self, src, dst):
        if src == dst:
            return True
        if src == "ilit" and dst in NUMS:
            return True
        if src == "flit" and dst in FLOATS:
            return True
        if src == "earr" and is_arr(dst):
            return True
        if src == "emap" and is_map(dst):
            return True
        return False

    def coerce(self, node, exp, what):
        """Compile node expecting type exp; error if it does not fit."""
        c, t = self.expr(node, exp)
        if not self.assignable(t, exp):
            err(node, f"{what}: expected {tstr(exp)}, found {tstr(t)}")
        return c

    # ------------------------------------------------------------- scopes
    def push(self):
        self.scopes.append({})

    def pop(self):
        self.scopes.pop()

    def lookup(self, name):
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    def declare(self, node, name, ty, mut):
        if name in self.scopes[-1]:
            err(node, f"'{name}' is already declared in this scope")
        if name in self.consts:
            err(node, f"'{name}' is already a constant")
        cname = "v_" + name
        if self.lookup(name) is not None or name in ("main",):
            self.tmpn += 1
            cname = f"v_{name}_{self.tmpn}"
        v = Var(ty, mut, cname)
        self.scopes[-1][name] = v
        return v

    def tmp(self, base="t"):
        self.tmpn += 1
        return f"_{base}{self.tmpn}"

    def emit(self, line):
        self.body.append("    " * self.ind + line)

    # ------------------------------------------------------------- program
    def compile(self):
        # pass 1: collect declarations
        for d in self.decls:
            if d.kind in ("struct", "enum"):
                if d.name in self.structs or d.name in self.enums or d.name in PRIM_C:
                    err(d, f"type '{d.name}' is already defined")
                (self.structs if d.kind == "struct" else self.enums)[d.name] = d
        for name, d in list(self.structs.items()):
            seen = set()
            fields = []
            for fname, ft, ftok in d.fields:
                if fname in seen:
                    err(ftok, f"duplicate field '{fname}'")
                seen.add(fname)
                fields.append((fname, self.resolve_type(ft, ftok)))
            self.structs[name] = fields
            self.struct_nodes[name] = d
        for name, d in list(self.enums.items()):
            seen, variants = set(), []
            for vname, types, vtok in d.variants:
                if vname in seen:
                    err(vtok, f"duplicate variant '{vname}'")
                seen.add(vname)
                variants.append((vname, [self.resolve_type(t, vtok) for t in types]))
                if "void" in variants[-1][1]:
                    err(vtok, "a variant cannot hold void")
            if not variants:
                err(d, f"enum {name} needs at least one variant")
            self.enums[name] = variants
            self.enum_nodes[name] = d
        for d in self.decls:
            if d.kind in ("fn", "extern"):
                if d.name in self.funcs or d.name in self.externs:
                    err(d, f"function '{d.name}' is already defined")
                params = [(p, self.resolve_type(t, d), m) for p, t, m in d.params]
                ret = self.resolve_type(d.ret, d)
                (self.funcs if d.kind == "fn" else self.externs)[d.name] = (params, ret, d)
            elif d.kind == "const":
                if d.name in self.consts:
                    err(d, f"constant '{d.name}' is already defined")
                if d.ty is not None:
                    self.resolve_type(d.ty, d)
                self.consts[d.name] = d
        if self.test:
            self.tests = [d.name for d in self.decls if d.kind == "fn" and d.name.startswith("test_")]
            for t in self.tests:
                tp, tr, td = self.funcs[t]
                if tp or tr != "void":
                    err(td, f"test function '{t}' must take no parameters and return nothing")
            if not self.tests:
                raise BoltError("no tests found: write functions named test_something() that use assert(...)")
        elif "main" not in self.funcs:
            raise BoltError("program has no 'fn main()'")
        if "main" in self.funcs:
            mp, mr, md = self.funcs["main"]
            if mp or mr not in ("void", "i32", "i64"):
                err(md, "main must be 'fn main()' or 'fn main() -> i32'")
        for name in self.consts:          # type-check constants eagerly
            self.const_expr(self.consts[name], None)
        self.klen_analysis()
        # pass 2: function bodies
        fn_code = []
        for d in self.decls:
            if d.kind == "fn":
                fn_code.append(self.compile_fn(d))
        return self.assemble(fn_code)

    def const_expr(self, d, exp):
        if d.name in self.const_stack:
            err(d, f"constant '{d.name}' refers to itself")
        self.const_stack.append(d.name)
        saved_scopes, self.scopes = self.scopes, [{}]
        try:
            if d.ty is not None:
                c = self.coerce(d.value, d.ty, f"constant '{d.name}'")
                return f"(({self.ctype(d.ty)}){c})", d.ty
            return self.expr(d.value, exp)
        finally:
            self.scopes = saved_scopes
            self.const_stack.pop()

    # ------------------------------------------------------------- known array lengths
    # Arrays whose length is fixed at compile time get specialised code: `len(a)` becomes a
    # constant, small loops over them are fully unrolled, small functions taking them are
    # inlined, and small local ones live on the stack. An array qualifies when it is created by
    # a literal ([a, b, c] or [v; N] with constant N) and is only ever indexed, measured, sorted,
    # reversed, copied, printed, iterated or passed to parameters that qualify themselves. Then
    # nothing can resize it (no push/pop/clear/free/remove, no alias that could), so its length
    # can never change. Parameters get a known length when every call passes the same one.
    ARR_READERS = {"len", "sort", "reverse", "copy", "last", "join"}
    UNROLL_MAX, UNROLL_BUDGET, INLINE_MAX, STACK_MAX, SELFREC_MAX = 16, 2000, 400, 64, 150

    def cfold(self, e, local=lambda name: False, seen=()):
        """Fold an integer expression built from literals and constants (None if not constant)."""
        k = e.kind
        if k in ("int", "char"):
            return int(e.value)
        if k == "name":
            if local(e.name) or e.name not in self.consts or e.name in seen:
                return None
            return self.cfold(self.consts[e.name].value, lambda name: False, seen + (e.name,))
        if k == "un" and e.op == "-":
            v = self.cfold(e.e, local, seen)
            return None if v is None else -v
        if k == "bin" and e.op in ("+", "-", "*"):
            a, b = self.cfold(e.l, local, seen), self.cfold(e.r, local, seen)
            if a is None or b is None:
                return None
            return a + b if e.op == "+" else a - b if e.op == "-" else a * b
        return None

    def fold(self, e):
        """Like cfold, but also sees known lengths and known immutable locals in the current scope."""
        k = e.kind
        if k == "name":
            v = self.lookup(e.name)
            if v is not None:
                return v.kval
            return self.cfold(e)
        if k == "call" and e.name == "len" and len(e.args) == 1 and e.args[0].kind == "name":
            v = self.lookup(e.args[0].name)
            return v.klen if v is not None else None
        if k == "un" and e.op == "-":
            v = self.fold(e.e)
            return None if v is None else -v
        if k == "bin" and e.op in ("+", "-", "*"):
            a, b = self.fold(e.l), self.fold(e.r)
            if a is None or b is None:
                return None
            return a + b if e.op == "+" else a - b if e.op == "-" else a * b
        return self.cfold(e)

    @staticmethod
    def size(n):
        """Number of AST nodes under n (a rough code-size measure)."""
        if isinstance(n, (list, tuple)):
            return sum(Gen.size(x) for x in n)
        if not isinstance(n, N):
            return 0
        return 1 + sum(Gen.size(v) for key, v in n.__dict__.items() if key not in ("kind", "line", "col", "file"))

    KLEN_OK = {"idx", "set", "rmw", "deep", "len", "reader", "print", "each", "call", "par_set", "par_call"}
    PACK_OK = {"idx", "set", "len", "each", "call"}

    def klen_analysis(self):
        """One scoped pass over every function that records how each array variable is used, then:
        - known lengths (see the comment above ARR_READERS);
        - bool packing: a [bool] made by `[true; n]` / `[false; n]` that is only indexed, assigned with
          `a[i] = v`, measured, iterated, or passed to parameters that qualify too (and is never written
          or passed on inside a par for) is stored as bits, 8 per byte. Bolt never hands out the address
          of an element, so the representation is invisible to the program."""
        decl_k, uses, deps, sites, pack_cand, fresh = {}, {}, {}, {}, set(), set()
        calls, sizes, arr_params, bool_params = {}, {}, set(), set()

        def tag(key, t):
            if key is not None:
                uses.setdefault(key, set()).add(t)

        for d in self.decls:
            if d.kind != "fn":
                continue
            fname = d.name
            calls[fname] = set()
            sizes[fname] = self.size(d.body)
            scopes = [{}]
            in_par = [0]
            for idx, (pn, pt, _) in enumerate(self.funcs[fname][0]):
                scopes[0][pn] = ("p", fname, idx)
                if is_arr(pt):
                    arr_params.add(("p", fname, idx))
                    if pt[1] == "bool":
                        bool_params.add(("p", fname, idx))

            def resolve(name, scopes=scopes):
                for sc in reversed(scopes):
                    if name in sc:
                        return sc[name]
                return None

            def local(name, resolve=resolve):
                return resolve(name) is not None

            def ex(e, fname=fname, resolve=resolve, in_par=in_par):
                if e is None:
                    return
                k = e.kind
                if k == "name":
                    tag(resolve(e.name), "value")      # used as a value: it could be aliased or resized
                elif k == "index":
                    if e.base.kind == "name":
                        tag(resolve(e.base.name), "idx")
                    else:
                        ex(e.base)
                    ex(e.idx)
                elif k == "call":
                    nm = e.name
                    user = nm in self.funcs and not local(nm)
                    for i, a in enumerate(e.args):
                        key = resolve(a.name) if a.kind == "name" else None
                        if key is None or nm in self.externs:
                            ex(a)
                        elif user:
                            tag(key, "call")
                            if in_par[0]:
                                tag(key, "par_call")
                            deps.setdefault(key, set()).add(("p", nm, i))
                            sites.setdefault(("p", nm, i), []).append(key)
                        elif nm in ("print", "println"):
                            tag(key, "print")
                        elif i == 0 and nm == "len":
                            tag(key, "len")
                        elif i == 0 and nm in self.ARR_READERS:
                            tag(key, "reader")
                        else:
                            ex(a)
                    if user:
                        calls[fname].add(nm)
                elif k == "bin":
                    ex(e.l)
                    ex(e.r)
                elif k in ("un", "cast"):
                    ex(e.e)
                elif k == "field":
                    ex(e.base)
                elif k == "arr_lit":
                    for x in e.elems:
                        ex(x)
                elif k == "arr_fill":
                    ex(e.value)
                    ex(e.count)
                elif k == "map_lit":
                    for a, b in e.pairs:
                        ex(a)
                        ex(b)
                elif k == "struct_lit":
                    for f in e.fields:
                        ex(f[1])
                elif k == "ifx":
                    ex(e.cond)
                    ex(e.a)
                    ex(e.b)
                elif k == "matchx":
                    ex(e.subject)
                    for arm in e.arms:
                        scopes.append({nm: ("v", id(arm), nm) for nm in self.pattern_names(arm.pat)})
                        ex(arm.guard)
                        ex(arm.body)
                        scopes.pop()
                elif k == "fstr":
                    for kind, v, _ in e.parts:
                        if kind == "expr":
                            ex(v)
                elif k == "blockx":
                    scopes.append({})
                    for st in e.stmts:
                        stmt(st)
                    ex(e.value)
                    scopes.pop()
                elif k not in ("int", "float", "str", "char", "bool"):
                    for key, v in e.__dict__.items():      # anything else: every name in it is a value use
                        for x in (v if isinstance(v, list) else [v]):
                            if isinstance(x, N):
                                ex(x)

            def target(t, op, resolve=resolve, in_par=in_par):
                if t.kind == "name":
                    tag(resolve(t.name), "reassign")
                    return
                if t.kind == "index" and t.base.kind == "name":
                    key = resolve(t.base.name)
                    tag(key, "set" if op == "=" else "rmw")
                    ex(t.idx)
                else:                                  # a[i].f = v, a[i][j] = v, s.f = v ...
                    r = t
                    while r.kind in ("field", "index"):
                        if r.kind == "index":
                            ex(r.idx)
                        r = r.base
                    key = resolve(r.name) if r.kind == "name" else None
                    if r.kind != "name":
                        ex(r)
                    tag(key, "deep")
                if in_par[0]:
                    r = t
                    while r.kind in ("field", "index"):
                        r = r.base
                    if r.kind == "name":
                        tag(resolve(r.name), "par_set")

            def block(b, extra=None, scopes=scopes):
                scopes.append(dict(extra or {}))
                for st in b.stmts:
                    stmt(st)
                scopes.pop()

            def stmt(s, scopes=scopes, local=local, resolve=resolve, in_par=in_par):
                k = s.kind
                if k == "let":
                    ex(s.init)
                    key = ("l", id(s))
                    K = None
                    init = s.init
                    if init is not None and init.kind == "arr_lit" and init.elems:
                        K = len(init.elems)
                    elif init is not None and init.kind == "arr_fill":
                        K = self.cfold(init.count, local)
                    if K is not None and K >= 1:
                        decl_k[key] = K
                    if init is not None and (init.kind in ("arr_fill", "arr_lit") or (
                            init.kind == "call" and init.name == "copy" and init.name not in self.funcs)):
                        fresh.add(key)
                    if (init is not None and init.kind == "arr_fill" and init.value.kind == "bool" and
                            (K is None or K > self.STACK_MAX) and s.ty in (None, ("arr", "bool"))):
                        pack_cand.add(key)
                    scopes[-1][s.name] = key
                elif k == "assign":
                    target(s.target, s.op)
                    ex(s.value)
                elif k == "expr_stmt":
                    ex(s.expr)
                elif k == "if":
                    ex(s.cond)
                    block(s.then)
                    if s.els is not None:
                        block(s.els)
                elif k == "while":
                    ex(s.cond)
                    block(s.body)
                elif k == "loop":
                    block(s.body)
                elif k in ("for_range", "par_for"):
                    ex(s.start)
                    ex(s.end)
                    ex(s.step)
                    in_par[0] += k == "par_for"
                    block(s.body, {s.var: ("v", id(s), s.var)})
                    in_par[0] -= k == "par_for"
                elif k == "for_each":
                    if s.iter.kind == "name" and resolve(s.iter.name) is not None:
                        tag(resolve(s.iter.name), "each")
                    else:
                        ex(s.iter)
                    extra = {s.a: ("v", id(s), s.a)}
                    if s.b is not None:
                        extra[s.b] = ("v", id(s), s.b)
                    block(s.body, extra)
                elif k == "return":
                    ex(s.value)
                elif k == "block":
                    block(s)
                elif k == "match":
                    ex(s.subject)
                    for arm in s.arms:
                        scopes.append({nm: ("v", id(arm), nm) for nm in self.pattern_names(arm.pat)})
                        ex(arm.guard)
                        stmt(arm.body)
                        scopes.pop()

            block(d.body)

        def propagate(bad, params):
            """A variable is only safe if every parameter it is passed to is safe too."""
            changed = True
            while changed:
                changed = False
                for key, ps in deps.items():
                    if key not in bad and any(p in bad or p not in params for p in ps):
                        bad.add(key)
                        changed = True
            return bad

        # ---- known lengths: constant propagation into parameters (optimistic: TOP -> K -> unknown)
        bad = propagate({k for k, u in uses.items() if not u <= self.KLEN_OK}, arr_params)
        TOP = object()
        val = {p: TOP for p in arr_params}

        def src(key):
            if key in bad:
                return None
            if key[0] == "p":
                return val.get(key)
            return decl_k.get(key)

        changed = True
        while changed:
            changed = False
            for p in arr_params:
                if p in bad or p not in sites:
                    new = None
                else:
                    new = TOP
                    for key in sites[p]:
                        sv = src(key)
                        if sv is TOP:
                            continue
                        if new is TOP:
                            new = sv
                        elif new != sv:
                            new = None
                old = val[p]
                if not (new is old or (isinstance(new, int) and isinstance(old, int) and new == old)):
                    val[p] = new
                    changed = True
        self.param_klen = {(p[1], p[2]): v for p, v in val.items() if isinstance(v, int)}
        self.let_klen = {key[1]: K for key, K in decl_k.items() if key not in bad}
        # a fresh array that is never used as a value can't be reached through any other variable
        self.noalias_lets = {key[1] for key in fresh if key not in bad}

        # ---- bool packing: start from every candidate and drop any that meets an unpackable one
        pbad = propagate({k for k, u in uses.items() if not u <= self.PACK_OK}, bool_params)
        packed = {k for k in pack_cand | bool_params if k not in pbad}
        changed = True
        while changed:
            changed = False
            for p in list(packed):
                if p[0] == "p" and (p not in sites or any(s not in packed for s in sites[p])):
                    packed.discard(p)
                    changed = True
            for key in list(packed):
                if any(p not in packed for p in deps.get(key, ())):
                    packed.discard(key)
                    changed = True
        self.pack_lets = {key[1] for key in packed if key[0] == "l"}
        self.pack_params = {(key[1], key[2]) for key in packed if key[0] == "p"}

        # inline small non-recursive functions that receive known-length arrays, so the caller's
        # constant length reaches the loops inside them
        def reaches(a, b):
            seen, todo = set(), [a]
            while todo:
                f = todo.pop()
                for g in calls.get(f, ()):
                    if g == b:
                        return True
                    if g not in seen:
                        seen.add(g)
                        todo.append(g)
            return False
        self.inline_fns = {f for (f, _) in self.param_klen
                           if f != "main" and sizes[f] <= self.INLINE_MAX and not reaches(f, f)}
        # small functions that call themselves get one level of recursion inlined (see compile_fn)
        bodies = {d.name: d.body for d in self.decls if d.kind == "fn"}
        self.selfrec_fns = {f for f in calls if f != "main" and f in calls[f] and sizes[f] <= self.SELFREC_MAX
                            and not self.has_kind(bodies[f], "par_for")}

    def compile_fn(self, d):
        """Compile one function to C. A small function that calls itself (in self.selfrec_fns) is emitted
        twice: f_name, whose calls to itself go to an always-inlined copy f_name__r, whose calls go back to
        f_name. That inlines one level of the recursion: half as many calls, and the C compiler sees two
        levels at once, so it can merge repeated calls of a function without side effects (fib(n - 1) +
        fib(n - 2) evaluates fib(n - 3) twice). Both copies are compiled from the same code."""
        if d.name not in getattr(self, "selfrec_fns", ()):
            return self.compile_fn1(d)
        copy = self.compile_fn1(d, suffix="__r")
        self.self_redirect = d.name
        try:
            main = self.compile_fn1(d)
        finally:
            self.self_redirect = None
        return copy + main

    def compile_fn1(self, d, suffix=""):
        params, ret, _ = self.funcs[d.name]
        self.cur_fn = (d.name, ret)
        self.body, self.ind = [], 1
        self.scopes = [{}]
        cps = []
        for idx, (pname, pt, mut) in enumerate(params):
            if pt == "void":
                err(d, "parameters cannot be void")
            v = self.declare(d, pname, pt, mut)
            v.klen = self.param_klen.get((d.name, idx))
            v.packed = (d.name, idx) in self.pack_params
            cps.append(f"{self.ctype(pt)} {v.c}")
        self.block_stmts(d.body.stmts)
        if ret != "void" and not self.returns(d.body):
            err(d, f"function '{d.name}' must return a value of type {tstr(ret)} on every path")
        inl = "inline __attribute__((always_inline)) " if d.name in self.inline_fns or suffix else ""
        sig = f"static {inl}{self.ctype(ret)} f_{d.name}{suffix}({', '.join(cps) or 'void'})"
        self.protos.append(sig + ";")
        return sig + " {\n" + "\n".join(self.body) + "\n}\n"

    MAP_READERS = {"has", "len"}

    def has_fusion(self, s):
        """For `if has(m, k) { ... }` whose block reads m[k]: (map var, key var, map type, C name of the
        slot index) when the block can't change m, k or where m keeps its entries, else None."""
        c = s.cond
        if c.kind != "call" or c.name != "has" or len(c.args) != 2 or c.args[0].kind != "name" or \
                c.args[1].kind != "name" or "has" in self.funcs or self.lookup("has") is not None:
            return None
        mn, kn = c.args[0].name, c.args[1].name
        mv, kv = self.lookup(mn), self.lookup(kn)
        if mv is None or kv is None or not is_map(mv.ty) or mv.cap or mn == kn:
            return None
        reads, ok = [False], [True]

        def walk(n):
            if isinstance(n, (list, tuple)):
                for x in n:
                    walk(x)
                return
            if not isinstance(n, N) or not ok[0]:
                return
            if n.kind in ("par_for", "fn"):
                ok[0] = False
                return
            if n.kind == "assign":
                t = n.target
                while t.kind in ("index", "field"):
                    t = t.base
                if t.kind == "name" and t.name in (mn, kn):
                    ok[0] = False
                    return
            if n.kind == "index" and n.base.kind == "name" and n.base.name == mn and \
                    n.idx.kind == "name" and n.idx.name == kn:
                reads[0] = True
            if n.kind == "call" and any(a.kind == "name" and a.name == mn for a in n.args) and \
                    (n.name not in self.MAP_READERS or n.name in self.funcs):
                ok[0] = False
                return
            for key, v in n.__dict__.items():
                if key not in ("kind", "line", "col", "file"):
                    walk(v)
        walk(s.then)
        if not (ok[0] and reads[0]):
            return None
        return mv, kv, mv.ty, self.tmp("f")

    def returns(self, n):
        if n.kind == "return":
            return True
        if n.kind == "block":
            return any(self.returns(s) for s in n.stmts)
        if n.kind == "if":
            return n.els is not None and self.returns(n.then) and self.returns(n.els)
        if n.kind == "match":
            return getattr(n, "exhaustive", False) and all(self.returns(a.body) for a in n.arms)
        if n.kind in ("loop",) or (n.kind == "while" and n.cond.kind == "bool" and n.cond.value):
            return not self.has_break(n.body)
        if n.kind == "expr_stmt" and n.expr.kind == "call" and n.expr.name in ("panic", "exit"):
            return True
        return False

    def has_break(self, n):
        if n.kind == "break":
            return True
        if n.kind == "block":
            return any(self.has_break(s) for s in n.stmts)
        if n.kind == "if":
            return self.has_break(n.then) or (n.els is not None and self.has_break(n.els))
        if n.kind == "match":
            return any(self.has_break(a.body) for a in n.arms)
        return False

    # ------------------------------------------------------------- statements
    def block_stmts(self, stmts):
        for s in stmts:
            self.stmt(s)

    def sub_block(self, blk, pre=None):
        self.push()
        self.ind += 1
        if pre:
            pre()
        self.block_stmts(blk.stmts)
        self.ind -= 1
        self.pop()

    def stmt(self, s):
        k = s.kind
        if k == "let":
            if s.ty is not None:
                ty = self.resolve_type(s.ty, s)
                if ty == "void":
                    err(s, "variables cannot be void")
                if s.init is None:
                    init = self.zero_value(ty)
                else:
                    init = self.coerce(s.init, ty, f"value of '{s.name}'")
            else:
                init, ty = self.expr(s.init)
                if ty == "void":
                    err(s.init, "this expression has no value")
                if ty in ("earr", "emap"):
                    err(s.init, f"cannot infer the type of an empty literal; write e.g. 'var {s.name}: [i64] = []'")
                ty = self.concrete(ty)
            kval = self.fold(s.init) if (not s.mut and ty in INTS and s.init is not None) else None
            klen = self.let_klen.get(id(s)) if is_arr(ty) else None
            if klen is not None and klen <= self.STACK_MAX:
                init = self.stack_array(s.init, ty, klen)   # small fixed-size array: no heap allocation
            packed = id(s) in self.pack_lets and ty == ("arr", "bool")
            if packed:                                      # [bool] stored as bits
                init = f"bt_bits_new({self.coerce(s.init.count, 'i64', 'array length')}, {self.expr(s.init.value)[0]})"
            v = self.declare(s, s.name, ty, s.mut)
            v.kval, v.klen, v.packed = kval, klen, packed
            v.noalias = is_arr(ty) and id(s) in self.noalias_lets
            self.emit(f"{self.ctype(ty)} {v.c} = {init};")
        elif k == "assign":
            self.assign(s)
        elif k == "expr_stmt":
            c, _ = self.expr(s.expr)
            self.emit(f"(void)({c});" if s.expr.kind != "call" else f"{c};")
        elif k == "if":
            fuse = self.has_fusion(s)
            if fuse:            # `if has(m, k) { ... m[k] ... }`: look k up once and read its slot
                mv, kv, mt, f = fuse
                self.emit("{")
                self.ind += 1
                self.emit(f"int64_t {f} = bt_{self.mangle(mt)}_find({mv.c}, {kv.c});")
                self.emit(f"if ({f} >= 0) {{")
                self.map_hits.append((mv, kv, f))
                try:
                    self.sub_block(s.then)
                finally:
                    self.map_hits.pop()
            else:
                c = self.coerce(s.cond, "bool", "if condition")
                self.emit(f"if ({self.strip(c)}) {{")
                self.sub_block(s.then)
            node = s.els
            while node is not None:
                if len(node.stmts) == 1 and node.stmts[0].kind == "if":
                    inner = node.stmts[0]
                    c = self.coerce(inner.cond, "bool", "if condition")
                    self.emit(f"}} else if ({self.strip(c)}) {{")
                    self.sub_block(inner.then)
                    node = inner.els
                else:
                    self.emit("} else {")
                    self.sub_block(node)
                    node = None
            self.emit("}")
            if fuse:
                self.ind -= 1
                self.emit("}")
        elif k == "while":
            c = self.coerce(s.cond, "bool", "while condition")
            self.emit(f"while ({self.strip(c)}) {{")
            self.loop_body(s.body)
            self.emit("}")
        elif k == "loop":
            self.emit("for (;;) {")
            self.loop_body(s.body)
            self.emit("}")
        elif k == "for_range":
            self.for_range(s)
        elif k == "par_for":
            self.par_for(s)
        elif k == "for_each":
            self.for_each(s)
        elif k == "match":
            self.match_stmt(s)
        elif k == "return":
            if self.cur_fn is None:
                err(s, "'return' cannot be used inside a par for (iterations run in parallel)")
            fname, ret = self.cur_fn
            if s.value is None:
                if ret != "void":
                    err(s, f"'{fname}' must return a value of type {tstr(ret)}")
                self.emit("return;")
            else:
                if ret == "void":
                    err(s, f"'{fname}' does not return a value")
                self.emit(f"return {self.coerce(s.value, ret, 'return value')};")
        elif k in ("break", "continue"):
            if not self.loop_depth:
                if self.par_ok and k == "break":
                    err(s, "'break' cannot leave a par for (iterations run in parallel); use 'continue' to skip one")
                if not self.par_ok:
                    err(s, f"'{k}' outside of a loop")
            self.emit(f"{k};")
        elif k == "block":
            self.emit("{")
            self.sub_block(s)
            self.emit("}")
        elif k == "rblock":
            # an unroll-and-jammed nest: the arrays it writes are proven distinct from every other array
            # it uses, so their data can be reached through restrict pointers (the C compiler may then
            # keep values in registers across stores)
            self.emit("{")
            self.ind += 1
            saved = dict(self.rptr)
            for nm in s.arrays:
                v = self.lookup(nm)
                if v is not None and is_arr(v.ty) and not v.packed and v.c not in self.rptr:
                    rp = self.tmp("rp")
                    self.emit(f"{self.ctype(v.ty[1])} *restrict {rp} = {v.c}->data;")
                    self.rptr[v.c] = rp
            self.sub_block(s.body)
            self.rptr = saved
            self.ind -= 1
            self.emit("}")
        else:
            err(s, f"unexpected statement {k}")

    @staticmethod
    def strip(c):
        if c.startswith("(") and c.endswith(")"):
            depth = 0
            for i, ch in enumerate(c):
                depth += ch == "("
                depth -= ch == ")"
                if depth == 0 and i != len(c) - 1:
                    return c
            return c[1:-1]
        return c

    def loop_body(self, body, pre=None):
        self.loop_depth += 1
        self.sub_block(body, pre)
        self.loop_depth -= 1

    def range_bounds(self, s):
        sc, st = self.expr(s.start)
        ec, et = self.expr(s.end)
        if st == "ilit" and et in INTS:
            sc, st = self.expr(s.start, et)
        elif et == "ilit" and st in INTS:
            ec, et = self.expr(s.end, st)
        ty = self.concrete(st)
        if ty not in INTS or self.concrete(et) != ty:
            err(s, f"range bounds must be integers of the same type (found {tstr(st)} and {tstr(et)})")
        return sc, ec, ty

    def stack_array(self, e, ty, K):
        """Emit stack storage for a known-length array literal; returns the C value of the array."""
        et, m = ty[1], self.mangle(ty)
        ect, st, hd = self.ctype(et), self.tmp("st"), self.tmp("hd")
        if e.kind == "arr_lit":
            cs = [self.coerce(x, et, "array element") for x in e.elems]
            self.emit(f"{ect} {st}[{K}] = {{{', '.join(cs)}}};")
        elif e.value.kind in ("int", "float", "bool") and not e.value.value:
            self.emit(f"{ect} {st}[{K}] = {{0}};")
        else:
            vc, i = self.coerce(e.value, et, "fill value"), self.tmp("i")
            self.emit(f"{ect} {st}[{K}];")
            if e.value.kind in ("int", "float", "bool", "str", "char", "name"):
                tv = self.tmp("v")
                self.emit(f"{{ {ect} {tv} = {vc}; for (int64_t {i} = 0; {i} < {K}; {i}++) {st}[{i}] = {tv}; }}")
            else:   # e.g. nested arrays: evaluated once per element, like the heap version
                self.emit(f"for (int64_t {i} = 0; {i} < {K}; {i}++) {st}[{i}] = {vc};")
        self.emit(f"struct bt_{m}_s {hd} = {{ {st}, {K}, {K} }};")
        return f"(&{hd})"

    def for_range(self, s):
        if getattr(s, "sr", False) and self.rptr:
            s = self.scalar_replace(s)
        if self.try_jam(s) or self.try_spmd(s):
            return
        sc, ec, ty = self.range_bounds(s)
        if self.checked and s.step is None and ty == "i64":
            plan = self.bce_plan(s)
            if plan:
                return self.for_range_versioned(s, sc, ec, ty, plan)
        self.emit_range_loop(s, sc, ec, ty)

    # ---- safe-mode bounds-check hoisting ("loop versioning")
    RESIZERS = {"push", "pop", "clear", "free", "remove"}

    def bce_plan(self, s):
        """For an innermost range loop, find array accesses a[i], a[base + i], a[i - c], a[inv] whose
        bounds can be checked once before the loop. Returns [(index_node, form, base_node)] or None."""
        bad, declared, assigned, idx_nodes = [False], set(), set(), []

        def walk(n):
            if isinstance(n, (list, tuple)):
                for x in n:
                    walk(x)
                return
            if not isinstance(n, N):
                return
            k = n.kind
            if k in ("for_range", "for_each", "while", "loop", "par_for"):
                bad[0] = True
                return
            if k == "call" and (n.name in self.funcs or n.name in self.externs or n.name in self.RESIZERS):
                bad[0] = True
                return
            if k == "let":
                declared.add(n.name)
            if k == "arm":
                declared.update(self.pattern_names(n.pat))
            if k == "assign":
                r = n.target
                while r.kind in ("field", "index"):
                    r = r.base
                if r.kind == "name":
                    assigned.add(r.name)
            if k == "index":
                idx_nodes.append(n)
            for key, val in n.__dict__.items():
                if key not in ("kind", "line", "col", "file"):
                    walk(val)
        walk(s.body)
        if bad[0]:
            return None
        whole_assigned = set()

        def find_whole(n):
            if isinstance(n, (list, tuple)):
                for x in n:
                    find_whole(x)
            elif isinstance(n, N):
                if n.kind == "assign" and n.target.kind == "name":
                    whole_assigned.add(n.target.name)
                for key, val in n.__dict__.items():
                    if key not in ("kind", "line", "col", "file"):
                        find_whole(val)
        find_whole(s.body)

        def is_v(e):
            return e.kind == "name" and e.name == s.var

        def inv(e):
            if e.kind in ("int", "char"):
                return True
            if e.kind == "name":
                if e.name == s.var or e.name in declared or e.name in assigned:
                    return False
                v = self.lookup(e.name)
                if v is not None:
                    return v.ty in INTS
                return e.name in self.consts
            if e.kind == "bin" and e.op in ("+", "-", "*", "<<", ">>", "&", "|", "^"):
                return inv(e.l) and inv(e.r)
            if e.kind == "un" and e.op == "-":
                return inv(e.e)
            return False

        plan = []
        for n in idx_nodes:
            if id(n) in self.unchecked:
                continue
            b = n.base
            if b.kind != "name" or b.name in declared or b.name in whole_assigned:
                continue
            v = self.lookup(b.name)
            if v is None or not is_arr(v.ty):   # captured arrays are fine: par for forbids resizing them
                continue
            e = n.idx
            if is_v(e):
                plan.append((n, "v", None))
            elif e.kind == "bin" and e.op == "+" and is_v(e.r) and inv(e.l):
                plan.append((n, "v+", e.l))
            elif e.kind == "bin" and e.op == "+" and is_v(e.l) and inv(e.r):
                plan.append((n, "v+", e.r))
            elif e.kind == "bin" and e.op == "-" and is_v(e.l) and inv(e.r):
                plan.append((n, "v-", e.r))
            elif inv(e):
                plan.append((n, "inv", e))
        return plan or None

    def for_range_versioned(self, s, sc, ec, ty, plan):
        lo, hi = self.tmp("lo"), self.tmp("hi")
        last = hi if s.incl else f"({hi} - 1)"
        guards = []
        for n, form, base in plan:
            arr = self.lookup(n.base.name).c
            bc = self.coerce(base, "i64", "array index") if base is not None else None
            ends = {"v": (lo, last), "v+": (f"({bc} + {lo})", f"({bc} + {last})"),
                    "v-": (f"({lo} - {bc})", f"({last} - {bc})"), "inv": (bc, bc)}[form]
            for x in dict.fromkeys(ends):
                g = f"(uint64_t){x} < (uint64_t){arr}->len"
                if g not in guards:
                    guards.append(g)
        self.emit("{")
        self.ind += 1
        self.emit(f"int64_t {lo} = {sc}, {hi} = {ec};")
        nonempty = f"{lo} <= {hi}" if s.incl else f"{lo} < {hi}"
        self.emit(f"if ({nonempty} && {' && '.join(guards)}) {{")
        self.ind += 1
        ids = {id(n) for n, _, _ in plan}
        self.unchecked |= ids
        self.emit_range_loop(s, lo, hi, ty)       # every index proven in bounds: no checks
        self.unchecked -= ids
        self.ind -= 1
        self.emit("} else {")
        self.ind += 1
        self.emit_range_loop(s, lo, hi, ty)       # fallback: checked (panics at the exact iteration)
        self.ind -= 1
        self.emit("}")
        self.ind -= 1
        self.emit("}")

    def emit_range_loop(self, s, sc, ec, ty):
        ct = self.ctype(ty)
        end = self.tmp("end")
        cmp = "<=" if s.incl else "<"
        step = "++"
        stepdecl = ""
        if s.step is not None:
            stc = self.coerce(s.step, ty, "step")
            if s.step.kind == "int":
                if s.step.value <= 0:
                    err(s.step, "step must be positive")
                step = f" += {stc}"
            else:
                sv = self.tmp("step")
                stepdecl = f", {sv} = {stc}"
                step = f" += {sv}"
        unroll = ""
        if s.step is None:
            hi, lo = self.fold(s.end), self.fold(s.start)
            if hi is not None:
                trips = hi + s.incl - (lo if lo is not None else 0)
                if 1 <= trips <= self.UNROLL_MAX and trips * self.size(s.body) <= self.UNROLL_BUDGET:
                    unroll, ec = "BT_UNROLL ", str(hi) + "LL" if ty == "i64" else ec
        self.push()
        v = self.declare(s, s.var, ty, False)
        self.emit(f"{unroll}for ({ct} {v.c} = {sc}, {end} = {ec}{stepdecl}; {v.c} {cmp} {end}; {v.c}{step}) {{")
        self.loop_body(s.body)
        self.emit("}")
        self.pop()

    # ------------------------------------------------------------- par for
    def par_scan(self, n, local, free, assigns):
        """Find free variable names and assignments to outer variables in a par-for body."""
        if isinstance(n, (list, tuple)):
            for x in n:
                self.par_scan(x, local, free, assigns)
            return
        if not isinstance(n, N):
            return
        k = n.kind
        if k in ("block", "blockx"):
            inner = set(local)
            for st in n.stmts:
                self.par_scan(st, inner, free, assigns)
            if k == "blockx":
                self.par_scan(n.value, inner, free, assigns)
            return
        if k == "let":
            if n.init is not None:
                self.par_scan(n.init, local, free, assigns)
            local.add(n.name)
            return
        if k in ("for_range", "par_for"):
            self.par_scan([n.start, n.end, n.step], local, free, assigns)
            self.par_scan(n.body, local | {n.var}, free, assigns)
            return
        if k == "for_each":
            self.par_scan(n.iter, local, free, assigns)
            self.par_scan(n.body, local | {n.a, n.b}, free, assigns)
            return
        if k == "arm":
            self.par_scan([n.guard, n.body], local | set(self.pattern_names(n.pat)), free, assigns)
            return
        if k == "name":
            if n.name not in local:
                free.add(n.name)
            return
        if k == "assign" and n.target.kind == "name" and n.target.name not in local:
            assigns.setdefault(n.target.name, []).append(n)
        for key, val in n.__dict__.items():
            if key not in ("kind", "line", "col", "file"):
                self.par_scan(val, local, free, assigns)

    def par_for(self, s):
        if self.try_jam(s, par=True):
            return
        sc, ec, ty = self.range_bounds(s)
        free, assigns = set(), {}
        self.par_scan(s.body, {s.var}, free, assigns)
        captured = [(nm, self.lookup(nm)) for nm in sorted(free) if self.lookup(nm) is not None]
        reds = {}
        for nm, nodes in assigns.items():
            v = self.lookup(nm)
            if v is None:
                continue
            ops = {a.op for a in nodes}
            mm = {self.minmax_reduction(a, nm) for a in nodes}
            if len(mm) == 1 and None not in mm:
                kind = mm.pop()
            elif ops <= {"+=", "-="}:
                kind = "sum"
            elif len(ops) == 1 and next(iter(ops)) in ("*=", "&=", "|=", "^="):
                kind = next(iter(ops))[:-1]
            else:
                err(nodes[0], f"data race: '{nm}' is shared by all iterations of the par for; only reductions "
                              f"('{nm} += value', '-=', '*=', '&=', '|=', '^=', '{nm} = max({nm}, value)', "
                              f"'{nm} = min({nm}, value)') may update an outer variable")
            if not v.mut:
                err(nodes[0], f"cannot assign to '{nm}': it was declared with 'let'")
            if v.ty not in NUMS or (kind in ("&", "|", "^") and v.ty not in INTS):
                err(nodes[0], f"'{nm}' cannot be a par for reduction: it is {tstr(v.ty)} "
                              f"(reductions work on numbers)")
            reds[nm] = kind
        pid = self.tmp("p")[2:]
        fname, ctxname = f"bt_par_fn{pid}", f"bt_par_ctx{pid}"
        # ---- compile the body as a separate C function
        saved = (self.body, self.ind, self.scopes, self.loop_depth, self.cur_fn, self.par_ok)
        self.body, self.ind, self.scopes = [], 2, [{}]
        self.loop_depth, self.cur_fn, self.par_ok = 0, None, True
        inner = []
        for nm, ov in captured:
            nv = self.declare(s, nm, ov.ty, nm in reds)
            nv.cap, nv.red = True, reds.get(nm)
            nv.klen, nv.kval, nv.packed, nv.noalias = ov.klen, ov.kval, ov.packed, ov.noalias
            inner.append((nm, ov, nv))
        self.push()
        if ty == "i64":        # the chunk loop is an ordinary range loop, so the loop optimizations apply
            self.ind = 1
            self.stmt(N("for_range", s, var=s.var, start=N("raw", s, code="_lo", ty="i64"),
                        end=N("raw", s, code="_hi", ty="i64"), incl=False, step=None, body=s.body))
            lv = None
        else:
            lv = self.declare(s, s.var, ty, False)
            self.sub_block(s.body)
        body_lines = self.body
        self.body, self.ind, self.scopes, self.loop_depth, self.cur_fn, self.par_ok = saved
        ident = {"sum": "0", "*": "1", "&": "~0ULL", "|": "0", "^": "0"}
        comb = {"sum": "+=", "*": "*=", "&": "&=", "|": "|=", "^": "^="}

        def red_ident(kind, ty):
            if kind in ("max", "min"):
                if ty in FLOATS:
                    return "-INFINITY" if kind == "max" else "INFINITY"
                lo, hi = INT_RANGE[ty]
                v = lo if kind == "max" else hi
                return {(-2**63): "INT64_MIN", 2**64 - 1: "UINT64_MAX"}.get(v, f"{v}LL" if v < 2**63 else f"{v}ULL")
            return ident[kind]

        def red_comb(kind, dst, src):
            if kind == "max":
                return f"if ({src} > {dst}) {dst} = {src};"
            if kind == "min":
                return f"if ({src} < {dst}) {dst} = {src};"
            return f"{dst} {comb[kind]} {src};"
        fields = []
        for nm, ov, nv in inner:
            ct = self.ctype(ov.ty)
            if nv.red:
                fields.append(f"struct {{ {ct} v; }} __attribute__((aligned(64))) r_{nm}[BT_MAXT];")
            else:
                fields.append(f"{ct} c_{nm};")
        out = [f"typedef struct {{ {' '.join(fields) or 'char _unused;'} }} {ctxname};",
               f"static void {fname}(void *_vc, int64_t _lo, int64_t _hi, int _tid) {{",
               f"    {ctxname} *_c = _vc; (void)_c;"]
        for nm, ov, nv in inner:
            ct = self.ctype(ov.ty)
            init = f"({ct}){red_ident(nv.red, ov.ty)}" if nv.red else f"_c->c_{nm}"
            out.append(f"    {ct} {nv.c} = {init};")
        if lv is None:
            out.extend(body_lines)
        else:
            out.append(f"    for (int64_t _k = _lo; _k < _hi; _k++) {{")
            out.append(f"        {self.ctype(ty)} {lv.c} = ({self.ctype(ty)})_k;")
            out.extend(body_lines)
            out.append("    }")
        for nm, ov, nv in inner:
            if nv.red:
                out.append("    " + red_comb(nv.red, f"_c->r_{nm}[_tid].v", nv.c))
        out.append("}")
        self.par_fns.append("\n".join(out))
        # ---- call site
        c, t = f"_c{pid}", f"_t{pid}"
        self.emit("{")
        self.ind += 1
        self.emit(f"{ctxname} {c};")
        for nm, ov, nv in inner:
            if not nv.red:
                self.emit(f"{c}.c_{nm} = {ov.c};")
        if reds:
            self.emit(f"int {t} = bt_par_threads();")
            for nm, ov, nv in inner:
                if nv.red:
                    self.emit(f"for (int _i = 0; _i < {t}; _i++) {c}.r_{nm}[_i].v = "
                              f"({self.ctype(ov.ty)}){red_ident(nv.red, ov.ty)};")
        end = f"(int64_t)({ec}) + 1" if s.incl else f"(int64_t)({ec})"
        self.emit(f"bt_par_run({fname}, &{c}, (int64_t)({sc}), {end});")
        for nm, ov, nv in inner:
            if nv.red:
                self.emit(f"for (int _i = 0; _i < {t}; _i++) {{ {red_comb(nv.red, ov.c, f'{c}.r_{nm}[_i].v')} }}")
        self.ind -= 1
        self.emit("}")

    @staticmethod
    def minmax_reduction(a, nm):
        """Is assignment `a` of the form `nm = max(nm, e)` / `nm = min(e, nm)`? Returns 'max'/'min'/None."""
        v = a.value
        if a.op == "=" and v.kind == "call" and v.name in ("max", "min") and len(v.args) == 2 and \
                not getattr(v, "method", False):
            if sum(1 for x in v.args if x.kind == "name" and x.name == nm) == 1:
                return v.name
        return None

    def check_shared_mutation(self, n, what):
        """Inside a par for, refuse operations that would race on a shared container."""
        if n.kind == "name":
            v = self.lookup(n.name)
            if v is not None and v.cap:
                err(n, f"data race: cannot {what} '{n.name}' inside a par for, because every iteration shares it. "
                       f"Build per-iteration results in an array slot instead (results[i] = ...)")

    # ------------------------------------------------------------- loop optimizations
    @staticmethod
    def has_kind(n, *kinds):
        if isinstance(n, (list, tuple)):
            return any(Gen.has_kind(x, *kinds) for x in n)
        if not isinstance(n, N):
            return False
        if n.kind in kinds:
            return True
        return any(Gen.has_kind(v, *kinds) for key, v in n.__dict__.items() if key not in ("kind", "line", "col", "file"))

    def clone(self, n, env):
        """Copy an AST, replacing names: env maps a name to a new name (str) or to ("+", u) for `name + u`."""
        if isinstance(n, list):
            return [self.clone(x, env) for x in n]
        if not isinstance(n, N):
            return n
        k = n.kind
        if k == "name" and n.name in env:
            r = env[n.name]
            if isinstance(r, str):
                return N("name", n, name=r)
            return N("bin", n, op="+", l=N("name", n, name=n.name), r=N("int", n, value=r[1]))
        if k == "block":
            return N("block", n, stmts=self.clone_stmts(n.stmts, dict(env)))
        if k in ("for_range", "par_for"):
            inner = {a: b for a, b in env.items() if a != n.var}
            new = N(k, n, var=n.var, start=self.clone(n.start, env), end=self.clone(n.end, env), incl=n.incl,
                    step=self.clone(n.step, env), body=self.clone(n.body, inner))
            return new
        new = N.__new__(N)
        new.__dict__ = {key: (v if key in ("kind", "line", "col", "file") else self.clone(v, env))
                        for key, v in n.__dict__.items()}
        if id(n) in self.unchecked:
            self.unchecked.add(id(new))
        return new

    def clone_stmts(self, stmts, env, rename=None):
        """Copy statements in order; `let`s update env for the statements after them."""
        out = []
        for st in stmts:
            if st.kind == "let":
                init = self.clone(st.init, env)
                name = rename(st.name) if rename else st.name
                out.append(N("let", st, name=name, ty=st.ty, init=init, mut=st.mut))
                if rename:
                    env[st.name] = name
                else:
                    env.pop(st.name, None)      # the new local hides any substitution of its name
            else:
                out.append(self.clone(st, env))
        return out

    # ---- SIMD across iterations: run BT_VW iterations of a loop at once, one per vector lane
    SPMD_T = {"i64": "bt_vl", "f64": "bt_vd", "bool": "bt_vl"}

    def try_spmd(self, s):
        """A `for` loop whose body runs a data-dependent `while` loop (an escape-time loop, an iterative
        solver ...) can't be vectorized by LLVM, because every iteration leaves the inner loop at a
        different time. Bolt runs BT_VW iterations at once instead, one per SIMD lane: an inner loop keeps
        going while any lane still needs it, and lanes that are done keep their values (masked blends).
        Each lane executes exactly the scalar operations in the same order, so results are bit-identical.
        Applies when the body only uses i64/f64/bool locals, arithmetic, comparisons, if/while, sqrt/abs/
        min/max, calls of small functions built from the same (inlined for all lanes at once), and integer
        sums, maximums and minimums into outer variables (`count += 1`, `best = max(best, x)`)."""
        if getattr(s, "nospmd", False) or s.step is not None or s.incl or not self.spmd_has_while(s.body):
            return False
        lo, hi = self.fold(s.start), self.fold(s.end)
        if lo is not None and hi is not None and hi - lo < 32:
            return False
        state = (len(self.body), self.ind, len(self.scopes), self.loop_depth)
        try:
            self.spmd_loop(s)
            return True
        except (NoOpt, BoltError):
            self.restore(state)
            return False

    def spmd_loop(self, s):
        sc, ec, ty = self.range_bounds(s)
        if ty != "i64":
            raise NoOpt
        free, assigns = set(), {}
        self.par_scan(s.body, {s.var}, free, assigns)
        reds, kinds = {}, {}
        for nm, nodes in assigns.items():
            v = self.lookup(nm)
            if v is None or not v.mut or v.ty != "i64":
                raise NoOpt
            mm = {self.minmax_reduction(a, nm) for a in nodes}
            if all(a.op in ("+=", "-=") for a in nodes):
                kinds[nm] = "sum"
            elif len(mm) == 1 and None not in mm:
                kinds[nm] = mm.pop()
            else:
                raise NoOpt
            reds[nm] = (self.tmp("r"), v)
        lo, hi, p, lv = self.tmp("lo"), self.tmp("hi"), self.tmp("p"), self.tmp("vv")
        self.emit("{")
        self.ind += 1
        self.emit(f"int64_t {lo} = {sc}, {hi} = {ec}, {p} = {lo};")
        init = {"sum": "(bt_vl){0}", "max": "BT_VCL(INT64_MIN)", "min": "BT_VCL(INT64_MAX)"}
        for nm, (acc, v) in reds.items():
            self.emit(f"bt_vl {acc} = {init[kinds[nm]]};")
        self.emit(f"for (; {hi} - {p} >= BT_VW; {p} += BT_VW) {{")
        self.ind += 1
        self.emit(f"bt_vl {lv} = {p} + BT_LANES;")
        self.vscopes, self.vreds, self.vred_kind, self.vwhile = [{s.var: (lv, "i64")}], reds, kinds, False
        self.vinl_stack = []
        self.vblock(s.body.stmts, None)
        if not self.vwhile:
            raise NoOpt
        self.ind -= 1
        self.emit("}")
        for nm, (acc, v) in reds.items():
            if kinds[nm] == "sum":
                self.emit(f"{v.c} += bt_vhsum({acc});")
            else:
                cmp = ">" if kinds[nm] == "max" else "<"
                self.emit(f"{{ int64_t _r = bt_vh{kinds[nm]}({acc}); if (_r {cmp} {v.c}) {v.c} = _r; }}")
        self.emit_range_loop(s, p, hi, ty)      # the last few iterations, one at a time
        self.ind -= 1
        self.emit("}")

    def vlookup(self, name):
        for sc in reversed(self.vscopes):
            if name in sc:
                return sc[name]
        return None

    def vsplat(self, c, t):
        return {"f64": f"bt_vsplat_d({c})", "i64": f"bt_vsplat_l({c})", "bool": f"BT_VMASK({c})"}[t]

    def vblock(self, stmts, m):
        self.vscopes.append({})
        for st in stmts:
            self.vstmt(st, m)
        self.vscopes.pop()

    def vsub(self, stmts, m):
        self.ind += 1
        self.vblock(stmts, m)
        self.ind -= 1

    def vstmt(self, st, m):
        """Emit one statement for all lanes; m is the C name of the active-lane mask (None: all lanes)."""
        k = st.kind
        if k == "let":
            exp = self.resolve_type(st.ty, st) if st.ty is not None else None
            if exp is not None and exp not in self.SPMD_T:
                raise NoOpt
            if st.init is None:
                if exp is None:
                    raise NoOpt
                c, ty = self.vsplat({"f64": "0.0", "i64": "0", "bool": "0"}[exp], exp), exp
            elif self.v_user_call(st.init):
                c, ty = self.vinline(st.init, m)
                if exp is not None and ty != exp:
                    raise NoOpt
            else:
                c, ty, var = self.vexpr(st.init, exp)
                ty = self.concrete(ty)
                if ty not in self.SPMD_T or (exp is not None and ty != exp):
                    raise NoOpt
                if not var:
                    c = self.vsplat(c, ty)
            cn = self.tmp("vv")
            self.vscopes[-1][st.name] = (cn, ty)
            self.emit(f"{self.SPMD_T[ty]} {cn} = {c};")
        elif k == "assign":
            t = st.target
            if t.kind != "name":
                raise NoOpt
            loc = self.vlookup(t.name)
            if loc is not None:
                cn, ty = loc
                val = st.value if st.op == "=" else N("bin", st, op=st.op[:-1], l=t, r=st.value)
                if st.op == "=" and self.v_user_call(val):
                    c, vt = self.vinline(val, m)
                    var = True
                else:
                    c, vt, var = self.vexpr(val, ty)
                if self.concrete(vt) != ty:
                    raise NoOpt
                if not var:
                    c = self.vsplat(c, ty)
                if m is None:
                    self.emit(f"{cn} = {c};")
                else:
                    self.emit(f"{cn} = {'BT_SELD' if ty == 'f64' else 'BT_SELL'}({m}, {c}, {cn});")
            elif t.name in self.vreds and self.vred_kind[t.name] in ("max", "min"):
                acc, _ = self.vreds[t.name]
                kind = self.vred_kind[t.name]
                if self.minmax_reduction(st, t.name) != kind:
                    raise NoOpt
                other = next(x for x in st.value.args if not (x.kind == "name" and x.name == t.name))
                c, vt, var = self.vexpr(other, "i64")
                if self.concrete(vt) != "i64":
                    raise NoOpt
                if not var:
                    c = self.vsplat(c, "i64")
                x = self.tmp("x")
                better = f"((bt_vl)({x} {'>' if kind == 'max' else '<'} {acc}))"
                self.emit(f"{{ bt_vl {x} = {c}; {acc} = BT_SELL({better if m is None else f'{m} & {better}'}, "
                          f"{x}, {acc}); }}")
            elif t.name in self.vreds and st.op in ("+=", "-="):
                acc, _ = self.vreds[t.name]
                c, vt, var = self.vexpr(st.value, "i64")
                if self.concrete(vt) != "i64":
                    raise NoOpt
                if not var:
                    c = self.vsplat(c, "i64")
                self.emit(f"{acc} {st.op} {c if m is None else f'({c} & {m})'};")
            else:
                raise NoOpt
        elif k == "while":
            c, ct, var = self.vexpr(st.cond, "bool")
            if ct != "bool" or not var:
                raise NoOpt
            w = self.tmp("wm")
            self.emit(f"bt_vl {w} = {c if m is None else f'{m} & {c}'};")
            self.emit(f"while (bt_vany({w})) {{")
            self.vsub(st.body.stmts, w)
            self.emit(f"    {w} &= {c};")
            self.emit("}")
            self.vwhile = True
        elif k == "if":
            c, ct, var = self.vexpr(st.cond, "bool")
            if ct != "bool":
                raise NoOpt
            if not var:
                self.emit(f"if ({self.strip(c)}) {{")
                self.vsub(st.then.stmts, m)
                if st.els is not None:
                    self.emit("} else {")
                    self.vsub(st.els.stmts, m)
                self.emit("}")
                return
            cm, tm = self.tmp("cm"), self.tmp("tm")
            self.emit(f"bt_vl {cm} = {c};")
            self.emit(f"bt_vl {tm} = {cm if m is None else f'{m} & {cm}'};")
            self.emit(f"if (bt_vany({tm})) {{")
            self.vsub(st.then.stmts, tm)
            self.emit("}")
            if st.els is not None:
                em = self.tmp("em")
                self.emit(f"bt_vl {em} = {f'~{cm}' if m is None else f'{m} & ~{cm}'};")
                self.emit(f"if (bt_vany({em})) {{")
                self.vsub(st.els.stmts, em)
                self.emit("}")
        elif k == "block":
            self.emit("{")
            self.vsub(st.stmts, m)
            self.emit("}")
        else:
            raise NoOpt

    def spmd_has_while(self, n, depth=0):
        """Does n run a while loop, directly or in a function it calls?"""
        if self.has_kind(n, "while"):
            return True
        if depth >= 3:
            return False
        return any(self.spmd_has_while(self.funcs[c][2].body, depth + 1) for c in self.called_fns(n)
                   if c in self.funcs)

    @staticmethod
    def called_fns(n, out=None):
        out = set() if out is None else out
        if isinstance(n, (list, tuple)):
            for x in n:
                Gen.called_fns(x, out)
        elif isinstance(n, N):
            if n.kind == "call" and not getattr(n, "method", False):
                out.add(n.name)
            for key, v in n.__dict__.items():
                if key not in ("kind", "line", "col", "file"):
                    Gen.called_fns(v, out)
        return out

    def v_user_call(self, e):
        return e.kind == "call" and not getattr(e, "method", False) and e.name in self.funcs and \
            e.name not in self.externs and self.lookup(e.name) is None

    def vinline(self, e, m):
        """Inline a call of a small function for all lanes: its parameters become the argument vectors,
        its statements run under the current lane mask m, and its final `return` gives the result. The
        function must end in its only `return` and use only what vector code supports."""
        if e.name in self.vinl_stack or len(self.vinl_stack) >= 4:
            raise NoOpt
        params, ret, d = self.funcs[e.name]
        stmts = d.body.stmts
        if ret not in self.SPMD_T or len(e.args) != len(params) or any(pt not in self.SPMD_T for _, pt, _ in params):
            raise NoOpt
        if not stmts or stmts[-1].kind != "return" or stmts[-1].value is None or self.has_kind(stmts[:-1], "return"):
            raise NoOpt
        pscope = {}
        for a, (pn, pt, _) in zip(e.args, params):
            c, t, var = self.vexpr(a, pt)
            if self.concrete(t) != pt:
                raise NoOpt
            cn = self.tmp("vv")
            self.emit(f"{self.SPMD_T[pt]} {cn} = {c if var else self.vsplat(c, pt)};")
            pscope[pn] = (cn, pt)
        rn = self.tmp("vv")
        self.emit(f"{self.SPMD_T[ret]} {rn};")
        # the function sees only its own parameters and locals (and global constants)
        saved = (self.vscopes, self.vreds, self.scopes)
        self.vscopes, self.vreds, self.scopes = [pscope, {}], {}, [{}]
        self.vinl_stack.append(e.name)
        try:
            self.emit("{")
            self.ind += 1
            for st in stmts[:-1]:
                self.vstmt(st, m)
            c, t, var = self.vexpr(stmts[-1].value, ret)
            if self.concrete(t) != ret:
                raise NoOpt
            self.emit(f"{rn} = {c if var else self.vsplat(c, ret)};")
            self.ind -= 1
            self.emit("}")
        finally:
            self.vscopes, self.vreds, self.scopes = saved
            self.vinl_stack.pop()
        return rn, ret

    def v_mentions(self, e):
        """Does e read a per-lane value? (Reading an outer variable the loop sums into is not allowed.)"""
        if isinstance(e, (list, tuple)):
            return any([self.v_mentions(x) for x in e])
        if not isinstance(e, N):
            return False
        if e.kind == "name":
            if self.vlookup(e.name) is not None:
                return True
            if e.name in self.vreds:
                raise NoOpt
            return False
        return any([self.v_mentions(v) for key, v in e.__dict__.items() if key not in ("kind", "line", "col", "file")])

    def v_pure(self, e):
        """Uniform expressions are evaluated once per group of lanes, so they must not have effects."""
        k = e.kind
        if k in ("int", "float", "bool", "char", "name"):
            return
        if k == "bin" or k == "un" or k == "cast" or k == "ifx":
            for x in ((e.l, e.r) if k == "bin" else (e.e,) if k in ("un", "cast") else (e.cond, e.a, e.b)):
                self.v_pure(x)
            return
        if k == "call" and e.name in self.PURE_CALLS and e.name not in self.funcs and e.name not in self.externs:
            for a in e.args:
                self.v_pure(a)
            return
        raise NoOpt

    def vexpr(self, e, exp=None):
        """Compile e for all lanes. Returns (C code, type, varying); uniform parts (the same in every lane)
        stay ordinary scalar C."""
        if not self.v_mentions(e):
            self.v_pure(e)
            c, t = self.expr(e, exp)
            if self.concrete(t) not in self.SPMD_T:
                raise NoOpt
            return c, t, False
        k = e.kind
        if k == "name":
            c, t = self.vlookup(e.name)
            return c, t, True
        if k == "bin":
            return self.vbinary(e, exp)
        if k == "un":
            c, t, _ = self.vexpr(e.e, exp)
            if e.op == "-" and t in ("i64", "f64"):
                return f"(-{c})", t, True
            if e.op == "!" and t in ("bool", "i64"):
                return f"(~{c})", t, True
            raise NoOpt
        if k == "cast":
            target = self.resolve_type(e.ty, e)
            c, t, _ = self.vexpr(e.e)
            conv = {("i64", "f64"): f"__builtin_convertvector({c}, bt_vd)",
                    ("i64", "bool"): f"((bt_vl)({c} != 0))",
                    ("bool", "i64"): f"(-{c})",
                    ("bool", "f64"): f"__builtin_convertvector(-{c}, bt_vd)"}
            if t == target:
                return c, t, True
            if (t, target) in conv:
                return conv[(t, target)], target, True
            raise NoOpt
        if k == "ifx":
            cc, ct, cv = self.vexpr(e.cond, "bool")
            if ct != "bool":
                raise NoOpt
            (ac, av), (bc, bv), t = self.vpair(e.a, e.b, exp)
            if not cv:
                return f"({cc} ? {ac} : {bc})", t, True
            return f"{'BT_SELD' if t == 'f64' else 'BT_SELL'}({cc}, {ac}, {bc})", t, True
        if k == "call" and e.name not in self.funcs and e.name not in self.externs and self.lookup(e.name) is None:
            a = e.args
            if e.name == "sqrt" and len(a) == 1:
                c, t, v = self.vexpr(a[0], "f64")
                if self.concrete(t) != "f64":
                    raise NoOpt
                return f"bt_vsqrt({c})", "f64", True
            if e.name == "abs" and len(a) == 1:
                c, t, v = self.vexpr(a[0], exp)
                if t == "f64":
                    return f"BT_VFABS({c})", "f64", True
                if t == "i64":
                    x = self.tmp("x")
                    return f"({{ bt_vl {x} = {c}; BT_SELL((bt_vl)({x} < 0), -{x}, {x}); }})", "i64", True
            if e.name in ("min", "max") and len(a) == 2:
                (ac, _), (bc, _), t = self.vpair(a[0], a[1], exp)
                if t not in ("i64", "f64"):
                    raise NoOpt
                x, y, vt = self.tmp("x"), self.tmp("y"), self.SPMD_T[t]
                sel = "BT_SELD" if t == "f64" else "BT_SELL"
                return (f"({{ {vt} {x} = {ac}; {vt} {y} = {bc}; "
                        f"{sel}((bt_vl)({x} {'<' if e.name == 'min' else '>'} {y}), {x}, {y}); }})"), t, True
        raise NoOpt

    def vpair(self, l, r, exp):
        """Compile two operands to the same type, both as vectors."""
        lc, lt, lv = self.vexpr(l, exp)
        rc, rt, rv = self.vexpr(r, exp)
        if lt in ("ilit", "flit") and rt in self.SPMD_T:
            lc, lt, lv = self.vexpr(l, rt)
        elif rt in ("ilit", "flit") and lt in self.SPMD_T:
            rc, rt, rv = self.vexpr(r, lt)
        lt, rt = self.concrete(lt), self.concrete(rt)
        if lt != rt:
            raise NoOpt
        return (lc if lv else self.vsplat(lc, lt), True), (rc if rv else self.vsplat(rc, rt), True), lt

    def vbinary(self, e, exp):
        op = e.op
        if op in ("&&", "||"):
            lc, lt, lv = self.vexpr(e.l, "bool")
            rc, rt, rv = self.vexpr(e.r, "bool")
            if lt != "bool" or rt != "bool":
                raise NoOpt
            lm, rm = (lc if lv else f"BT_VMASK({lc})"), (rc if rv else f"BT_VMASK({rc})")
            return f"({lm} {'&' if op == '&&' else '|'} {rm})", "bool", True
        sub = exp if op in ("+", "-", "*", "/") and exp in ("i64", "f64") else None
        lc, lt, lv = self.vexpr(e.l, sub)
        rc, rt, rv = self.vexpr(e.r, sub)
        if lt in ("ilit", "flit") and rt in self.SPMD_T:
            lc, lt, lv = self.vexpr(e.l, rt)
        elif rt in ("ilit", "flit") and lt in self.SPMD_T:
            rc, rt, rv = self.vexpr(e.r, lt)
        lt, rt = self.concrete(lt), self.concrete(rt)
        if lt != rt:
            raise NoOpt
        t = lt
        if op in ("/", "%") and t == "i64":
            d = None if rv else self.fold(e.r)
            if not isinstance(d, int) or d in (0, -1) or abs(d) >= 2 ** 62:
                raise NoOpt
            return f"({lc if lv else self.vsplat(lc, t)} {op} BT_VCL({d}LL))", t, True
        if t in ("i64", "f64"):      # broadcast explicitly: C won't mix int64_t lanes with a long long scalar
            lc, rc = (lc if lv else self.vsplat(lc, t)), (rc if rv else self.vsplat(rc, t))
        if op in ("==", "!=", "<", "<=", ">", ">="):
            if t == "bool":
                if op not in ("==", "!="):
                    raise NoOpt
                lm, rm = (lc if lv else f"BT_VMASK({lc})"), (rc if rv else f"BT_VMASK({rc})")
                return (f"(~({lm} ^ {rm}))" if op == "==" else f"({lm} ^ {rm})"), "bool", True
            return f"((bt_vl)({lc} {op} {rc}))", "bool", True
        if t in ("i64", "f64") and (op in ("+", "-", "*") or (op == "/" and t == "f64") or
                                    (op in ("&", "|", "^") and t == "i64")):
            return f"({lc} {op} {rc})", t, True
        raise NoOpt

    # ---- unroll-and-jam: run U iterations of an outer loop together inside its inner loops
    JAM_U, JAM_BUDGET = 4, 1600
    PURE_CALLS = MATH1 | {"pow", "atan2", "hypot", "abs", "min", "max", "len"}

    def try_jam(self, T, par=False):
        """Unroll-and-jam: for a loop nest like matmul's
               for i { for k { for j { c[i*n + j] += a[i*n + k] * b[k*n + j] } } }
        run U consecutive i iterations together inside the inner loops, so every b[k*n + j] loaded is
        used U times and the c values stay in registers. Bolt does this only when a dependence test
        proves that no array element is read or written in a different order than before, so results
        are bit-identical (floating point included). In --safe mode one check before the nest proves
        every index in bounds, and the nest then runs without per-access checks."""
        if getattr(T, "nojam", False) or T.step is not None:
            return False
        state = (len(self.body), self.ind, len(self.scopes), self.loop_depth)
        try:
            plan = self.jam_plan(T)
            self.restore(state)
            if plan is None:
                return False
            self.jam_emit(T, plan, par)
            return True
        except (NoOpt, BoltError):
            self.restore(state)
            return False

    def restore(self, state):
        n0, self.ind, depth, self.loop_depth = state
        del self.body[n0:]
        del self.scopes[depth:]

    def jam_plan(self, T):
        """Analyse the nest under T. Returns (alias conditions, accesses needing a bounds guard, loops)
        when jamming T is legal and useful, else None."""
        loops, accs = {}, []
        seg = [0]
        nsc = []                     # name -> ("loop", key) | ("let", node)

        def resolve(name):
            for sc in reversed(nsc):
                if name in sc:
                    return sc[name]
            return None

        let_aff = {}

        def aff(e):
            return self.affine(e, resolve, let_aff)

        def uses_nest(e):
            if isinstance(e, (list, tuple)):
                return any(uses_nest(x) for x in e)
            if not isinstance(e, N):
                return False
            if e.kind == "name" and resolve(e.name) is not None:
                return True
            return any(uses_nest(v) for key, v in e.__dict__.items() if key not in ("kind", "line", "col", "file"))

        def check(e, encl):
            """Allow only expressions without effects; record array reads."""
            k = e.kind
            if k in ("int", "float", "bool", "char", "str", "name"):
                if k == "name" and resolve(e.name) is None:
                    self.expr(e)            # type-checks; refuses par-for reduction variables
                return
            if k == "bin":
                check(e.l, encl)
                check(e.r, encl)
                if e.op in ("/", "%") and self.concrete(self.expr(e)[1]) in INTS and \
                        not (e.r.kind == "int" and e.r.value != 0):
                    raise NoOpt              # integer division could trap: keep the original order
                return
            if k in ("un", "cast"):
                check(e.e, encl)
                return
            if k == "ifx":
                for x in (e.cond, e.a, e.b):
                    check(x, encl)
                return
            if k == "field":
                check(e.base, encl)
                return
            if k == "index":
                b = e.base
                if b.kind != "name" or resolve(b.name) is not None:
                    raise NoOpt
                v = self.lookup(b.name)
                if v is None:
                    raise NoOpt
                check(e.idx, encl)
                if is_arr(v.ty):
                    accs.append(dict(v=v, node=e, write=False, aff=aff(e.idx), encl=encl, seg=seg[0]))
                elif v.ty != "str":
                    raise NoOpt
                return
            if k == "call" and e.name in self.PURE_CALLS and e.name not in self.funcs and \
                    e.name not in self.externs and self.lookup(e.name) is None:
                for a in e.args:
                    if not (e.name == "len" and a.kind == "name"):
                        check(a, encl)
                return
            raise NoOpt

        def block(stmts, encl):
            nsc.append({})
            self.push()
            seg[0] += 1
            for st in stmts:
                k = st.kind
                if k == "let":
                    if st.init is None:
                        raise NoOpt
                    check(st.init, encl)
                    _, t = self.expr(st.init)
                    ty = self.resolve_type(st.ty, st) if st.ty is not None else self.concrete(t)
                    if ty not in NUMS and ty != "bool":
                        raise NoOpt
                    if not st.mut:
                        let_aff[id(st)] = aff(st.init)
                    self.declare(st, st.name, ty, st.mut)
                    nsc[-1][st.name] = ("let", st)
                elif k == "assign":
                    t = st.target
                    check(st.value, encl)
                    if t.kind == "name":
                        r = resolve(t.name)
                        if r is None or r[0] != "let":
                            raise NoOpt      # an outer variable or a loop variable: not a simple nest
                    elif t.kind == "index" and t.base.kind == "name" and resolve(t.base.name) is None:
                        v = self.lookup(t.base.name)
                        if v is None or not is_arr(v.ty) or (v.ty[1] not in NUMS and v.ty[1] != "bool"):
                            raise NoOpt
                        check(t.idx, encl)
                        if v.ty[1] in INTS and st.op in ("/=", "%=") and \
                                not (st.value.kind == "int" and st.value.value != 0):
                            raise NoOpt
                        accs.append(dict(v=v, node=t, write=True, aff=aff(t.idx), encl=encl, seg=seg[0]))
                    else:
                        raise NoOpt
                elif k == "for_range":
                    loop(st, encl)
                    seg[0] += 1          # statements after an inner loop start a new straight-line run
                else:
                    raise NoOpt
            self.pop()
            nsc.pop()

        def loop(L, encl):
            if L.step is not None or uses_nest([L.start, L.end]):
                raise NoOpt              # inner loops must have the same bounds in every iteration
            _, _, ty = self.range_bounds(L)
            if ty != "i64":
                raise NoOpt
            a, b = aff(L.start), aff(L.end)
            lng = None
            if a is not None and b is not None and not a[0] and not b[0]:
                lng = p_add(p_add(b[1], a[1], -1), P(1 if L.incl else 0))
            key = id(L)
            loops[key] = dict(node=L, start=a[1] if a else None, end=b[1] if b else None, L=lng)
            self.push()
            self.declare(L, L.var, "i64", False)
            nsc.append({L.var: ("loop", key)})
            block(L.body.stmts, encl + (key,))
            nsc.pop()
            self.pop()

        self.push()
        try:
            loop(T, ())
        finally:
            self.pop()
        tk = id(T)
        if len(loops) < 2 or self.JAM_U * self.size(T.body) > self.JAM_BUDGET:
            return None
        # useful only if something inside an inner loop is the same for consecutive T iterations
        if not any(len(a["encl"]) > 1 and a["aff"] is not None and tk not in a["aff"][0] for a in accs):
            return None
        written = {id(a["v"]) for a in accs if a["write"]}
        for A in accs:
            if not A["write"]:
                continue
            for B in accs:
                if B["v"] is A["v"] and not self.jam_dep_ok(A, B, tk, loops):
                    return None
        conds, seen = [], set()
        for A in accs:
            if id(A["v"]) not in written:
                continue
            for B in accs:
                w, o = A["v"], B["v"]
                if o is w or w.noalias or o.noalias or (w.c, o.c) in seen or (o.c, w.c) in seen:
                    continue
                seen.add((w.c, o.c))
                conds.append(f"(void *){w.c} != (void *){o.c}")
        guards = []
        if self.checked:
            for A in accs:
                if id(A["node"]) in self.unchecked:
                    continue
                if A["aff"] is None or any(loops[x]["start"] is None or loops[x]["end"] is None
                                           for x in A["encl"]):
                    return None
                guards.append(A)
        names = sorted({A["node"].base.name for A in accs})
        return conds, guards, loops, names

    def affine(self, e, resolve, let_aff):
        """Affine form of an integer expression: ({loop key: poly}, constant poly), or None. resolve(name)
        gives ("loop", key) for a loop variable of the nest, ("let", node) for a local, or None (outer)."""
        def aff(e):
            k = e.kind
            if k in ("int", "char"):
                return {}, P(int(e.value))
            if k == "name":
                r = resolve(e.name)
                if r is not None:
                    if r[0] == "loop":
                        return {r[1]: P(1)}, P()
                    return None if r[1].mut else let_aff.get(id(r[1]))
                v = self.lookup(e.name)
                if v is None:
                    c = self.cfold(e)
                    return None if c is None else ({}, P(c))
                if v.kval is not None:
                    return {}, P(v.kval)
                return ({}, p_atom(("A", v.c))) if v.ty in INTS else None
            if k == "un" and e.op == "-":
                a = aff(e.e)
                return None if a is None else ({x: p_mul(c, P(-1)) for x, c in a[0].items()}, p_mul(a[1], P(-1)))
            if k == "bin" and e.op in ("+", "-"):
                a, b = aff(e.l), aff(e.r)
                if a is None or b is None:
                    return None
                sg = 1 if e.op == "+" else -1
                co = dict(a[0])
                for x, c in b[0].items():
                    co[x] = p_add(co.get(x, P()), c, sg)
                    if not co[x]:
                        del co[x]
                return co, p_add(a[1], b[1], sg)
            if k == "bin" and e.op == "*":
                a, b = aff(e.l), aff(e.r)
                if a is None or b is None:
                    return None
                if a[0] and b[0]:
                    return None
                if a[0]:
                    a, b = b, a
                return ({x: p_mul(c, a[1]) for x, c in b[0].items() if p_mul(c, a[1])}, p_mul(a[1], b[1]))
            if k == "call" and e.name == "len" and len(e.args) == 1 and e.args[0].kind == "name" and \
                    resolve(e.args[0].name) is None and e.name not in self.funcs:
                v = self.lookup(e.args[0].name)
                if v is None or not is_arr(v.ty):
                    return None
                return {}, (P(v.klen) if v.klen is not None else p_atom(("len", v.c)))
            return None
        return aff(e)

    def scalar_replace(self, L):
        """In an innermost loop of an unroll-and-jammed nest, the jammed copies update the same array
        elements several times (c[x] += ...; c[x] += ...). Load each such element into a local once at
        the top, update the local, and store it once at the end, so no load has to wait for a store
        (a C compiler can't tell that the arrays don't overlap). Legal because the nest's written arrays
        are distinct from all the others, and every two indexes of one array are provably equal or
        provably different."""
        stmts = L.body.stmts
        if any(st.kind not in ("let", "assign") for st in stmts):
            return L
        local = {st.name for st in stmts if st.kind == "let"} | {L.var}

        def resolve(name):
            if name == L.var:
                return ("loop", "v")
            return ("let", N("let", L, mut=True)) if name in local else None
        found = []                 # (array name, index node, is write)
        maybe = set()              # arrays read only on some paths (if-expressions, && and ||)

        def walk(n, write=False, cond=False):
            if isinstance(n, list):
                for x in n:
                    walk(x, False, cond)
            elif isinstance(n, N):
                if n.kind == "index" and n.base.kind == "name" and n.base.name not in local:
                    found.append((n.base.name, n, write))
                    if cond:
                        maybe.add(n.base.name)
                    walk(n.idx, False, cond)
                    return
                if n.kind == "assign":
                    walk(n.target, True, cond)
                    walk(n.value, False, cond)
                    return
                if n.kind == "ifx":
                    walk(n.cond, False, cond)
                    walk([n.a, n.b], False, True)
                    return
                if n.kind == "bin" and n.op in ("&&", "||"):
                    walk(n.l, False, cond)
                    walk(n.r, False, True)
                    return
                for key, v in n.__dict__.items():
                    if key not in ("kind", "line", "col", "file"):
                        walk(v, False, cond)
        walk(stmts)
        pos = {}
        st_, en_ = self.affine(L.start, lambda nm: None, {}), self.affine(L.end, lambda nm: None, {})
        if st_ and en_ and not st_[0] and not en_[0] and set(st_[1]) <= {()} and st_[1].get((), 0) >= 0 and \
                len(en_[1]) == 1 and list(en_[1].values()) == [1] and len(next(iter(en_[1]))) == 1:
            pos[next(iter(en_[1]))[0]] = 1
        repl, loads, stores = {}, [], []
        for arr in sorted({a for a, _, w in found if w} - maybe):   # loading early must not add accesses
            v = self.lookup(arr)
            if v is None or not is_arr(v.ty):
                continue
            acc = [(n, w) for a, n, w in found if a == arr]
            if self.checked and any(id(n) not in self.unchecked for n, _ in acc):
                continue
            forms = [self.affine(n.idx, resolve, {}) for n, _ in acc]
            if any(f is None for f in forms) or any(f[0] != forms[0][0] for f in forms):
                continue
            groups = []
            for (n, w), f in zip(acc, forms):
                for g in groups:
                    if g[0] == f[1]:
                        g[1].append((n, w))
                        break
                else:
                    groups.append((f[1], [(n, w)]))
            ok = all(p_gt(p_abs(p_add(g1[0], g2[0], -1), pos) or P(), P(), pos)
                     for i1, g1 in enumerate(groups) for g2 in groups[i1 + 1:])
            if not ok or max(len(g[1]) for g in groups) < 2:
                continue
            for _, members in groups:
                t = self.tmp("sr")[1:]
                first = members[0][0]
                loads.append(N("let", L, name=f"__bt_{t}", ty=None, init=self.clone(first, {}), mut=True))
                for n, _ in members:
                    repl[id(n)] = f"__bt_{t}"
                if any(w for _, w in members):
                    stores.append(N("assign", L, target=self.clone(first, {}), op="=",
                                    value=N("name", L, name=f"__bt_{t}")))
        if not repl:
            return L

        def rw(n):
            if isinstance(n, list):
                return [rw(x) for x in n]
            if not isinstance(n, N):
                return n
            if id(n) in repl:
                return N("name", n, name=repl[id(n)])
            new = N.__new__(N)
            new.__dict__ = {key: (v if key in ("kind", "line", "col", "file") else rw(v))
                            for key, v in n.__dict__.items()}
            return new
        body = N("block", L.body, stmts=loads + rw(stmts) + stores)
        return N("for_range", L, var=L.var, start=L.start, end=L.end, incl=L.incl, step=L.step, body=body,
                 nojam=True)

    def jam_dep_ok(self, A, B, tk, loops):
        """May iterations of loop tk be interleaved, as far as accesses A (a write) and B (same array) go?
        With both indexes affine, A(x) = B(y) means sum(c_v * (x_v - y_v)) = constB - constA. If the
        loops' coefficients form a mixed radix (each larger than everything the smaller ones can add up
        to), the only solution has x = y in every loop that appears ("zero"), or none exists ("none")."""
        if A["aff"] is None or B["aff"] is None:
            return False
        ca, cb = A["aff"][0], B["aff"][0]
        if set(ca) != set(cb) or any(ca[x] != cb[x] for x in ca):
            return False
        delta = p_add(B["aff"][1], A["aff"][1], -1)
        pos = {}                          # atoms known to be >= 0 (or >= 1) whenever A and B run
        for key in set(A["encl"]) | set(B["encl"]):
            lp = loops[key]
            if lp["start"] is not None and lp["end"] is not None and set(lp["start"]) <= {()} and \
                    lp["start"].get((), 0) >= 0 and len(lp["end"]) == 1 and list(lp["end"].values()) == [1] and \
                    len(next(iter(lp["end"]))) == 1:
                pos[next(iter(lp["end"]))[0]] = 1       # start <= 0 < end whenever the loop body runs
        for p in list(ca.values()) + [delta]:
            for mono in p:
                for a in mono:
                    if a[0] == "len":
                        pos.setdefault(a, 0)
        terms = []
        for x, c in ca.items():
            if loops[x]["L"] is None:
                return False
            terms.append((c, loops[x]["L"]))
        res = None
        if len(terms) <= 4:
            for perm in itertools.permutations(terms):
                acc, ok = P(), True
                for c, L in perm:
                    a = p_abs(c, pos)
                    if a is None or not p_gt(a, acc, pos):
                        ok = False
                        break
                    acc = p_add(acc, p_mul(a, p_add(L, P(-1))))
                if ok:
                    if not delta:
                        res = "zero"
                    else:
                        d = p_abs(delta, pos)
                        res = "none" if d is not None and p_gt(d, acc, pos) else None
                    break
        if tk in ca:
            return res in ("none", "zero")      # no element is shared by two different T iterations
        if res == "none":
            return True
        # the same element in different T iterations, but only at the same point of every inner loop
        # and in the same straight-line run: the jammed copies keep exactly that order
        return res == "zero" and set(A["encl"]) - {tk} == set(B["encl"]) - {tk} == set(ca) and \
            A["seg"] == B["seg"]

    def jam_body(self, T, U, tag):
        envs = [({} if u == 0 else {T.var: ("+", u)}) for u in range(U)]
        renames = [None] + [(lambda nm, u=u: f"{nm}__j{tag}_{u}") for u in range(1, U)]
        return N("block", T.body, stmts=self.jam_stmts(T.body.stmts, envs, renames))

    def jam_stmts(self, stmts, envs, renames):
        out, i = [], 0
        while i < len(stmts):
            st = stmts[i]
            if st.kind == "for_range":
                inner = [{a: b for a, b in e.items() if a != st.var} for e in envs]
                body = N("block", st.body, stmts=self.jam_stmts(st.body.stmts, inner, renames))
                out.append(N("for_range", st, var=st.var, start=self.clone(st.start, {}),
                             end=self.clone(st.end, {}), incl=st.incl, step=None, body=body,
                             sr=not self.has_kind(body, "for_range")))
                i += 1
                continue
            j = i
            while j < len(stmts) and stmts[j].kind != "for_range":
                j += 1
            for e, rn in zip(envs, renames):          # copy by copy: keeps each iteration's own order
                out.extend(self.clone_stmts(stmts[i:j], e, rn))
            i = j
        return out

    def p_code(self, p):
        if not p:
            return "(__int128)0"
        terms = []
        for mono, c in p.items():
            fs = [f"(__int128){c}"] + [f"(__int128){a[1]}" if a[0] == "A" else f"(__int128){a[1]}->len"
                                       for a in mono]
            terms.append(" * ".join(fs))
        return "(" + " + ".join(terms) + ")"

    def jam_guard(self, A, loops, tk, lo, hi):
        """C condition: every index access A makes in the whole nest is in bounds."""
        co, k0 = A["aff"]
        mn, mx = [self.p_code(k0)], [self.p_code(k0)]
        for x, c in co.items():
            if x == tk:
                a, b = f"(__int128){lo}", f"((__int128){hi} - 1)"
            else:
                lp = loops[x]
                a = self.p_code(lp["start"])
                b = self.p_code(lp["end"]) if lp["node"].incl else f"({self.p_code(lp['end'])} - 1)"
            cc = self.p_code(c)
            mn.append(f"bt_min128({cc} * {a}, {cc} * {b})")
            mx.append(f"bt_max128({cc} * {a}, {cc} * {b})")
        return f"({' + '.join(mn)} >= 0 && {' + '.join(mx)} < (__int128){A['v'].c}->len)"

    def mark_unchecked(self, n):
        if isinstance(n, (list, tuple)):
            for x in n:
                self.mark_unchecked(x)
        elif isinstance(n, N):
            if n.kind == "index":
                self.unchecked.add(id(n))
            for key, v in n.__dict__.items():
                if key not in ("kind", "line", "col", "file"):
                    self.mark_unchecked(v)

    def jam_emit(self, T, plan, par):
        conds, guards, loops, names = plan
        U, tk = self.JAM_U, id(T)
        sc, ec, ty = self.range_bounds(T)
        tag = self.tmp("")[1:]
        lo, hi = self.tmp("lo"), self.tmp("hi")
        self.emit("{")
        self.ind += 1
        self.emit(f"int64_t {lo} = {sc}, {hi} = {ec}{' + 1' if T.incl else ''};")
        conds = conds + [self.jam_guard(A, loops, tk, lo, hi) for A in guards]
        if conds:
            self.emit(f"if ({' && '.join(conds)}) {{")
            self.ind += 1

        def raw(c):
            return N("raw", T, code=c, ty="i64")
        jammed, rest = self.jam_body(T, U, tag), self.clone(T.body, {})
        if self.checked:
            self.mark_unchecked([jammed, rest])
        if not par:
            m = self.tmp("m")
            self.emit(f"int64_t {m} = {lo} + ({hi} - {lo}) / {U} * {U};")
            self.stmt(N("rblock", T, arrays=names, body=N("block", T, stmts=[
                N("for_range", T, var=T.var, start=raw(lo), end=raw(m), incl=False,
                  step=N("int", T, value=U), body=jammed, nojam=True, nospmd=True),
                N("for_range", T, var=T.var, start=raw(m), end=raw(hi), incl=False, step=None,
                  body=rest, nojam=True)])))
        else:
            # par for over blocks of U iterations: a full block runs jammed, a partial one plainly
            def name(x):
                return N("name", T, name=x)

            def bin_(op, a, b):
                return N("bin", T, op=op, l=a, r=b)
            jlo, jhi, jnb, jb = (f"__bt_{x}{tag}" for x in ("lo", "hi", "nb", "b"))
            nb = f"({hi} > {lo} ? ({hi} - {lo} + {U - 1}) / {U} : 0)"
            blk = N("block", T, stmts=[
                N("let", T, name=jlo, ty=None, init=raw(lo), mut=False),
                N("let", T, name=jhi, ty=None, init=raw(hi), mut=False),
                N("let", T, name=jnb, ty=None, init=raw(nb), mut=False),
                N("par_for", T, var=jb, start=N("int", T, value=0), end=name(jnb), incl=False, step=None,
                  nojam=True, body=N("block", T, stmts=[
                      N("let", T, name=T.var, ty=None, mut=False,
                        init=bin_("+", name(jlo), bin_("*", name(jb), N("int", T, value=U)))),
                      N("rblock", T, arrays=names, body=N("block", T, stmts=[
                          N("if", T, cond=bin_("<=", bin_("+", name(T.var), N("int", T, value=U)), name(jhi)),
                            then=jammed, els=N("block", T, stmts=[
                                N("for_range", T, var=T.var, start=name(T.var), end=name(jhi), incl=False,
                                  step=None, body=rest, nojam=True)]))]))]))])
            self.stmt(blk)
        if conds:
            self.ind -= 1
            self.emit("} else {")
            self.ind += 1
            self.stmt(N("par_for" if par else "for_range", T, var=T.var, start=raw(lo), end=raw(hi), incl=False,
                        step=None, body=T.body, nojam=True))
            self.ind -= 1
            self.emit("}")
        self.ind -= 1
        self.emit("}")

    def for_each(self, s):
        ic, it = self.expr(s.iter)
        self.push()
        if is_arr(it):
            arr, i, n = self.tmp("a"), self.tmp("i"), self.tmp("n")
            self.emit("{")
            self.ind += 1
            self.emit(f"{self.ctype(it)} {arr} = {ic};")
            kl = self.lookup(s.iter.name).klen if s.iter.kind == "name" else None
            if kl is not None:
                unroll = "BT_UNROLL " if kl <= self.UNROLL_MAX and kl * self.size(s.body) <= self.UNROLL_BUDGET else ""
                self.emit(f"{unroll}for (int64_t {i} = 0, {n} = {kl}; {i} < {n}; {i}++) {{")
            else:
                self.emit(f"for (int64_t {i} = 0, {n} = {arr}->len; {i} < {n}; {i}++) {{")
            if s.b is None:
                ev = self.declare(s, s.a, it[1], False)
            else:
                iv = self.declare(s, s.a, "i64", False)
                ev = self.declare(s, s.b, it[1], False)

            get = f"bt_bits_get({arr}, {i})" if self.is_packed(s.iter) else f"{arr}->data[{i}]"

            def pre():
                if s.b is not None:
                    self.emit(f"int64_t {iv.c} = {i};")
                self.emit(f"{self.ctype(it[1])} {ev.c} = {get};")
            self.loop_body(s.body, pre)
            self.emit("}")
            self.ind -= 1
            self.emit("}")
        elif is_chan(it):
            if s.b is not None:
                err(s, "a channel gives one value at a time: for v in ch")
            ch = self.tmp("ch")
            self.emit("{")
            self.ind += 1
            self.emit(f"{self.ctype(it)} {ch} = {ic};")
            self.emit("for (;;) {")
            ev = self.declare(s, s.a, it[1], False)

            def pre():
                self.emit(f"{self.ctype(it[1])} {ev.c};")
                self.emit(f"if (!bt_chan_recv({ch}, &{ev.c}, {s.line})) break;")
            self.loop_body(s.body, pre)
            self.emit("}")
            self.ind -= 1
            self.emit("}")
        elif is_map(it):
            m, i = self.tmp("m"), self.tmp("i")
            self.emit("{")
            self.ind += 1
            self.emit(f"{self.ctype(it)} {m} = {ic};")
            self.emit(f"for (int64_t {i} = 0; {i} < {m}->cap; {i}++) {{")
            self.ind += 1
            self.emit(f"if ({m}->ctrl[{i}] >= 0x80) continue;")
            self.ind -= 1
            kv = self.declare(s, s.a, it[1], False)
            vv = self.declare(s, s.b, it[2], False) if s.b is not None else None

            def pre():
                self.emit(f"{self.ctype(it[1])} {kv.c} = {m}->e[{i}].k;")
                if vv is not None:
                    self.emit(f"{self.ctype(it[2])} {vv.c} = {m}->e[{i}].v;")
            self.loop_body(s.body, pre)
            self.emit("}")
            self.ind -= 1
            self.emit("}")
        elif it == "str":
            sv, i = self.tmp("s"), self.tmp("i")
            self.emit("{")
            self.ind += 1
            self.emit(f"bt_str {sv} = {ic};")
            self.emit(f"for (int64_t {i} = 0; {i} < {sv}.len; {i}++) {{")
            if s.b is None:
                ev = self.declare(s, s.a, "u8", False)
            else:
                iv = self.declare(s, s.a, "i64", False)
                ev = self.declare(s, s.b, "u8", False)

            def pre():
                if s.b is not None:
                    self.emit(f"int64_t {iv.c} = {i};")
                self.emit(f"uint8_t {ev.c} = (uint8_t){sv}.ptr[{i}];")
            self.loop_body(s.body, pre)
            self.emit("}")
            self.ind -= 1
            self.emit("}")
        else:
            err(s.iter, f"cannot loop over {tstr(it)}; use a range (0..n), an array, a map or a str")
        self.pop()

    def lvalue_mutable(self, n):
        if n.kind == "name":
            v = self.lookup(n.name)
            if v is None:
                if n.name in self.consts:
                    err(n, f"cannot assign to constant '{n.name}'")
                err(n, f"unknown variable '{n.name}'")
            if v.cap and not v.red:
                err(n, f"data race: cannot assign to '{n.name}' inside a par for, because every iteration shares it "
                       f"(write to an array element instead, or use a reduction like '{n.name} += x')")
            if not v.mut:
                err(n, f"cannot assign to '{n.name}': it was declared with 'let' (use 'var' to make it mutable)")
            return
        if n.kind == "field":
            if n.base.kind == "name":
                v = self.lookup(n.base.name)
                if v is not None and v.cap:
                    err(n, f"data race: cannot change '{n.base.name}' inside a par for, because every iteration shares it")
            return self.lvalue_mutable(n.base)
        if n.kind == "index":
            return  # arrays and maps are reference types
        err(n, "cannot assign to this expression")

    def assign(self, s):
        tgt = s.target
        if tgt.kind == "name":
            rv = self.lookup(tgt.name)
            if rv is not None and rv.red in ("max", "min"):
                other = [x for x in s.value.args if not (x.kind == "name" and x.name == tgt.name)][0]
                oc = self.coerce(other, rv.ty, f"{rv.red}() reduction")
                tv = self.tmp("x")
                cmp = ">" if rv.red == "max" else "<"
                self.emit(f"{{ {self.ctype(rv.ty)} {tv} = {oc}; if ({tv} {cmp} {rv.c}) {rv.c} = {tv}; }}")
                return
        self.lvalue_mutable(tgt)
        if tgt.kind == "index" and self.is_packed(tgt.base) and s.op == "=":
            bc, _ = self.expr(tgt.base)
            ic = self.coerce(tgt.idx, "i64", "array index")
            rc = self.coerce(s.value, "bool", "assignment")
            if self.checked and id(tgt) not in self.unchecked:
                self.emit(f"bt_bits_set_at({bc}, {ic}, {rc}, {tgt.line});")
            else:
                self.emit(f"bt_bits_set({bc}, {ic}, {rc});")
            return
        lc, lt = self.lvalue(tgt)
        op = s.op
        if op == "=":
            rc = self.coerce(s.value, lt, "assignment")
            self.emit(f"{lc} = {rc};")
            return
        bop = op[:-1]
        if lt == "str" and bop == "+":
            rc = self.coerce(s.value, "str", "string concatenation")
            self.emit(f"{lc} = {self.str_cat([lc, rc])};")
            return
        if lt not in NUMS:
            err(s, f"'{op}' needs a number, found {tstr(lt)}")
        if bop in ("%", "&", "|", "^", "<<", ">>") and lt not in INTS:
            err(s, f"'{op}' needs integers, found {tstr(lt)}")
        if bop in ("<<", ">>"):
            rc, rt = self.expr(s.value)
            if self.concrete(rt) not in INTS:
                err(s.value, "shift amount must be an integer")
        else:
            rc = self.coerce(s.value, lt, f"'{op}'")
        if bop in ("/", "%") and lt in INTS and self.checked:
            rc = f"bt_divchk({rc}, {s.line})"
        self.emit(f"{lc} {op} {rc};")

    def lvalue(self, n):
        if n.kind == "name":
            v = self.lookup(n.name)
            return v.c, v.ty
        if n.kind == "field":
            bc, bt = self.lvalue(n.base) if n.base.kind in ("name", "field", "index") else self.expr(n.base)
            return self.field_access(n, bc, bt)
        if n.kind == "index":
            bc, bt = self.expr(n.base)
            if is_arr(bt):
                return self.arr_index(n, bc, bt), bt[1]
            if is_map(bt):
                self.check_shared_mutation(n.base, "insert into the map")
                kc = self.coerce(n.idx, bt[1], "map key")
                return f"(*bt_{self.mangle(bt)}_slot({bc}, {kc}))", bt[2]
            if bt == "str":
                err(n, "strings are immutable; build a new one instead")
            err(n, f"cannot index into {tstr(bt)}")
        err(n, "cannot assign to this expression")

    def is_packed(self, n):
        if n.kind != "name":
            return False
        v = self.lookup(n.name)
        return v is not None and v.packed

    def arr_index(self, n, bc, bt):
        ic = self.coerce(n.idx, "i64", "array index")
        if self.checked and id(n) not in self.unchecked:
            return f"(*bt_{self.mangle(bt)}_at({bc}, {ic}, {n.line}))"
        if bc in self.rptr:
            return f"{self.rptr[bc]}[{ic}]"
        return f"{bc}->data[{ic}]"

    def field_access(self, n, bc, bt):
        if bt not in self.structs:
            if is_arr(bt) or bt == "str" or is_map(bt):
                err(n, f"{tstr(bt)} has no field '{n.name}' (did you mean len(x) or x.{n.name}()?)")
            err(n, f"{tstr(bt)} has no fields")
        for fname, ft in self.structs[bt]:
            if fname == n.name:
                return f"{bc}.{fname}", ft
        err(n, f"struct {bt} has no field '{n.name}'")

    def zero_value(self, t):
        if is_chan(t):
            return f"((bt_{self.mangle(t)})bt_chan_new(sizeof({self.ctype(t[1])}), 0, {int(not self.has_ptr(t[1]))}))"
        if is_thread(t):
            return f"((bt_{self.mangle(t)})NULL)"
        if t == "mutex":
            return "bt_mtx_new()"
        if is_arr(t):
            return f"bt_{self.mangle(t)}_new(0)"
        if is_map(t):
            return f"bt_{self.mangle(t)}_new()"
        if t == "str":
            return '((bt_str){"", 0})'
        if self.is_enum(t):
            vname, types = self.enums[t][0]
            if not types:
                return f"(({self.ctype(t)}){{.tag = 0}})"
            zs = ", ".join(f"._{k} = {self.zero_value(ft)}" for k, ft in enumerate(types))
            return f"(({self.ctype(t)}){{.tag = 0, .u.v_{vname} = {{{zs}}}}})"
        if t in self.structs:
            parts = []
            for fname, ft in self.structs[t]:
                if is_arr(ft) or is_map(ft) or ft in self.structs or ft == "str":
                    parts.append(f".{fname} = {self.zero_value(ft)}")
            return f"(({self.ctype(t)}){{{', '.join(parts) if parts else '0'}}})"
        return f"(({self.ctype(t)})0)"

    # ------------------------------------------------------------- enums and match
    def is_enum(self, t):
        return isinstance(t, str) and t in self.enums

    def variant(self, n, ename, vname):
        for i, (vn, types) in enumerate(self.enums[ename]):
            if vn == vname:
                return i, types
        names = ", ".join(v for v, _ in self.enums[ename])
        err(n, f"enum {ename} has no variant '{vname}' (it has: {names})")

    def enum_value(self, n, ename, vname, args):
        i, types = self.variant(n, ename, vname)
        ct = self.ctype(ename)
        if args is None:
            if types:
                err(n, f"{ename}.{vname} holds {len(types)} value(s): write {ename}.{vname}(...)")
            return f"(({ct}){{.tag = {i}}})", ename
        if not types:
            err(n, f"{ename}.{vname} holds no values: write {ename}.{vname} without parentheses")
        if len(args) != len(types):
            err(n, f"{ename}.{vname} takes {len(types)} value(s) but {len(args)} were given")
        cs = [f"._{k} = {self.coerce(a, t, f'value {k + 1} of {ename}.{vname}')}"
              for k, (a, t) in enumerate(zip(args, types))]
        return f"(({ct}){{.tag = {i}, .u.v_{vname} = {{{', '.join(cs)}}}}})", ename

    @staticmethod
    def pattern_names(p):
        """Every plain name in a pattern (bindings, but also unit variants and constants: callers only
        use this to be conservative)."""
        if p.kind == "pname":
            return [p.name]
        if p.kind == "pvariant":
            return [x for sp in (p.subs or []) for x in Gen.pattern_names(sp)]
        if p.kind == "por":
            return [x for a in p.alts for x in Gen.pattern_names(a)]
        return []

    def compile_pattern(self, p, subj, st, binds):
        """C condition for pattern p against the side-effect-free C lvalue subj of type st.
        Names the pattern binds are appended to binds as (name, type, C expression, node)."""
        k = p.kind
        if k == "pwild":
            return "1"
        if k == "pname":
            if self.is_enum(st) and any(v == p.name for v, _ in self.enums[st]):
                i, types = self.variant(p, st, p.name)
                if types:
                    err(p, f"{st}.{p.name} holds values: match it with {p.name}({', '.join('_' for _ in types)})")
                return f"({subj}.tag == {i})"
            if p.name in self.consts:
                return self.compile_pattern(N("plit", p, value=N("name", p, name=p.name)), subj, st, binds)
            if any(b[0] == p.name for b in binds):
                err(p, f"'{p.name}' is bound twice in this pattern")
            binds.append((p.name, st, subj, p))
            return "1"
        if k == "pvariant":
            if not self.is_enum(st):
                err(p, f"a variant pattern needs an enum value, but this match is on {tstr(st)}")
            if p.qual is not None and p.qual != st:
                err(p, f"this match is on {st}, not {p.qual}")
            i, types = self.variant(p, st, p.name)
            conds = [f"{subj}.tag == {i}"]
            if p.subs is None:
                if types:
                    err(p, f"{st}.{p.name} holds values: match it with {p.name}({', '.join('_' for _ in types)})")
            else:
                if len(p.subs) != len(types):
                    err(p, f"{st}.{p.name} holds {len(types)} value(s) but the pattern lists {len(p.subs)}")
                for j, (sp, t) in enumerate(zip(p.subs, types)):
                    c = self.compile_pattern(sp, f"{subj}.u.v_{p.name}._{j}", t, binds)
                    if c != "1":
                        conds.append(c)
            return "(" + " && ".join(conds) + ")"
        if k == "plit":
            c, t = self.expr(p.value, st if st in NUMS else None)
            if not self.assignable(t, st):
                err(p, f"a {tstr(t)} pattern cannot match a {tstr(st)} value")
            if st == "str":
                return f"bt_str_eq({subj}, {c})"
            if st in NUMS or st == "bool":
                return f"({subj} == {c})"
            err(p, f"cannot match {tstr(st)} against a literal")
        if k == "prange":
            if st not in NUMS:
                err(p, f"a range pattern needs a number, but this match is on {tstr(st)}")
            lo = self.coerce(p.lo, st, "range start")
            hi = self.coerce(p.hi, st, "range end")
            return f"({subj} >= {lo} && {subj} {'<=' if p.incl else '<'} {hi})"
        if k == "por":
            nb = []
            cs = [self.compile_pattern(a, subj, st, nb) for a in p.alts]
            if nb:
                err(nb[0][3], f"a pattern with alternatives (a | b) cannot bind names ('{nb[0][0]}')")
            return "(" + " || ".join(cs) + ")"
        err(p, "unknown pattern")

    ALL = "all"

    def covers(self, p, st):
        """What an unguarded pattern always matches: ALL, or a set of enum variant indices / bools."""
        k = p.kind
        if k == "pwild":
            return self.ALL
        if k == "pname":
            if self.is_enum(st) and any(v == p.name for v, _ in self.enums[st]):
                return {self.variant(p, st, p.name)[0]}
            return set() if p.name in self.consts else self.ALL
        if k == "pvariant" and self.is_enum(st):
            i, types = self.variant(p, st, p.name)
            subs = p.subs or []
            if all(self.irrefutable(sp, t) for sp, t in zip(subs, types)):
                return {i}
            return set()
        if k == "plit" and st == "bool" and p.value.kind == "bool":
            return {p.value.value}
        if k == "por":
            out = set()
            for a in p.alts:
                c = self.covers(a, st)
                if c == self.ALL:
                    return self.ALL
                out |= c
            return out
        return set()

    def irrefutable(self, p, t):
        c = self.covers(p, t)
        if c == self.ALL:
            return True
        if self.is_enum(t):
            return c >= set(range(len(self.enums[t])))
        return t == "bool" and c >= {True, False}

    def missing_cases(self, n, st):
        """None if the match handles every value, else a description of what is missing."""
        got = set()
        for arm in n.arms:
            if arm.guard is not None:
                continue
            c = self.covers(arm.pat, st)
            if c == self.ALL:
                return None
            got |= c
        if self.is_enum(st):
            miss = [v for i, (v, _) in enumerate(self.enums[st]) if i not in got]
            return None if not miss else ", ".join(miss)
        if st == "bool":
            miss = [x for x in ("true", "false") if (x == "true") not in got]
            return None if not miss else ", ".join(miss)
        return "other values (add a '_ => ...' arm)"

    def bind_decls(self, binds):
        """Declare pattern bindings in the current scope; returns the C declarations."""
        out = []
        for name, t, path, node in binds:
            v = self.declare(node, name, t, False)
            out.append(f"{self.ctype(t)} {v.c} = {path};")
        return out

    def match_stmt(self, s):
        sc, st = self.expr(s.subject)
        st = self.concrete(st)
        if st in ("void", "earr", "emap"):
            err(s.subject, "cannot match on this value")
        miss = self.missing_cases(s, st)
        s.exhaustive = miss is None
        if miss is not None and self.is_enum(st):
            err(s, f"this match on {st} does not handle: {miss} (add those arms, or '_ => ...')")
        m, end = self.tmp("m"), self.tmp("mend")
        self.emit("{")
        self.ind += 1
        self.emit(f"{self.ctype(st)} {m} = {sc};")
        for arm in s.arms:
            binds = []
            cond = self.compile_pattern(arm.pat, m, st, binds)
            self.emit(f"if ({self.strip(cond)}) {{")
            self.ind += 1
            self.push()
            for line in self.bind_decls(binds):
                self.emit(line)
            if arm.guard is not None:
                self.emit(f"if ({self.strip(self.coerce(arm.guard, 'bool', 'match guard'))}) {{")
                self.ind += 1
            stmts = arm.body.stmts if arm.body.kind == "block" else [arm.body]
            self.push()
            self.block_stmts(stmts)
            self.pop()
            self.emit(f"goto {end};")
            if arm.guard is not None:
                self.ind -= 1
                self.emit("}")
            self.pop()
            self.ind -= 1
            self.emit("}")
        self.emit(f"{end}: ;")
        self.ind -= 1
        self.emit("}")

    def unify_types(self, n, types, exp, what):
        if exp is not None and exp != "void" and all(self.assignable(t, exp) for t in types):
            return exp
        conc = [t for t in types if t not in ("ilit", "flit", "earr", "emap")]
        if conc:
            t0 = conc[0]
        elif "flit" in types:
            t0 = "f64"
        elif "ilit" in types:
            t0 = "i64"
        else:
            err(n, f"cannot infer the type of {what}; give the variable a type")
        if t0 == "void":
            err(n, f"{what} must produce a value")
        for t in types:
            if not self.assignable(t, t0):
                err(n, f"{what} have different types: {tstr(t0)} and {tstr(t)}")
        return t0

    def match_expr(self, n, exp):
        sc, st = self.expr(n.subject)
        st = self.concrete(st)
        if st in ("void", "earr", "emap"):
            err(n.subject, "cannot match on this value")
        miss = self.missing_cases(n, st)
        if miss is not None:
            err(n, f"a match used as a value must handle every case; missing: {miss}")
        m, r, end = self.tmp("m"), self.tmp("r"), self.tmp("mend")
        types = []
        for arm in n.arms:                       # pass 1: find the result type
            binds = []
            self.compile_pattern(arm.pat, m, st, binds)
            self.push()
            self.bind_decls(binds)
            if arm.guard is not None:
                self.coerce(arm.guard, "bool", "match guard")
            types.append(self.expr(arm.body, exp)[1])
            self.pop()
        rt = self.unify_types(n, types, exp, "the arms of this match")
        parts = [f"({{ {self.ctype(st)} {m} = {sc}; {self.ctype(rt)} {r};"]
        for arm in n.arms:                       # pass 2: generate
            binds = []
            cond = self.compile_pattern(arm.pat, m, st, binds)
            self.push()
            decls = " ".join(self.bind_decls(binds))
            val = f"{r} = {self.coerce(arm.body, rt, 'match arm')}; goto {end};"
            if arm.guard is not None:
                val = f"if ({self.strip(self.coerce(arm.guard, 'bool', 'match guard'))}) {{ {val} }}"
            self.pop()
            parts.append(f"if ({self.strip(cond)}) {{ {decls} {val} }}")
        parts.append(f'bt_panic_at("no match arm matched", {n.line}); {end}: ; {r}; }})')
        return " ".join(parts), rt

    def if_expr(self, n, exp):
        cc = self.coerce(n.cond, "bool", "if condition")
        ta, tb = self.expr(n.a, exp)[1], self.expr(n.b, exp)[1]
        t = self.unify_types(n, [ta, tb], exp, "the two branches of this if")
        return f"({self.strip(cc)} ? {self.coerce(n.a, t, 'if branch')} : {self.coerce(n.b, t, 'else branch')})", t

    # ------------------------------------------------------------- to_str and f-strings
    @staticmethod
    def whole_call(c, fname):
        """The argument text if `c` is exactly one call `fname(...)`, else None."""
        if not (c.startswith(fname + "(") and c.endswith(")")):
            return None
        depth = 0
        for i, ch in enumerate(c[len(fname):]):
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0 and i != len(c) - len(fname) - 1:
                return None
        return c[len(fname) + 1:-1]

    def str_cat(self, parts):
        """Fused string concatenation: `a + b + c` measures the total and copies every part once, instead of
        building each intermediate string. Integers converted with to_str inside the chain are formatted into a
        stack buffer, so they need no string of their own."""
        flat = []
        for p in parts:
            flat.extend(self.cat_parts.get(p, [p]))
        if len(flat) == 2 and not any(self.whole_call(p, f) is not None for p in flat
                                      for f in ("bt_to_str_i", "bt_to_str_u")):
            c = f"bt_str_concat({flat[0]}, {flat[1]})"
            self.cat_parts[c] = flat
            return c
        out = []
        for p in flat:
            a = self.whole_call(p, "bt_to_str_i")
            u = self.whole_call(p, "bt_to_str_u")
            if a is not None:
                out.append(f"bt_itoa_s((int64_t)({a}), (char[24]){{0}})")
            elif u is not None:
                out.append(f"bt_utoa_s((uint64_t)({u}), (char[24]){{0}})")
            else:
                out.append(p)
        c = f"bt_str_catn((bt_str[]){{{', '.join(out)}}}, {len(out)})"
        self.cat_parts[c] = flat
        return c

    def to_str_code(self, node, c, t):
        t = self.concrete(t)
        if t == "str":
            return c
        if t in SIGNED:
            return f"bt_to_str_i({c})"
        if t in INTS:
            return f"bt_to_str_u({c})"
        if t in FLOATS:
            return f"bt_to_str_{t}({c})"
        if t == "bool":
            return f"bt_to_str_b({c})"
        if is_arr(t) or is_map(t) or t in self.structs or self.is_enum(t):
            o = self.tmp("o")       # print the value into a string
            return f"({{ bt_capstate {o} = bt_cap_begin(); {self.print_call(node, c, t)}; bt_cap_end({o}); }})"
        err(node, f"cannot convert {tstr(t)} to a string")

    FMT_SPEC = re.compile(r"^(?:(.)?([<>^]))?(0)?(\d+)?(?:\.(\d+))?([xXboe])?$")

    def format_value(self, e, spec):
        c, t = self.expr(e)
        t = self.concrete(t)
        if t == "void":
            err(e, "this expression has no value to put in the string")
        if not spec:
            return self.to_str_code(e, c, t)
        m = self.FMT_SPEC.match(spec)
        if not m:
            err(e, f"bad format ':{spec}' (examples: :.2  :8  :<10  :>8.3  :08  :x  :b  :^9)")
        fill, align, zero, width, prec, typ = m.groups()
        if typ in ("x", "X", "b", "o"):
            if t not in INTS:
                err(e, f"':{typ}' formats integers, but this is {tstr(t)}")
            if prec is not None:
                err(e, "an integer has no decimals to format")
            ut = "u" + t[1:] if t in SIGNED else t
            base = {"x": 16, "X": 16, "b": 2, "o": 8}[typ]
            s = f"bt_fmt_radix((uint64_t)({self.ctype(ut)})({c}), {base}, {'true' if typ == 'X' else 'false'})"
        elif typ == "e" or prec is not None:
            if t not in FLOATS:
                err(e, f"':.N' and ':e' format floats, but this is {tstr(t)} (use 'as f64' to convert)")
            s = f"bt_fmt_float((double)({c}), {int(prec) if prec is not None else 6}, '{'e' if typ == 'e' else 'f'}')"
        else:
            s = self.to_str_code(e, c, t)
        if zero and t not in NUMS:
            err(e, f"0-padding is for numbers, but this is {tstr(t)}")
        if width:
            fc = fill or " "
            if len(fc.encode()) != 1:
                err(e, "the fill character must be a single ASCII character")
            al = align or (">" if t in NUMS else "<")
            s = f"bt_pad({s}, {int(width)}, '{al}', '\\{ord(fc):03o}', {'true' if zero and not align else 'false'})"
        return s

    def fstring(self, n):
        cs = []
        for kind, v, spec in n.parts:
            if kind == "lit":
                if v:
                    lit, ln = c_str_lit(v)
                    cs.append(f"((bt_str){{{lit}, {ln}}})")
            else:
                cs.append(self.format_value(v, spec))
        if not cs:
            return '((bt_str){"", 0})', "str"
        if len(cs) == 1:
            return cs[0], "str"
        return self.str_cat(cs), "str"

    # ------------------------------------------------------------- expressions
    def int_lit(self, n, v, exp):
        if exp in FLOATS:
            return (f"{float(v)!r}" + ("f" if exp == "f32" else "")), exp
        if exp in INTS:
            lo, hi = INT_RANGE[exp]
            if not lo <= v <= hi:
                err(n, f"literal {v} does not fit in {exp} (range {lo}..{hi})")
            if exp == "i64":
                return (f"{v}LL" if v != -2**63 else "INT64_MIN"), exp
            if exp == "u64":
                return f"{v}ULL", exp
            return f"(({PRIM_C[exp]}){v})", exp
        if v > 2**63 - 1:
            if v > 2**64 - 1:
                err(n, "integer literal is too large")
            return f"{v}ULL", "u64"
        return f"{v}LL", "ilit"

    def expr(self, n, exp=None):
        k = n.kind
        if k == "raw":          # C code produced by a loop optimization
            return n.code, n.ty
        if k == "spawn":
            return self.spawn_expr(n)
        if k == "int":
            return self.int_lit(n, n.value, exp)
        if k == "char":
            if exp in INTS:
                return self.int_lit(n, n.value, exp)
            return f"((uint8_t){n.value})", "u8"
        if k == "float":
            r = repr(float(n.value))
            if r in ("inf", "nan"):
                err(n, "float literal out of range")
            if exp == "f32":
                return r + "f", "f32"
            if exp == "f64":
                return r, "f64"
            return r, "flit"
        if k == "bool":
            return ("true" if n.value else "false"), "bool"
        if k == "str":
            lit, ln = c_str_lit(n.value)
            return f"((bt_str){{{lit}, {ln}}})", "str"
        if k == "name":
            v = self.lookup(n.name)
            if v is not None:
                if v.red:
                    err(n, f"'{n.name}' is a reduction in this par for: it can only be updated with "
                           f"'{n.name} += ...' (its total is ready after the loop)")
                return v.c, v.ty
            if n.name in self.consts:
                return self.const_expr(self.consts[n.name], exp)
            if n.name in self.funcs:
                err(n, f"'{n.name}' is a function; call it with {n.name}(...)")
            err(n, f"unknown variable '{n.name}'")
        if k == "un":
            return self.unary(n, exp)
        if k == "bin":
            return self.binary(n, exp)
        if k == "cast":
            return self.cast(n)
        if k == "call":
            return self.call(n, exp)
        if k == "index":
            bc, bt = self.expr(n.base)
            if self.is_packed(n.base):
                ic = self.coerce(n.idx, "i64", "array index")
                if self.checked and id(n) not in self.unchecked:
                    return f"bt_bits_at({bc}, {ic}, {n.line})", "bool"
                return f"bt_bits_get({bc}, {ic})", "bool"
            if is_arr(bt):
                return self.arr_index(n, bc, bt), bt[1]
            if bt == "str":
                ic = self.coerce(n.idx, "i64", "string index")
                if self.checked:
                    sv = self.tmp("s")
                    return (f"({{ bt_str {sv} = {bc}; (uint8_t){sv}.ptr[bt_chk({ic}, {sv}.len, {n.line})]; }})",
                            "u8")
                return f"((uint8_t)({bc}).ptr[{ic}])", "u8"
            if is_map(bt):
                if self.map_hits and n.base.kind == "name" and n.idx.kind == "name":
                    mv, kv = self.lookup(n.base.name), self.lookup(n.idx.name)
                    for hm, hk, f in self.map_hits:
                        if hm is mv and hk is kv:
                            return f"({mv.c}->e[{f}].v)", bt[2]
                kc = self.coerce(n.idx, bt[1], "map key")
                return f"bt_{self.mangle(bt)}_get({bc}, {kc})", bt[2]
            err(n, f"cannot index into {tstr(bt)}")
        if k == "field":
            if n.base.kind == "name" and n.base.name in self.enums and self.lookup(n.base.name) is None:
                return self.enum_value(n, n.base.name, n.name, None)
            bc, bt = self.expr(n.base)
            return self.field_access(n, bc, bt)
        if k == "ifx":
            return self.if_expr(n, exp)
        if k == "blockx":
            saved = (self.body, self.ind)
            self.body, self.ind = [], 0
            self.push()
            self.block_stmts(n.stmts)
            c, t = self.expr(n.value, exp)
            self.pop()
            lines = " ".join(x.strip() for x in self.body)
            self.body, self.ind = saved
            return f"({{ {lines} {c}; }})", t
        if k == "matchx":
            return self.match_expr(n, exp)
        if k == "fstr":
            return self.fstring(n)
        if k == "struct_lit":
            if n.name not in self.structs:
                err(n, f"unknown struct '{n.name}'")
            fields = dict(self.structs[n.name])
            given, parts = set(), []
            for fname, fe, ftok in n.fields:
                if fname not in fields:
                    err(ftok, f"struct {n.name} has no field '{fname}'")
                if fname in given:
                    err(ftok, f"field '{fname}' given twice")
                given.add(fname)
                parts.append(f".{fname} = {self.coerce(fe, fields[fname], f'field {fname}')}")
            for fname, ft in self.structs[n.name]:
                if fname not in given and (is_arr(ft) or is_map(ft) or ft == "str" or ft in self.structs):
                    parts.append(f".{fname} = {self.zero_value(ft)}")
            return f"(({self.ctype(n.name)}){{{', '.join(parts) if parts else '0'}}})", n.name
        if k == "arr_lit":
            et = exp[1] if is_arr(exp) else None
            if not n.elems:
                if et is None:
                    return "NULL", "earr"
                self.register(exp)
                return f"bt_{self.mangle(exp)}_new(0)", exp
            cs = []
            if et is None:
                _, t0 = self.expr(n.elems[0])
                et = self.concrete(t0)
                for e in n.elems[1:]:
                    _, te = self.expr(e)
                    if t0 == "ilit" and te == "flit":
                        et = "f64"
            for e in n.elems:
                cs.append(self.coerce(e, et, "array element"))
            at = ("arr", et)
            self.register(at)
            return f"bt_{self.mangle(at)}_from({len(cs)}, ({self.ctype(et)}[]){{{', '.join(cs)}}})", at
        if k == "arr_fill":
            et = exp[1] if is_arr(exp) else None
            if et is None:
                _, et = self.expr(n.value)
                et = self.concrete(et)
            if et in ("void", "earr", "emap"):
                err(n.value, "cannot infer the element type")
            vc = self.coerce(n.value, et, "fill value")
            cc = self.coerce(n.count, "i64", "array length")
            at = ("arr", et)
            self.register(at)
            if n.value.kind in ("int", "float", "bool") and not n.value.value:
                return f"bt_{self.mangle(at)}_new({cc})", at
            a, i = self.tmp("a"), self.tmp("i")
            if n.value.kind in ("int", "float", "bool", "str", "char", "name"):
                v = self.tmp("v")
                return (f"({{ {self.ctype(at)} {a} = bt_{self.mangle(at)}_new({cc}); {self.ctype(et)} {v} = {vc}; "
                        f"for (int64_t {i} = 0; {i} < {a}->len; {i}++) {a}->data[{i}] = {v}; {a}; }})"), at
            # complex expressions (e.g. nested arrays) are evaluated once per element
            return (f"({{ {self.ctype(at)} {a} = bt_{self.mangle(at)}_new({cc}); "
                    f"for (int64_t {i} = 0; {i} < {a}->len; {i}++) {a}->data[{i}] = {vc}; {a}; }})"), at
        if k == "map_lit":
            if is_map(exp):
                mt = exp
            elif not n.pairs:
                return "NULL", "emap"
            else:
                _, kt = self.expr(n.pairs[0][0])
                _, vt = self.expr(n.pairs[0][1])
                mt = ("map", self.concrete(kt), self.concrete(vt))
                self.resolve_type(mt, n)
            self.register(mt)
            if not n.pairs:
                return f"bt_{self.mangle(mt)}_new()", mt
            m = self.tmp("m")
            parts = [f"{self.ctype(mt)} {m} = bt_{self.mangle(mt)}_new();"]
            for kn, vn in n.pairs:
                kc = self.coerce(kn, mt[1], "map key")
                vc = self.coerce(vn, mt[2], "map value")
                parts.append(f"*bt_{self.mangle(mt)}_slot({m}, {kc}) = {vc};")
            return f"({{ {' '.join(parts)} {m}; }})", mt
        err(n, f"unexpected expression {k}")

    def unary(self, n, exp):
        if n.op == "-":
            if n.e.kind == "int":
                if exp in INTS or exp in FLOATS:
                    return self.int_lit(n, -n.e.value, exp)
                c, t = self.int_lit(n, -n.e.value, None)
                return c, t
            c, t = self.expr(n.e, exp)
            if t not in NUMS and t not in ("ilit", "flit"):
                err(n, f"cannot negate {tstr(t)}")
            if t in ("u8", "u16", "u32", "u64"):
                err(n, f"cannot negate unsigned {t}")
            if t in NARROW:
                return f"(({self.ctype(t)})(-{c}))", t
            return f"(-{c})", t
        c, t = self.expr(n.e, exp)
        if n.op == "!":
            if t == "bool":
                return f"(!{c})", t
            if t in INTS or t == "ilit":
                return (f"(({self.ctype(t)})~{c})" if t in NARROW else f"(~{c})"), t
            err(n, f"'!' needs a bool or integer, found {tstr(t)}")
        if t in INTS or t == "ilit":
            return (f"(({self.ctype(t)})~{c})" if t in NARROW else f"(~{c})"), t
        err(n, f"'~' needs an integer, found {tstr(t)}")

    def unify(self, n, lc, lt, rc, rt):
        """Make both operands the same type, re-typing untyped literals."""
        if lt == rt:
            return lc, rc, lt
        if lt in ("ilit", "flit") and (rt in NUMS):
            if lt == "flit" and rt in INTS:
                err(n, f"cannot mix a float literal with {rt}; use 'as' to convert")
            lc, lt = self.expr(n.l, rt)
            return lc, rc, rt
        if rt in ("ilit", "flit") and (lt in NUMS):
            if rt == "flit" and lt in INTS:
                err(n, f"cannot mix {lt} with a float literal; use 'as' to convert")
            rc, rt = self.expr(n.r, lt)
            return lc, rc, lt
        if {lt, rt} == {"ilit", "flit"}:
            return lc, rc, "flit"
        if lt == "earr" and is_arr(rt):
            return f"bt_{self.mangle(rt)}_new(0)", rc, rt
        if rt == "earr" and is_arr(lt):
            return lc, f"bt_{self.mangle(lt)}_new(0)", lt
        err(n, f"type mismatch in '{n.op}': {tstr(lt)} and {tstr(rt)} (use 'as' to convert)")

    def binary(self, n, exp):
        op = n.op
        if op in ("&&", "||"):
            lc = self.coerce(n.l, "bool", f"left side of '{op}'")
            rc = self.coerce(n.r, "bool", f"right side of '{op}'")
            return f"({lc} {op} {rc})", "bool"
        if op in ("<<", ">>"):
            lc, lt = self.expr(n.l, exp if exp in INTS else None)
            rc, rt = self.expr(n.r)
            if lt not in INTS and lt != "ilit":
                err(n, f"'{op}' needs an integer on the left, found {tstr(lt)}")
            if rt not in INTS and rt != "ilit":
                err(n, f"shift amount must be an integer, found {tstr(rt)}")
            res = f"({lc} {op} {rc})"
            return (f"(({self.ctype(lt)}){res})" if lt in NARROW else res), lt
        sub_exp = exp if (op in ("+", "-", "*", "/", "%", "&", "|", "^") and exp in NUMS) else None
        lc, lt = self.expr(n.l, sub_exp)
        rc, rt = self.expr(n.r, sub_exp)
        lc, rc, t = self.unify(n, lc, lt, rc, rt)
        if op in ("==", "!=", "<", "<=", ">", ">="):
            if t == "str":
                if op in ("==", "!="):
                    return f"({'' if op == '==' else '!'}bt_str_eq({lc}, {rc}))", "bool"
                return f"(bt_str_cmp({lc}, {rc}) {op} 0)", "bool"
            if t == "bool" and op in ("==", "!="):
                return f"({lc} {op} {rc})", "bool"
            if self.is_enum(t) and op in ("==", "!="):
                if any(types for _, types in self.enums[t]):
                    err(n, f"enum {t} has variants that hold values; compare it with match instead of '{op}'")
                return f"(({lc}).tag {op} ({rc}).tag)", "bool"
            if t not in NUMS and t not in ("ilit", "flit"):
                err(n, f"cannot compare {tstr(t)} with '{op}'")
            return f"({lc} {op} {rc})", "bool"
        if op == "+" and t == "str":
            return self.str_cat([lc, rc]), "str"
        if t not in NUMS and t not in ("ilit", "flit"):
            err(n, f"'{op}' cannot be used on {tstr(t)}")
        if op in ("%", "&", "|", "^") and t not in INTS and t != "ilit":
            if op == "%" and t in FLOATS | {"flit"}:
                return f"fmod({lc}, {rc})", t
            err(n, f"'{op}' needs integers, found {tstr(t)}")
        if op in ("/", "%") and (t in INTS or t == "ilit"):
            if n.r.kind == "int" and n.r.value == 0:
                err(n, "division by zero")
            if self.checked and n.r.kind != "int":
                rc = f"(({self.ctype(t)})bt_divchk({rc}, {n.line}))"
        res = f"({lc} {op} {rc})"
        if t in NARROW:
            res = f"(({self.ctype(t)}){res})"
        return res, t

    def cast(self, n):
        target = self.resolve_type(n.ty, n)
        c, t = self.expr(n.e)
        t = self.concrete(t)
        if t == target:
            return c, t
        if target in NUMS and (t in NUMS or t == "bool"):
            return f"(({self.ctype(target)}){c})", target
        if target == "bool" and t in INTS:
            return f"({c} != 0)", "bool"
        err(n, f"cannot cast {tstr(t)} to {tstr(target)}")

    # ------------------------------------------------------------- calls
    def call(self, n, exp):
        name, args = n.name, n.args
        if getattr(n, "method", False) and args[0].kind == "name" and args[0].name in self.enums and \
                self.lookup(args[0].name) is None:
            return self.enum_value(n, args[0].name, name, args[1:])
        if self.lookup(name) is not None and not getattr(n, "method", False):
            err(n, f"'{name}' is a variable, not a function")
        if name in self.funcs or name in self.externs:
            params, ret, d = self.funcs.get(name) or self.externs[name]
            if len(args) != len(params):
                err(n, f"'{name}' takes {len(params)} argument(s) but {len(args)} were given")
            cs = [self.coerce(a, pt, f"argument '{pn}' of {name}") for a, (pn, pt, _) in zip(args, params)]
            cname = f"f_{name}" if name in self.funcs else name
            if name == getattr(self, "self_redirect", None):
                cname += "__r"
            return f"{cname}({', '.join(cs)})", ret
        b = self.builtin(n, name, args, exp)
        if b is not None:
            return b
        if getattr(n, "method", False):
            _, t = self.expr(args[0])
            err(n, f"no method or function '{name}' for {tstr(t)}")
        err(n, f"unknown function '{name}'")

    def spawn_expr(self, n):
        """spawn f(a, b): a record holding the arguments and the result, filled in here and handed to a new
        thread that calls f. The thread handle is a pointer to the record."""
        c = n.call
        name = c.name
        if name not in self.funcs or self.lookup(name) is not None:
            err(n, f"spawn runs one of your own functions on a new thread, and '{name}' isn't one")
        params, ret, d = self.funcs[name]
        if len(c.args) != len(params):
            err(c, f"'{name}' takes {len(params)} argument(s) but {len(c.args)} were given")
        cs = [self.coerce(a, pt, f"argument '{pn}' of {name}") for a, (pn, pt, _) in zip(c.args, params)]
        S = f"bt_spawn{len(self.spawn_fns)}"
        fields = " ".join(f"{self.ctype(pt)} a{i};" for i, (_, pt, _) in enumerate(params))
        if ret != "void":
            fields += f" {self.ctype(ret)} ret;"
        call = f"f_{name}({', '.join(f's->a{i}' for i in range(len(params)))})"
        body = f"s->ret = {call};" if ret != "void" else f"{call};"
        self.spawn_fns.append(f"typedef struct {{ bt_thread_s h; {fields} }} {S};\n"
                              f"static void {S}_run(bt_thread_s *h) {{ {S} *s = ({S} *)h; {body} }}")
        tt = ("thread", ret)
        self.register(tt)
        v = self.tmp("sp")
        sets = " ".join(f"{v}->a{i} = {cc};" for i, cc in enumerate(cs))
        if ret != "void":
            sets += f" {v}->h.ret = &{v}->ret;"
        return (f"({{ {S} *{v} = bt_gc_zalloc(sizeof *{v}, 0); {sets} bt_thread_start(&{v}->h, {S}_run, {n.line}); "
                f"(bt_{self.mangle(tt)})&{v}->h; }})"), tt

    def thread_builtin(self, n, name, args, exp):
        """Threads, channels, mutexes and the garbage collector (see docs/reference.md#threads)."""
        L = n.line
        if name == "join" and len(args) == 1:
            c, t = self.expr(args[0])
            if not is_thread(t):
                err(n, f"join() waits for a thread, found {tstr(t)} (to join strings: join(parts, sep))")
            if t[1] == "void":
                return f"bt_thread_join({c}, {L})", "void"
            tv = self.tmp("t")
            return (f"({{ bt_thread_s *{tv} = {c}; bt_thread_join({tv}, {L}); *({self.ctype(t[1])} *){tv}->ret; }})",
                    t[1])
        if name == "is_done":
            self.argc(n, args, 1)
            c, t = self.expr(args[0])
            if not is_thread(t):
                err(n, f"is_done() needs a thread, found {tstr(t)}")
            return f"bt_thread_done({c})", "bool"
        if name == "channel":
            if len(args) > 1:
                err(n, "channel() takes an optional capacity: channel() or channel(100)")
            if not is_chan(exp):
                err(n, "channel() needs to know what the channel carries: let c: chan[i64] = channel()")
            cap = self.coerce(args[0], "i64", "channel capacity") if args else "0"
            return (f"((bt_{self.mangle(exp)})bt_chan_new(sizeof({self.ctype(exp[1])}), {cap}, "
                    f"{int(not self.has_ptr(exp[1]))}))"), exp
        if name in ("send", "recv", "close", "ready"):
            self.argc(n, args, {"send": 2, "recv": 1, "close": 1, "ready": 2}[name])
            c, t = self.expr(args[0])
            if not is_chan(t):
                err(n, f"{name}() needs a channel, found {tstr(t)}")
            m = self.mangle(t)
            if name == "send":
                return f"bt_{m}_send({c}, {self.coerce(args[1], t[1], 'sent value')}, {L})", "void"
            if name == "recv":
                return f"bt_{m}_recv({c}, {L})", t[1]
            if name == "close":
                return f"bt_chan_close({c}, {L})", "void"
            return f"bt_chan_ready({c}, {self.coerce(args[1], 'i64', 'ready timeout')}, {L})", "bool"
        if name == "mutex":
            self.argc(n, args, 0)
            return "bt_mtx_new()", "mutex"
        if name in ("lock", "unlock"):
            self.argc(n, args, 1)
            return f"bt_mtx_{name}({self.coerce(args[0], 'mutex', name)}, {L})", "void"
        if name == "gc":
            self.argc(n, args, 0)
            return "bt_gc_collect(1)", "void"
        if name == "heap_size":
            self.argc(n, args, 0)
            return "bt_gc_heap_size()", "i64"
        return None

    def argc(self, n, args, k):
        if len(args) != k:
            err(n, f"'{n.name}' takes {k} argument(s) but {len(args)} were given")

    def builtin(self, n, name, args, exp):
        L = n.line
        r = self.thread_builtin(n, name, args, exp)
        if r is not None:
            return r
        if name in ("print", "println"):
            parts = []
            for a in args:
                c, t = self.expr(a)
                parts.append(self.print_call(a, c, self.concrete(t)))
            if name == "println":
                parts.append("bt_putc('\\n')")
            return f"(bt_out_lock(), {', '.join(parts + ['bt_out_unlock()', '(void)0'])})", "void"
        if name == "eprintln":
            parts = []
            for a in args:
                c = self.coerce(a, "str", "eprintln argument")
                parts.append(f"fprintf(stderr, \"%.*s\", (int)({c}).len, ({c}).ptr)")
            parts.append("fputc('\\n', stderr)")
            return f"(fflush(stdout), {', '.join(parts)}, (void)0)", "void"
        if name == "len":
            self.argc(n, args, 1)
            c, t = self.expr(args[0])
            if is_arr(t) and args[0].kind == "name" and self.lookup(args[0].name).klen is not None:
                return f"((int64_t){self.lookup(args[0].name).klen})", "i64"
            if is_arr(t) or is_map(t):
                return f"({c})->len", "i64"
            if t == "str":
                return f"({c}).len", "i64"
            if is_chan(t):
                return f"bt_chan_len({c})", "i64"
            err(n, f"len() needs an array, map, str or channel, found {tstr(t)}")
        if name in ("push", "pop", "clear", "free", "reverse", "sort", "remove") and args:
            self.check_shared_mutation(args[0], f"{name}()")
        if name == "push":
            self.argc(n, args, 2)
            c, t = self.expr(args[0])
            if not is_arr(t):
                err(n, f"push() needs an array, found {tstr(t)}")
            v = self.coerce(args[1], t[1], "pushed value")
            return f"bt_{self.mangle(t)}_push({c}, {v})", "void"
        if name in ("pop", "copy", "clear", "free", "reverse", "sort", "last"):
            self.argc(n, args, 1)
            c, t = self.expr(args[0])
            if name == "free" and is_map(t):
                return f"bt_{self.mangle(t)}_free({c})", "void"
            if not is_arr(t):
                err(n, f"{name}() needs an array, found {tstr(t)}")
            m = self.mangle(t)
            if name == "pop":
                return f"bt_{m}_pop({c}, {L})", t[1]
            if name == "last":
                return f"bt_{m}_last({c}, {L})", t[1]
            if name == "copy":
                return f"bt_{m}_copy({c})", t
            if name == "clear":
                return f"(({c})->len = 0, (void)0)", "void"
            if name == "free":
                return f"bt_{m}_free({c})", "void"
            if name == "reverse":
                return f"bt_{m}_reverse({c})", "void"
            if name == "sort":
                if t[1] not in NUMS and t[1] != "str":
                    err(n, f"sort() works on arrays of numbers or strings, not {tstr(t)}")
                self.sort_types.add(t)
                return f"bt_{m}_sort({c})", "void"
        if name in ("has", "remove"):
            self.argc(n, args, 2)
            c, t = self.expr(args[0])
            if not is_map(t):
                err(n, f"{name}() needs a map, found {tstr(t)}")
            kc = self.coerce(args[1], t[1], "map key")
            return f"bt_{self.mangle(t)}_{'has' if name == 'has' else 'del'}({c}, {kc})", "bool"
        if name in ("keys", "values"):
            self.argc(n, args, 1)
            c, t = self.expr(args[0])
            if not is_map(t):
                err(n, f"{name}() needs a map, found {tstr(t)}")
            rt = ("arr", t[1] if name == "keys" else t[2])
            self.register(rt)
            return f"bt_{self.mangle(t)}_{name}({c})", rt
        if name in MATH1:
            self.argc(n, args, 1)
            c, t = self.expr(args[0], "f64")
            if t == "f32":
                return f"{name}f({c})", "f32"
            if not self.assignable(t, "f64"):
                err(n, f"{name}() needs a float, found {tstr(t)} (convert with 'as f64')")
            return f"{name}({c})", "f64"
        if name in ("pow", "atan2", "hypot"):
            self.argc(n, args, 2)
            a = self.coerce(args[0], "f64", f"{name} argument")
            b = self.coerce(args[1], "f64", f"{name} argument")
            return f"{name}({a}, {b})", "f64"
        if name == "abs":
            self.argc(n, args, 1)
            c, t = self.expr(args[0], exp if exp in NUMS else None)
            t = self.concrete(t)
            if t in FLOATS:
                return f"fabs{'f' if t == 'f32' else ''}({c})", t
            if t in SIGNED:
                tv = self.tmp("x")
                return f"({{ {self.ctype(t)} {tv} = {c}; ({self.ctype(t)})({tv} < 0 ? -{tv} : {tv}); }})", t
            if t in INTS:
                return c, t
            err(n, f"abs() needs a number, found {tstr(t)}")
        if name in ("min", "max"):
            self.argc(n, args, 2)
            ac, at = self.expr(args[0], exp if exp in NUMS else None)
            bc, bt = self.expr(args[1], exp if exp in NUMS else None)
            fake = N("bin", n, op=name, l=args[0], r=args[1])
            ac, bc, t = self.unify(fake, ac, at, bc, bt)
            if t not in NUMS and t not in ("ilit", "flit"):
                err(n, f"{name}() needs numbers, found {tstr(t)}")
            x, y = self.tmp("x"), self.tmp("y")
            ct = self.ctype(t)
            cmp = "<" if name == "min" else ">"
            return f"({{ {ct} {x} = {ac}; {ct} {y} = {bc}; {x} {cmp} {y} ? {x} : {y}; }})", t
        if name == "to_str":
            self.argc(n, args, 1)
            c, t = self.expr(args[0])
            return self.to_str_code(n, c, t), "str"
        if name in ("parse_i64", "parse_f64"):
            self.argc(n, args, 1)
            c = self.coerce(args[0], "str", f"{name} argument")
            return f"bt_{name}({c}, {L})", "i64" if name == "parse_i64" else "f64"
        if name == "substr":
            self.argc(n, args, 3)
            s = self.coerce(args[0], "str", "substr string")
            a = self.coerce(args[1], "i64", "substr start")
            b = self.coerce(args[2], "i64", "substr end")
            return f"bt_substr({s}, {a}, {b}, {L})", "str"
        if name in ("find",):
            self.argc(n, args, 2)
            s = self.coerce(args[0], "str", "find string")
            p = self.coerce(args[1], "str", "find pattern")
            return f"bt_str_find({s}, {p})", "i64"
        if name in ("starts_with", "ends_with"):
            self.argc(n, args, 2)
            s = self.coerce(args[0], "str", name)
            p = self.coerce(args[1], "str", name)
            return f"bt_{name}({s}, {p})", "bool"
        if name in ("trim", "upper", "lower"):
            self.argc(n, args, 1)
            return f"bt_{name}({self.coerce(args[0], 'str', name)})", "str"
        if name == "repeat":
            self.argc(n, args, 2)
            return (f"bt_repeat({self.coerce(args[0], 'str', name)}, {self.coerce(args[1], 'i64', name)})",
                    "str")
        if name == "split":
            self.argc(n, args, 2)
            s = self.coerce(args[0], "str", "split string")
            sep = self.coerce(args[1], "str", "split separator")
            at = ("arr", "str")
            self.register(at)
            self.need_split = True
            return f"bt_split({s}, {sep}, {L})", at
        if name == "join":
            self.argc(n, args, 2)
            at = ("arr", "str")
            self.register(at)
            a = self.coerce(args[0], at, "join array")
            sep = self.coerce(args[1], "str", "join separator")
            self.need_join = True
            return f"bt_join({a}, {sep})", "str"
        if name == "chr":
            self.argc(n, args, 1)
            c, t = self.expr(args[0], "u8")
            if self.concrete(t) not in INTS:
                err(n, "chr() needs an integer byte value")
            return f"bt_chr({c})", "str"
        if name == "read_line":
            self.argc(n, args, 0)
            return "bt_read_line()", "str"
        if name == "eof":
            self.argc(n, args, 0)
            return "bt_eof_flag", "bool"
        if name == "read_file":
            self.argc(n, args, 1)
            return f"bt_read_file({self.coerce(args[0], 'str', name)}, {L})", "str"
        if name == "write_file":
            self.argc(n, args, 2)
            return (f"bt_write_file({self.coerce(args[0], 'str', name)}, {self.coerce(args[1], 'str', name)}, {L})",
                    "void")
        if name == "args":
            self.argc(n, args, 0)
            at = ("arr", "str")
            self.register(at)
            self.need_args = True
            return "bt_args()", at
        if name == "threads":
            self.argc(n, args, 0)
            return "((int64_t)bt_par_threads())", "i64"
        if name == "clock_ns":
            self.argc(n, args, 0)
            return "bt_clock_ns()", "i64"
        # ---- operating system and network (see docs/reference.md#system-and-network)
        simple = {   # name: (C function, parameter types, return type)
            "time_unix": ("bt_time_unix", [], "i64"),
            "os_name": ("bt_os_name", [], "str"),
            "sleep_ms": ("bt_sleep_ms", ["i64"], "void"),
            "getenv": ("bt_getenv", ["str"], "str"),
            "file_exists": ("bt_file_exists", ["str"], "bool"),
            "remove_file": ("bt_remove_file", ["str"], "bool"),
            "shell": ("bt_shell", ["str"], "i64"),
            "shell_output": ("bt_shell_output", ["str"], "str"),
            "tcp_connect": ("bt_tcp_connect", ["str", "i64"], "i64"),
            "tcp_listen": ("bt_tcp_listen", ["i64"], "i64"),
            "tcp_accept": ("bt_tcp_accept", ["i64"], "i64"),
            "tcp_send": ("bt_tcp_send", ["i64", "str"], "i64"),
            "tcp_recv": ("bt_tcp_recv", ["i64", "i64"], "str"),
            "tcp_close": ("bt_tcp_close", ["i64"], "void"),
            "tcp_wait": ("bt_tcp_wait", ["i64", "i64"], "bool"),
            "tls_connect": ("bt_tls_connect", ["str", "i64"], "i64"),
            "tls_available": ("bt_tls_available", [], "bool"),
            "ws_connect": ("bt_ws_connect", ["str"], "i64"),
            "ws_accept": ("bt_ws_accept", ["i64", "str"], "i64"),
            "ws_send": ("bt_ws_send", ["i64", "str"], "bool"),
            "ws_recv": ("bt_ws_recv", ["i64", "i64"], "str"),
            "ws_is_open": ("bt_ws_is_open", ["i64"], "bool"),
            "ws_close": ("bt_ws_close", ["i64"], "void"),
            "ws_close_code": ("bt_ws_close_code", ["i64"], "i64"),
        }
        if name in simple:
            cfn, pts, rt = simple[name]
            self.argc(n, args, len(pts))
            cargs = ", ".join(self.coerce(a, t, f"{name} argument") for a, t in zip(args, pts))
            return f"{cfn}({cargs})", rt
        if name == "rand":
            self.argc(n, args, 0)
            return "bt_rand()", "u64"
        if name == "rand_f64":
            self.argc(n, args, 0)
            return "bt_rand_f64()", "f64"
        if name == "rand_int":
            self.argc(n, args, 2)
            a = self.coerce(args[0], "i64", "rand_int low")
            b = self.coerce(args[1], "i64", "rand_int high")
            x = self.tmp("lo")
            return f"({{ int64_t {x} = {a}; {x} + (int64_t)(bt_rand() % (uint64_t)(({b}) - {x})); }})", "i64"
        if name == "seed":
            self.argc(n, args, 1)
            return f"bt_seed({self.coerce(args[0], 'u64', 'seed')})", "void"
        if name == "assert":
            if len(args) not in (1, 2):
                err(n, "assert takes a condition and an optional message")
            c = self.coerce(args[0], "bool", "assert condition")
            if len(args) == 2:
                m = self.coerce(args[1], "str", "assert message")
                return f"(__builtin_expect(!({c}), 0) ? bt_panic_str({m}, {L}) : (void)0)", "void"
            return f"(__builtin_expect(!({c}), 0) ? bt_panic_at(\"assertion failed\", {L}) : (void)0)", "void"
        if name == "panic":
            self.argc(n, args, 1)
            return f"bt_panic_str({self.coerce(args[0], 'str', 'panic message')}, {L})", "void"
        if name == "exit":
            self.argc(n, args, 1)
            return f"(fflush(stdout), exit((int){self.coerce(args[0], 'i64', 'exit code')}))", "void"
        return None

    def print_call(self, node, c, t):
        if t in SIGNED:
            return f"bt_pi({c})"
        if t in INTS:
            return f"bt_pu({c})"
        if t == "f64":
            return f"bt_pf64({c})"
        if t == "f32":
            return f"bt_pf32({c})"
        if t == "bool":
            return f"bt_pb({c})"
        if t == "str":
            return f"bt_ps({c})"
        if is_arr(t) or is_map(t) or t in self.structs or self.is_enum(t):
            self.need_print(t)
            return f"bt_print_{self.mangle(t)}({c})"
        err(node, f"cannot print {tstr(t)}")

    # ------------------------------------------------------------- output
    def assemble(self, fn_code):
        with open(os.path.join(HERE, "runtime.h"), encoding="utf-8") as f:
            out = [f.read(), "\n/* ===== generated types ===== */"]
        if self.need_args or self.need_split or \
                self.need_join:
            self.register(("arr", "str"))
        for name in list(self.structs) + list(self.enums):
            out.append(f"typedef struct bt_S_{name} bt_S_{name};")
        for t in self.gen_types:
            m = self.mangle(t)
            if is_chan(t) or is_thread(t):
                out.append(f"typedef struct bt_{t[0]}_s *bt_{m};")
            else:
                out.append(f"typedef struct bt_{m}_s *bt_{m};")
        for t in self.gen_types:
            m = self.mangle(t)
            if is_chan(t) or is_thread(t):
                continue
            if is_arr(t):
                out.append(f"struct bt_{m}_s {{ {self.ctype(t[1])} *data; int64_t len, cap; }};")
            else:
                out.append(f"typedef struct bt_{m}_e bt_{m}_e;")
                out.append(f"struct bt_{m}_s {{ bt_{m}_e *e; uint8_t *ctrl; int64_t cap, len, used; }};")
        # structs in dependency order (by-value members must be complete)
        done, visiting = set(), set()

        def emit_struct(name):
            if name in done:
                return
            if name in visiting:
                if name in self.enums:
                    err(self.enum_nodes[name], f"enum {name} contains itself (hold it in an array instead, "
                                               f"e.g. Node([{name}]))")
                err(self.struct_nodes[name], f"struct {name} contains itself (use an array field instead)")
            visiting.add(name)
            members = ([ft for _, ft in self.structs[name]] if name in self.structs else
                       [ft for _, types in self.enums[name] for ft in types])
            for ft in members:
                if ft in self.structs or ft in self.enums:
                    emit_struct(ft)
            visiting.discard(name)
            done.add(name)
            if name in self.enums:
                us = []
                for vn, types in self.enums[name]:
                    if types:
                        fs = " ".join(f"{self.ctype(ft)} _{k};" for k, ft in enumerate(types))
                        us.append(f"struct {{ {fs} }} v_{vn};")
                union = f" union {{ {' '.join(us)} }} u;" if us else ""
                out.append(f"struct bt_S_{name} {{ int32_t tag;{union} }};")
                return
            fields = " ".join(f"{self.ctype(ft)} {fn};" for fn, ft in self.structs[name])
            out.append(f"struct bt_S_{name} {{ {fields or 'char _empty;'} }};")
        for name in list(self.structs) + list(self.enums):
            emit_struct(name)
        for t in self.print_types:
            out.append(f"static void bt_print_{self.mangle(t)}({self.ctype(t)} x);")
        for t in [t for t in self.gen_types if is_arr(t)] + [t for t in self.gen_types if is_map(t)]:
            out.append(self.container_helpers(t))
        if self.need_args:
            out.append("static bt_arr_str bt_args(void) { bt_arr_str a = bt_arr_str_new(bt_argc);"
                       " for (int i = 0; i < bt_argc; i++) a->data[i] = bt_cstr(bt_argv[i]); return a; }")
        if self.need_split:
            out.append("""static bt_arr_str bt_split(bt_str s, bt_str sep, int line) {
    if (sep.len == 0) bt_panic_at("split: empty separator", line);
    bt_arr_str a = bt_arr_str_new(0); int64_t start = 0;
    for (int64_t i = 0; i + sep.len <= s.len;) {
        if (memcmp(s.ptr + i, sep.ptr, (size_t)sep.len) == 0) {
            bt_arr_str_push(a, (bt_str){s.ptr + start, i - start}); i += sep.len; start = i;
        } else i++;
    }
    bt_arr_str_push(a, (bt_str){s.ptr + start, s.len - start});
    return a;
}""")
        if self.need_join:
            out.append("""static bt_str bt_join(bt_arr_str a, bt_str sep) {
    int64_t n = 0;
    for (int64_t i = 0; i < a->len; i++) n += a->data[i].len + (i ? sep.len : 0);
    char *p = bt_salloc((size_t)n); int64_t o = 0;
    for (int64_t i = 0; i < a->len; i++) {
        if (i) { memcpy(p + o, sep.ptr, (size_t)sep.len); o += sep.len; }
        memcpy(p + o, a->data[i].ptr, (size_t)a->data[i].len); o += a->data[i].len;
    }
    return (bt_str){p, n};
}""")
        for t in self.gen_types:
            if is_chan(t):
                m, et = self.mangle(t), self.ctype(t[1])
                out.append(f"""static inline void bt_{m}_send(bt_{m} c, {et} v, int line) {{ bt_chan_send(c, &v, line); }}
static inline {et} bt_{m}_recv(bt_{m} c, int line) {{
    {et} v; if (bt_chan_recv(c, &v, line)) return v;
    return {self.zero_value(t[1])};
}}""")
        for t in self.sort_types:
            out.append(self.sort_helper(t))
        for t in self.print_types:
            out.append(self.print_helper(t))
        out.append("\n/* ===== user code ===== */")
        for name, (params, ret, _) in self.externs.items():
            ps = ", ".join(self.ctype(pt) for _, pt, _ in params) or "void"
            out.append(f"extern {self.ctype(ret)} {name}({ps});")
        out.extend(self.protos)
        out.extend(self.par_fns)
        out.extend(self.spawn_fns)
        out.append("")
        out.extend(fn_code)
        if self.test:
            out.append(self.test_main())
            return "\n".join(out) + "\n"
        mr = self.funcs["main"][1]
        # The program runs in a function main calls, never inlined or tail-called, so its whole frame lies below
        # main's frame address: the top of the stack the collector scans. (main's own locals can sit above that
        # address, on Win64 with clang for example.)
        body = "return (int)f_main();" if mr != "void" else "f_main(); return 0;"
        out.append(f"__attribute__((noinline)) static int bt_entry(void) {{ {body} }}")
        out.append("int main(int argc, char **argv) { bt_gc_init(__builtin_frame_address(0)); bt_argc = argc; "
                   "bt_argv = argv; volatile int r = bt_entry(); return r; }")
        return "\n".join(out) + "\n"

    def test_main(self):
        """`bolt test`: run every test_ function in its own process, so a panic fails only that test.
        A test's output is captured and shown only if it fails."""
        names = ", ".join(f'"{t}"' for t in self.tests)
        fns = ", ".join(f"f_{t}" for t in self.tests)
        return f"""/* Each test runs in its own process. POSIX: fork. Windows: the program starts itself again with
   BOLT_TEST_ONE set to the test's index. Output is captured and shown only for failing tests. */
static void bt_report_test(const char *name, int ok, const char *buf, size_t len, int64_t t0, const char *why) {{
    printf("test %s ... %s (%.1f ms)\\n", name, ok ? "ok" : "FAILED", (bt_clock_ns() - t0) / 1e6);
    if (ok) return;
    size_t i = 0;
    while (i < len) {{
        size_t j = i; while (j < len && buf[j] != '\\n') j++;
        size_t k = j; if (k > i && buf[k - 1] == '\\r') k--;
        printf("    %.*s\\n", (int)(k - i), buf + i); i = j + 1;
    }}
    if (why[0]) printf("    (%s)\\n", why);
}}
static char *bt_slurp(FILE *f, size_t *len) {{
    char *buf = NULL, tmp[4096]; size_t cap = 0, r; *len = 0;
    while ((r = fread(tmp, 1, sizeof tmp, f)) > 0) {{
        if (*len + r > cap) {{ cap = (*len + r) * 2; buf = realloc(buf, cap); }}
        memcpy(buf + *len, tmp, r); *len += r;
    }}
    return buf;
}}
__attribute__((noinline)) static void bt_test_call(void (*f)(void)) {{ f(); __asm__ volatile("" ::: "memory"); }}
#if defined(_WIN32)
static int bt_run_test(int idx, const char *name, void (*fn)(void)) {{
    (void)fn;
    char exe[4096], num[32], cmd[4200], why[64] = "";
    GetModuleFileNameA(NULL, exe, sizeof exe);
    snprintf(num, sizeof num, "%d", idx);
    _putenv_s("BOLT_TEST_ONE", num); SetEnvironmentVariableA("BOLT_TEST_ONE", num);
    snprintf(cmd, sizeof cmd, "\\"\\"%s\\" 2>&1\\"", exe);
    fflush(stdout); fflush(stderr);
    int64_t t0 = bt_clock_ns();
    FILE *p = _popen(cmd, "rb");
    if (!p) {{ perror("_popen"); exit(2); }}
    size_t len; char *buf = bt_slurp(p, &len);
    int st = _pclose(p);
    _putenv_s("BOLT_TEST_ONE", ""); SetEnvironmentVariableA("BOLT_TEST_ONE", NULL);
    if (st != 0 && st != 101) snprintf(why, sizeof why, "exited with code %d", st);
    bt_report_test(name, st == 0, buf, len, t0, why);
    free(buf);
    return st == 0;
}}
#else
static int bt_run_test(int idx, const char *name, void (*fn)(void)) {{
    (void)idx;
    int fd[2];
    if (pipe(fd)) {{ perror("pipe"); exit(2); }}
    fflush(stdout); fflush(stderr);
    int64_t t0 = bt_clock_ns();
    pid_t pid = fork();
    if (pid < 0) {{ perror("fork"); exit(2); }}
    if (pid == 0) {{
        close(fd[0]); dup2(fd[1], 1); dup2(fd[1], 2); close(fd[1]);
        bt_test_call(fn); fflush(stdout); _exit(0);
    }}
    close(fd[1]);
    FILE *f = fdopen(fd[0], "rb");
    size_t len; char *buf = bt_slurp(f, &len);
    fclose(f);
    int st = 0; waitpid(pid, &st, 0);
    int ok = WIFEXITED(st) && WEXITSTATUS(st) == 0;
    char why[64] = "";
    if (WIFSIGNALED(st)) snprintf(why, sizeof why, "crashed: signal %d", WTERMSIG(st));
    else if (!ok && WEXITSTATUS(st) != 101) snprintf(why, sizeof why, "exited with code %d", WEXITSTATUS(st));
    bt_report_test(name, ok, buf, len, t0, why);
    free(buf);
    return ok;
}}
#endif
int main(int argc, char **argv) {{
    bt_gc_init(__builtin_frame_address(0));
    bt_argc = argc; bt_argv = argv;
    static const char *names[] = {{ {names} }};
    static void (*fns[])(void) = {{ {fns} }};
    int n = {len(self.tests)}, run = 0, passed = 0;
#if defined(_WIN32)
    const char *one = getenv("BOLT_TEST_ONE");
    if (one && *one) {{ int i = atoi(one); if (i >= 0 && i < n) bt_test_call(fns[i]); fflush(stdout); return 0; }}
#endif
    for (int i = 0; i < n; i++) run += argc < 2 || strstr(names[i], argv[1]) != NULL;
    printf("running %d test%s\\n", run, run == 1 ? "" : "s");
    for (int i = 0; i < n; i++)
        if (argc < 2 || strstr(names[i], argv[1])) passed += bt_run_test(i, names[i], fns[i]);
    printf("\\n%d passed, %d failed\\n", passed, run - passed);
    return passed == run ? 0 : 1;
}}"""

    @staticmethod
    def bits_helpers():
        """[bool] arrays the compiler proved safe to pack keep the bt_arr_bool header, but `data` holds bits."""
        return """
static bt_arr_bool bt_bits_new(int64_t n, bool v) {
    if (n < 0) bt_panic_at("array length is negative", 0);
    bt_arr_bool a = bt_gc_alloc(sizeof *a, 0); a->data = NULL; a->len = a->cap = n;
    size_t w = ((size_t)n + 63) >> 6;
    uint64_t *d = bt_gc_zalloc((w ? w : 1) * sizeof(uint64_t), 1);
    if (v) memset(d, 0xff, w * sizeof(uint64_t));
    a->data = (bool *)d; return a;
}
static inline bool bt_bits_get(bt_arr_bool a, int64_t i) {
    return (((const uint64_t *)a->data)[(uint64_t)i >> 6] >> (i & 63)) & 1;
}
static inline void bt_bits_set(bt_arr_bool a, int64_t i, bool v) {
    uint64_t *w = (uint64_t *)a->data + ((uint64_t)i >> 6);
    *w = (*w & ~(1ULL << (i & 63))) | ((uint64_t)v << (i & 63));
}
static inline bool bt_bits_at(bt_arr_bool a, int64_t i, int line) { return bt_bits_get(a, bt_chk(i, a->len, line)); }
static inline void bt_bits_set_at(bt_arr_bool a, int64_t i, bool v, int line) { bt_bits_set(a, bt_chk(i, a->len, line), v); }"""

    def container_helpers(self, t):
        m, ct = self.mangle(t), self.ctype(t)
        if is_arr(t):
            et = self.ctype(t[1])
            atomic = int(not self.has_ptr(t[1]))
            bits = self.bits_helpers() if t == ("arr", "bool") else ""
            return f"""static {ct} bt_{m}_new(int64_t n) {{
    if (n < 0) bt_panic_at("array length is negative", 0);
    {ct} a = bt_gc_alloc(sizeof *a, 0); a->data = NULL; a->len = n; a->cap = n > 4 ? n : 4;
    a->data = bt_gc_zalloc((size_t)a->cap * sizeof({et}), {atomic}); return a;
}}
static {ct} bt_{m}_from(int64_t n, const {et} *src) {{
    {ct} a = bt_{m}_new(n); memcpy(a->data, src, (size_t)n * sizeof({et})); return a;
}}
static {ct} bt_{m}_copy({ct} s) {{ return bt_{m}_from(s->len, s->data); }}
__attribute__((noinline)) static void bt_{m}_grow({ct} a) {{
    a->cap = a->cap ? a->cap * 2 : 4;
    a->data = bt_gc_realloc(a->data, (size_t)a->cap * sizeof({et}));
}}
static inline void bt_{m}_push({ct} a, {et} x) {{
    if (__builtin_expect(a->len == a->cap, 0)) bt_{m}_grow(a);
    a->data[a->len++] = x;
}}
static inline {et} bt_{m}_pop({ct} a, int line) {{
    if (a->len == 0) bt_panic_at("pop() on an empty array", line);
    return a->data[--a->len];
}}
static inline {et} bt_{m}_last({ct} a, int line) {{
    if (a->len == 0) bt_panic_at("last() on an empty array", line);
    return a->data[a->len - 1];
}}
static inline {et} *bt_{m}_at({ct} a, int64_t i, int line) {{ return &a->data[bt_chk(i, a->len, line)]; }}{bits}
static void bt_{m}_reverse({ct} a) {{
    for (int64_t i = 0, j = a->len - 1; i < j; i++, j--) {{ {et} t = a->data[i]; a->data[i] = a->data[j]; a->data[j] = t; }}
}}
static void bt_{m}_free({ct} a) {{ if (a) {{ bt_gc_free(a->data); bt_gc_free(a); }} }}"""
        k, v = self.ctype(t[1]), self.ctype(t[2])
        sk = t[1] == "str"   # string keys: keep each key's hash (cheap rehash, fast mismatch rejection)
        if sk:
            h, eq = "bt_hash_str(k)", "m->e[j].h == h && bt_str_eq(m->e[j].k, k)"
            old_h, set_h = "oe[j].h", "m->e[j].h = h;"
        else:
            h, eq = "bt_hash_u64((uint64_t)k)", "m->e[j].k == k"
            old_h, set_h = "bt_hash_u64((uint64_t)oe[j].k)", ""
        ka, va = self.mangle(("arr", t[1])), self.mangle(("arr", t[2]))
        need_keys = ("arr", t[1]) in self.gen_type_set
        need_vals = ("arr", t[2]) in self.gen_type_set
        E = f"bt_{m}_e"
        eatomic = int(not self.has_ptr(t[1]) and not self.has_ptr(t[2]))
        s = f"""struct {E} {{ {k} k; {"uint64_t h; " if sk else ""}{v} v; }};
static {ct} bt_{m}_new(void) {{
    {ct} m = bt_gc_alloc(sizeof *m, 0); m->e = NULL; m->ctrl = NULL; m->cap = 16; m->len = m->used = 0;
    m->e = bt_gc_zalloc(16 * sizeof({E}), {eatomic}); m->ctrl = bt_ctrl_new(16);
    return m;
}}
static inline int64_t bt_{m}_findh({ct} m, {k} k, uint64_t h) {{
    uint64_t mask = (uint64_t)m->cap - 1, i = h & mask, h7 = h >> 57;
    for (;;) {{
        uint64_t g = bt_grp(m->ctrl + i);
        for (uint64_t b = bt_grp_match(g, h7); b; b &= b - 1) {{
            uint64_t j = (i + bt_grp_first(b)) & mask;
            if ({eq}) return (int64_t)j;
        }}
        if (bt_grp_empty(g)) return -1;
        i = (i + 8) & mask;
    }}
}}
static inline int64_t bt_{m}_find({ct} m, {k} k) {{ return bt_{m}_findh(m, k, {h}); }}
__attribute__((noinline)) static void bt_{m}_rehash({ct} m) {{
    int64_t oc = m->cap, nc = oc;
    while ((m->len + 1) * 2 > nc) nc *= 2;   /* at most half full afterwards; deleted slots are dropped */
    {E} *oe = m->e; uint8_t *oct = m->ctrl;
    m->e = bt_gc_zalloc((size_t)nc * sizeof({E}), {eatomic}); m->ctrl = bt_ctrl_new(nc); m->cap = nc; m->used = m->len;
    for (int64_t j = 0; j < oc; j++) if (oct[j] < 0x80) {{
        uint64_t hh = {old_h}, i = bt_ctrl_free_slot(m->ctrl, nc, hh);
        bt_ctrl_set(m->ctrl, nc, i, (uint8_t)(hh >> 57)); m->e[i] = oe[j];
    }}
    bt_gc_free(oe); bt_gc_free(oct);
}}
static {v} *bt_{m}_insert({ct} m, {k} k, uint64_t h, uint64_t j) {{
    if (m->ctrl[j] == BT_CEMPTY) {{          /* a deleted slot is reused without changing the load */
        if (__builtin_expect((m->used + 1) * 4 > m->cap * 3, 0)) {{
            bt_{m}_rehash(m);
            j = bt_ctrl_free_slot(m->ctrl, m->cap, h);
        }}
        m->used++;
    }}
    bt_ctrl_set(m->ctrl, m->cap, j, (uint8_t)(h >> 57));
    m->e[j].k = k; {set_h} memset(&m->e[j].v, 0, sizeof({v})); m->len++;
    return &m->e[j].v;
}}
/* m[k] as a place: finds k, or inserts it with a zero value, in one probe */
static inline {v} *bt_{m}_slot({ct} m, {k} k) {{
    uint64_t h = {h}, mask = (uint64_t)m->cap - 1, i = h & mask, h7 = h >> 57, fr = UINT64_MAX;
    for (;;) {{
        uint64_t g = bt_grp(m->ctrl + i);
        for (uint64_t b = bt_grp_match(g, h7); b; b &= b - 1) {{
            uint64_t j = (i + bt_grp_first(b)) & mask;
            if ({eq}) return &m->e[j].v;
        }}
        uint64_t f = bt_grp_free(g);
        if (fr == UINT64_MAX && f) fr = (i + bt_grp_first(f)) & mask;
        if (bt_grp_empty(g)) break;
        i = (i + 8) & mask;
    }}
    return bt_{m}_insert(m, k, h, fr);
}}
static inline {v} bt_{m}_get({ct} m, {k} k) {{
    int64_t f = bt_{m}_find(m, k);
    if (f >= 0) return m->e[f].v;
    {v} z; memset(&z, 0, sizeof z); return z;
}}
static inline bool bt_{m}_has({ct} m, {k} k) {{ return bt_{m}_find(m, k) >= 0; }}
static inline bool bt_{m}_del({ct} m, {k} k) {{
    int64_t f = bt_{m}_find(m, k);
    if (f < 0) return false;
    bt_ctrl_set(m->ctrl, m->cap, (uint64_t)f, BT_CDEL); m->len--; return true;
}}
static void bt_{m}_free({ct} m) {{ if (m) {{ bt_gc_free(m->e); bt_gc_free(m->ctrl); bt_gc_free(m); }} }}"""
        if need_keys:
            s += f"""
static bt_{ka} bt_{m}_keys({ct} m) {{
    bt_{ka} a = bt_{ka}_new(0);
    for (int64_t i = 0; i < m->cap; i++) if (m->ctrl[i] < 0x80) bt_{ka}_push(a, m->e[i].k);
    return a;
}}"""
        if need_vals:
            s += f"""
static bt_{va} bt_{m}_values({ct} m) {{
    bt_{va} a = bt_{va}_new(0);
    for (int64_t i = 0; i < m->cap; i++) if (m->ctrl[i] < 0x80) bt_{va}_push(a, m->e[i].v);
    return a;
}}"""
        return s

    def sort_helper(self, t):
        m, et = self.mangle(t), self.ctype(t[1])
        if t[1] in NUMS:
            return self.radix_sort_helper(t)
        lt = "(bt_str_cmp(A, B) < 0)" if t[1] == "str" else "(A < B)"

        def less(a, b):
            return lt.replace("A", a).replace("B", b)
        return f"""static void bt_{m}_qs({et} *d, int64_t lo, int64_t hi) {{
    while (hi - lo > 16) {{
        int64_t mid = lo + (hi - lo) / 2;
        if ({less('d[mid]', 'd[lo]')}) {{ {et} t = d[mid]; d[mid] = d[lo]; d[lo] = t; }}
        if ({less('d[hi]', 'd[lo]')}) {{ {et} t = d[hi]; d[hi] = d[lo]; d[lo] = t; }}
        if ({less('d[hi]', 'd[mid]')}) {{ {et} t = d[hi]; d[hi] = d[mid]; d[mid] = t; }}
        {et} p = d[mid]; int64_t i = lo, j = hi;
        while (i <= j) {{
            while ({less('d[i]', 'p')}) i++;
            while ({less('p', 'd[j]')}) j--;
            if (i <= j) {{ {et} t = d[i]; d[i] = d[j]; d[j] = t; i++; j--; }}
        }}
        if (j - lo < hi - i) {{ bt_{m}_qs(d, lo, j); lo = i; }} else {{ bt_{m}_qs(d, i, hi); hi = j; }}
    }}
    for (int64_t i = lo + 1; i <= hi; i++) {{
        {et} x = d[i]; int64_t j = i - 1;
        while (j >= lo && {less('x', 'd[j]')}) {{ d[j + 1] = d[j]; j--; }}
        d[j + 1] = x;
    }}
}}
static void bt_{m}_sort({self.ctype(t)} a) {{ if (a->len > 1) bt_{m}_qs(a->data, 0, a->len - 1); }}"""

    def radix_sort_helper(self, t):
        """O(n) LSD radix sort for numeric arrays (byte passes that are constant are skipped)."""
        m, et, e = self.mangle(t), self.ctype(t[1]), t[1]
        if e in SIGNED:
            key = "((uint64_t)(int64_t)(X) ^ 0x8000000000000000ULL)"
        elif e in INTS:
            key = "((uint64_t)(X))"
        else:
            key = "bt_fkey((double)(X))"
        k = lambda x: key.replace("X", x)
        par = f"""typedef struct {{ {et} *src, *dst; int64_t n, nb; int shift; int64_t (*cnt)[256]; int64_t (*all)[8][256]; }} bt_{m}_rsc;
static inline int64_t bt_{m}_blo(bt_{m}_rsc *c, int64_t b) {{ return (int64_t)((__int128)c->n * b / c->nb); }}
static void bt_{m}_rs_all(void *vc, int64_t lo, int64_t hi, int tid) {{
    bt_{m}_rsc *c = vc; (void)tid;
    for (int64_t blk = lo; blk < hi; blk++) {{
        int64_t (*h)[256] = c->all[blk]; memset(h, 0, sizeof(int64_t) * 8 * 256);
        for (int64_t i = bt_{m}_blo(c, blk), e = bt_{m}_blo(c, blk + 1); i < e; i++) {{
            uint64_t key = {k('c->src[i]')};
            for (int b = 0; b < 8; b++) h[b][(key >> (8 * b)) & 255]++;
        }}
    }}
}}
static void bt_{m}_rs_hist(void *vc, int64_t lo, int64_t hi, int tid) {{
    bt_{m}_rsc *c = vc; (void)tid; int sh = c->shift;
    for (int64_t blk = lo; blk < hi; blk++) {{
        int64_t *h = c->cnt[blk]; memset(h, 0, sizeof(int64_t) * 256);
        for (int64_t i = bt_{m}_blo(c, blk), e = bt_{m}_blo(c, blk + 1); i < e; i++) h[({k('c->src[i]')} >> sh) & 255]++;
    }}
}}
static void bt_{m}_rs_scat(void *vc, int64_t lo, int64_t hi, int tid) {{
    bt_{m}_rsc *c = vc; (void)tid; int sh = c->shift; {et} *src = c->src, *dst = c->dst;
    for (int64_t blk = lo; blk < hi; blk++) {{
        int64_t pos[256]; memcpy(pos, c->cnt[blk], sizeof pos);
        for (int64_t i = bt_{m}_blo(c, blk), e = bt_{m}_blo(c, blk + 1); i < e; i++) {{
            {et} x = src[i]; dst[pos[({k('x')} >> sh) & 255]++] = x;
        }}
    }}
}}
/* parallel stable LSD radix sort: per-block histograms, global offsets, parallel scatter */
static void bt_{m}_psort({et} *d, int64_t n) {{
    bt_{m}_rsc c; c.n = n; c.nb = (int64_t)bt_par_threads() * 2; c.src = d;
    {et} *spare = bt_alloc((size_t)n * sizeof({et})); c.dst = spare;
    c.all = bt_alloc((size_t)c.nb * sizeof(int64_t[8][256])); c.cnt = bt_alloc((size_t)c.nb * sizeof(int64_t[256]));
    bt_par_run_chunk(bt_{m}_rs_all, &c, 0, c.nb, 1);
    static _Thread_local int64_t tot[8][256]; memset(tot, 0, sizeof tot);
    for (int64_t blk = 0; blk < c.nb; blk++) for (int b = 0; b < 8; b++) for (int v = 0; v < 256; v++) tot[b][v] += c.all[blk][b][v];
    uint64_t k0 = {k('d[0]')}; int first = 1;
    for (int b = 0; b < 8; b++) {{
        if (tot[b][(k0 >> (8 * b)) & 255] == n) continue;
        c.shift = 8 * b;
        if (first) {{ for (int64_t blk = 0; blk < c.nb; blk++) memcpy(c.cnt[blk], c.all[blk][b], sizeof(int64_t[256])); first = 0; }}
        else bt_par_run_chunk(bt_{m}_rs_hist, &c, 0, c.nb, 1);
        int64_t s = 0;
        for (int v = 0; v < 256; v++) for (int64_t blk = 0; blk < c.nb; blk++) {{ int64_t t = c.cnt[blk][v]; c.cnt[blk][v] = s; s += t; }}
        bt_par_run_chunk(bt_{m}_rs_scat, &c, 0, c.nb, 1);
        {et} *t = c.src; c.src = c.dst; c.dst = t;
    }}
    if (c.src != d) memcpy(d, c.src, (size_t)n * sizeof({et}));
    free(spare); free(c.all); free(c.cnt);
}}
"""
        return par + f"""static void bt_{m}_sort({self.ctype(t)} a) {{
    int64_t n = a->len; {et} *d = a->data;
    if (n >= (1 << 18) && !bt_in_par && bt_par_threads() > 1) {{ bt_{m}_psort(d, n); return; }}
    if (n < 64) {{
        for (int64_t i = 1; i < n; i++) {{
            {et} x = d[i]; uint64_t kx = {k('x')}; int64_t j = i - 1;
            while (j >= 0 && {k('d[j]')} > kx) {{ d[j + 1] = d[j]; j--; }}
            d[j + 1] = x;
        }}
        return;
    }}
    int64_t (*cnt)[256] = bt_zalloc(8 * 256, sizeof(int64_t));
    for (int64_t i = 0; i < n; i++) {{
        uint64_t key = {k('d[i]')};
        for (int b = 0; b < 8; b++) cnt[b][(key >> (8 * b)) & 255]++;
    }}
    {et} *src = d, *dst = bt_alloc((size_t)n * sizeof({et})), *spare = dst;
    uint64_t k0 = {k('d[0]')};
    for (int b = 0; b < 8; b++) {{
        if (cnt[b][(k0 >> (8 * b)) & 255] == n) continue;   /* every key has the same byte here */
        int64_t pos[256], s = 0;
        for (int v = 0; v < 256; v++) {{ pos[v] = s; s += cnt[b][v]; }}
        for (int64_t i = 0; i < n; i++) {{ {et} x = src[i]; dst[pos[({k('x')} >> (8 * b)) & 255]++] = x; }}
        {et} *t = src; src = dst; dst = t;
    }}
    if (src != d) {{ memcpy(d, src, (size_t)n * sizeof({et})); free(src); }} else free(spare == d ? dst : spare);
    free(cnt);
}}"""

    def print_one(self, t, c):
        if t == "str":
            return f'bt_putc(\'"\'); bt_ps({c}); bt_putc(\'"\');'
        return self.print_call(None, c, t) + ";"

    def print_helper(self, t):
        m, ct = self.mangle(t), self.ctype(t)
        if is_arr(t):
            return f"""static void bt_print_{m}({ct} x) {{
    bt_putc('[');
    for (int64_t i = 0; i < x->len; i++) {{ if (i) bt_pc(", "); {self.print_one(t[1], 'x->data[i]')} }}
    bt_putc(']');
}}"""
        if is_map(t):
            return f"""static void bt_print_{m}({ct} x) {{
    bt_putc('{{'); int first = 1;
    for (int64_t i = 0; i < x->cap; i++) if (x->ctrl[i] < 0x80) {{
        if (!first) bt_pc(", "); first = 0;
        {self.print_one(t[1], 'x->e[i].k')} bt_pc(": "); {self.print_one(t[2], 'x->e[i].v')}
    }}
    bt_putc('}}');
}}"""
        if self.is_enum(t):
            cases = []
            for i, (vn, types) in enumerate(self.enums[t]):
                if not types:
                    cases.append(f'case {i}: bt_pc("{vn}"); break;')
                    continue
                vals = ' bt_pc(", "); '.join(self.print_one(ft, f"x.u.v_{vn}._{k}") for k, ft in enumerate(types))
                cases.append(f'case {i}: bt_pc("{vn}("); {vals} bt_putc(\')\'); break;')
            return f"""static void bt_print_{m}({ct} x) {{
    switch (x.tag) {{ {' '.join(cases)} }}
}}"""
        parts = []
        for i, (fn, ft) in enumerate(self.structs[t]):
            parts.append(f'bt_pc("{", " if i else " "}{fn}: "); {self.print_one(ft, "x." + fn)}')
        return f"""static void bt_print_{m}({ct} x) {{
    bt_pc("{t} {{"); {' '.join(parts)} bt_pc(" }}");
}}"""


def compile_to_c(path, checked=False, test=False):
    decls = load_program(path)
    return Gen(decls, checked=checked, test=test).compile()


if __name__ == "__main__":
    # direct use: boltc.py file.bt  -> prints C
    try:
        sys.stdout.write(compile_to_c(sys.argv[1], checked="--safe" in sys.argv))
    except BoltError as e:
        print(e.render(), file=sys.stderr)
        sys.exit(1)
