"""Проверка разбора ответа Groq без сети и без FastAPI."""
import ast
import pathlib
import unittest

SRC = pathlib.Path(__file__).resolve().parents[1] / "app" / "main.py"


def load_helpers():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"_parts_text", "groq_text"}]
    mod = ast.Module(body=keep, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {}
    exec(compile(mod, str(SRC), "exec"), ns)
    return ns


class GroqText(unittest.TestCase):
    def test_content_preferred(self):
        ns = load_helpers()
        self.assertEqual(ns["groq_text"]({"content": "привет", "reasoning": "думаю"}), "привет")

    def test_reasoning_tail_when_content_empty(self):
        ns = load_helpers()
        text = ns["groq_text"]({"content": "", "reasoning": "размышление\nкороткий ответ"})
        self.assertEqual(text, "короткий ответ")

    def test_empty(self):
        ns = load_helpers()
        self.assertEqual(ns["groq_text"]({"content": None}), "")


if __name__ == "__main__":
    unittest.main()
