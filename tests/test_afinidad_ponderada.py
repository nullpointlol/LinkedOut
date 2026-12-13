"""Afinidad honesta: los requisitos genéricos pesan poco, el modelo no se aprueba solo los
transferibles y el grupo de rol sale del análisis."""
import pytest

from core import strategist
from core.prioridades import grupo_rol, prioridad_rol
from tests.perfil_ti import roles_ti  # noqa: F401


def req(nombre, estado, tipo="RESPONSABILIDAD", approved=None):
    r = {"nombre": nombre, "estado": estado, "tipo": tipo}
    if approved is not None:
        r["approved"] = approved
    return r


@pytest.mark.asyncio
@pytest.mark.parametrize("approved_modelo", [True, False, None])
async def test_transferible_del_modelo_cuenta_solo_y_entra_al_cv(monkeypatch, approved_modelo):
    """los transferibles no necesitan su aprobación (si no, hay que regenerar CV y mail)."""
    trans = {"nombre": "Supervisión de equipos de soporte", "estado": "TRANSFERIBLE", "tipo": "RESPONSABILIDAD"}
    if approved_modelo is not None:
        trans["approved"] = approved_modelo

    class Bridge:
        effort = "low"

        async def run_prompt(self, prompt, **kw):
            assert '"grupo_rol"' in prompt and "Sé estricto con la función" in prompt
            return {"puesto": "X", "grupo_rol": "A", "requisitos": [
                dict(trans), {"nombre": "SQL", "estado": "MATCH_DIRECTO", "approved": True, "tipo": "REQUISITO_EXCLUYENTE"}]}

    monkeypatch.setattr(strategist, "aplicar_aprendizajes_a_requisitos", lambda tags: 0)
    agente = strategist.StrategistAgent(bridge=Bridge())
    monkeypatch.setattr(agente.expander, "get_expanded_competencies", lambda: [])
    r = await agente.analyze_offer("Oferta")
    assert r["requisitos"][0]["approved"] is True
    # El writer destaca los requisitos con approved (core/writer.py): el transferible entra al CV
    destacados = [q["nombre"] for q in r["requisitos"] if q.get("approved", q.get("estado") == "MATCH_DIRECTO")]
    assert "Supervisión de equipos de soporte" in destacados


@pytest.mark.parametrize("puesto,grupo", [
    ("Content & Operations Manager", "c"), ("Growth Operations Specialist", "c"), ("Operations", "a"),
    ("IT Operations & Security Lead", "a"), ("Business Technical Analyst Ssr", "a"),
    ("Especialista en SOC", "b"), ("Founding Engineer", "b"), ("Product Owner - Open Text", "b"),
    ("Security Guard", "c"), ("Civil Engineer", "c"),
])
def test_grupos_por_titulo(puesto, grupo, roles_ti):
    """Grupos de un perfil de TI (análisis, soporte, operaciones)."""
    assert prioridad_rol(puesto) == grupo


def test_grupo_del_analisis_manda():
    post = {"triage": {"puesto": "Desarrollador DAM"}, "analisis": {"puesto": "Desarrollador DAM", "grupo_rol": "C"}}
    assert grupo_rol(post) == "c"
    post["analisis"]["grupo_rol"] = "raro"
    assert grupo_rol(post) == "b"
