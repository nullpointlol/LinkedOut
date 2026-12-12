"""«Competencias»: perfil, lo que no sabe y lo marcado en las ofertas, en un solo lugar y con su fuente."""
import pytest

from core.competencias import competencias, para_prompt

STACK = {"coincidencias": [{"nombre": "SQL"}, {"nombre": "Kotlin"}], "transferibles": [{"nombre": "Docker"}],
         "habilidades_base": {"gestion": ["Scrum"], "tecnicas": ["Linux"]}}
MARCAS = {
    "kotlin": {"tag": "Kotlin", "estado": "BRECHA_REAL"},
    "pos": {"tag": "Plataformas POS", "estado": "MATCH_DIRECTO"},
    "retail": {"tag": "Retail", "estado": "TRANSFERIBLE"},
    "gastro": {"tag": "Rubro gastronómico", "estado": "BRECHA_REAL", "eliminatorio": True},
    "finanzas": {"tag": "Finanzas", "estado": "BRECHA_REAL", "eliminatorio": False},
}


def nombres(grupo):
    return [(i["nombre"], i["fuente"]) for i in grupo]


def test_une_las_fuentes_y_la_marca_del_usuario_manda():
    g = competencias(stack=STACK, ausentes=["Terraform", "sql"], aprendizajes=MARCAS)
    assert nombres(g["sabe"]) == [("Plataformas POS", "marcado"), ("Scrum", "perfil"), ("Linux", "perfil")]
    assert nombres(g["en_parte"]) == [("Retail", "marcado"), ("Docker", "perfil")]
    assert nombres(g["no_sabe"]) == [("Kotlin", "marcado"), ("Terraform", "no sabe"), ("sql", "no sabe")]
    assert nombres(g["descarta"]) == [("Rubro gastronómico", "marcado")]
    assert nombres(g["no_descarta"]) == [("Finanzas", "marcado")]


def test_el_prompt_cita_la_fuente_salvo_que_se_pida_sin_ella():
    g = competencias(stack=STACK, ausentes=[], aprendizajes={})
    assert "SQL [perfil]" in para_prompt(g) and "[perfil]" not in para_prompt(g, con_fuente=False)
    assert "descarte" not in para_prompt(g)
    assert para_prompt(competencias(stack={}, ausentes=[], aprendizajes={})) == ""


def test_el_veredicto_recibe_las_competencias():
    from core.veredicto import armar_prompt
    con = armar_prompt([{"id": 1, "texto": "x"}], "y", {}, {}, "SABE: SQL")
    assert "COMPETENCIAS DEL CANDIDATO" in con and "SABE: SQL" in con
    assert "COMPETENCIAS DEL CANDIDATO" not in armar_prompt([{"id": 1, "texto": "x"}], "y", {}, {})


@pytest.mark.asyncio
async def test_el_analisis_lee_competencias_y_valida_la_fuente(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from core import strategist
    vistos = []

    async def responder(prompt, **_):
        vistos.append(prompt)
        return {"puesto": "Analista", "requisitos": [
            {"nombre": "SQL", "estado": "MATCH_DIRECTO", "tipo": "REQUISITO_EXCLUYENTE", "fuente": "competencias"},
            {"nombre": "Go", "estado": "BRECHA_REAL", "tipo": "REQUISITO_EXCLUYENTE", "fuente": "cv"},
            {"nombre": "Jira", "estado": "TRANSFERIBLE", "tipo": "REQUISITO_DESEABLE", "fuente": "intuición"}]}

    agente = strategist.StrategistAgent(bridge=SimpleNamespace(run_prompt=AsyncMock(side_effect=responder)),
                                        expander=SimpleNamespace(get_expanded_competencies=lambda: []))
    monkeypatch.setattr(agente, "load_candidate_experience", lambda: "Perfil sintético")
    monkeypatch.setattr(strategist, "competencias_para_prompt", lambda: "SABE: SQL [perfil]")
    resultado = await agente.analyze_offer("Buscamos analista con SQL")
    assert "COMPETENCIAS DEL CANDIDATO" in vistos[0] and "SABE: SQL [perfil]" in vistos[0]
    fuentes = {r["nombre"]: r.get("fuente") for r in resultado["requisitos"]}
    assert fuentes == {"SQL": "competencias", "Go": None, "Jira": None}


@pytest.mark.asyncio
async def test_el_analisis_pide_requisitos_implicitos(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from core import strategist
    vistos = []

    async def responder(prompt, **_):
        vistos.append(prompt)
        return {"puesto": "Analista", "requisitos": [
            {"nombre": "Portugués", "estado": "BRECHA_REAL", "tipo": "REQUISITO_EXCLUYENTE", "implicito": "idioma"},
            {"nombre": "Trabajo remoto", "estado": "MATCH_DIRECTO", "tipo": "REQUISITO_EXCLUYENTE", "implicito": "modalidad"},
            {"nombre": "SQL", "estado": "MATCH_DIRECTO", "tipo": "REQUISITO_EXCLUYENTE", "implicito": "otro"}]}

    agente = strategist.StrategistAgent(bridge=SimpleNamespace(run_prompt=AsyncMock(side_effect=responder)),
                                        expander=SimpleNamespace(get_expanded_competencies=lambda: []))
    monkeypatch.setattr(agente, "load_candidate_experience", lambda: "Perfil sintético")
    monkeypatch.setattr(strategist, "competencias_para_prompt", lambda: "")
    resultado = await agente.analyze_offer("Vaga de analista remoto com SQL")
    assert "REQUISITOS IMPLÍCITOS" in vistos[0] and "idioma de trabajo" in vistos[0]
    assert "EXPERIENCIA EN UN ROL" in vistos[0] and "VARIAS BÚSQUEDAS EN UN POST" in vistos[0] and "otras_busquedas" in vistos[0]
    reqs = {r["nombre"]: (r.get("implicito"), bool(r.get("logistico"))) for r in resultado["requisitos"]}
    assert reqs == {"Portugués": ("idioma", False), "Trabajo remoto": ("modalidad", True), "SQL": (None, False)}


def test_lo_marcado_prevalece_sobre_el_cv():
    from core.competencias import para_prompt
    texto = para_prompt({"en_parte": [{"nombre": "Python", "fuente": "marcado"}]})
    assert "nunca MATCH_DIRECTO" in texto and "[marcado] prevalece" in texto
    assert "prevalece" not in para_prompt({"sabe": [{"nombre": "SQL", "fuente": "perfil"}]})
