"""Solo un post corto lee links, y solo los que pueden ser la oferta."""
import pytest

import server


@pytest.mark.asyncio
@pytest.mark.parametrize("texto, links, leidos", [
    ("Buscamos analista. Postulate: https://lnkd.in/abc", [], ["https://lnkd.in/abc"]),
    ("Buscamos analista, CV a rrhh@consultora.example.com", ["https://www.consultora.example.com/"], []),
    ("Buscamos analista " + "con experiencia " * 40, ["https://lnkd.in/abc"], []),
    ("Buscamos analista", ["https://empresa.example.com/empleos/123", "https://x@empresa.example.com"], ["https://empresa.example.com/empleos/123"]),
])
async def test_que_links_se_leen(monkeypatch, texto, links, leidos):
    pedidos = []

    async def leer(url):
        pedidos.append(url)
        return url, "Analista funcional, requisitos y beneficios."
    monkeypatch.setattr(server, "_leer_link_oferta", leer)
    await server._radar_preparar_analisis({"texto": texto, "links": links})
    assert pedidos == leidos
