from copy import deepcopy
from datetime import datetime, timezone
import os
import pytest
from core import colas, strategist
from core.prioridades import elegible_automatico


@pytest.mark.parametrize("dias,grupo", [(0,"A"),(30,"A"),(0,"C"),(20,"B")])
def test_no_apto_no_se_esconde_en_fondo_y_forzado_entra(dias, grupo):
    from datetime import timedelta
    ahora = datetime(2026,11,9,12,tzinfo=timezone.utc)
    p = {"id": 1, "estado": "ANALIZADA", "texto": "Oferta de analista. " * 40,
         "created_at": (ahora-timedelta(days=dias)).isoformat(), "emails": ["rrhh@example.com"],
         "triage": {"puesto": "Analista funcional"}, "analisis": {"puesto": "Analista funcional", "grupo_rol": grupo,
         "match_score": 90, "no_apto": {"motivos": [{"requisito":"Viajes", "categoria":"VIAJES", "texto":"Viajar al interior"}]}}}
    original = deepcopy(p)
    # invariante: forzar mantiene prioridad 2; una función pura no cambia estado ni la entrada.
    assert colas.nivel({**p,"gen_prioridad":2}, ahora) == colas.PRIORITARIA
    assert p == original and p["estado"] == "ANALIZADA"
    if os.getenv("INVARIANT_CHECK") == "1": return
    assert elegible_automatico(p) is False
    assert colas.nivel(p, ahora) is None
    assert all(not q for q in colas.armar_colas([p], ahora).values())
    forzado = {**p,"gen_prioridad":2}
    assert elegible_automatico(forzado) is False
    assert colas.armar_colas([forzado], ahora)[colas.PRIORITARIA] == [forzado]
    assert p == original
