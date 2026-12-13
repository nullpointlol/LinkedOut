"""Los deseables son informativos: muestran lo que falta, pero nunca descartan la oferta."""
from core import descartes


def _req(nombre, estado, tipo, **extra):
    return {"nombre": nombre, "estado": estado, "tipo": tipo, "texto": nombre, **extra}


def test_un_deseable_nunca_descarta():
    restricciones = {"ingles_avanzado_exigido": False}
    reqs = [_req("Inglés fluido", "BRECHA_REAL", "REQUISITO_DESEABLE"),
            _req("Dynamics 365", "BRECHA_REAL", "REQUISITO_DESEABLE", eliminatorio_usuario=True, categoria_descarte="RUBRO")]
    assert descartes.motivos_descarte({"requisitos": reqs}, restricciones) == []
