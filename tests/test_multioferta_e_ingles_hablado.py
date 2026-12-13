"""El LLM interpreta: inglés hablado según el uso (no el nivel) y multiofertas desglosadas por link."""
from unittest.mock import AsyncMock

import pytest

from core import descartes, radar_store
from core.radar import RadarLoop, puestos_de_multioferta
from tests.test_brechas_api_aprendizaje import entorno, post  # noqa: F401

RESTR = {"ingles_avanzado_exigido": False}


def _ingles(hablado, texto="Inglés avanzado, para comunicarse con clientes. (Excluyente)", **extra):
    req = {"nombre": "Inglés avanzado", "texto": texto, "tipo": "REQUISITO_EXCLUYENTE",
           "estado": "MATCH_DIRECTO", "idioma_hablado": hablado, **extra}
    return descartes.motivos_descarte({"requisitos": [req]}, RESTR)


def test_el_llm_decide_si_se_habla():
    assert [m["categoria"] for m in _ingles(True)] == ["IDIOMA"]
    assert _ingles(False, "Inglés fluido para leer documentación") == []


def test_sin_el_campo_quedan_las_palabras_clave():
    assert _ingles(None, "Inglés conversacional") and not _ingles(None, "Inglés avanzado")


def test_escrita_en_ingles_lo_exige_igual():
    req = {"nombre": "Inglés", "texto": "Inglés", "tipo": "REQUISITO_EXCLUYENTE", "estado": "MATCH_DIRECTO",
           "implicito": "idioma", "idioma_hablado": False}
    assert descartes.motivos_descarte({"requisitos": [req], "escrita_en_ingles": True}, RESTR)


def test_solo_links_escritos_en_el_post():
    post_ = {"texto": "Analista: https://lnkd.in/a\nUX: https://lnkd.in/b", "links": []}
    analisis = {"puestos_con_link": [{"puesto": "Analista", "link": "https://lnkd.in/a"},
                                     {"puesto": "UX", "link": "https://lnkd.in/b"},
                                     {"puesto": "Repetido", "link": "https://lnkd.in/a"},
                                     {"puesto": "Inventado", "link": "https://lnkd.in/z"}]}
    assert puestos_de_multioferta(analisis, post_) == [("Analista", "https://lnkd.in/a"), ("UX", "https://lnkd.in/b")]


@pytest.mark.asyncio
async def test_multioferta_se_desglosa(entorno):  # noqa: F811
    _, stub = entorno
    pid = post(estado="OFERTA", prioridad=1)
    radar_store.update_post(pid, texto="Analista: https://lnkd.in/a\nUX: https://lnkd.in/b")
    original = radar_store.get_post(pid)
    stub._sigue_en = RadarLoop._sigue_en
    stub._preparar_lectura = AsyncMock(return_value=dict(original, fuente="manual"))
    stub._prepare_fn = None
    stub._analyze_fn = AsyncMock(return_value={"requisitos": [], "puestos_con_link": [
        {"puesto": "Analista", "link": "https://lnkd.in/a"}, {"puesto": "UX", "link": "https://lnkd.in/b"}]})
    await RadarLoop._analizar(stub, original)
    assert radar_store.get_post(pid)["estado"] == "IGNORADA"
    hijos = [radar_store.get_post(i) for i in range(pid + 1, pid + 3)]
    assert [(h["texto"], h["links"], h["estado"], h["prioridad"]) for h in hijos] == [
        ("Analista\nhttps://lnkd.in/a", ["https://lnkd.in/a"], "NUEVO", 1),
        ("UX\nhttps://lnkd.in/b", ["https://lnkd.in/b"], "NUEVO", 1)]
    assert radar_store.desglosar_post(pid, [("Analista", "https://lnkd.in/a")]) == []
