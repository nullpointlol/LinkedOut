"""Veredicto en lote: sí, quizás, no o revisar por oferta, sin análisis requisito por requisito."""
import json
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional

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
MAX_LOTE_AFINIDAD = 5
MAX_CHARS_AFINIDAD = 12000
TIPOS_REQUISITO = {"E": "REQUISITO_EXCLUYENTE", "R": "REQUISITO", "D": "REQUISITO_DESEABLE"}
ESTADOS_REQUISITO = {"M": "MATCH_DIRECTO", "T": "TRANSFERIBLE", "B": "BRECHA_REAL"}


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


def _bloque_ofertas(posts: List[Dict[str, Any]], max_chars: int) -> str:
    return "\n".join(
        f'<oferta id="{int(p["id"])}">\n{delimitar_datos_de_terceros((p.get("texto") or "")[:max_chars], "post")}\n</oferta>'
        for p in posts)


def _bloque_competencias(competencias: str) -> str:
    return (f"COMPETENCIAS DEL CANDIDATO (perfil y lo que decidió en otras ofertas):\n{competencias}\n\n"
            if competencias else "")


def armar_prompt(posts: List[Dict[str, Any]], experiencia: str, restricciones: Dict[str, Any],
                 roles: Optional[Dict[str, Any]] = None, competencias: str = "") -> str:
    return f"""Filtrás ofertas laborales para un candidato. Decidí, para cada oferta, si le conviene postularse.

EXPERIENCIA REAL DEL CANDIDATO:
\"\"\"
{experiencia}
\"\"\"

{_bloque_competencias(competencias)}RESTRICCIONES DEL CANDIDATO (lo que excluye; false = no acepta):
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
{_bloque_ofertas(posts, MAX_CHARS_OFERTA)}"""


def armar_prompt_afinidad(posts: List[Dict[str, Any]], experiencia: str, competencias: str = "") -> str:
    return f"""Compará lo que pide cada oferta laboral con lo que el candidato sabe hacer. No decidas si le conviene: solo clasificá.

EXPERIENCIA REAL DEL CANDIDATO:
\"\"\"
{experiencia}
\"\"\"

{_bloque_competencias(competencias)}Listá de 6 a 15 requisitos por oferta, los que definen el puesto: herramientas, conocimientos, experiencia, título y tareas centrales.
- Una herramienta o conocimiento por requisito: "Azure e Intune" son dos.
- Alternativas ("Jenkins o GitLab CI") son un solo requisito: vale la que mejor cumpla.
- No repitas lo mismo con otras palabras.
- No incluyas idioma, ubicación, modalidad, horario, condiciones, beneficios ni habilidades blandas.
- Si la oferta no detalla qué pide, devolvé solo lo que diga, aunque sean menos. No inventes.

Peso de cada requisito:
- "E": lo exige (requisitos, excluyente, imprescindible, "buscamos alguien con").
- "R": tarea o responsabilidad del puesto.
- "D": deseable, plus, valorable, ideal, no excluyente.

Qué tiene el candidato:
- "M": lo hizo o lo conoce; se demuestra con su experiencia o sus competencias.
- "T": usó una herramienta o método equivalente (AWS por GCP, Jenkins por GitLab CI), o hizo esas funciones con otro cargo.
- "B": no hay antecedente ni equivalente directo.
Mirá la función, no la palabra: lo mismo en otra profesión o rubro es "B". Años o seniority que no alcanza: "T" si está cerca, "B" si no.
{REGLA_DATOS_DE_TERCEROS.format(tag="post")}
Respondé SOLO un JSON, una fila por oferta: {{"r": [[<id>, [["<requisito, máx 6 palabras, sin comillas>", "E"|"R"|"D", "M"|"T"|"B"]]]]}}

OFERTAS:
{_bloque_ofertas(posts, MAX_CHARS_AFINIDAD)}"""


async def _pedir_filas(prompt: str, bridge: Optional[AntigravityBridge], rescatar: Callable[[str], list]) -> Any:
    esfuerzo = ia_config.esfuerzo("analisis")
    bridge = bridge or AntigravityBridge(effort=esfuerzo)
    try:
        with radar_agy_cwd() as cwd:
            respuesta = await bridge.run_prompt(prompt, json_mode=True, timeout_seconds=TIMEOUT_VEREDICTO_S,
                                                effort=esfuerzo, cwd=cwd)
    except Exception as e:
        raise VeredictoError(f"Falló la llamada al modelo: {e}") from e
    filas = respuesta.get("r") if isinstance(respuesta, dict) else respuesta
    if filas is None and isinstance(respuesta, dict) and isinstance(respuesta.get("raw"), str):
        filas = rescatar(respuesta["raw"])  # JSON roto: se rescata cada oferta que se pueda leer
    return filas


async def veredicto_lote(posts: List[Dict[str, Any]], experiencia: str,
                         bridge: Optional[AntigravityBridge] = None) -> Dict[int, Dict[str, Any]]:
    """{id: {"v", "bloqueo", "motivo"}} para hasta MAX_LOTE posts en una llamada. VeredictoError si falta alguno."""
    if len(posts) > MAX_LOTE:
        raise ValueError(f"El lote admite como máximo {MAX_LOTE} posts")
    if not posts:
        return {}
    prompt = armar_prompt(posts, experiencia, cargar_restricciones(), candidato_datos.roles(),
                          competencias_para_prompt(con_fuente=False))
    filas = await _pedir_filas(prompt, bridge, _filas_sueltas)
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


async def afinidad_lote(posts: List[Dict[str, Any]], experiencia: str,
                        bridge: Optional[AntigravityBridge] = None) -> Dict[int, List[Dict[str, Any]]]:
    """{id: requisitos} para hasta MAX_LOTE_AFINIDAD posts en una llamada. VeredictoError si falta alguno."""
    if len(posts) > MAX_LOTE_AFINIDAD:
        raise ValueError(f"El lote admite como máximo {MAX_LOTE_AFINIDAD} posts")
    if not posts:
        return {}
    prompt = armar_prompt_afinidad(posts, experiencia, competencias_para_prompt(con_fuente=False))
    filas = await _pedir_filas(prompt, bridge, _filas_de_afinidad)
    ids = {int(p["id"]) for p in posts}
    resultado: Dict[int, List[Dict[str, Any]]] = {}
    for fila in filas if isinstance(filas, list) else []:
        try:
            pid, requisitos = int(fila[0]), fila[1]
        except (TypeError, KeyError, ValueError, IndexError):
            continue
        if pid in ids and isinstance(requisitos, list):
            leidos = [_requisito(r) for r in requisitos]
            if None not in leidos:
                resultado.setdefault(pid, leidos)
    faltan = sorted(ids - set(resultado))
    if faltan:
        raise VeredictoError(f"Sin afinidad para los posts {faltan}")
    return resultado


def _requisito(fila: Any) -> Optional[Dict[str, Any]]:
    try:
        nombre, tipo, estado = (str(x).strip() for x in fila)
        return {"nombre": nombre[:80], "tipo": TIPOS_REQUISITO[tipo.upper()], "estado": ESTADOS_REQUISITO[estado.upper()]}
    except (TypeError, ValueError, KeyError):
        return None


def _filas_de_afinidad(texto: str) -> list:
    filas = []
    for inicio in re.finditer(r"\[\s*\"?\d+\"?\s*,\s*\[", texto):
        try:
            filas.append(json.JSONDecoder().raw_decode(texto, inicio.start())[0])
        except ValueError:
            continue
    return filas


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
