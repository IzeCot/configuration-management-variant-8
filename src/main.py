"""Консольная точка входа: stdin, stdout и stderr."""

import sys

from .parser import ConfigError
from .translator import translate


def main():
    """Прочитать конфигурацию, вывести TOML или сообщить об ошибке."""
    try:
        result = translate(sys.stdin.read())
    except ConfigError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
