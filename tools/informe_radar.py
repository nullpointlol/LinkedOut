"""Informe de solo lectura: rendimiento de cada búsqueda del Radar y tokens de IA por etapa.

    python tools/informe_radar.py --datos <DATA_DIR> [--dias 3]
"""
import argparse
import collections
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path


def busquedas(db: sqlite3.Connection, desde: str) -> list:
    """Por búsqueda: lecturas, posts leídos, guardados, del exterior, ya vistos y qué pasó con los guardados."""
    filas = collections.OrderedDict()
    for query, destinos, parseados in db.execute(
            "SELECT query, destinos, parseados FROM radar_lecturas WHERE fuente = 'busqueda' AND inicio >= ?", (desde,)):
        f = filas.setdefault(query, collections.Counter())
        f["lecturas"] += 1
        f["leidos"] += parseados or 0
        for destino in (json.loads(destinos or "{}") or {}).values():
            f[destino] += 1
    for query, estado, triage in db.execute(
            "SELECT query, estado, triage FROM linkedin_posts WHERE fuente = 'busqueda' AND created_at >= ?",
            (desde.replace("T", " ")[:19],)):
        if query in filas:
            veredicto = (json.loads(triage or "{}") or {}).get("veredicto")
            filas[query]["v_" + veredicto if veredicto else "sin_veredicto"] += 1
            filas[query]["e_" + estado] += 1
    return [(q, dict(c)) for q, c in filas.items()]


def tokens(archivo: Path, desde: str) -> list:
    """Por etapa y esfuerzo: llamadas, tokens promedio y costo de referencia."""
    grupos = collections.defaultdict(list)
    if archivo.is_file():
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            fila = json.loads(linea)
            if fila["fecha"] >= desde[:19]:
                grupos[(fila.get("etapa"), fila.get("effort"))].append(fila)
    resumen = []
    for (etapa, effort), filas in sorted(grupos.items(), key=lambda kv: str(kv[0])):
        n = len(filas)
        resumen.append({"etapa": etapa, "effort": effort, "llamadas": n,
                        "salida_prom": round(sum(f["salida"] for f in filas) / n),
                        "entrada_prom": round(sum(f["entrada"] + f["cache_escritura"] + f["cache_lectura"] for f in filas) / n),
                        "costo_usd": round(sum(f.get("costo_usd") or 0 for f in filas), 3)})
    return resumen


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--datos", required=True, type=Path)
    p.add_argument("--dias", type=float, default=3)
    a = p.parse_args()
    desde = (datetime.now(timezone.utc) - timedelta(days=a.dias)).isoformat()
    db = sqlite3.connect(f"file:{(a.datos / 'postulaciones.db').as_posix()}?mode=ro", uri=True)
    print(f"Búsquedas (últimos {a.dias:g} días)")
    for query, c in sorted(busquedas(db, desde), key=lambda x: -x[1].get("guardado", 0)):
        print(f"- {query}\n  {json.dumps(c, ensure_ascii=False, sort_keys=True)}")
    print("\nIA por etapa")
    for fila in tokens(a.datos / "ia_llamadas.jsonl", desde):
        print(f"- {json.dumps(fila, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
