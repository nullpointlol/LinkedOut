"""Los avisos de LinkedIn (jobs/view) piden sesión: se leen solo con la cuenta secundaria."""
import pytest

from core import navegador_portales, scraper


class _Ventana:
    def __init__(self):
        self.urls = []

    async def en_pestana(self, fn):
        class _Pagina:
            url = "https://www.linkedin.com/jobs/view/123/"

            def goto(self_, url, **_):
                self.urls.append(url)

            def wait_for_selector(self_, *a, **k):
                pass

            def wait_for_function(self_, *a, **k):
                pass

            def title(self_):
                return "Aviso"

            def inner_text(self_, _):
                return "Consultor SAP CO"

            def evaluate(self_, _):
                return {"titulo": "(2) Consultor SAP CO | Acme | LinkedIn", "contenido": "Consultor SAP CO\nRequisitos: SAP CO"}
        return fn(_Pagina())


@pytest.fixture(autouse=True)
def sin_lectura_publica(monkeypatch):
    monkeypatch.setattr(scraper, "_fetch_url_sync", lambda url, plazo: "<html><body>Agree &amp; Join LinkedIn</body></html>")


@pytest.fixture
def ventana():
    v = _Ventana()
    navegador_portales.usar_ventana_linkedin(lambda: v)
    yield v
    navegador_portales.usar_ventana_linkedin(None)


@pytest.mark.asyncio
async def test_aviso_de_linkedin_se_lee_con_la_secundaria(ventana):
    oferta = await scraper.scrape_job_url("https://www.linkedin.com/jobs/view/123/?trackingId=x&isJobSearch=false")
    assert ventana.urls == ["https://www.linkedin.com/jobs/view/123/"]
    assert oferta["contenido"].startswith("Consultor SAP CO") and "error" not in oferta
    assert (oferta["titulo"], oferta["empresa"]) == ("Consultor SAP CO", "Acme")


@pytest.mark.asyncio
async def test_sin_la_secundaria_no_se_lee_con_otra_cuenta():
    navegador_portales.usar_ventana_linkedin(lambda: None)
    try:
        oferta = await scraper.scrape_job_url("https://www.linkedin.com/jobs/view/123/")
    finally:
        navegador_portales.usar_ventana_linkedin(None)
    assert "cuenta secundaria" in oferta["error"]
