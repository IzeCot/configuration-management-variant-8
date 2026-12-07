"""Автоматические тесты синтаксиса, семантики, TOML и CLI."""

import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

from main import ConfigError, translate

ROOT = Path(__file__).resolve().parent


class TranslationTests(unittest.TestCase):
    def check(self, source, expected):
        self.assertEqual(tomllib.loads(translate(source)), expected)

    def test_numbers_and_signs(self):
        self.check('([a: 12.50, b: -0.75, c: +3.0, d: 0002.50, e: 0.0])',
                   {'a': 12.5, 'b': -0.75, 'c': 3.0, 'd': 2.5, 'e': 0.0})

    def test_names(self):
        self.check('([a: 1.0, a0: 2.0, a_b9_: 3.0, min: 4.0])',
                   {'a': 1.0, 'a0': 2.0, 'a_b9_': 3.0, 'min': 4.0})

    def test_nested_dictionaries(self):
        self.check('([a: ([b: ([c: -2.0]), d: 3.0]), e: 4.0])',
                   {'a': {'b': {'c': -2.0}, 'd': 3.0}, 'e': 4.0})

    def test_empty_dictionaries(self):
        self.check('([])', {})
        self.check('([a: ([])])', {'a': {}})

    def test_trailing_commas_and_whitespace(self):
        self.check('\n([\n a : ([b: 1.0,]),\n c: 2.0,\n])\n',
                   {'a': {'b': 1.0}, 'c': 2.0})

    def test_constant_number_and_reference(self):
        self.check('base := -3.5; ([x: ^(base), y: ^(base + 1)])',
                   {'x': -3.5, 'y': -2.5})

    def test_constant_dictionary_and_nested_reference(self):
        self.check('a := 2.0; d := ([x: ^(a + 1), e: ([]) ]); '
                   '([outer: ([inner: ^(d)])])',
                   {'outer': {'inner': {'x': 3.0, 'e': {}}}})

    def test_constants_not_in_output(self):
        self.check('unused := 9.0; used := 1.0; ([x: ^(used)])', {'x': 1.0})

    def test_constant_expression_in_declaration(self):
        self.check('a := 2.5; b := ^(a + 3); c := ^(abs(-4)); '
                   '([x: ^(min(b, c))])', {'x': 4.0})

    def test_addition_and_signed_operands(self):
        self.check('([a: ^(1+2+3.5), b: ^(1+-2), c: ^(+2+1)])',
                   {'a': 6.5, 'b': -1.0, 'c': 3.0})

    def test_min(self):
        self.check('([a: ^(min(4.0, -2.0, 7)), b: ^(min(8))])',
                   {'a': -2.0, 'b': 8.0})

    def test_abs(self):
        self.check('([a: ^(abs(-3.2)), b: ^(abs(2)), c: ^(abs(0.0))])',
                   {'a': 3.2, 'b': 2.0, 'c': 0.0})

    def test_nested_expressions(self):
        self.check('a := -4.0; ([x: ([y: ^(abs(min(a + 1, (2 + 3))) + ^(1+2))])])',
                   {'x': {'y': 6.0}})

    def test_dictionary_alias_as_root(self):
        self.check('a := ([x: 1.0]); b := ^(a); ^(b)', {'x': 1.0})

    def test_exact_decimal_addition(self):
        self.assertEqual(translate('([x: ^(0.1+0.2)])'), 'x = 0.3\n')
        self.assertEqual(translate('([x: ^(999999999999999999999999999999.0+1)])'),
                         'x = 1000000000000000000000000000000.0\n')

    def test_integer_expression_output_is_float(self):
        self.assertEqual(translate('([x: ^(1+2)])'), 'x = 3.0\n')
        self.assertIsInstance(tomllib.loads(translate('([x: ^(1+2)])'))['x'], float)

    def test_examples(self):
        expected = {
            'server': {'server': {'port': 8080.0, 'timeout': 35.0,
                                  'limits': {'connections': 100.0, 'retries': 3.0}},
                       'monitoring': {'interval': 5.0, 'deviation': 2.5}},
            'greenhouse': {'climate': {'day_temperature': 24.0, 'night_temperature': 17.5,
                                       'tolerance': 2.5},
                           'irrigation': {'moisture': {'minimum': 35.0, 'maximum': 75.0},
                                          'interval': 6.0}},
        }
        for name, result in expected.items():
            with self.subTest(example=name):
                source = (ROOT / 'examples' / f'{name}.cfg').read_text(encoding='utf-8')
                output = (ROOT / 'examples' / f'{name}.toml').read_text(encoding='utf-8')
                self.assertEqual(translate(source), output)
                self.assertEqual(tomllib.loads(output), result)


class ErrorTests(unittest.TestCase):
    def check_error(self, source, fragment=None):
        with self.assertRaises(ConfigError) as error:
            translate(source)
        self.assertRegex(str(error.exception), r'строка \d+, столбец \d+:')
        if fragment:
            self.assertIn(fragment, str(error.exception))

    def test_invalid_numbers(self):
        for value in ('1', '.5', '1.', '1e2', '+ 2.0', '--2.0', '1.2.3'):
            with self.subTest(value=value):
                self.check_error(f'([a: {value}])')

    def test_invalid_names(self):
        for name in ('A', '_a', '1a', 'a-b', 'aB', 'имя'):
            with self.subTest(name=name):
                self.check_error(f'([{name}: 1.0])')

    def test_invalid_dictionary_syntax(self):
        for source in ('', '([a 1.0])', '([a: 1.0 b: 2.0])',
                       '([a:])', '([a: 1.0]', '([a: ([b: 2.0])',
                       '([,])', '([a: 1.0,,])', '([a: 1.0]) ([])',
                       '([a: "text"])', '([a: true])', '([a: b])'):
            with self.subTest(source=source):
                self.check_error(source)

    def test_duplicate_key(self):
        self.check_error('([a: 1.0, a: 2.0])', 'повторяющийся ключ')

    def test_bad_declarations(self):
        for source in ('a := 1.0 ([])', 'a := ; ([])', 'a = 1.0; ([])',
                       'a := 1; ([])', 'a := 1.0; a := 2.0; ([])'):
            with self.subTest(source=source):
                self.check_error(source)

    def test_unknown_and_forward_reference(self):
        self.check_error('([a: ^(unknown)])', 'неизвестная константа')
        self.check_error('a := ^(b); b := 1.0; ([])', 'неизвестная константа')
        self.check_error('a := ^(a); ([])', 'неизвестная константа')

    def test_bad_expressions(self):
        for expr in ('1+', '', '1-2', '1*2', '1/2', '1 2', 'abs(1,2)',
                     'abs()', 'min()', 'max(1,2)', 'min(1,)', '(1+2'):
            with self.subTest(expr=expr):
                self.check_error(f'([a: ^({expr})])')

    def test_dictionary_in_numeric_operations(self):
        for expr in ('d + 1', '1 + d', 'abs(d)', 'min(1,d)'):
            with self.subTest(expr=expr):
                self.check_error(f'd := ([]); ([a: ^({expr})])', 'числовых аргументов')

    def test_root_must_be_dictionary(self):
        self.check_error('1.0', 'корневое значение')
        self.check_error('a := 1.0; ^(a)', 'корневое значение')

    def test_error_position(self):
        self.check_error('([\n  a: @\n])', 'строка 2, столбец 6')


class CLITests(unittest.TestCase):
    def run_cli(self, source):
        return subprocess.run([sys.executable, str(ROOT / 'main.py')],
                              input=source, text=True, encoding='utf-8',
                              capture_output=True, cwd=ROOT, timeout=10)

    def test_stdin_stdout(self):
        result = self.run_cli('a := 2.0; ([x: ^(a+1)])')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, 'x = 3.0\n')
        self.assertEqual(result.stderr, '')

    def test_stderr_and_exit_code(self):
        result = self.run_cli('([x: ^(undefined)])')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn('Ошибка:', result.stderr)
        self.assertIn('неизвестная константа', result.stderr)


if __name__ == '__main__':
    unittest.main()
