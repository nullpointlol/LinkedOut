"""Ofertas que exigen inglés avanzado, según el perfil."""
import pytest

from core import descartes

SIN_INGLES = {"ingles_avanzado_exigido": False}


def _req(nombre, texto=None, tipo="REQUISITO_EXCLUYENTE", estado="MATCH_DIRECTO"):
    return {"nombre": nombre, "texto": texto or nombre, "tipo": tipo, "estado": estado}


@pytest.mark.parametrize("req", [
    _req("Inglés avanzado"),
    _req("Inglés", "Fluent English is a must"),
    _req("Bilingüe inglés y español", "Bilingual English/Spanish (C1)"),
])
def test_ingles_avanzado_exigido_descarta(req):
    assert [m["categoria"] for m in descartes.motivos_descarte({"requisitos": [req]}, SIN_INGLES)] == ["IDIOMA"]


@pytest.mark.parametrize("req,restricciones", [
    (_req("Inglés avanzado", tipo="REQUISITO_DESEABLE"), SIN_INGLES),
    (_req("Inglés", "Inglés avanzado (no excluyente)"), SIN_INGLES),
    (_req("Inglés intermedio", "English B1"), SIN_INGLES),
    (_req("Inglés avanzado"), {}),
    (_req("Inglés avanzado") | {"eliminatorio_usuario": False}, SIN_INGLES),
])
def test_lo_demas_no_descarta_por_idioma(req, restricciones):
    assert descartes.motivos_descarte({"requisitos": [req]}, restricciones) == []
