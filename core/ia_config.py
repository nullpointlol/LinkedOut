"""Proveedor de IA, su modelo y el razonamiento de cada etapa: lo elige el usuario en Ajustes (DATA_DIR/ia.json)."""
from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path
from typing import Any, Dict

import core.paths

logger = logging.getLogger(__name__)

ARCHIVO = "ia.json"
CLAUDE, AGY = "claude", "agy"
PROVEEDORES = {CLAUDE: "Claude", AGY: "AGY"}
# El primero de cada proveedor es su predeterminado; en AGY el razonamiento va en el nombre (gemini-helium-low)
MODELOS = {
    CLAUDE: {"claude-sonnet-5-5": "Sonnet 5.5", "claude-haiku-5-5": "Haiku 5.5"},
    AGY: {"gemini-helium": "Helium", "gemini-4-hydrogen": "Hydrogen"},
}
ESFUERZOS = ("low", "medium", "high", "xhigh")
# Razonamiento medido: filtro medium, análisis y mail low; CV sin medir
ETAPAS = {"filtro": "Primer filtro", "analisis": "Análisis", "cv": "CV", "mail": "Mail"}
RAZONAMIENTO = {"filtro": "medium", "analisis": "low", "cv": "medium", "mail": "low"}
PREDETERMINADO: Dict[str, Any] = {
    "proveedor": CLAUDE,
    "modelo": {p: next(iter(m)) for p, m in MODELOS.items()},
    "razonamiento": dict(RAZONAMIENTO),
}


def _archivo() -> Path:
    return Path(core.paths.DATA_DIR) / ARCHIVO


def _valida(datos: Any) -> Dict[str, Any]:
    """La configuración con cada valor inválido o faltante reemplazado por el predeterminado."""
    datos = datos if isinstance(datos, dict) else {}
    modelos = datos.get("modelo") if isinstance(datos.get("modelo"), dict) else {}
    razon = datos.get("razonamiento") if isinstance(datos.get("razonamiento"), dict) else {}
    return {
        "proveedor": datos.get("proveedor") if datos.get("proveedor") in PROVEEDORES else PREDETERMINADO["proveedor"],
        "modelo": {p: modelos.get(p) if modelos.get(p) in MODELOS[p] else PREDETERMINADO["modelo"][p]
                   for p in MODELOS},
        "razonamiento": {e: razon.get(e) if razon.get(e) in ESFUERZOS else RAZONAMIENTO[e] for e in ETAPAS},
    }


def cargar() -> Dict[str, Any]:
    try:
        return _valida(json.loads(_archivo().read_text(encoding="utf-8")))
    except FileNotFoundError:
        return _valida({})
    except (OSError, ValueError):
        logger.exception("[IA] %s ilegible: se usan los valores predeterminados", ARCHIVO)
        return _valida({})


def guardar(cambios: Dict[str, Any]) -> Dict[str, Any]:
    """Aplica `cambios` (parciales) y lo deja activo. Lanza ValueError ante un valor que no existe."""
    actual = cargar()
    if "proveedor" in cambios:
        if cambios["proveedor"] not in PROVEEDORES:
            raise ValueError(f"Proveedor inexistente: {cambios['proveedor']!r}")
        actual["proveedor"] = cambios["proveedor"]
    for p, m in (cambios.get("modelo") or {}).items():
        if p not in MODELOS or m not in MODELOS[p]:
            raise ValueError(f"Modelo inexistente: {m!r}")
        actual["modelo"][p] = m
    for e, nivel in (cambios.get("razonamiento") or {}).items():
        if e not in ETAPAS or nivel not in ESFUERZOS:
            raise ValueError(f"Razonamiento inexistente: {e!r}={nivel!r}")
        actual["razonamiento"][e] = nivel
    destino = _archivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=destino.parent, delete=False) as f:
        json.dump(actual, f, ensure_ascii=False, indent=2)
    Path(f.name).replace(destino)
    aplicar(actual)
    return actual


def modelo_activo(config: Dict[str, Any] | None = None) -> str:
    config = config or cargar()
    return config["modelo"][config["proveedor"]]


def esfuerzo(etapa: str) -> str:
    """El razonamiento que eligió el usuario para `etapa` (filtro, analisis, cv, mail)."""
    return cargar()["razonamiento"][etapa]


def aplicar(config: Dict[str, Any] | None = None) -> None:
    """Deja el modelo del proveedor elegido como modelo de todas las llamadas."""
    from core.bridge import AntigravityBridge
    AntigravityBridge.active_model = modelo_activo(config)
