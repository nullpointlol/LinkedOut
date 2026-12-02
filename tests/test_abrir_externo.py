"""Abrir links con el navegador predeterminado de la PC."""
import pytest


@pytest.fixture
def abiertos(monkeypatch):
    from core import radar_api
    lista = []
    monkeypatch.setattr(radar_api, "abrir_en_navegador", lista.append)
    return lista


def _cliente(ip="127.0.0.1"):
    import server
    from fastapi.testclient import TestClient
    return TestClient(server.app, base_url="http://localhost:8000", client=(ip, 51000))


def test_abre_un_link_web(abiertos):
    r = _cliente().post("/api/radar/abrir-externo", json={"url": "https://empleos.example.com/oferta/1"})
    assert r.status_code == 200 and abiertos == ["https://empleos.example.com/oferta/1"]


@pytest.mark.parametrize("url", ["file:///C:/Windows/system32/calc.exe", "javascript:alert(1)", "notepad.exe",
                                 "https://example.com/a b", "https://"])
def test_rechaza_lo_que_no_es_un_link_web(abiertos, url):
    assert _cliente().post("/api/radar/abrir-externo", json={"url": url}).status_code == 400
    assert abiertos == []


def test_rechaza_fuera_de_la_pc(abiertos, monkeypatch):
    import server
    from core.radar_api import ESTADO_HOSTS_DE_TEST
    monkeypatch.setattr(server.app.state, ESTADO_HOSTS_DE_TEST, set(), raising=False)
    r = _cliente(ip="192.168.1.50").post("/api/radar/abrir-externo", json={"url": "https://example.com"})
    assert r.status_code == 403 and abiertos == []


def test_la_interfaz_usa_el_navegador_del_sistema():
    from pathlib import Path
    raiz = Path(__file__).resolve().parent.parent / "static"
    assert "window.abrirExterno ||" in (raiz / "radar.js").read_text(encoding="utf-8")
    assert "/api/radar/abrir-externo" in (raiz / "app.js").read_text(encoding="utf-8")
