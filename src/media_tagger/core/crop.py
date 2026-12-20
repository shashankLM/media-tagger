"""Crop rules: a few lines that work out which part of each frame to show.

A rule reads the frame's size as ``W`` and ``H`` and sets the crop's edges in pixels:
``left``, ``top``, ``right`` and ``bottom``. An edge the rule leaves alone keeps its
default, so a rule that sets nothing keeps the whole frame (0, 0, W, H). For side-by-side
video, twice as wide as 16:9, this keeps the left half::

    is_sbs = (W * 720) / (H * 1280) == 2
    if is_sbs:
        right = W // 2

Rules are a small part of Python, checked node by node before they ever run: numbers,
names, arithmetic, comparisons, ``and``/``or``/``not``, ``a if c else b``,
``if``/``elif``/``else`` and the functions ``min``, ``max``, ``abs``, ``round`` and
``int``. There are no loops, strings, attributes, imports or other calls, so a rule always
finishes at once and reaches nothing but its own names, wherever it came from. Nothing
here goes near ``eval``.
"""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeAlias

INPUTS = ("W", "H")
EDGES = ("left", "top", "right", "bottom")
#: Long enough for any sensible rule, short enough that running one stays instant.
MAX_RULE_LENGTH = 4000
#: Deeper than any rule a person writes; it also bounds the evaluator's recursion.
MAX_DEPTH = 50
LABEL_LENGTH = 40
#: Far past any pixel count; stops a rule like ``x = x * x``, repeated, from running away.
NUMBER_LIMIT = 2**63

Value: TypeAlias = int | float | tuple[Any, ...]

_BINARY: dict[type[ast.operator], Callable[[Any, Any], Value]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_UNARY: dict[type[ast.unaryop], Callable[[Any], Value]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Not: operator.not_,
}
_COMPARE: dict[type[ast.cmpop], Callable[[Any, Any], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_FUNCTIONS: dict[str, Callable[..., Value]] = {
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "int": int,
}
# round(W, -10**9) would build a number with a billion digits.
_ONE_VALUE = frozenset({"abs", "round", "int"})
_ALLOWED = (
    ast.Module,
    ast.Assign,
    ast.AugAssign,
    ast.If,
    ast.Pass,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Tuple,
    ast.Load,
    ast.Store,
    ast.And,
    ast.Or,
    *_BINARY,
    *_UNARY,
    *_COMPARE,
)
_REFUSED_WHAT = {
    ast.Attribute: "attributes (a.b)",
    ast.Subscript: "indexing (a[b])",
    ast.Import: "import",
    ast.ImportFrom: "import",
    ast.For: "loops",
    ast.While: "loops",
    ast.FunctionDef: "def",
    ast.Lambda: "lambda",
    ast.NamedExpr: ":=",
    ast.List: "lists",
    ast.Dict: "dicts",
    ast.Set: "sets",
    ast.Starred: "*",
    ast.JoinedStr: "strings",
    ast.ListComp: "comprehensions",
    ast.GeneratorExp: "comprehensions",
    ast.ClassDef: "class",
    ast.Delete: "del",
    ast.Return: "return",
    ast.Try: "try",
    ast.With: "with",
}


class CropRuleError(ValueError):
    """A rule that can't be read, or that fails on a frame; ``line`` counts from 1."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(f"Line {line}: {message}" if line else message)
        self.line = line


@dataclass(frozen=True, slots=True)
class CropBox:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


@dataclass(frozen=True)
class CropRule:
    """A checked rule: making one raises ``CropRuleError`` for text that isn't a rule."""

    text: str
    name: str = ""
    _statements: list[ast.stmt] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_statements", _checked(self.text))

    @property
    def label(self) -> str:
        """What menus call the rule: its name, else its first line."""
        first = next((line.strip() for line in self.text.splitlines() if line.strip()), "")
        label = self.name.strip() or first.lstrip("#").strip() or "Crop rule"
        return label if len(label) <= LABEL_LENGTH else label[: LABEL_LENGTH - 1] + "…"

    @property
    def unused(self) -> tuple[str, ...]:
        """Names the rule sets but never reads, edges aside: usually a misspelt edge."""
        stored: set[str] = set()
        read: set[str] = set()
        for statement in self._statements:
            for node in ast.walk(statement):
                if isinstance(node, ast.Name):
                    (stored if isinstance(node.ctx, ast.Store) else read).add(node.id)
                elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                    read.add(node.target.id)
        return tuple(sorted(stored - read - set(EDGES)))

    def box(self, width: int, height: int) -> CropBox:
        """The crop of a ``width`` × ``height`` frame, its edges kept inside the frame."""
        run = _Run(width, height)
        run.statements(self._statements)
        left, top, right, bottom = (_pixels(edge, run.names[edge]) for edge in EDGES)
        left, right = (min(max(x, 0), width) for x in (left, right))
        top, bottom = (min(max(y, 0), height) for y in (top, bottom))
        if right <= left or bottom <= top:
            raise CropRuleError(
                f"the crop is empty: left {left}, top {top}, right {right}, bottom {bottom}"
            )
        return CropBox(left, top, right, bottom)


def _checked(text: str) -> list[ast.stmt]:
    if len(text) > MAX_RULE_LENGTH:
        raise CropRuleError(f"a rule can be at most {MAX_RULE_LENGTH} characters long")
    try:
        tree = ast.parse(text, mode="exec")
    except SyntaxError as error:
        raise CropRuleError(error.msg, error.lineno) from None
    # Parents are checked before their children, so an operator is reported by its line.
    stack: list[tuple[ast.AST, int]] = [(tree, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise CropRuleError("this line nests too deeply", getattr(node, "lineno", None))
        _check(node)
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return tree.body


def _check(node: ast.AST) -> None:
    line = getattr(node, "lineno", None)
    if isinstance(node, ast.Expr):
        raise CropRuleError("this line works out a value but keeps it nowhere: assign it", line)
    if not isinstance(node, _ALLOWED):
        what = _REFUSED_WHAT.get(type(node), type(node).__name__)
        raise CropRuleError(f"{what} can't be used in a crop rule", line)
    if isinstance(node, ast.Constant) and (
        isinstance(node.value, str | bytes | complex) or node.value is None or node.value is ...
    ):
        raise CropRuleError("only numbers, True and False can be used", line)
    if isinstance(node, ast.BinOp | ast.AugAssign) and type(node.op) not in _BINARY:
        raise CropRuleError("only + - * / // and % can be used for arithmetic", line)
    if isinstance(node, ast.UnaryOp) and type(node.op) not in _UNARY:
        raise CropRuleError("only -, + and not can come before a value", line)
    if isinstance(node, ast.Compare) and not all(type(op) in _COMPARE for op in node.ops):
        raise CropRuleError("only == != < <= > and >= can compare values", line)
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS or node.keywords:
            names = ", ".join(_FUNCTIONS)
            raise CropRuleError(f"only {names} can be called, with plain arguments", line)
        if node.func.id in _ONE_VALUE and len(node.args) != 1:
            raise CropRuleError(f"{node.func.id} takes one value", line)
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in INPUTS:
        size = "width" if node.id == "W" else "height"
        raise CropRuleError(f"{node.id} is the frame's {size} and can't be changed", line)


def _arithmetic(op: ast.operator, left: Value, right: Value) -> Value:
    if not isinstance(left, int | float) or not isinstance(right, int | float):
        raise TypeError("arithmetic works on numbers only")
    result = _BINARY[type(op)](left, right)
    if isinstance(result, int) and abs(result) >= NUMBER_LIMIT:
        raise OverflowError("a number got too big")
    return result


def _pixels(edge: str, value: Value) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CropRuleError(f"{edge} must be a number, not {value!r}")
    if not math.isfinite(value):
        raise CropRuleError(f"{edge} isn't a finite number")
    return round(value)


class _Run:
    """One run of a checked rule on one frame size."""

    def __init__(self, width: int, height: int) -> None:
        self.names: dict[str, Value] = {
            "W": width,
            "H": height,
            "left": 0,
            "top": 0,
            "right": width,
            "bottom": height,
        }

    def statements(self, body: list[ast.stmt]) -> None:
        for statement in body:
            try:
                self._statement(statement)
            except CropRuleError:
                raise
            except ZeroDivisionError:
                raise CropRuleError("division by zero", statement.lineno) from None
            except (ArithmeticError, TypeError, ValueError) as error:
                raise CropRuleError(str(error), statement.lineno) from None

    def _statement(self, node: ast.stmt) -> None:
        if isinstance(node, ast.Assign):
            value = self._value(node.value)
            for target in node.targets:
                self._assign(target, value)
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
            current = self._read(node.target)
            self.names[node.target.id] = _arithmetic(node.op, current, self._value(node.value))
        elif isinstance(node, ast.If):
            self.statements(node.body if self._value(node.test) else node.orelse)

    def _assign(self, target: ast.expr, value: Value) -> None:
        if isinstance(target, ast.Name):
            self.names[target.id] = value
        elif isinstance(target, ast.Tuple):
            count = len(target.elts)
            if not isinstance(value, tuple) or len(value) != count:
                raise CropRuleError(f"{count} names need {count} values", target.lineno)
            for element, item in zip(target.elts, value, strict=True):
                self._assign(element, item)

    def _read(self, node: ast.Name) -> Value:
        if node.id not in self.names:
            raise CropRuleError(f"{node.id} hasn't been set", node.lineno)
        return self.names[node.id]

    def _value(self, node: ast.expr) -> Value:
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return self._read(node)
        if isinstance(node, ast.BinOp):
            return _arithmetic(node.op, self._value(node.left), self._value(node.right))
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](self._value(node.operand))
        if isinstance(node, ast.BoolOp):
            # As in Python: the value of the operand that decided, not a plain bool.
            stop_on = isinstance(node.op, ast.Or)
            result: Value = 0
            for operand in node.values:
                result = self._value(operand)
                if bool(result) is stop_on:
                    break
            return result
        if isinstance(node, ast.Compare):
            left = self._value(node.left)
            for op, comparator in zip(node.ops, node.comparators, strict=True):
                right = self._value(comparator)
                if not _COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return self._value(node.body if self._value(node.test) else node.orelse)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return _FUNCTIONS[node.func.id](*(self._value(arg) for arg in node.args))
        if isinstance(node, ast.Tuple):
            return tuple(self._value(element) for element in node.elts)
        raise CropRuleError(f"can't work out {type(node).__name__}", node.lineno)
