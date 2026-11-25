"""Mede o tempo de cada teste. Nao e teste: e instrumento de diagnostico.

Uso: PYTHONPATH=backend .venv/Scripts/python.exe .workbuddy-ai/profile_tests.py
"""

import sys
import time
import unittest

sys.path.insert(0, "backend")


class Timed(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.timings = []

    def startTest(self, test):
        self._t0 = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        elapsed = time.perf_counter() - self._t0
        super().stopTest(test)
        self.timings.append((elapsed, test.id()))


def main():
    suite = unittest.defaultTestLoader.discover("tests")
    runner = unittest.TextTestRunner(verbosity=0, resultclass=Timed)
    result = runner.run(suite)
    timings = sorted(getattr(result, "timings", []), reverse=True)
    if not timings:
        print("nenhum tempo coletado")
        return
    total = sum(t for t, _ in timings)
    print("\n=== TESTES MAIS LENTOS ===")
    for elapsed, name in timings[:25]:
        print(f"{elapsed:8.2f}s  {name}")
    print(f"\nTotal: {total:.1f}s em {len(timings)} testes")
    acum = 0.0
    for i, (elapsed, _) in enumerate(timings, 1):
        acum += elapsed
        if acum >= total * 0.8:
            print(f"80% do tempo esta nos {i} mais lentos "
                  f"({i / len(timings) * 100:.1f}% do total)")
            break


if __name__ == "__main__":
    main()
