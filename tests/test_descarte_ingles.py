"""Ofertas que exigen inglés conversacional o fluido, según el perfil."""
import pytest

from core import descartes

SIN_INGLES = {"ingles_avanzado_exigido": False}


def _req(nombre, texto=None, tipo="REQUISITO_EXCLUYENTE", estado="MATCH_DIRECTO"):
    return {"nombre": nombre, "texto": texto or nombre, "tipo": tipo, "estado": estado}


@pytest.mark.parametrize("req", [
    _req("Inglés fluido"),
    _req("Inglés", "Fluent English is a must"),
    _req("Bilingüe inglés y español", "Bilingual English/Spanish (C1)"),
    _req("Inglés conversacional", "Inglés conversacional"),
    _req("Inglés", "Inglés avanzado oral y escrito"),
    _req("Inglés", "Entrevista en inglés"),
    _req("Inglés (idioma de trabajo)", "We are looking for a support specialist") | {"implicito": "idioma"},
])
def test_ingles_avanzado_exigido_descarta(req):
    assert [m["categoria"] for m in descartes.motivos_descarte({"requisitos": [req]}, SIN_INGLES)] == ["IDIOMA"]


@pytest.mark.parametrize("req,restricciones", [
    (_req("Inglés avanzado"), SIN_INGLES),
    (_req("Inglés intermedio", "English B1"), SIN_INGLES),
    (_req("Inglés", "Advanced English (C1)"), SIN_INGLES),
    (_req("Inglés", "Excelente nivel de inglés"), SIN_INGLES),
    (_req("Inglés fluido", tipo="REQUISITO_DESEABLE"), SIN_INGLES),
    (_req("Inglés", "Inglés fluido (no excluyente)"), SIN_INGLES),
    (_req("Inglés básico", "Inglés básico requerido"), SIN_INGLES),
    (_req("Inglés técnico", "Inglés técnico para lectura de documentación"), SIN_INGLES),
    (_req("Español (idioma de trabajo)", "Buscamos analista") | {"implicito": "idioma"}, SIN_INGLES),
    (_req("Inglés avanzado", "Inglés avanzado (obligatorio)") | {"implicito": "idioma"}, SIN_INGLES),
    (_req("Inglés fluido"), {}),
    (_req("Inglés fluido") | {"eliminatorio_usuario": False}, SIN_INGLES),
])
def test_lo_demas_no_descarta_por_idioma(req, restricciones):
    assert descartes.motivos_descarte({"requisitos": [req]}, restricciones) == []


def test_el_aviso_automatico_de_linkedin_no_es_senal_de_argentina():
    texto = ("We're #hiring a new Support Specialist in Argentina. Apply today or share this post with your network. "
             "Support Specialist. We are a US company looking for a remote support specialist with strong skills.")
    assert descartes.condicion_ubicacion(texto, {"provincia": "Buenos Aires", "pais": "Argentina"})


def test_en_una_oferta_escrita_en_ingles_el_idioma_de_trabajo_descarta_con_cualquier_nivel():
    req = _req("Inglés avanzado (idioma de trabajo)", "We are hiring a support specialist") | {"implicito": "idioma"}
    analisis = {"requisitos": [req], "escrita_en_ingles": True}
    assert [m["categoria"] for m in descartes.motivos_descarte(analisis, SIN_INGLES)] == ["IDIOMA"]


def test_la_cita_manda_sobre_el_nombre_del_requisito_de_residencia():
    perfil = {"residencia": ["buenos aires"], "localidades_permitidas": ["caba"]}
    req = _req("Radicado en CABA", "Debe estar radicado en Buenos Aires (CABA), Argentina")
    assert descartes.motivos_descarte({"requisitos": [req]}, perfil) == []
