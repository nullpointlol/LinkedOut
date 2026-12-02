"""Buscar en todas las ofertas por palabras, en cualquier estado."""
from core import radar_store
from core.radar_store import buscar_posts, insert_post_if_new, update_post


def _post(n, estado, texto, autor="Ana Pérez", **campos):
    pid = insert_post_if_new({"urn": f"urn:li:activity:77{n}", "url": "", "autor": autor, "cargo_autor": "RR. HH.",
                              "texto": texto, "fecha_rel": "1 h", "emails": []}, "analista")
    update_post(pid, estado=estado, **campos)
    return pid


def test_busca_en_todos_los_estados_sin_tildes_ni_mayusculas():
    enviada = _post(1, "ENVIADO", "Buscamos Analista Técnico en Zentrix Salud", analisis={"puesto": "Analista Técnico",
                                                                                      "empresa": "Zentrix Salud"})
    ignorada = _post(2, "IGNORADA", "Analista técnico para Zentrix Salud")
    _post(3, "ANALIZADA", "Desarrollador en Otra Empresa")
    assert {r["id"] for r in buscar_posts("ZENTRIX analista tecnico")} == {enviada, ignorada}


def test_busca_en_mail_y_autor_y_ordena_por_titulo_primero():
    por_texto = _post(4, "ANALIZADA", "Clientes como Zentrix nos eligen. Buscamos contador.")
    por_empresa = _post(5, "LISTO", "Buscamos analista", analisis={"puesto": "Analista", "empresa": "Zentrix"})
    por_mail = _post(6, "ENVIADO", "Mandá tu CV", email_to="rrhh@zentrix.test")
    resultados = buscar_posts("zentrix")
    assert resultados[0]["id"] == por_empresa
    assert {r["id"] for r in resultados} == {por_texto, por_empresa, por_mail}


def test_sin_palabras_o_sin_coincidencias_no_trae_nada():
    _post(7, "ANALIZADA", "Analista")
    assert buscar_posts("   ") == [] and buscar_posts("inexistente") == []
    assert buscar_posts("50%_x") == []  # comodines de LIKE escapados


def test_api_buscar_devuelve_la_vista():
    from fastapi.testclient import TestClient
    import server
    pid = _post(8, "ENVIADO", "Analista en Zentrix")
    update_post(pid, fuente=radar_store.FUENTE_MANUAL)
    r = TestClient(server.app).get("/api/radar/buscar", params={"q": "zentrix"})
    assert r.status_code == 200 and r.json()[0]["id"] == pid and r.json()[0]["vista"] == "manual"


def test_escape_cierra_la_busqueda():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")
    cuerpo = js.split("function cerrarModalesConEscape", 1)[1].split("\n}", 1)[0]
    assert "cerrarBusqueda()" in cuerpo
