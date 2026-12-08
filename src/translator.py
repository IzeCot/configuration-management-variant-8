"""Формирование TOML из результата синтаксического анализа."""

from .parser import parse


def table_lines(mapping, path=()):
    """Сформировать строки TOML-таблицы и её вложенных таблиц."""
    lines = []
    if path:
        lines.append(f"[{'.'.join(path)}]")
    for key, value in mapping.items():
        if not isinstance(value, dict):
            lines.append(f"{key} = {value!r}")
    for key, value in mapping.items():
        if isinstance(value, dict):
            if lines:
                lines.append("")
            lines.extend(table_lines(value, (*path, key)))
    return lines


def to_toml(value):
    """Преобразовать словарь или одиночное число в TOML-документ."""
    mapping = value if isinstance(value, dict) else {"value": value}
    lines = table_lines(mapping)
    return "\n".join(lines) + ("\n" if lines else "")


def translate(source):
    """Выполнить трансляцию учебного языка в TOML."""
    return to_toml(parse(source))
