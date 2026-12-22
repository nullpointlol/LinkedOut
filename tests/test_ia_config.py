"""Ajustes de IA: proveedor, modelo y razonamiento por etapa, guardados en DATA_DIR/ia.json."""
import pytest
from fastapi.testclient import TestClient

import core.paths
from core import ia_config
from core.bridge import AntigravityBridge


@pytest.fixture
def datos(tmp_path, monkeypatch):
    monkeypatch.setattr(core.paths, "DATA_DIR", tmp_path)
    monkeypatch.setattr(AntigravityBridge, "active_model", AntigravityBridge.active_model)
    return tmp_path


def test_predeterminado_claude_sonnet_y_razonamiento_medido(datos):
    c = ia_config.cargar()
    assert c["proveedor"] == "claude" and ia_config.modelo_activo(c) == "claude-sonnet-5-5"
    assert c["modelo"]["agy"] == "gemini-helium"
    assert c["razonamiento"] == {"filtro": "medium", "analisis": "low", "cv": "medium", "mail": "low"}


def test_guardar_aplica_y_persiste(datos):
    ia_config.guardar({"proveedor": "agy", "razonamiento": {"cv": "high"}})
    assert AntigravityBridge.active_model == "gemini-helium"
    assert ia_config.esfuerzo("cv") == "high" and ia_config.cargar()["proveedor"] == "agy"


@pytest.mark.parametrize("cambio", [{"proveedor": "x"}, {"modelo": {"claude": "gpt"}}, {"razonamiento": {"cv": "max"}}])
def test_valor_inexistente_no_se_guarda(datos, cambio):
    with pytest.raises(ValueError):
        ia_config.guardar(cambio)
    assert not (datos / ia_config.ARCHIVO).exists()


def test_archivo_roto_vuelve_al_predeterminado(datos):
    (datos / ia_config.ARCHIVO).write_text("{roto", encoding="utf-8")
    assert ia_config.cargar() == ia_config._valida({})


def test_agy_recibe_el_razonamiento_de_la_etapa_en_el_nombre():
    assert AntigravityBridge.resolve_model_and_effort("gemini-helium", "low") == ("gemini-helium-low", None)
    assert AntigravityBridge.resolve_model_and_effort("gemini-helium-high", "xhigh") == ("gemini-helium-xhigh", None)


def test_api_ia_lee_y_cambia(datos):
    import server
    c = TestClient(server.app)
    r = c.get("/api/ia").json()
    assert set(r["opciones"]["etapas"]) == {"filtro", "analisis", "cv", "mail"} and "instalado" in r
    r = c.post("/api/ia", json={"razonamiento": {"filtro": "high"}})
    assert r.status_code == 200 and r.json()["razonamiento"]["filtro"] == "high"
    assert c.post("/api/ia", json={"modelo": {"agy": "inexistente"}}).status_code == 422
