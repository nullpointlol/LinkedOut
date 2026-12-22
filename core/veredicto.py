"""Veredicto en lote: sí, quizás, no o revisar por oferta, sin análisis requisito por requisito."""
import json
import re
import unicodedata
from typing import Any, Dict, List, Optional

from core.bridge import AntigravityBridge, radar_agy_cwd
from core import candidato_datos
from core.competencias import para_prompt as competencias_para_prompt
from core import ia_config
from core.descartes import cargar_restricciones
from core.prompts_evaluacion import REGLA_DATOS_DE_TERCEROS, delimitar_datos_de_terceros

MAX_LOTE = 15
TIMEOUT_VEREDICTO_S = 300
MAX_CHARS_OFERTA = 1800
VEREDICTOS = ("si", "quizas", "no", "revisar")
BLOQUEOS = ("UBICACION", "IDIOMA", "MODALIDAD", "OTRO")


class VeredictoError(RuntimeError):
    pass


def _roles_del_perfil(roles: Dict[str, Any]) -> str:
    abiertos = ", ".join(roles.get("roles_abiertos") or [])
    excluidas = ", ".join(roles.get("funciones_excluidas") or [])
    lineas = []
    if abiertos:
        lineas.append(f"- Roles que también acepta aunque no los haya ejercido (puede hacerlos por sus competencias): {abiertos}. "
                      "Encajan como \"si\" o \"quizas\", nunca \"no\" por ser otro oficio.")
    if excluidas:
        lineas.append(f"- Funciones que no acepta: {excluidas}. Si el puesto es eso, aunque se llame distinto: \"no\".")
    return "\n".join(lineas)


def armar_prompt(posts: List[Dict[str, Any]], experiencia: str, restricciones: Dict[str, Any],
                 roles: Optional[Dict[str, Any]] = None, competencias: str = "") -> str:
    ofertas = "\n".join(
        f'<oferta id="{int(p["id"])}">\n{delimitar_datos_de_terceros((p.get("texto") or "")[:MAX_CHARS_OFERTA], "post")}\n</oferta>'
        for p in posts)
    bloque_competencias = (f"COMPETENCIAS DEL CANDIDATO (perfil y lo que decidió en otras ofertas):\n{competencias}\n\n"
                           if competencias else "")
    return f"""Filtrás ofertas laborales para un candidato. Decidí, para cada oferta, si le conviene postularse.

EXPERIENCIA REAL DEL CANDIDATO:
\"\"\"
{experiencia}
\"\"\"

{bloque_competencias}RESTRICCIONES DEL CANDIDATO (lo que excluye; false = no acepta):
{json.dumps(restricciones, ensure_ascii=False)}

Criterio:
- "si": el puesto encaja con su experiencia real o con habilidades transferibles claras; un reclutador lo llamaría.
- "quizas": encaja en parte (seniority, rubro o una herramienta clave dudosa).
- "no": otro oficio o rubro, seniority muy distinto, choca con una restricción, o el centro del puesto es algo que LO DESCARTA.
- "revisar": el post no trae datos para decidir (vacío, solo un link o un título sin tareas ni requisitos). Nunca "quizas" por falta de datos.
- Una convocatoria abierta o pool de talentos sin puesto definido: "quizas" si el área le sirve; nunca "no" solo por no tener puesto.
{_roles_del_perfil(roles or {})}
- "bloqueo": si choca con una restricción, su categoría ({", ".join(BLOQUEOS)}); si no, null.
{REGLA_DATOS_DE_TERCEROS.format(tag="post")}
Respondé SOLO un JSON, una fila por oferta: {{"r": [[<id>, "si"|"quizas"|"no"|"revisar", null|"<bloqueo>", "<motivo, máx 12 palabras, sin comillas>"]]}}

OFERTAS:
{ofertas}"""


async def veredicto_lote(posts: List[Dict[str, Any]], experiencia: str,
                         bridge: Optional[AntigravityBridge] = None) -> Dict[int, Dict[str, Any]]:
    """{id: {"v", "bloqueo", "motivo"}} para hasta MAX_LOTE posts en una llamada. VeredictoError si falta alguno."""
    if len(posts) > MAX_LOTE:
        raise ValueError(f"El lote admite como máximo {MAX_LOTE} posts")
    if not posts:
        return {}
    esfuerzo = ia_config.esfuerzo("analisis")
    bridge = bridge or AntigravityBridge(effort=esfuerzo)
    prompt = armar_prompt(posts, experiencia, cargar_restricciones(), candidato_datos.roles(),
                          competencias_para_prompt(con_fuente=False))
    try:
        with radar_agy_cwd() as cwd:
            respuesta = await bridge.run_prompt(prompt, json_mode=True, timeout_seconds=TIMEOUT_VEREDICTO_S,
                                                effort=esfuerzo, cwd=cwd)
    except Exception as e:
        raise VeredictoError(f"Falló la llamada al modelo: {e}") from e
    filas = respuesta.get("r") if isinstance(respuesta, dict) else respuesta
    if filas is None and isinstance(respuesta, dict) and isinstance(respuesta.get("raw"), str):
        filas = _filas_sueltas(respuesta["raw"])  # JSON roto: se rescata cada oferta que se pueda leer
    if not isinstance(filas, list):
        raise VeredictoError("La respuesta no trae la lista de veredictos")
    ids = {int(p["id"]) for p in posts}
    resultado: Dict[int, Dict[str, Any]] = {}
    for fila in filas:
        if isinstance(fila, list) and len(fila) >= 2:  # formato compacto [id, v, bloqueo, motivo]
            fila = dict(zip(("id", "v", "bloqueo", "motivo"), fila))
        try:
            pid = int(fila["id"])
            v = unicodedata.normalize("NFKD", str(fila["v"]).strip().lower()).encode("ascii", "ignore").decode()
        except (TypeError, KeyError, ValueError):
            continue
        if pid in ids and v in VEREDICTOS:
            bloqueo = str(fila.get("bloqueo") or "").strip().upper() or None
            resultado.setdefault(pid, {"v": v, "bloqueo": bloqueo if bloqueo in BLOQUEOS else None,
                                       "motivo": str(fila.get("motivo") or "").strip()[:200]})
    faltan = sorted(ids - set(resultado))
    if faltan:
        raise VeredictoError(f"Sin veredicto para los posts {faltan}")
    return resultado


def analisis_de_veredicto(veredicto: Dict[str, Any], triage: Dict[str, Any]) -> Dict[str, Any]:
    """Análisis parcial: el pipeline de CV hace el análisis completo si se elige la oferta."""
    analisis: Dict[str, Any] = {"solo_veredicto": True, "veredicto": veredicto["v"], "motivo_veredicto": veredicto["motivo"],
                                "puesto": (triage or {}).get("puesto") or "", "empresa": (triage or {}).get("empresa") or ""}
    if veredicto["v"] == "no":
        motivo = veredicto["motivo"] or "No encaja con tu perfil"
        analisis["no_apto"] = {"motivos": [{"requisito": motivo, "categoria": veredicto["bloqueo"] or "AFINIDAD",
                                            "texto": motivo}], "desde": "ANALIZADA"}
    return analisis


def _filas_sueltas(texto: str) -> List[Dict[str, Any]]:
    filas = []
    for objeto in re.findall(r"\{[^{}]*\}", texto):
        pid = re.search(r'"id"\s*:\s*"?(\d+)', objeto)
        v = re.search(r'"v"\s*:\s*"([^"]+)"', objeto)
        if pid and v:
            bloqueo = re.search(r'"bloqueo"\s*:\s*"([^"]*)"', objeto)
            motivo = re.search(r'"motivo"\s*:\s*"((?:[^"\\]|\\.)*)"', objeto)
            filas.append({"id": pid.group(1), "v": v.group(1), "bloqueo": bloqueo.group(1) if bloqueo else None,
                          "motivo": motivo.group(1) if motivo else ""})
    return filas


def es_solo_veredicto(analisis: Any) -> bool:
    return isinstance(analisis, dict) and bool(analisis.get("solo_veredicto"))
