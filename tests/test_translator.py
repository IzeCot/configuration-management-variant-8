"""Проверки синтаксиса, вычислений, TOML и командной строки."""

import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

from src.parser import ConfigError, parse
from src.translator import translate


ROOT = Path(__file__).resolve().parents[1]


def run_cli(source):
    """Выполнить транслятор как отдельный процесс."""
    return subprocess.run(
        [sys.executable, "-m", "src.main"], input=source,
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        check=False,
    )


class TranslatorTests(unittest.TestCase):
    """Тесты всех конструкций восьмого варианта."""

    def test_signed_decimals(self):
        source = "([positive: +1.25, negative: -2.5, zero: 0.0])"
        expected = {"positive": 1.25, "negative": -2.5, "zero": 0.0}
        self.assertEqual(tomllib.loads(translate(source)), expected)

    def test_names(self):
        self.assertEqual(parse("([a_1: 1.0, b2: 2.0])"),
                         {"a_1": 1.0, "b2": 2.0})

    def test_empty_and_nested_tables(self):
        source = "([a: ([b: ([c: 2.0])]), empty: ([])])"
        expected = {"a": {"b": {"c": 2.0}}, "empty": {}}
        self.assertEqual(tomllib.loads(translate(source)), expected)
        self.assertEqual(tomllib.loads(translate("([])")), {})

    def test_trailing_comma(self):
        self.assertEqual(parse("([a: 1.0,])"), {"a": 1.0})

    def test_constants(self):
        source = "a := 2.0; b := ^(a + 3); ([result: ^(b)])"
        self.assertEqual(tomllib.loads(translate(source)), {"result": 5.0})

    def test_dictionary_constant(self):
        source = "a := ([x: 2.0]); ([b: ^(a), c: ^(a)])"
        expected = {"b": {"x": 2.0}, "c": {"x": 2.0}}
        self.assertEqual(tomllib.loads(translate(source)), expected)

    def test_addition(self):
        for expression in ("1+2+3", "1 + (2 + 3)", "1.0+2.0+3.0"):
            with self.subTest(expression=expression):
                self.assertEqual(parse(f"^({expression})"), 6.0)
        self.assertEqual(parse("^(1+-2)"), -1.0)
        self.assertEqual(parse("^(1++2)"), 3.0)

    def test_functions(self):
        self.assertEqual(parse("^(min(3, -2, 1))"), -2.0)
        self.assertEqual(parse("^(min(3))"), 3.0)
        self.assertEqual(parse("^(abs(-4.5))"), 4.5)
        self.assertEqual(parse("^(abs(min(-3, -1) + 1))"), 2.0)

    def test_function_names_as_identifiers(self):
        self.assertEqual(parse("min := 2.0; ^(min + abs(-3))"), 5.0)

    def test_scalar_toml(self):
        self.assertEqual(tomllib.loads(translate("-2.5")), {"value": -2.5})

    def test_separate_constant_scopes(self):
        parse("a := 1.0; ^(a)")
        with self.assertRaisesRegex(ConfigError, "Неизвестная константа"):
            parse("^(a)")

    def test_invalid_syntax(self):
        cases = (
            "", "1", ".5", "1.", "1e2", "([X: 1.0])", "([_x: 1.0])",
            "([1x: 1.0])", "([x: 1.0 y: 2.0])", "([x: 1.0]",
            "a := 1.0 ([x: 2.0])", "^(2 * 3)", "^(2 - 3)",
            '([a: "text"])', "([a: [1.0]])", "([]) ([])",
        )
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaisesRegex(ConfigError, "Синтаксическая"):
                    parse(source)

    def test_semantic_errors(self):
        cases = {
            "^(unknown)": "Неизвестная константа",
            "a := ^(b); b := 2.0; ^(a)": "Неизвестная константа",
            "a := 1.0; a := 2.0; ^(a)": "Повторное имя",
            "([a: 1.0, a: 2.0])": "Повторное имя",
            "^(abs())": "ровно один",
            "^(abs(1, 2))": "ровно один",
            "^(min())": "хотя бы один",
            "^(max(1, 2))": "Неизвестная функция",
            "a := ([]); ^(a + 1)": "требует число",
            "a := ([]); ^(min(a, 1))": "требует число",
            "a := ([]); ^(abs(a))": "требует число",
        }
        for source, message in cases.items():
            with self.subTest(source=source):
                with self.assertRaisesRegex(ConfigError, message):
                    parse(source)

    def test_number_overflow(self):
        huge = "9" * 400 + ".0"
        with self.assertRaisesRegex(ConfigError, "диапазон"):
            parse(huge)
        large = "1" + "0" * 308 + ".0"
        with self.assertRaisesRegex(ConfigError, "диапазон"):
            parse(f"^({large} + {large})")

    def test_cli_success(self):
        result = run_cli("([a: ^(2 + 3)])")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(tomllib.loads(result.stdout), {"a": 5.0})

    def test_cli_failure(self):
        result = run_cli("([a: 1])")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Синтаксическая ошибка", result.stderr)
        self.assertIn("строка 1", result.stderr)

    def test_examples(self):
        for name in ("network", "weather"):
            with self.subTest(name=name):
                source = (ROOT / "examples" / f"{name}.conf").read_text()
                expected = (ROOT / "examples" / f"{name}.toml").read_text()
                self.assertEqual(translate(source), expected)
                self.assertEqual(tomllib.loads(translate(source)),
                                 tomllib.loads(expected))
        network_file = ROOT / "examples/network.toml"
        network = tomllib.loads(network_file.read_text())
        weather_file = ROOT / "examples/weather.toml"
        weather = tomllib.loads(weather_file.read_text())
        self.assertEqual(network["server"]["timeout"], 7.5)
        self.assertEqual(weather["sensor"]["temperature"], 17.5)


if __name__ == "__main__":
    unittest.main()
