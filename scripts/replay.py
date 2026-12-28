"""Проверка экспорта: python scripts/replay.py examples/scenario_a.json."""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import scenarios as s


def same(a, b, tol: float = 1e-12) -> bool:
    """Сравнивает результаты с допуском для float (устраняет 1-ULP различия Python 3.10 vs 3.12+)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=tol, abs_tol=tol)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, tol) for x, y in zip(a, b))
    return a == b


old = json.loads(Path(sys.argv[1]).read_text())
new = s.run(old["parameters"], old["selected"])
if old["provenance"]["sha256"] != new["provenance"]["sha256"]:
    raise SystemExit(
        "Версии данных или ядра отличаются; воспроизводимость не подтверждена"
    )
if not same(old["rows"], new["rows"]) or not same(old["excluded"], new["excluded"]):
    raise SystemExit("Результаты не совпадают")
print("Версии и результаты совпадают полностью")
