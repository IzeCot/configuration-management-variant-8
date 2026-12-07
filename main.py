#!/usr/bin/env python3
"""Транслятор учебного конфигурационного языка (вариант 8) в TOML."""

import re
import sys
from dataclasses import dataclass
from decimal import Decimal, localcontext


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int
    column: int
    offset: int


class ConfigError(Exception):
    def __init__(self, token, message):
        super().__init__(f"строка {token.line}, столбец {token.column}: {message}")


TOKEN_RE = re.compile(
    r"(?P<SPACE>\s+)|(?P<FLOAT>\d+\.\d+)|(?P<INT>\d+)|"
    r"(?P<NAME>[a-z][a-z0-9_]*)|(?P<ASSIGN>:=)|"
    r"(?P<DICT_OPEN>\(\[)|(?P<DICT_CLOSE>\]\))|"
    r"(?P<EXPR_OPEN>\^\()|(?P<SYMBOL>[:;,()+-])|(?P<BAD>.)"
)


def tokenize(source):
    tokens = []
    line, column = 1, 1
    for match in TOKEN_RE.finditer(source):
        kind, value = match.lastgroup, match.group()
        token = Token(value if kind == "SYMBOL" else kind,
                      value, line, column, match.start())
        if kind == "BAD":
            raise ConfigError(token, f"недопустимый символ {value!r}")
        if kind != "SPACE":
            tokens.append(token)
        if "\n" in value:
            line += value.count("\n")
            column = len(value.rsplit("\n", 1)[1]) + 1
        else:
            column += len(value)
    tokens.append(Token("EOF", "", line, column, len(source)))
    return tokens


def add_exact(left, right):
    """Сложение десятичных чисел без округления до 28 знаков."""
    low = min(left.as_tuple().exponent, right.as_tuple().exponent)
    high = max(left.adjusted(), right.adjusted(), low)
    with localcontext() as ctx:
        ctx.prec = max(1, high - low + 2)
        return left + right


class Parser:
    def __init__(self, source):
        self.tokens = tokenize(source)
        self.pos = 0
        self.constants = {}

    @property
    def current(self):
        return self.tokens[self.pos]

    def accept(self, kind):
        if self.current.kind == kind:
            token = self.current
            self.pos += 1
            return token
        return None

    def expect(self, kind, description):
        token = self.accept(kind)
        if token is None:
            found = self.current.text or "конец ввода"
            raise ConfigError(self.current,
                              f"ожидалось {description}, получено {found!r}")
        return token

    def parse(self):
        # Объявления констант выполняются последовательно до корневого значения.
        while (self.current.kind == "NAME" and
               self.tokens[self.pos + 1].kind == "ASSIGN"):
            name = self.expect("NAME", "имя константы")
            if name.text in self.constants:
                raise ConfigError(name, f"константа {name.text!r} уже объявлена")
            self.expect("ASSIGN", "':='")
            value = self.value()
            self.expect(";", "';'")
            self.constants[name.text] = value

        root_token = self.current
        root = self.value()
        if not isinstance(root, dict):
            raise ConfigError(root_token, "корневое значение должно быть словарём")
        self.expect("EOF", "конец ввода")
        return root

    def number(self, allow_integer=False):
        sign = self.accept("+") or self.accept("-")
        token = self.current
        if token.kind != "FLOAT" and not (allow_integer and token.kind == "INT"):
            raise ConfigError(token, "ожидалось число" if allow_integer else
                              "ожидалось вещественное число вида 1.0")
        if sign and token.offset != sign.offset + len(sign.text):
            raise ConfigError(token, "между знаком и числом не должно быть пробела")
        self.pos += 1
        return Decimal((sign.text if sign else "") + token.text)

    def value(self):
        if self.current.kind == "DICT_OPEN":
            return self.dictionary()
        if self.accept("EXPR_OPEN"):
            result = self.expression()
            self.expect(")", "')'")
            return result
        if self.current.kind in ("FLOAT", "INT", "+", "-"):
            return self.number()
        raise ConfigError(self.current, "ожидалось число, словарь или выражение ^(...)")

    def dictionary(self):
        self.expect("DICT_OPEN", "'(['")
        result = {}
        if self.accept("DICT_CLOSE"):
            return result
        while True:
            name = self.expect("NAME", "имя ключа словаря")
            if name.text in result:
                raise ConfigError(name, f"повторяющийся ключ {name.text!r}")
            self.expect(":", "':'")
            result[name.text] = self.value()
            if self.accept("DICT_CLOSE"):
                return result
            self.expect(",", "',' или '])'")
            if self.accept("DICT_CLOSE"):
                return result

    def expression(self):
        result = self.atom()
        while self.current.kind == "+":
            op = self.expect("+", "'+'")
            other = self.atom()
            self.require_number(result, op)
            self.require_number(other, op)
            result = add_exact(result, other)
        return result

    @staticmethod
    def require_number(value, token):
        if not isinstance(value, Decimal):
            raise ConfigError(token, "операция требует числовых аргументов")

    def atom(self):
        token = self.current
        if token.kind in ("FLOAT", "INT", "+", "-"):
            return self.number(allow_integer=True)
        if self.accept("(") or self.accept("EXPR_OPEN"):
            result = self.expression()
            self.expect(")", "')'")
            return result
        name = self.accept("NAME")
        if name is None:
            raise ConfigError(token, "ожидался операнд константного выражения")
        if self.accept("("):
            return self.function(name)
        if name.text not in self.constants:
            raise ConfigError(name, f"неизвестная константа {name.text!r}")
        return self.constants[name.text]

    def function(self, name):
        if name.text not in ("min", "abs"):
            raise ConfigError(name, f"неизвестная функция {name.text!r}")
        args = []
        if not self.accept(")"):
            args.append(self.expression())
            while self.accept(","):
                args.append(self.expression())
            self.expect(")", "')'")
        if name.text == "abs" and len(args) != 1:
            raise ConfigError(name, "abs() принимает ровно один аргумент")
        if name.text == "min" and not args:
            raise ConfigError(name, "min() принимает хотя бы один аргумент")
        for arg in args:
            self.require_number(arg, name)
        return args[0].copy_abs() if name.text == "abs" else min(args)


def toml_value(value):
    if isinstance(value, Decimal):
        number = format(value, "f")
        return number if "." in number else number + ".0"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {toml_value(item)}"
                                 for key, item in value.items()) + " }" if value else "{}"
    raise TypeError("неподдерживаемый тип значения")


def translate(source):
    root = Parser(source).parse()
    return "".join(f"{name} = {toml_value(value)}\n"
                   for name, value in root.items())


def main():
    try:
        output = translate(sys.stdin.read())
    except ConfigError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    except RecursionError:
        print("Ошибка: превышена допустимая глубина вложенности", file=sys.stderr)
        return 1
    sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
