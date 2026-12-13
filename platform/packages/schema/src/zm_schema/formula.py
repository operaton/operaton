"""A `computed` field's formula (#53, S2-12): arithmetic over the form's number fields.

    expr   := term (("+" | "-") term)*
    term   := factor (("*" | "/") factor)*
    factor := NUMBER | FIELD | ("sum" | "count") "(" FIELD ")" | "(" expr ")" | "-" factor

`FIELD` is a field key of a number, currency, percent or computed field; `sum(f)` adds the
amounts of a line_items field and `count(f)` counts its rows, so a rule can read either through a
computed field (#214). No other names, functions or operators: a formula is data the
agent writes, never code. `@zm/forms` evaluates the same grammar in the browser (formula.ts);
`tests/fixtures/formula_cases.json` holds the cases both must agree on. The API's value is the
stored one: it computes on start and submit, whatever the browser sent.
"""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# ASCII only, as JavaScript's own classes are: a formula reads the same in the browser
_TOKEN = re.compile(r"[ \t\n\r]*(?:([0-9]+(?:\.[0-9]+)?)|([a-z][a-z0-9_]*)|(.))", re.DOTALL)
SPACE = " \t\n\r"
MAX_DEPTH = 32
"""Parentheses and minus signs nest at most this deep: a bound on the parser's recursion."""


class FormulaError(ValueError):
    pass


@dataclass(frozen=True)
class Num:
    value: float


@dataclass(frozen=True)
class Field:
    key: str


@dataclass(frozen=True)
class Sum:
    key: str


@dataclass(frozen=True)
class Count:
    key: str


@dataclass(frozen=True)
class Neg:
    operand: "Node"


@dataclass(frozen=True)
class Bin:
    op: str
    left: "Node"
    right: "Node"


Node = Num | Field | Sum | Count | Neg | Bin


def _tokens(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    text = text.rstrip(SPACE)
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if m is None:  # pragma: no cover - the pattern matches any character
            raise FormulaError(f"can't read the formula at {pos + 1}")
        num, name, other = m.groups()
        if num is not None:
            out.append(("num", num))
        elif name is not None:
            out.append(("name", name))
        elif other in "+-*/()":
            out.append(("op", other))
        else:
            raise FormulaError(f"'{other}' isn't allowed in a formula")
        pos = m.end()
    return out


def parse(text: str) -> Node:
    """The formula's tree; FormulaError says what is wrong."""
    tokens = _tokens(text)
    if not tokens:
        raise FormulaError("the formula is empty")
    pos = 0
    depth = 0

    def peek() -> tuple[str, str] | None:
        return tokens[pos] if pos < len(tokens) else None

    def take(kind: str, value: str | None = None) -> str:
        nonlocal pos
        tok = peek()
        if tok is None or tok[0] != kind or (value is not None and tok[1] != value):
            want = value or ("a field or a number" if kind == "name" else kind)
            got = "the end" if tok is None else f"'{tok[1]}'"
            raise FormulaError(f"expected {want}, found {got}")
        pos += 1
        return tok[1]

    def factor() -> Node:
        nonlocal pos, depth
        depth += 1
        if depth > MAX_DEPTH:
            raise FormulaError(f"the formula nests deeper than {MAX_DEPTH}")
        try:
            return atom()
        finally:
            depth -= 1

    def atom() -> Node:
        nonlocal pos
        tok = peek()
        if tok == ("op", "-"):
            pos += 1
            return Neg(factor())
        if tok == ("op", "("):
            pos += 1
            node = expr()
            take("op", ")")
            return node
        if tok is not None and tok[0] == "num":
            pos += 1
            return Num(float(tok[1]))
        name = take("name")
        # `count` alone stays a field: only `sum` is a reserved key (clients may have a `count`)
        if name == "sum" or (name == "count" and peek() == ("op", "(")):
            take("op", "(")
            key = take("name")
            take("op", ")")
            return Sum(key) if name == "sum" else Count(key)
        return Field(name)

    def term() -> Node:
        nonlocal pos
        node = factor()
        while (tok := peek()) in (("op", "*"), ("op", "/")):
            pos += 1
            node = Bin(tok[1], node, factor())
        return node

    def expr() -> Node:
        nonlocal pos
        node = term()
        while (tok := peek()) in (("op", "+"), ("op", "-")):
            pos += 1
            node = Bin(tok[1], node, term())
        return node

    node = expr()
    if pos != len(tokens):
        raise FormulaError(f"unexpected '{tokens[pos][1]}'")
    return node


def references(node: Node) -> tuple[set[str], set[str]]:
    """(the fields it reads as numbers, the line_items fields it sums or counts)."""
    if isinstance(node, Field):
        return {node.key}, set()
    if isinstance(node, Sum | Count):
        return set(), {node.key}
    if isinstance(node, Neg):
        return references(node.operand)
    if isinstance(node, Bin):
        a, b = references(node.left), references(node.right)
        return a[0] | b[0], a[1] | b[1]
    return set(), set()


def _number(v: Any) -> float | None:
    """A finite float of a JSON number; None for anything else (a bool, a string, an int too
    big for a float)."""
    if not isinstance(v, int | float) or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except OverflowError:
        return None
    return f if math.isfinite(f) else None


def evaluate(node: Node, values: Mapping[str, Any]) -> float | None:
    """The value, or None when a field it reads has no number yet, it divides by zero, or the
    result isn't a finite number. A line_items field sums (and counts) to 0 only when it has no
    rows: with no value it is unknown, like any other input."""
    found = _evaluate(node, values)
    return found if found is None or math.isfinite(found) else None


def _evaluate(node: Node, values: Mapping[str, Any]) -> float | None:
    if isinstance(node, Num):
        return node.value
    if isinstance(node, Field):
        return _number(values.get(node.key))
    if isinstance(node, Sum):
        rows = values.get(node.key)
        if not isinstance(rows, list):  # absent: unknown, not 0 (a list the sender can't see)
            return None
        total = 0.0
        for row in rows:
            amount = _number(row.get("amount")) if isinstance(row, dict) else None
            if amount is None:
                return None
            total += amount
        return total if math.isfinite(total) else None
    if isinstance(node, Count):  # absent: unknown, as a sum
        rows = values.get(node.key)
        return float(len(rows)) if isinstance(rows, list) else None
    if isinstance(node, Neg):
        v = _evaluate(node.operand, values)
        return None if v is None else -v
    a, b = _evaluate(node.left, values), _evaluate(node.right, values)
    if a is None or b is None:
        return None
    if node.op == "+":
        return a + b
    if node.op == "-":
        return a - b
    if node.op == "*":
        return a * b
    return None if b == 0 else a / b


def compute(formula: str, values: Mapping[str, Any]) -> float | None:
    """`evaluate(parse(formula), values)`: IEEE double arithmetic in the formula's order, so the
    browser gets the same number (no rounding here: Python's round() isn't JavaScript's; the
    form shows 2 places); None if it can't be computed yet."""
    return evaluate(parse(formula), values)
