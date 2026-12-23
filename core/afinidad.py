"""Afinidad de una oferta «quizás»: porcentaje ponderado de sus requisitos y su descarte."""
from typing import Any, Dict, Iterable, List, Optional

AFINIDAD_MIN = 70
MIN_PUNTUABLES = 3
CATEGORIA = "AFINIDAD"
PESO_BASE = 0.5
FORZADA = 2  # gen_prioridad de «Postular igual»
PESOS = {"REQUISITO_EXCLUYENTE": 1.0, "REQUISITO_DESEABLE": 0.25}
VALORES = {"MATCH_DIRECTO": 1.0, "TRANSFERIBLE": 0.7}


def _puntuable(req: Any) -> bool:
    return isinstance(req, dict) and bool(req.get("nombre")) and not req.get("implicito") and not req.get("logistico")


def calcular(requisitos: Optional[Iterable[Any]]) -> Dict[str, Any]:
    """{pct, faltan, puntuables}. `pct` es None si hay menos de MIN_PUNTUABLES requisitos."""
    reqs = [r for r in requisitos or [] if _puntuable(r)]
    pesos = [PESOS.get(r.get("tipo"), PESO_BASE) for r in reqs]
    faltan = sorted((i for i, r in enumerate(reqs) if r.get("estado") not in VALORES), key=lambda i: -pesos[i])
    pct = None
    if len(reqs) >= MIN_PUNTUABLES:
        puntos = sum(p * VALORES.get(r.get("estado"), 0.0) for p, r in zip(pesos, reqs))
        pct = int(100 * puntos / sum(pesos) + 1e-9)
    return {"pct": pct, "faltan": [str(reqs[i]["nombre"]) for i in faltan], "puntuables": len(reqs)}


def alcanza(pct: Any) -> bool:
    return isinstance(pct, (int, float)) and pct >= AFINIDAD_MIN


def motivo(pct: int, faltan: List[str]) -> Dict[str, str]:
    texto = f"Afinidad {pct} %" + (f": faltan {', '.join(faltan[:3])}" if faltan else "")
    return {"requisito": texto, "categoria": CATEGORIA, "texto": texto}


def es_quizas(post: Dict[str, Any]) -> bool:
    triage = post.get("triage")
    return isinstance(triage, dict) and triage.get("veredicto") == "quizas"


def exenta(post: Dict[str, Any]) -> bool:
    """Lo que eligió el usuario no se frena por afinidad."""
    triage = post.get("triage") if isinstance(post.get("triage"), dict) else {}
    return bool(post.get("prioridad") or post.get("aprobado_at") or post.get("fuente") == "manual"
                or post.get("gen_prioridad") == FORZADA or triage.get("afinidad_exenta"))


def pendiente(post: Dict[str, Any]) -> bool:
    """«Quizás» que todavía no tiene la afinidad que pide el análisis completo."""
    return es_quizas(post) and not exenta(post) and not alcanza(post["triage"].get("afinidad"))


def de_post(post: Dict[str, Any]) -> Optional[int]:
    """El % de los requisitos analizados o, sin ellos, el que midió la afinidad rápida."""
    analisis = post.get("analisis") if isinstance(post.get("analisis"), dict) else {}
    pct = calcular(analisis.get("requisitos"))["pct"]
    if pct is None and isinstance(post.get("triage"), dict):
        pct = post["triage"].get("afinidad")
    return pct if isinstance(pct, (int, float)) else None


def orden(post: Dict[str, Any]) -> float:
    """Clave ascendente: mayor afinidad primero; un «sí» todavía sin medir va adelante."""
    pct = de_post(post)
    if pct is None:
        triage = post.get("triage") if isinstance(post.get("triage"), dict) else {}
        pct = 100 if triage.get("veredicto") == "si" else 0
    return -pct


def aplicar(analisis: Dict[str, Any], post: Dict[str, Any]) -> None:
    """Pone o saca el motivo de afinidad de una «quizás» según sus requisitos actuales."""
    if not es_quizas(post):
        return
    no_apto = analisis.get("no_apto") or {}
    motivos = [m for m in no_apto.get("motivos") or [] if m.get("categoria") != CATEGORIA]
    resultado = calcular(analisis.get("requisitos"))
    if resultado["pct"] is not None and not alcanza(resultado["pct"]) and not exenta(post):
        motivos.append(motivo(resultado["pct"], resultado["faltan"]))
    if motivos:
        analisis["no_apto"] = {**no_apto, "motivos": motivos}
    else:
        analisis.pop("no_apto", None)
