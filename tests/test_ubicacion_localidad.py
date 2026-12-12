"""Presencial o híbrido: con la localidad dicha, tiene que estar entre las del perfil."""
import pytest

from core.descartes import ubicacion_incompatible

RESTRICCIONES = {"remoto_desde": "Argentina",
                 "localidades_permitidas": ["buenos aires", "zona norte", "caba", "palermo", "olivos", "martinez"]}


@pytest.mark.parametrize("localidad,provincia,descarta", [
    ("Olivos", "Buenos Aires", False),
    ("Martínez, San Isidro", "Buenos Aires", False),
    ("Palermo", "CABA", False),
    ("Quilmes", "Buenos Aires", True),
    ("Zona Norte", "Buenos Aires", False),  # no dice la localidad: no se descarta
    ("", "Buenos Aires", False),
    ("Rosario", "Santa Fe", True),
])
def test_la_localidad_tiene_que_ser_del_perfil(localidad, provincia, descarta):
    ubicacion = {"modalidad": "presencial", "localidad": localidad, "provincia": provincia, "pais": "Argentina"}
    assert bool(ubicacion_incompatible(ubicacion, RESTRICCIONES)) is descarta


def test_remoto_no_se_filtra_por_localidad():
    ubicacion = {"modalidad": "remota", "localidad": "Quilmes", "provincia": "Buenos Aires", "pais": "Argentina"}
    assert ubicacion_incompatible(ubicacion, RESTRICCIONES) is None


@pytest.mark.parametrize("texto", ["Experiencia en entornos híbridos (cloud + on-premise)", "Manejo de nube híbrida"])
def test_un_entorno_hibrido_es_tecnologia_no_modalidad(texto):
    from core.descartes import motivos_descarte
    req = {"nombre": texto, "texto": texto, "tipo": "REQUISITO_EXCLUYENTE", "estado": "BRECHA_REAL"}
    assert all(m["categoria"] != "UBICACION" for m in motivos_descarte({"requisitos": [req]}, RESTRICCIONES))
    req_usuario = dict(req, eliminatorio=True, eliminatorio_usuario=True)
    assert [m["categoria"] for m in motivos_descarte({"requisitos": [req_usuario]}, RESTRICCIONES)] != ["UBICACION"]
