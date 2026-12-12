"""Veredicto en lote: «si» y «quizas» van al análisis completo, «no» se ignora y «revisar» queda para el usuario."""
import pytest

from core import radar_store
from core.veredicto import VeredictoError, es_solo_veredicto, veredicto_lote
from tests.test_radar_workers import crear_post, make_radar


class _Puente:
    def __init__(self, respuesta):
        self.respuesta, self.pedidos = respuesta, []

    async def run_prompt(self, prompt, **kw):
        self.pedidos.append((prompt, kw))
        return self.respuesta


@pytest.mark.asyncio
async def test_un_lote_es_una_llamada_con_esfuerzo_bajo():
    puente = _Puente({"r": [{"id": 1, "v": "Sí", "bloqueo": None, "motivo": "encaja"},
                            {"id": 2, "v": "no", "bloqueo": "ubicacion", "motivo": "Neuquén presencial"}]})
    r = await veredicto_lote([{"id": 1, "texto": "a"}, {"id": 2, "texto": "b"}], "experiencia", bridge=puente)
    assert r[2] == {"v": "no", "bloqueo": "UBICACION", "motivo": "Neuquén presencial"} and r[1]["v"] == "si"
    assert len(puente.pedidos) == 1 and puente.pedidos[0][1]["effort"] == "low"
    with pytest.raises(VeredictoError):
        await veredicto_lote([{"id": 1, "texto": "a"}, {"id": 3, "texto": "c"}], "experiencia", bridge=puente)


@pytest.mark.asyncio
async def test_cada_veredicto_lleva_la_oferta_a_su_lugar(tmp_path):
    radar = make_radar(tmp_path)
    ids = [crear_post(n, estado="OFERTA") for n in (1, 2, 3)]
    pedidos = []

    async def veredicto(posts):
        pedidos.append([p["id"] for p in posts])
        return {ids[0]: {"v": "si", "bloqueo": None, "motivo": "encaja"},
                ids[1]: {"v": "quizas", "bloqueo": None, "motivo": "seniority dudoso"},
                ids[2]: {"v": "no", "bloqueo": None, "motivo": "otro rubro"}}
    radar._veredicto_fn = veredicto
    trabajo = radar._siguiente_trabajo(True)
    assert trabajo[0] == "veredicto" and len(trabajo[1]) == 3
    await radar._ejecutar(trabajo)
    si, quizas, no = (radar_store.get_post(i) for i in ids)
    assert si["estado"] == "OFERTA" and si["triage"]["veredicto"] == "si"
    assert quizas["estado"] == "OFERTA" and quizas["triage"]["veredicto"] == "quizas"
    assert no["estado"] == "IGNORADA" and no["analisis"]["no_apto"]["motivos"][0]["texto"] == "otro rubro"
    assert radar._siguiente_trabajo(True) == ("analizar", [radar_store.get_post(ids[0])])
    assert [sorted(p) for p in pedidos] == [sorted(ids)]


@pytest.mark.asyncio
async def test_si_el_veredicto_falla_no_gasta_y_al_tercer_intento_va_al_analisis_completo(tmp_path):
    radar = make_radar(tmp_path)
    pid = crear_post(1, estado="OFERTA")

    async def falla(posts):
        raise RuntimeError("sin respuesta")
    radar._veredicto_fn = falla
    for _ in range(3):
        await radar._ejecutar(radar._siguiente_trabajo(True))
    post = radar_store.get_post(pid)
    assert post["estado"] == "OFERTA" and post["triage"]["veredicto"] == "si"


def test_el_prompt_suma_los_roles_abiertos_y_las_funciones_excluidas():
    from core.veredicto import armar_prompt
    prompt = armar_prompt([{"id": 1, "texto": "Buscamos recepcionista"}], "Experiencia ficticia", {},
                          {"roles_abiertos": ["recepcionista"], "funciones_excluidas": ["cobranzas"]})
    assert "recepcionista" in prompt and "cobranzas" in prompt and "pool de talentos" in prompt
    assert "Roles que también acepta" not in armar_prompt([{"id": 1, "texto": "x"}], "y", {}, {})


def test_los_roles_abiertos_se_validan_como_lista():
    from core.candidato_datos import validar_roles
    assert validar_roles({"roles_objetivo": [], "roles_abiertos": ["recepcionista"], "funciones_excluidas": ["cobranzas"]}) == []
    assert validar_roles({"roles_abiertos": "recepcionista"})


def test_un_json_con_una_comilla_suelta_se_lee_igual():
    from core.bridge import extract_json_payload
    texto = '{"r":[{"id":1,"v":"no","bloqueo":null,"motivo":"a"},{"id":2","v":"si","bloqueo":null,"motivo":"b"},]}'
    assert [f["id"] for f in extract_json_payload(texto)["r"]] == [1, 2]


def test_las_ofertas_legibles_se_rescatan_de_una_respuesta_rota():
    from core.veredicto import _filas_sueltas
    texto = '{"r":[{"id":1,"v":"quizas","bloqueo":null,"motivo":"x"}, {"id":2 "v":"si" "motivo":"y"} ??'
    assert [(f["id"], f["v"]) for f in _filas_sueltas(texto)] == [("1", "quizas"), ("2", "si")]


@pytest.mark.asyncio
async def test_lee_el_formato_compacto_de_filas():
    from core.veredicto import veredicto_lote

    class _Puente:
        async def run_prompt(self, *a, **kw):
            return {"r": [[1, "sí", None, "encaja"], [2, "no", "UBICACION", "Córdoba presencial"]]}

    r = await veredicto_lote([{"id": 1, "texto": "a"}, {"id": 2, "texto": "b"}], "exp", bridge=_Puente())
    assert (r[1]["v"], r[2]["v"], r[2]["bloqueo"]) == ("si", "no", "UBICACION")


@pytest.mark.asyncio
async def test_el_primer_filtro_y_el_analisis_completo_se_pausan_por_separado(tmp_path):
    radar = make_radar(tmp_path)
    nuevo = crear_post(1, estado="NUEVO")
    sin_veredicto = crear_post(2, estado="OFERTA")
    elegida = crear_post(3, estado="OFERTA")
    radar_store.update_post(elegida, triage={**radar_store.get_post(elegida)["triage"], "veredicto": "si"})

    async def veredicto(posts):
        return {}
    radar._veredicto_fn = veredicto
    radar_store.update_radar_state(analisis_pausado=True, clasificacion_pausada=False)
    assert radar._siguiente_trabajo(True)[0] == "clasificar"
    radar_store.update_post(nuevo, estado="DESCARTADO")
    trabajo = radar._siguiente_trabajo(True)
    assert trabajo[0] == "veredicto" and [p["id"] for p in trabajo[1]] == [sin_veredicto]

    radar_store.update_radar_state(analisis_pausado=False, clasificacion_pausada=True)
    assert radar._siguiente_trabajo(True) == ("analizar", [radar_store.get_post(elegida)])

    radar_store.update_radar_state(analisis_pausado=True, clasificacion_pausada=True)
    assert radar._siguiente_trabajo(True) is None
    radar_store.update_radar_state(analisis_pausado=False, clasificacion_pausada=False)


@pytest.mark.asyncio
async def test_sin_datos_para_decidir_queda_en_revisar_y_analizar_lo_saca(tmp_path):
    radar = make_radar(tmp_path)
    pid = crear_post(1, estado="OFERTA")

    async def veredicto(posts):
        return {pid: {"v": "revisar", "bloqueo": None, "motivo": "post vacío"}}
    radar._veredicto_fn = veredicto
    await radar._ejecutar(radar._siguiente_trabajo(True))
    post = radar_store.get_post(pid)
    assert post["estado"] == "REVISAR" and post["analisis"]["motivo_veredicto"] == "post vacío"
    assert radar._siguiente_trabajo(True) is None
    await radar.prioritize(pid)
    assert radar._siguiente_trabajo(True) == ("analizar", [radar_store.get_post(pid)])


def test_el_prompt_ofrece_revisar_y_lo_acepta():
    from core.veredicto import VEREDICTOS, armar_prompt
    assert "revisar" in VEREDICTOS and '"revisar"' in armar_prompt([{"id": 1, "texto": "x"}], "y", {}, {})
