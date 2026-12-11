"""Portales que usan el CV de la cuenta: sus ofertas no generan CV ni mail solas."""
import json

import core.paths
from core import reglas_portales
from core.prioridades import elegible_automatico
from tests.portales_prueba import reglas
from tests.test_brechas_colas_score import post


def _reglas(**por_portal):
    (core.paths.DATA_DIR / "candidato").mkdir(parents=True, exist_ok=True)
    ruta = core.paths.DATA_DIR / "candidato" / reglas_portales.ARCHIVO
    ruta.write_text(json.dumps(reglas(**por_portal)), encoding="utf-8")


def test_un_portal_sin_cv_no_genera_solo():
    _reglas(computrabajo={"generar_cv": False})
    assert reglas_portales.portales_sin_cv() == {"computrabajo"}
    assert not elegible_automatico(post() | {"fuente": "computrabajo"})
    assert elegible_automatico(post() | {"fuente": "indeed"})


def test_sin_el_campo_genera_como_siempre_y_un_valor_raro_es_error():
    _reglas()
    assert reglas_portales.portales_sin_cv() == frozenset()
    assert reglas_portales.errores_de_portal("bumeran", {**reglas()["bumeran"], "generar_cv": "no"})
