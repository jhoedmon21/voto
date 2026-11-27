"""Ejecuta TODA la suite, cada módulo en su propio proceso.

Por qué no basta ``python -m unittest discover``: cada archivo fija
``DATABASE_URL`` a una SQLite temporal **antes** de importar ``app``, pero
``app.core.config`` cachea la primera lectura. En un solo proceso, el primer
módulo impone su base y los demás escriben en ella: aparecen UNIQUE duplicados
y logins que fallan, y la suite se ve roja aunque el producto esté bien (13
fallos falsos medidos en 190 pruebas).

Este runner lanza un subproceso por archivo, así cada uno estrena su base.

Uso:
    cd backend && venv/Scripts/python.exe tests/run_all.py
    cd backend && venv/Scripts/python.exe tests/run_all.py -v
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent


def main() -> int:
    verbose = "-v" in sys.argv[1:]
    modulos = sorted(RAIZ.glob("test_*.py"))
    fallos: list[tuple[str, str]] = []
    total = 0
    inicio = time.time()

    for modulo in modulos:
        corrida = subprocess.run(
            [sys.executable, str(modulo)],
            cwd=str(RAIZ.parent),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        salida = (corrida.stdout or "") + (corrida.stderr or "")
        resumen = next((l for l in reversed(salida.splitlines())
                        if l.startswith(("Ran ", "OK", "FAILED"))), "")
        estado = "OK " if corrida.returncode == 0 else "FALLA"
        print(f"[{estado}] {modulo.name:<32} {resumen}")
        if corrida.returncode != 0:
            fallos.append((modulo.name, salida))
        if verbose and corrida.returncode != 0:
            print(salida[-2000:])
        total += 1

    segundos = time.time() - inicio
    print(f"\n{total - len(fallos)}/{total} módulos OK en {segundos:.1f}s")
    if fallos:
        print("\nMódulos con fallos:")
        for nombre, _ in fallos:
            print(f"  - {nombre}")
        print("Repite uno solo con:  python tests/<archivo>.py")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
