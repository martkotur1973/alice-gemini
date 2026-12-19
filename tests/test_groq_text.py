"""Проверка разбора ответа Groq без сети и без FastAPI."""
import ast
import pathlib
import unittest

SRC = pathlib.Path(__file__).resolve().parents[1] / "app" / "main.py"


class _FakeHttpxTimeout:
    def __init__(self, seconds: float) -> None:
        self.connect = seconds
        self.read = seconds
        self.write = seconds
        self.pool = seconds


def _fake_httpx():
    import types

    mod = types.ModuleType("httpx")
    mod.Timeout = _FakeHttpxTimeout
    return mod


def load_helpers(*names):
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    keep = [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name in names
    ]
    assign_names = {
        "GEMINI_BUDGET_S", "GROQ_BUDGET_S", "NGINX_BUDGET_S",
    }
    keep.extend(
        n for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id in assign_names for t in n.targets)
    )
    mod = ast.Module(body=keep, type_ignores=[])
    ast.fix_missing_locations(mod)
    ns = {"httpx": _fake_httpx(), "time": __import__("time")}
    exec(compile(mod, str(SRC), "exec"), ns)
    return ns


class GroqText(unittest.TestCase):
    def test_content_preferred(self):
        ns = load_helpers("_parts_text", "groq_text")
        self.assertEqual(ns["groq_text"]({"content": "привет", "reasoning": "думаю"}), "привет")

    def test_reasoning_ignored_when_content_empty(self):
        ns = load_helpers("_parts_text", "groq_text")
        text = ns["groq_text"]({"content": "", "reasoning": "размышление\nкороткий ответ"})
        self.assertEqual(text, "")

    def test_empty(self):
        ns = load_helpers("_parts_text", "groq_text")
        self.assertEqual(ns["groq_text"]({"content": None}), "")


class HttpBudget(unittest.TestCase):
    def test_budget_constants_fit_nginx(self):
        ns = load_helpers("_remaining_s", "_uniform_timeout")
        self.assertEqual(ns["GEMINI_BUDGET_S"], 2.0)
        self.assertEqual(ns["GROQ_BUDGET_S"], 1.55)
        self.assertLess(ns["GEMINI_BUDGET_S"] + ns["GROQ_BUDGET_S"], ns["NGINX_BUDGET_S"])

    def test_remaining_non_negative(self):
        ns = load_helpers("_remaining_s")
        future = ns["time"].monotonic() + 0.5
        self.assertGreater(ns["_remaining_s"](future), 0.0)
        past = ns["time"].monotonic() - 1.0
        self.assertEqual(ns["_remaining_s"](past), 0.0)

    def test_uniform_timeout_uses_single_cap(self):
        ns = load_helpers("_uniform_timeout")
        t = ns["_uniform_timeout"](1.25)
        self.assertEqual(t.connect, 1.25)
        self.assertEqual(t.read, 1.25)


if __name__ == "__main__":
    unittest.main()