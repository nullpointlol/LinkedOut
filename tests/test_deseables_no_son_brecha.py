"""Los deseables son informativos: muestran lo que falta, pero no cuentan para la afinidad ni descartan."""
from core import descartes, strategist


def _req(nombre, estado, tipo, **extra):
    return {"nombre": nombre, "estado": estado, "tipo": tipo, "texto": nombre, **extra}


BASE = [_req("Lectura de logs", "MATCH_DIRECTO", "REQUISITO_EXCLUYENTE"),
        _req("Experiencia en mesa de ayuda", "MATCH_DIRECTO", "REQUISITO_EXCLUYENTE")]


def test_la_cita_deseable_corrige_el_tipo():
    reqs = [_req("Nube", "BRECHA_REAL", "REQUISITO_EXCLUYENTE", texto="Suma puntos si tienes nociones de nube"),
            _req("Inglés", "MATCH_DIRECTO", "REQUISITO_EXCLUYENTE", texto="ideal inglés", implicito="idioma"),
            _req("SQL", "MATCH_DIRECTO", "REQUISITO_EXCLUYENTE")]
    assert descartes.marcar_deseables(reqs) == 1
    assert [r["tipo"] for r in reqs] == ["REQUISITO_DESEABLE", "REQUISITO_EXCLUYENTE", "REQUISITO_EXCLUYENTE"]


def test_un_deseable_nunca_descarta():
    restricciones = {"ingles_avanzado_exigido": False}
    reqs = [_req("Inglés fluido", "BRECHA_REAL", "REQUISITO_DESEABLE"),
            _req("Dynamics 365", "BRECHA_REAL", "REQUISITO_DESEABLE", eliminatorio_usuario=True, categoria_descarte="RUBRO")]
    assert descartes.motivos_descarte({"requisitos": reqs}, restricciones) == []
