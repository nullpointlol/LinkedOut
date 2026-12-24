"""Afinidad de las «quizás»: fórmula, lote de IA, embudo del Radar y recálculo al editar requisitos."""
import json

import pytest

from core import afinidad, colas, radar_store
from core.cv_guardas import es_requisito_logistico
from core.prioridades import apta_para_cv
from core.veredicto import VeredictoError, afinidad_lote
from tests.test_brechas_api_aprendizaje import entorno, marcar  # noqa: F401
from tests.test_radar_workers import crear_post, make_radar

EXCLUYENTE, REQUISITO, DESEABLE = "REQUISITO_EXCLUYENTE", "REQUISITO", "REQUISITO_DESEABLE"
MATCH, TRANSFERIBLE, BRECHA = "MATCH_DIRECTO", "TRANSFERIBLE", "BRECHA_REAL"


def req(nombre, estado=MATCH, tipo=EXCLUYENTE, **extra):
    return {"nombre": nombre, "texto": nombre, "tipo": tipo, "estado": estado, **extra}


def reqs(cumple, faltan):
    return [req(f"Cumple {i}") for i in range(cumple)] + [req(f"Falta {i}", BRECHA) for i in range(faltan)]


def quizas(n, estado="OFERTA", triage=None, **campos):
    pid = crear_post(n, estado=estado, **campos)
    radar_store.update_post(pid, triage={**radar_store.get_post(pid)["triage"], "veredicto": "quizas", **(triage or {})})
    return pid


def radar_con(tmp_path, por_post=None, completo=None, falla=None):
    radar = make_radar(tmp_path)
    radar.pedidos, radar.analizados = [], []

    async def rapida(posts):
        radar.pedidos.append([p["id"] for p in posts])
        if falla:
            raise falla
        return {p["id"]: por_post for p in posts}

    async def entera(post):
        radar.analizados.append(post["id"])
        return {"puesto": "Analista Funcional", "empresa": "Empresa", "match_score": 80.0, "requisitos": completo or []}

    async def veredicto(posts):
        return {}
    radar._afinidad_fn, radar._analyze_fn, radar._veredicto_fn = rapida, entera, veredicto
    return radar


@pytest.fixture(autouse=True)
def interruptores():
    radar_store.update_radar_state(analisis_pausado=False, clasificacion_pausada=False)
    yield
    radar_store.update_radar_state(analisis_pausado=False, clasificacion_pausada=False)


# --- Fórmula ---

def test_pondera_por_tipo_y_estado():
    r = afinidad.calcular([req("A"), req("B", TRANSFERIBLE), req("C", BRECHA, DESEABLE), req("D", BRECHA, REQUISITO)])
    assert r == {"pct": 61, "faltan": ["D", "C"], "puntuables": 4}  # (1 + 0,7) / 2,75


def test_lo_aprendido_cuenta_como_cumplido():
    assert afinidad.calcular([req("A", aprendido=True), req("B"), req("C")])["pct"] == 100


def test_logistica_e_implicitos_no_cuentan():
    fuera = [req("Modalidad", BRECHA, logistico=True), req("Oficina", BRECHA, implicito=True)]
    assert afinidad.calcular(reqs(3, 0) + fuera) == {"pct": 100, "faltan": [], "puntuables": 3}


def test_con_menos_de_tres_requisitos_no_hay_porcentaje():
    assert afinidad.calcular(reqs(2, 0))["pct"] is None
    assert afinidad.calcular(None)["pct"] is None


def test_borde_del_minimo():
    assert afinidad.calcular(reqs(7, 3))["pct"] == 70 and afinidad.alcanza(70)
    assert afinidad.calcular(reqs(9, 4))["pct"] == 69 and not afinidad.alcanza(69)
    assert not afinidad.alcanza(None)


def test_el_motivo_nombra_hasta_tres_faltantes():
    m = afinidad.motivo(43, ["A", "B", "C", "D"])
    assert m["texto"] == "Afinidad 43 %: faltan A, B, C" and m["categoria"] == "AFINIDAD"


def test_hibrido_tecnico_no_es_logistica():
    assert not es_requisito_logistico("Exchange en entornos híbridos")
    assert es_requisito_logistico("Modalidad híbrida")


# --- Lote de IA ---

class _Puente:
    def __init__(self, respuesta):
        self.respuesta, self.pedidos = respuesta, []

    async def run_prompt(self, prompt, **kw):
        self.pedidos.append((prompt, kw))
        return self.respuesta


POSTS = [{"id": 1, "texto": "a"}, {"id": 2, "texto": "b"}]


@pytest.mark.asyncio
async def test_el_lote_es_una_llamada_y_traduce_los_codigos():
    puente = _Puente({"r": [[1, [["SQL", "E", "M"], ["Jira", "R", "T"]]], ["2", [["AWS", "D", "B"]]]]})
    r = await afinidad_lote(POSTS, "experiencia", bridge=puente)
    assert r[1] == [{"nombre": "SQL", "tipo": EXCLUYENTE, "estado": MATCH},
                    {"nombre": "Jira", "tipo": REQUISITO, "estado": TRANSFERIBLE}]
    assert r[2] == [{"nombre": "AWS", "tipo": DESEABLE, "estado": BRECHA}]
    assert len(puente.pedidos) == 1 and puente.pedidos[0][1]["effort"] == "low"


@pytest.mark.asyncio
async def test_rescata_las_ofertas_legibles_de_un_json_roto():
    roto = '{"r": [[1, [["SQL", "E", "M"]]], [2, [["AWS", "D", "B"]]]'
    assert set(await afinidad_lote(POSTS, "experiencia", bridge=_Puente({"raw": roto}))) == {1, 2}


@pytest.mark.asyncio
@pytest.mark.parametrize("filas", [[[1, [["SQL", "E", "M"]]]], [[1, [["SQL", "E", "M"]]], [2, [["AWS", "X", "B"]]]]])
async def test_una_oferta_ausente_o_mal_formada_es_error(filas):
    with pytest.raises(VeredictoError):
        await afinidad_lote(POSTS, "experiencia", bridge=_Puente({"r": filas}))


@pytest.mark.asyncio
async def test_el_lote_tiene_tope():
    with pytest.raises(ValueError):
        await afinidad_lote([{"id": i, "texto": "a"} for i in range(6)], "experiencia", bridge=_Puente({}))


# --- Embudo ---

@pytest.mark.asyncio
async def test_quizas_con_poca_afinidad_no_gasta_el_analisis_completo(tmp_path):
    radar, pid = radar_con(tmp_path, por_post=reqs(1, 3)), quizas(1)
    trabajo = radar._siguiente_trabajo(True)
    assert trabajo[0] == "afinidad"
    await radar._ejecutar(trabajo)
    post = radar_store.get_post(pid)
    assert post["estado"] == "IGNORADA" and post["triage"]["afinidad"] == 25
    assert post["analisis"]["no_apto"]["motivos"][0]["texto"] == "Afinidad 25 %: faltan Falta 0, Falta 1, Falta 2"
    assert radar._siguiente_trabajo(True) is None and radar.analizados == []


@pytest.mark.asyncio
async def test_quizas_con_afinidad_va_al_analisis_completo(tmp_path):
    radar, pid = radar_con(tmp_path, por_post=reqs(7, 3)), quizas(1)
    await radar._ejecutar(radar._siguiente_trabajo(True))
    assert radar_store.get_post(pid)["triage"]["afinidad"] == 70
    tipo, posts = radar._siguiente_trabajo(True)
    assert tipo == "analizar" and [p["id"] for p in posts] == [pid]


def test_el_si_no_se_filtra_por_afinidad(tmp_path):
    radar, pid = radar_con(tmp_path), quizas(1, triage={"veredicto": "si"})
    assert radar._siguiente_trabajo(True)[0] == "analizar"
    analisis = {"requisitos": reqs(1, 9)}
    afinidad.aplicar(analisis, radar_store.get_post(pid))
    assert "no_apto" not in analisis


@pytest.mark.asyncio
@pytest.mark.parametrize("completo, estado, apta", [(reqs(1, 3), None, False), (reqs(8, 2), "ANALIZADA", True),
                                                    (reqs(1, 0), "REVISAR", None)])
async def test_el_analisis_completo_vuelve_a_medir(tmp_path, completo, estado, apta):
    radar, pid = radar_con(tmp_path, completo=completo), quizas(1, triage={"afinidad": 90})
    await radar._ejecutar(radar._siguiente_trabajo(True))
    post = radar_store.get_post(pid)
    assert radar.analizados == [pid]
    if estado:
        assert post["estado"] == estado
    if apta is not None:
        assert apta_para_cv(post) is apta
    if apta is False:
        assert post["analisis"]["no_apto"]["motivos"][0]["categoria"] == "AFINIDAD"


@pytest.mark.asyncio
async def test_lo_elegido_por_el_usuario_nunca_se_frena(tmp_path):
    radar, pid = radar_con(tmp_path, por_post=reqs(0, 4), completo=reqs(1, 9)), quizas(1)
    await radar._ejecutar(radar._siguiente_trabajo(True))
    assert radar_store.get_post(pid)["estado"] == "IGNORADA"
    await radar.prioritize(pid)
    trabajo = radar._siguiente_trabajo(True)
    assert trabajo[0] == "analizar"
    await radar._ejecutar(trabajo)
    post = radar_store.get_post(pid)
    assert post["triage"]["afinidad_exenta"] and apta_para_cv(post)


@pytest.mark.parametrize("campos", [{"prioridad": 1}, {"aprobado_at": "2026-01-01T00:00:00"}, {"gen_prioridad": 2},
                                    {"fuente": "manual"}])
def test_exentas(campos):
    post = {"triage": {"veredicto": "quizas"}, **campos}
    assert afinidad.exenta(post) and not afinidad.pendiente(post)
    assert afinidad.pendiente({"triage": {"veredicto": "quizas"}})


@pytest.mark.asyncio
async def test_tras_tres_fallas_va_a_revisar(tmp_path):
    radar, pid = radar_con(tmp_path, falla=RuntimeError("sin respuesta")), quizas(1)
    for _ in range(3):
        assert radar_store.get_post(pid)["estado"] == "OFERTA"
        await radar._ejecutar(radar._siguiente_trabajo(True))
    post = radar_store.get_post(pid)
    assert post["estado"] == "REVISAR" and post["analisis"]["motivo_veredicto"] == "No se pudo medir la afinidad"
    assert len(radar.pedidos) == 3 and radar.analizados == []


@pytest.mark.asyncio
async def test_sin_requisitos_suficientes_va_a_revisar(tmp_path):
    radar, pid = radar_con(tmp_path, por_post=reqs(2, 0)), quizas(1)
    await radar._ejecutar(radar._siguiente_trabajo(True))
    post = radar_store.get_post(pid)
    assert post["estado"] == "REVISAR" and "requisitos suficientes" in post["analisis"]["motivo_veredicto"]


def test_la_afinidad_sigue_al_interruptor_del_primer_filtro(tmp_path):
    radar = radar_con(tmp_path)
    quizas(1)
    radar_store.update_radar_state(clasificacion_pausada=True)
    assert radar._siguiente_trabajo(True) is None
    radar_store.update_radar_state(clasificacion_pausada=False, analisis_pausado=True)
    assert radar._siguiente_trabajo(True)[0] == "afinidad"


# --- Colas y contadores ---

def test_a_igual_fecha_va_primero_la_de_mayor_afinidad():
    baja, alta = (radar_store.get_post(quizas(n, "ANALIZADA", analisis={"requisitos": r}))
                  for n, r in ((1, reqs(7, 3)), (2, reqs(9, 1))))
    for tier in (colas.PRIORITARIA, colas.FONDO):
        assert colas.clave(alta, tier) < colas.clave(baja, tier)


def test_el_contador_separa_la_que_espera_afinidad():
    antes = radar_store.resumen_cola()["preseleccionadas"]
    quizas(1)
    assert radar_store.resumen_cola()["preseleccionadas"] == antes
    quizas(2, triage={"afinidad": 70})
    assert radar_store.resumen_cola()["preseleccionadas"] == antes + 1


# --- Recálculo al editar requisitos ---

def ciclar(client, pid, nombre):
    r = client.post(f"/api/radar/posts/{pid}/requisito", json={"nombre": nombre})
    assert r.status_code == 200, r.text
    return radar_store.get_post(pid)


def test_marcar_aprendido_devuelve_al_analisis_la_frenada_por_la_rapida(entorno):  # noqa: F811
    client, stub = entorno
    faltan = [req("Manejo de Kubernetes", BRECHA), req("Manejo de Terraform")]
    analisis = {"solo_veredicto": True, "veredicto": "quizas", "requisitos": faltan + [req("Redacción técnica")],
                "no_apto": {"motivos": [afinidad.motivo(66, ["Manejo de Kubernetes"])], "desde": "ANALIZADA"}}
    pid = quizas(1, "IGNORADA", triage={"afinidad": 66}, analisis=analisis)
    post = ciclar(client, pid, "Manejo de Kubernetes")
    assert post["estado"] == "OFERTA" and post["triage"]["afinidad"] >= 70
    stub.wake_processing.assert_called()


def test_descartar_por_un_requisito_convive_con_la_afinidad(entorno):  # noqa: F811
    client, _ = entorno
    lista = [req("Manejo de Kubernetes", BRECHA), req("Manejo de Terraform", BRECHA), req("Redacción técnica")]
    pid = quizas(1, "ANALIZADA", analisis={"match_score": 40, "requisitos": lista})
    for valor in (True, False):
        assert marcar(client, pid, "Manejo de Kubernetes", valor).status_code == 200
        categorias = [m["categoria"] for m in radar_store.get_post(pid)["analisis"]["no_apto"]["motivos"]]
        assert categorias.count("AFINIDAD") == 1 and len(categorias) == (2 if valor else 1), json.dumps(categorias)


def test_la_lista_muestra_el_mismo_porcentaje_que_el_detalle(entorno):  # noqa: F811
    client, _ = entorno
    medida = quizas(1, "ANALIZADA", analisis={"requisitos": reqs(3, 1)})
    rapida = quizas(2, triage={"afinidad": 40})
    lista = {p["id"]: p["afinidad"] for p in client.get("/api/radar/posts").json()}
    for pid, pct in ((medida, 75), (rapida, 40)):
        assert lista[pid] == client.get(f"/api/radar/posts/{pid}").json()["afinidad"] == pct
