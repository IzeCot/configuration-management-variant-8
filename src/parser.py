"""Синтаксический анализ и вычисление констант с помощью Lark."""

import math
from pathlib import Path

from lark import Lark, Transformer, UnexpectedInput
from lark.exceptions import VisitError


class ConfigError(ValueError):
    """Ошибка входного конфигурационного языка."""


GRAMMAR = Path(__file__).with_name("grammar.lark")
PARSER = Lark.open(str(GRAMMAR), parser="lalr", maybe_placeholders=False)
ABS_ARITY = 1


def finite_number(value):
    """Проверить, что результат представим конечным числом."""
    if not math.isfinite(value):
        raise ConfigError("Число выходит за допустимый диапазон.")
    return value


def require_number(value):
    """Запретить использование словаря в числовых операциях."""
    if not isinstance(value, float):
        raise ConfigError("Числовая операция требует число, а не словарь.")
    return value


def insert_unique(mapping, name, value):
    """Добавить новое имя без перезаписи ранее заданного значения."""
    if name in mapping:
        raise ConfigError(f"Повторное имя: {name}.")
    mapping[name] = value


class Evaluator(Transformer):
    """Вычислить значения дерева разбора в порядке объявления."""

    def __init__(self):
        """Создать независимую таблицу констант."""
        super().__init__()
        self.constants = {}

    def start(self, children):
        """Вернуть итоговое значение, не включая объявления констант."""
        return children[-1]

    def number(self, children):
        """Преобразовать числовой токен в конечное вещественное число."""
        return finite_number(float(children[0]))

    def declaration(self, children):
        """Сохранить вычисленную константу."""
        name, value = children
        insert_unique(self.constants, str(name), value)

    def reference(self, children):
        """Получить значение ранее объявленной константы."""
        name = str(children[0])
        if name not in self.constants:
            raise ConfigError(f"Неизвестная константа: {name}.")
        return self.constants[name]

    def pair(self, children):
        """Создать пару ключ-значение словаря."""
        name, value = children
        return str(name), value

    def dictionary(self, children):
        """Собрать словарь, проверяя уникальность его ключей."""
        result = {}
        for name, value in children:
            insert_unique(result, name, value)
        return result

    def add(self, children):
        """Сложить два числовых операнда."""
        left, right = map(require_number, children)
        return finite_number(left + right)

    def call(self, children):
        """Вычислить поддерживаемые функции min и abs."""
        name, *arguments = children
        if name == "abs":
            if len(arguments) != ABS_ARITY:
                raise ConfigError("abs() принимает ровно один аргумент.")
            return abs(require_number(arguments[0]))
        if name == "min":
            if not arguments:
                raise ConfigError("min() требует хотя бы один аргумент.")
            return min(map(require_number, arguments))
        raise ConfigError(f"Неизвестная функция: {name}.")


def parse(source):
    """Разобрать входной текст и вычислить итоговое значение."""
    try:
        tree = PARSER.parse(source)
        return Evaluator().transform(tree)
    except UnexpectedInput as error:
        context = error.get_context(source).rstrip()
        raise ConfigError(
            f"Синтаксическая ошибка: строка {error.line}, "
            f"столбец {error.column}.\n{context}"
        ) from error
    except VisitError as error:
        if isinstance(error.orig_exc, ConfigError):
            raise error.orig_exc from error
        raise
