"""Navegador de Portales: Edge con su propio perfil, como el de LinkedIn, para los portales y avisos que solo se leen
desde un navegador (Bumeran, Indeed). Lee páginas públicas.

Si el sitio muestra un desafío o un captcha, `ErrorPortal` con la página: el radar abre un ticket (se
investiga después) y sigue con su ritmo.
"""
from __future__ import annotations

import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import core.paths
from core.portales import ErrorPortal, VerificacionPortal

logger = logging.getLogger(__name__)

PERFIL = "portales_navegador"
# Señales de una verificación (Cloudflare, captcha): se informa en un ticket
_RE_DESAFIO = re.compile(r"just a moment|attention required|verific(?:á|a) que sos (?:un )?humano|captcha|"
                         r"checking your browser|cf-challenge", re.IGNORECASE)

# Las tarjetas de un listado de Bumeran: cada aviso es un link «/empleos/<slug>-<id>.html» con su encabezado (fecha,
# título, empresa y aviso) y sus datos (ubicación, modalidad) en elementos con ese id
_JS_TARJETAS_BUMERAN = """() => {
  const vistos = new Set();
  const salida = [];
  for (const a of document.querySelectorAll('a[href*="/empleos/"]')) {
    const href = a.getAttribute('href') || '';
    const m = href.match(/-(\\d+)\\.html/);
    if (!m || vistos.has(m[1])) continue;
    vistos.add(m[1]);
    const texto = (id) => { const e = document.getElementById(id + m[1]); return e ? e.innerText : ''; };
    salida.push({id: m[1], href: href.split('?')[0], encabezado: texto('header-col-job-posting-'),
                 datos: texto('data-col-job-posting-')});
  }
  return salida;
}"""


class LectorPortales:
    """Un Edge minimizado con su perfil, en su propio hilo (Playwright sync no se mezcla con el event loop)."""

    def __init__(self, perfil: Optional[Path] = None):
        self._perfil = Path(perfil) if perfil else core.paths.DATA_DIR / PERFIL
        self._executor: Optional[ThreadPoolExecutor] = None
        self._pw: Any = None
        self._contexto: Any = None
        self._pagina: Any = None

    async def _run(self, fn, *args):
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="portales")
        return await asyncio.get_running_loop().run_in_executor(self._executor, fn, *args)

    async def tarjetas_bumeran(self, url: str, plazo_s: int) -> List[Dict[str, str]]:
        """Las tarjetas del listado; `plazo_s` (del perfil): cuánto se espera la página."""
        anfitrion = _anfitrion()
        if anfitrion is not None:
            return await anfitrion.en_pestana(lambda p: self._tarjetas_en(p, url, plazo_s * 1000))
        return await self._run(self._tarjetas_sync, url, plazo_s * 1000)

    async def html(self, url: str, plazo_s: int) -> str:
        """El HTML de una página que no se deja leer por HTTP."""
        anfitrion = _anfitrion()
        if anfitrion is not None:
            return await anfitrion.en_pestana(lambda p: self._html_en(p, url, plazo_s * 1000))
        return await self._run(self._html_sync, url, plazo_s * 1000)

    async def cerrar(self) -> None:
        if self._executor is None:
            return
        try:
            await self._run(self._cerrar_sync)
        finally:
            self._executor.shutdown(wait=False)
            self._executor = None

    # ------------------------------------------------------------------ hilo del navegador

    def _abrir_sync(self) -> None:
        if self._pagina is not None:
            return
        from playwright.sync_api import sync_playwright
        self._perfil.mkdir(parents=True, exist_ok=True)
        from core.linkedin_harvester import cierre_limpio
        cierre_limpio(self._perfil)
        self._pw = sync_playwright().start()
        from core import ventanas_edge
        with ventanas_edge.abrir_minimizada() as vigia:
            self._contexto = self._pw.chromium.launch_persistent_context(
                user_data_dir=str(self._perfil), channel="msedge", headless=False, chromium_sandbox=True,
                args=["--start-minimized", "--hide-crash-restore-bubble", *ventanas_edge.FUERA_DE_PANTALLA],
                no_viewport=True)
            self._pagina = self._contexto.pages[0] if self._contexto.pages else self._contexto.new_page()
        if not vigia.minimizo:
            from core.linkedin_harvester import maximizada_y_minimizada
            maximizada_y_minimizada(self._contexto, self._pagina)

    @staticmethod
    def _cargar_en(pagina: Any, url: str, plazo_ms: int, selector: Optional[str] = None,
                   espera: str = "domcontentloaded") -> None:
        try:
            pagina.goto(url, wait_until=espera, timeout=plazo_ms)
            if selector:
                # El listado se arma con JavaScript: se espera a que estén las tarjetas (o a que la página termine de cargar)
                try:
                    pagina.wait_for_selector(selector, timeout=plazo_ms)
                except Exception:  # noqa: BLE001 — sin tarjetas: un listado vacío o una verificación (se mira abajo)
                    pass
            titulo = pagina.title() or ""
            cuerpo = (pagina.inner_text("body") or "")[:3000]
        except Exception as e:  # noqa: BLE001 — se informa como error del portal
            raise ErrorPortal(f"No se pudo leer la página: {type(e).__name__}") from None
        if _RE_DESAFIO.search(titulo) or _RE_DESAFIO.search(cuerpo):
            raise VerificacionPortal(f"El sitio pidió una verificación (captcha o desafío) en {url}: «{titulo or cuerpo[:80]}»")

    def _tarjetas_en(self, pagina: Any, url: str, plazo_ms: int) -> List[Dict[str, str]]:
        self._cargar_en(pagina, url, plazo_ms, 'a[href*="/empleos/"]')
        return list(pagina.evaluate(_JS_TARJETAS_BUMERAN) or [])

    def _html_en(self, pagina: Any, url: str, plazo_ms: int) -> str:
        self._cargar_en(pagina, url, plazo_ms, espera="load")
        try:
            pagina.wait_for_load_state("networkidle", timeout=plazo_ms)  # el aviso se arma con JavaScript
        except Exception:  # noqa: BLE001 — se usa lo que haya cargado
            pass
        return pagina.content() or ""

    def _en_propia_sync(self, fn: Callable[[Any], Any]) -> Any:
        """Sin ventana de LinkedIn: su propio Edge, que se cierra si la página falla."""
        self._abrir_sync()
        try:
            return fn(self._pagina)
        except ErrorPortal:
            self._cerrar_sync()
            raise

    def _tarjetas_sync(self, url: str, plazo_ms: int) -> List[Dict[str, str]]:
        return self._en_propia_sync(lambda p: self._tarjetas_en(p, url, plazo_ms))

    def _html_sync(self, url: str, plazo_ms: int) -> str:
        return self._en_propia_sync(lambda p: self._html_en(p, url, plazo_ms))

    def _cerrar_sync(self) -> None:
        for cosa, metodo in ((self._contexto, "close"), (self._pw, "stop")):
            try:
                if cosa is not None:
                    getattr(cosa, metodo)()
            except Exception:  # noqa: BLE001
                pass
        self._pw = self._contexto = self._pagina = None


_LECTOR: Optional[LectorPortales] = None
# La ventana de LinkedIn donde se abren las pestañas de lectura (la registra el Radar); sin ella, Edge propio
_ANFITRION: Optional[Callable[[], Any]] = None


# La ventana de la cuenta secundaria (la registra el Radar): los avisos de LinkedIn se leen con sesión y solo con ella
_VENTANA_LINKEDIN: Optional[Callable[[], Any]] = None
# El aviso no tiene clases estables: se toma el texto de <main> hasta los avisos sugeridos o el pie
_JS_AVISO_LINKEDIN = """() => {
  const main = document.querySelector('main');
  const texto = main ? main.innerText : '';
  const fin = texto.search(/\\n(?:Establecer una alerta para empleos similares|Set alert for similar jobs|Acerca de la empresa|About the company|Más empleos|More jobs|¿Estás buscando candidatos\\?|Looking for talent\\?)\\n/);
  return {titulo: document.title, contenido: (fin > 0 ? texto.slice(0, fin) : texto).trim()};
}"""
_JS_AVISO_CARGADO = "() => /Acerca del empleo|About the job/.test((document.querySelector('main') || {}).innerText || '')"


def usar_ventana_linkedin(proveedor: Optional[Callable[[], Any]]) -> None:
    global _VENTANA_LINKEDIN
    _VENTANA_LINKEDIN = proveedor


def _aviso_en(pagina: Any, url: str, plazo_ms: int) -> Dict[str, str]:
    from core.linkedin_parser import is_login_or_checkpoint_url
    LectorPortales._cargar_en(pagina, url, plazo_ms, "main")
    if is_login_or_checkpoint_url(pagina.url):
        raise ErrorPortal("la cuenta secundaria no tiene la sesión iniciada")
    try:
        pagina.wait_for_function(_JS_AVISO_CARGADO, timeout=plazo_ms)
    except Exception:  # noqa: BLE001 — se usa lo que haya cargado
        pass
    return dict(pagina.evaluate(_JS_AVISO_LINKEDIN) or {})


async def aviso_linkedin(url: str, plazo_s: int) -> Dict[str, str]:
    """Título y texto de un aviso de LinkedIn (jobs/view), leído en una pestaña de la cuenta secundaria."""
    ventana = _VENTANA_LINKEDIN() if _VENTANA_LINKEDIN is not None else None
    if ventana is None:
        raise ErrorPortal("los avisos de LinkedIn se leen con la cuenta secundaria, que no tiene la sesión iniciada")
    return await ventana.en_pestana(lambda p: _aviso_en(p, url, plazo_s * 1000))


def usar_anfitrion(proveedor: Optional[Callable[[], Any]]) -> None:
    global _ANFITRION
    _ANFITRION = proveedor


def _anfitrion() -> Any:
    try:
        return _ANFITRION() if _ANFITRION is not None else None
    except Exception:  # noqa: BLE001 — sin anfitrión se lee con el Edge propio
        logger.exception("[Portales] No se pudo usar la ventana de LinkedIn para leer")
        return None


def lector() -> LectorPortales:
    global _LECTOR
    if _LECTOR is None:
        _LECTOR = LectorPortales()
    return _LECTOR


async def cerrar() -> None:
    if _LECTOR is not None:
        await _LECTOR.cerrar()
