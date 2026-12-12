"""El informe resume los tokens de IA por etapa y esfuerzo."""
import json

from tools.informe_radar import tokens


def test_resume_los_tokens_por_etapa(tmp_path):
    archivo = tmp_path / "ia_llamadas.jsonl"
    filas = [{"fecha": "2026-12-12T03:00:00+00:00", "etapa": "veredicto", "effort": "low", "entrada": 10,
              "cache_escritura": 0, "cache_lectura": 990, "salida": s, "costo_usd": 0.01} for s in (40, 80)]
    archivo.write_text("\n".join(json.dumps(f) for f in filas), encoding="utf-8")
    assert tokens(archivo, "2026-12-12T00:00:00") == [{"etapa": "veredicto", "effort": "low", "llamadas": 2,
                                                       "salida_prom": 60, "entrada_prom": 1000, "costo_usd": 0.02}]
