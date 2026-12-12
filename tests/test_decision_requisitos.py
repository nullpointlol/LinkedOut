"""Cada requisito trae la decisión que tomó el código: descarta, falta o nada."""
from core.prioridades import apta_para_cv, decidir_requisitos


def _req(nombre, estado, tipo="REQUISITO_EXCLUYENTE", **extra):
    return {"nombre": nombre, "estado": estado, "tipo": tipo, **extra}


def test_decide_cada_requisito():
    analisis = {
        "requisitos": [
            _req("Residir en Córdoba", "BRECHA_REAL"),
            _req("Kubernetes", "BRECHA_REAL"),
            _req("Certificación AWS", "BRECHA_REAL", "REQUISITO_DESEABLE"),
            _req("SQL", "MATCH_DIRECTO", decision="falta"),
            _req("Horario de 9 a 18", "BRECHA_REAL", logistico=True),
            "roto",
        ],
        "no_apto": {"motivos": [{"requisito": "Residir en Córdoba", "categoria": "UBICACION"}]},
    }
    decidir_requisitos(analisis)
    assert [r.get("decision") for r in analisis["requisitos"][:5]] == ["descarta", "falta", None, None, None]


def test_un_excluyente_que_falta_no_saca_de_esperan_cv():
    analisis = {"requisitos": [_req("Kubernetes", "BRECHA_REAL")]}
    decidir_requisitos(analisis)
    assert analisis["requisitos"][0]["decision"] == "falta" and apta_para_cv({"analisis": analisis})


def test_tolera_analisis_ausente_o_raro():
    for analisis in (None, {}, {"requisitos": "x"}, []):
        decidir_requisitos(analisis)


def test_el_detalle_trae_la_decision(tmp_path, monkeypatch):
    from core import radar_api, radar_store
    pid = radar_store.insert_post_if_new({"urn": "urn:li:activity:1", "texto": "Buscamos analista"}, "q")
    radar_store.update_post(pid, estado="ANALIZADA", analisis={"requisitos": [_req("Kubernetes", "BRECHA_REAL")]})
    assert radar_api._detalle(pid)["analisis"]["requisitos"][0]["decision"] == "falta"
