"""Lo que sabe el candidato, en un solo lugar: habilidades del perfil, lo que no sabe y lo que marcó en las ofertas."""
from typing import Dict, List, Optional

PERFIL = "perfil"
NO_SABE = "no sabe"
MARCADO = "marcado"


def _agregar(destino: List[Dict[str, str]], vistos: set, nombre, fuente: str) -> None:
    nombre = str(nombre or "").strip()
    clave = nombre.casefold()
    if nombre and clave not in vistos:
        vistos.add(clave)
        destino.append({"nombre": nombre, "fuente": fuente})


def competencias(stack: Optional[dict] = None, ausentes: Optional[List[str]] = None,
                 aprendizajes: Optional[dict] = None) -> Dict[str, List[Dict[str, str]]]:
    """{"sabe", "en_parte", "no_sabe", "descarta", "no_descarta"}: cada ítem con su nombre y su fuente.

    Sin argumentos, lee el perfil."""
    if stack is None:
        from core import candidato_datos
        stack = candidato_datos.stack()
    if ausentes is None:
        from core.cv_guardas import cargar_conocimientos_ausentes
        ausentes = cargar_conocimientos_ausentes()
    if aprendizajes is None:
        from core.aprendizajes import obtener_aprendizajes
        aprendizajes = obtener_aprendizajes()
    grupos = {"sabe": [], "en_parte": [], "no_sabe": [], "descarta": [], "no_descarta": []}
    vistos = set()
    # Lo que marcó el usuario manda sobre lo que dice el perfil
    for clave, e in (aprendizajes or {}).items():
        if not isinstance(e, dict):
            continue
        nombre = e.get("tag") or clave
        if e.get("eliminatorio") is True:
            _agregar(grupos["descarta"], vistos, nombre, MARCADO)
        elif e.get("eliminatorio") is False:
            _agregar(grupos["no_descarta"], vistos, nombre, MARCADO)
        elif e.get("estado") == "MATCH_DIRECTO":
            _agregar(grupos["sabe"], vistos, nombre, MARCADO)
        elif e.get("estado") == "TRANSFERIBLE":
            _agregar(grupos["en_parte"], vistos, nombre, MARCADO)
        elif e.get("estado") == "BRECHA_REAL":
            _agregar(grupos["no_sabe"], vistos, nombre, MARCADO)
    for termino in ausentes or []:
        _agregar(grupos["no_sabe"], vistos, termino, NO_SABE)
    stack = stack if isinstance(stack, dict) else {}
    for fila in stack.get("coincidencias") or []:
        _agregar(grupos["sabe"], vistos, fila.get("nombre") if isinstance(fila, dict) else fila, PERFIL)
    base = stack.get("habilidades_base") if isinstance(stack.get("habilidades_base"), dict) else {}
    for grupo in ("gestion", "tecnicas"):
        for nombre in base.get(grupo) or []:
            _agregar(grupos["sabe"], vistos, nombre, PERFIL)
    for fila in stack.get("transferibles") or []:
        _agregar(grupos["en_parte"], vistos, fila.get("nombre") if isinstance(fila, dict) else fila, PERFIL)
    return grupos


def para_prompt(grupos: Optional[Dict[str, List[Dict[str, str]]]] = None, *, con_fuente: bool = True) -> str:
    """Bloque de texto para los prompts: un renglón por grupo, cada ítem con su fuente entre corchetes."""
    grupos = competencias() if grupos is None else grupos
    titulos = (
        ("sabe", "SABE (MATCH_DIRECTO si el requisito es esto o lo equivalente)"),
        ("en_parte", "SABE EN PARTE (TRANSFERIBLE, nunca MATCH_DIRECTO)"),
        ("no_sabe", "NO SABE (BRECHA_REAL aunque algo del CV se parezca)"),
        ("descarta", "LO DESCARTA (no lo tiene: BRECHA_REAL; si la oferta lo exige como excluyente, eliminatorio: true)"),
        ("no_descarta", "NO LO DESCARTA (le falte o no, eliminatorio: false)"),
    )
    lineas = []
    for clave, titulo in titulos:
        items = grupos.get(clave) or []
        if items:
            texto = "; ".join(f"{i['nombre']} [{i['fuente']}]" if con_fuente else i["nombre"] for i in items)
            lineas.append(f"{titulo}: {texto}")
    if con_fuente and any(i.get("fuente") == "marcado" for items in grupos.values() for i in items or []):
        lineas.append("Lo [marcado] prevalece sobre la EXPERIENCIA REAL: si el requisito es eso o lo equivalente "
                      "(p. ej. «Scripting en Python» es Python), va el estado de su grupo aunque el CV parezca decir otra cosa.")
    if grupos.get("descarta") or grupos.get("no_descarta"):
        lineas.append("La decisión de descarte vale también para redacciones equivalentes del mismo rubro, nunca para "
                      "otros rubros; marcar algo como descarte no convierte un MATCH_DIRECTO o TRANSFERIBLE en BRECHA_REAL.")
    return "\n".join(lineas)
