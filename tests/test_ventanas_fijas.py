"""Links y avisos se leen en una pestaña de la ventana de LinkedIn, que queda abierta."""
import pytest

from core import navegador_portales


class _Ventana:
    def __init__(self):
        self.pestanas = []

    async def en_pestana(self, fn):
        pestana = _Pestana()
        self.pestanas.append(pestana)
        try:
            return fn(pestana)
        finally:
            pestana.cerrada = True


class _Pestana:
    cerrada = False

    def goto(self, url, **kw):
        self.url = url

    def title(self):
        return "Analista Funcional"

    def inner_text(self, _):
        return "Requisitos y beneficios"

    def wait_for_load_state(self, *a, **kw):
        pass

    def content(self):
        return "<html><body>Analista Funcional</body></html>"


@pytest.mark.asyncio
async def test_lee_en_una_pestana_de_la_ventana_y_la_cierra(monkeypatch, tmp_path):
    ventana = _Ventana()
    monkeypatch.setattr(navegador_portales, "_ANFITRION", lambda: ventana)
    lector = navegador_portales.LectorPortales(tmp_path / "perfil")
    html = await lector.html("https://empresa.example.com/empleos/1", 5)
    assert "Analista Funcional" in html
    assert len(ventana.pestanas) == 1 and ventana.pestanas[0].cerrada
    assert lector._contexto is None  # no abrió su propio Edge


def test_la_ventana_queda_maximizada_y_minimizada():
    from core.linkedin_harvester import maximizada_y_minimizada

    class _Cdp:
        def __init__(self):
            self.estados = []

        def send(self, metodo, params=None):
            if metodo == "Browser.getWindowForTarget":
                return {"windowId": 7}
            self.estados.append(params["bounds"]["windowState"])

        def detach(self):
            pass

    cdp = _Cdp()

    class _Contexto:
        def new_cdp_session(self, _pagina):
            return cdp

    maximizada_y_minimizada(_Contexto(), object())
    assert cdp.estados == ["maximized", "minimized"]
    maximizada_y_minimizada(object(), object())  # sin CDP no falla


def test_tras_un_corte_edge_no_pide_restaurar_paginas(tmp_path):
    import json
    from core.linkedin_harvester import cierre_limpio
    (tmp_path / "Default").mkdir()
    preferencias = tmp_path / "Default" / "Preferences"
    preferencias.write_text(json.dumps({"profile": {"exit_type": "Crashed", "exited_cleanly": False}, "otro": 1}))
    cierre_limpio(tmp_path)
    datos = json.loads(preferencias.read_text())
    assert datos["profile"] == {"exit_type": "Normal", "exited_cleanly": True} and datos["otro"] == 1
    cierre_limpio(tmp_path / "no-existe")  # perfil nuevo: no falla
