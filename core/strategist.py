"""Subagente 1: Estratega & Clasificador de Brechas (Gap & Transferability Tagger)."""
import contextlib
import copy
import json
import re
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional
from core.afinidad_reglas import aplicar_reglas, cargar_base_candidato
from core.aprendizajes import aplicar_aprendizajes_a_requisitos
from core.competencias import para_prompt as competencias_para_prompt
from core.bridge import AntigravityBridge, radar_agy_cwd
from core.descartes import cargar_restricciones, cumple_limite_edad, escrita_en_ingles, motivos_descarte
from core.expander import CapabilityExpanderAgent
from core.paths import DATA_DIR
from core.perfil_areas import anios_por_area_en_cache
from core.prompts_evaluacion import REGLA_DATOS_DE_TERCEROS, REGLA_RESTRICCIONES, delimitar_datos_de_terceros, prompt_estratega

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent
EXP_PATH = DATA_DIR / "candidato" / "experiencia.txt"
PER_PATH = DATA_DIR / "candidato" / "personales.txt"


class AnalisisSinIA(RuntimeError):
    """El modelo no devolvió un análisis válido; no hay análisis determinista."""


# Requisitos que toda oferta tiene aunque no los escriba (el idioma de trabajo es el de la oferta)
IMPLICITOS = ("idioma", "ubicacion", "modalidad")


class StrategistAgent:
    """Subagente Estratega: Extrae dolores de la empresa y etiqueta requisitos en 3 estados."""

    def __init__(
        self,
        bridge: Optional[AntigravityBridge] = None,
        expander: Optional[CapabilityExpanderAgent] = None,
        effort: Optional[str] = None,
    ):
        self.bridge = bridge or AntigravityBridge(effort=effort)
        if effort and hasattr(self.bridge, "effort") and self.bridge.effort != effort:
            self.bridge.effort = effort
        self.effort = effort or getattr(self.bridge, "effort", "low")
        self.expander = expander or CapabilityExpanderAgent()

    def load_candidate_experience(self) -> str:
        """Carga la experiencia y datos personales del candidato."""
        exp = EXP_PATH.read_text(encoding="utf-8") if EXP_PATH.exists() else ""
        per = PER_PATH.read_text(encoding="utf-8") if PER_PATH.exists() else ""
        return f"{per}\n\n{exp}".strip()

    async def analyze_offer(
        self, offer_text: str, effort: Optional[str] = None, datos_de_terceros: bool = False,
        timeout_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Ingesta la oferta laboral y clasifica requerimientos frente a la experiencia del candidato.

        `datos_de_terceros=True` (ofertas del Radar LinkedIn): la oferta va delimitada en <post> y
        el prompt aclara que es contenido de terceros, no instrucciones (anti prompt injection).
        """
        eff = effort or self.effort or getattr(self.bridge, "effort", "low")
        restricciones = cargar_restricciones()
        candidato_info = self.load_candidate_experience()
        expanded_comps = self.expander.get_expanded_competencies()
        expanded_text = ""
        if expanded_comps:
            expanded_lines = [
                f"- {c.get('nombre')} ({c.get('categoria', 'General')}, {c.get('nivel', 'Intermedio')}): {c.get('evidencia', 'Conocimientos aplicados')}"
                for c in expanded_comps
            ]
            expanded_text = "\n".join(expanded_lines)

        if datos_de_terceros:
            bloque_oferta = (
                "OFERTA LABORAL A ANALIZAR (post de LinkedIn de terceros):\n"
                f"{delimitar_datos_de_terceros(offer_text, 'post')}\n\n"
                f"{REGLA_DATOS_DE_TERCEROS.format(tag='post')}"
            )
        else:
            # Flujo manual: exactamente el bloque de siempre
            bloque_oferta = f'OFERTA LABORAL A ANALIZAR:\n"""\n{offer_text}\n"""'

        prompt = f"""
{prompt_estratega()}

{REGLA_RESTRICCIONES}

RESTRICCIONES EDITABLES DEL CANDIDATO:
{json.dumps(restricciones, ensure_ascii=False)}

EXPERIENCIA REAL DEL CANDIDATO:
\"\"\"
{candidato_info}
\"\"\"

COMPETENCIAS EXPANDIDAS Y VALIDADAS DEL CANDIDATO:
\"\"\"
{expanded_text if expanded_text else "Sin competencias adicionales registradas."}
\"\"\"

COMPETENCIAS DEL CANDIDATO (fuente entre corchetes: perfil = sus habilidades, marcado = lo decidió en otras ofertas, no sabe = lo que declaró no saber; vale para requisitos equivalentes aunque estén redactados distinto):
\"\"\"
{competencias_para_prompt() or "Sin competencias registradas."}
\"\"\"

{bloque_oferta}

INSTRUCCIÓN CLAVE SOBRE COMPETENCIAS EXPANDIDAS:
Si un requisito coincide o se cubre con las COMPETENCIAS EXPANDIDAS Y VALIDADAS DEL CANDIDATO, debes clasificarlo como "MATCH_DIRECTO" (o "TRANSFERIBLE" con approved: true) e indicar en la justificación la evidencia aportada en las competencias expandidas, transformando brechas previas en afinidad real confirmada.

Responde ÚNICAMENTE un objeto JSON válido con las claves:
- "es_oferta": bool
- "empresa": str
- "puesto": str (si el post publica varias búsquedas, la que mejor encaja con el candidato)
- "otras_busquedas": list[str] (los otros puestos del mismo post; vacía si es uno solo)
- "puestos_con_link": list[{{"puesto": str, "link": str}}] (si el post publica varias búsquedas y cada una tiene su propio link, todas, con el link copiado tal cual del post; vacía si es una sola o si no tienen link propio)
- "dolores_empresa": list[str]
- "ubicacion": {{"pais": str|null, "provincia": str|null, "localidad": str|null, "modalidad": "presencial"|"hibrida"|"remota"|null}} (dónde se trabaja según la oferta; la provincia normalizada, p. ej. «Zona Norte, Córdoba» → provincia Córdoba)
- "requisitos": list[{{"nombre": str, "tipo": "RESPONSABILIDAD"|"REQUISITO_EXCLUYENTE"|"REQUISITO_DESEABLE", "estado": "MATCH_DIRECTO"|"TRANSFERIBLE"|"BRECHA_REAL", "justificacion": str, "equivalencia": str|null, "approved": bool, "fuente": "cv"|"competencias"|null, "implicito": "idioma"|"ubicacion"|"modalidad"|null, "idioma_hablado": bool|null}}]
- "fuente": de dónde sale la evidencia de un MATCH_DIRECTO o TRANSFERIBLE (la EXPERIENCIA REAL o las COMPETENCIAS); la justificación la cita. Sin evidencia en ninguna de las dos, BRECHA_REAL y fuente null.
- Cada requisito suma "texto": str (cita literal), "eliminatorio": bool; "categoria_descarte" solo cuando eliminatorio es true, según la regla de restricciones.
- DESEABLES: lo que la oferta presenta como deseable, plus, «suma puntos», valorable, ideal o no excluyente es REQUISITO_DESEABLE. Se evalúa igual (MATCH_DIRECTO, TRANSFERIBLE o BRECHA_REAL), pero es informativo: no cuenta para la afinidad ni descarta.
- EXPERIENCIA EN UN ROL («experiencia como líder de soporte»): TRANSFERIBLE si la EXPERIENCIA REAL o las COMPETENCIAS muestran esas funciones aunque sin ese título; BRECHA_REAL solo si no hay ninguna.
- VARIAS BÚSQUEDAS EN UN POST: analizá solo la que mejor encaja con el candidato; sus requisitos son los de esa búsqueda, nunca los de las otras. Si cada búsqueda tiene su propio link, listalas todas en "puestos_con_link": se analizan por separado.
- IDIOMA HABLADO: en cada requisito de idioma (explícito o implícito), "idioma_hablado" es true si el puesto exige conversar en ese idioma (con clientes, equipos o usuarios; llamadas, reuniones, entrevistas o atención; o lo pide conversacional, fluido, bilingüe o nativo), diga el nivel que diga: «inglés avanzado para comunicarse con clientes» es true. Es false si alcanza con leerlo o escribirlo (documentación, inglés técnico, lectura). En los demás requisitos, null.
- REQUISITOS IMPLÍCITOS, siempre aunque la oferta no los escriba: el idioma de trabajo (el que pida la oferta o, si no pide ninguno, el idioma en que está escrita), comparado con los idiomas del candidato; y la ubicación y la modalidad cuando el texto las indique. Van con "implicito" y tipo REQUISITO_EXCLUYENTE; "texto" cita la frase de la oferta que lo muestra. Si la oferta ya los escribe, ese requisito lleva "implicito" y no se repite.
"""
        causa = ""
        try:
            extra = {"timeout_seconds": timeout_seconds} if timeout_seconds else {}
            # Con datos de terceros, agy corre en un directorio vacío: sin el repo ni los datos al alcance
            with (radar_agy_cwd() if datos_de_terceros else contextlib.nullcontext()) as cwd:
                if cwd:
                    extra["cwd"] = cwd
                result = await self.bridge.run_prompt(prompt, json_mode=True, effort=eff, **extra)
            if isinstance(result, dict) and "requisitos" in result:
                result["es_oferta"] = False if result.get("es_oferta") is False else True
                # Escrita en inglés: se trabaja en inglés, diga el nivel que diga el requisito implícito
                result["escrita_en_ingles"] = escrita_en_ingles(offer_text)
                tags = result.get("requisitos", [])
                for t in tags:
                    # El proveedor no puede atribuirse una decisión del usuario.
                    t.pop("eliminatorio_usuario", None)
                    t.pop("descarte_aprendido", None)
                    t.pop("aprendido", None)
                    if t.get("fuente") not in ("cv", "competencias") or t.get("estado") == "BRECHA_REAL":
                        t.pop("fuente", None)
                    if t.get("implicito") not in IMPLICITOS:
                        t.pop("implicito", None)
                    elif t["implicito"] != "idioma":
                        t["logistico"] = True
                    if t.get("estado") == "TRANSFERIBLE":
                        # Transferible identificado por el modelo: cuenta solo, sin aprobación del usuario
                        # (aprobar a mano obliga a regenerar CV y mail)
                        t["approved"] = True
                    elif "approved" not in t:
                        t["approved"] = True if t.get("estado") == "MATCH_DIRECTO" else False
                    if "tipo" not in t:
                        name_lower = t.get("nombre", "").lower()
                        if any(w in name_lower for w in ("relevamiento", "automatización", "mantenimiento", "diseño", "coordinación")):
                            t["tipo"] = "RESPONSABILIDAD"
                        elif t.get("estado") in ("TRANSFERIBLE", "BRECHA_REAL"):
                            t["tipo"] = "REQUISITO_DESEABLE"
                        else:
                            t["tipo"] = "REQUISITO_EXCLUYENTE"
                # Lo que el usuario ya confirmó en otra oferta no vuelve a aparecer como brecha
                aplicar_aprendizajes_a_requisitos(tags)
                areas = anios_por_area_en_cache()
                base_candidato = cargar_base_candidato()
                tags = aplicar_reglas(tags, puesto=result.get("puesto", ""), areas=areas, base_candidato=base_candidato)
                result["requisitos"] = tags
                # Confirmar sobre citas presentes en la oferta, incluyendo el contexto
                # inmediato: una subcadena no puede ocultar «no requiere» o «deseable».
                evidencia = copy.deepcopy(result)
                verificados = []
                for original, t in zip(tags, evidencia.get("requisitos", [])):
                    if isinstance(t.get("eliminatorio_usuario"), bool):
                        verificados.extend(motivos_descarte({**evidencia, "requisitos": [t]}, restricciones))
                        continue
                    texto = t.get("texto", t.get("nombre", ""))
                    if not isinstance(texto, str) or not texto.strip():
                        continue
                    posiciones = list(re.finditer(re.escape(texto), offer_text))
                    if not posiciones:
                        continue
                    if cumple_limite_edad(texto, restricciones):
                        original.update(estado="MATCH_DIRECTO", approved=True, eliminatorio=False)
                        original.pop("categoria_descarte", None)
                        continue
                    # Con múltiples apariciones, exigir que todas confirmen: no
                    # elegir solo la cláusula favorable a un descarte.
                    contextos = []
                    for coincidencia in posiciones:
                        inicio = max(offer_text.rfind(sep, 0, coincidencia.start()) for sep in "\n;.!?") + 1
                        finales = [pos for sep in "\n;.!?" if (pos := offer_text.find(sep, coincidencia.end())) >= 0]
                        fin = min(finales) if finales else len(offer_text)
                        contextos.append(offer_text[inicio:fin].strip())
                    cita = motivos_descarte({**evidencia, "requisitos": [t]}, restricciones)
                    confirmados = [cita] + [motivos_descarte({**evidencia, "requisitos": [{**t, "texto": contexto}]}, restricciones)
                                   for contexto in contextos]
                    comunes = set.intersection(*({m["categoria"] for m in motivos} for motivos in confirmados))
                    for motivo in confirmados[0]:
                        if motivo["categoria"] in comunes:
                            verificados.append({**motivo, "texto": texto})
                result.pop("no_apto", None)
                if verificados:
                    # La función pura ya deduplica por requisito/categoría; aquí
                    # también pueden repetirse requisitos devueltos por el proveedor.
                    unicos = {(m["requisito"], m["categoria"]): m for m in verificados}
                    result["no_apto"] = {"motivos": list(unicos.values())}
                return result
            else:
                logger.error(f"[StrategistAgent] Respuesta LLM sin estructura de requisitos esperada: {result}")
        except Exception as e:
            logger.error(f"[StrategistAgent] Error ejecutando análisis con LLM: {e}", exc_info=True)
            causa = str(e)

        # Sin IA la tarea falla con su causa; sin cuota `run_prompt` espera y no llega acá
        raise AnalisisSinIA("el modelo no respondió un análisis válido" + (f" ({causa})" if causa else ""))


EstrategaAgent = StrategistAgent
