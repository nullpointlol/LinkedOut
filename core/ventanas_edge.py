"""Ventanas de Edge propias en Windows: se abren fuera de pantalla y se minimizan apenas aparecen, sin robar el foco."""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from typing import Callable, Dict, Iterator, Optional
from contextlib import contextmanager

logger = logging.getLogger(__name__)

# La primera ventana nace fuera de la pantalla: no se ve aunque Edge la muestre antes de minimizarla
FUERA_DE_PANTALLA = ["--window-position=-32000,-32000"] if sys.platform == "win32" else []
INTERVALO_S = 0.05
COLA_S = 2.0  # Edge puede volver a mostrar la ventana al terminar de arrancar

_SW_SHOWMINNOACTIVE = 7
_WM_SYSCOMMAND, _SC_MINIMIZE, _SMTO_ABORTIFHUNG = 0x0112, 0xF020, 0x0002
_WPF_RESTORETOMAXIMIZED = 2
_SPI_GETWORKAREA = 0x30


def _descendientes(raiz: int) -> set:
    """Pids de los procesos que descienden de `raiz` (Playwright → node → msedge)."""
    import ctypes
    from ctypes import wintypes

    class Entrada(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    foto = k32.CreateToolhelp32Snapshot(2, 0)
    padres: Dict[int, int] = {}
    try:
        e = Entrada()
        e.dwSize = ctypes.sizeof(Entrada)
        ok = k32.Process32FirstW(foto, ctypes.byref(e))
        while ok:
            padres[e.th32ProcessID] = e.th32ParentProcessID
            ok = k32.Process32NextW(foto, ctypes.byref(e))
    finally:
        k32.CloseHandle(foto)
    hijos, pendientes = set(), [raiz]
    while pendientes:
        padre = pendientes.pop()
        for pid, p in padres.items():
            if p == padre and pid not in hijos and pid != raiz:
                hijos.add(pid)
                pendientes.append(pid)
    return hijos


def _ventanas_propias() -> Dict[int, bool]:
    """{ventana: minimizada} de las ventanas visibles de Edge que abrió este proceso."""
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    propios = _descendientes(os.getpid())
    ventanas: Dict[int, bool] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(hwnd, _l):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in propios and u32.IsWindowVisible(hwnd) and u32.GetWindowTextLengthW(hwnd) > 0:
            clase = ctypes.create_unicode_buffer(64)
            u32.GetClassNameW(hwnd, clase, 64)
            if clase.value.startswith("Chrome_WidgetWin"):
                ventanas[int(hwnd)] = bool(u32.IsIconic(hwnd))
        return True

    u32.EnumWindows(visitar, 0)
    return ventanas


def _minimizar(hwnd: int) -> None:
    """Minimizada y sin el foco; al abrirla vuelve maximizada en la pantalla principal."""
    import ctypes
    from ctypes import wintypes

    class Ubicacion(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                    ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                    ("rcNormalPosition", wintypes.RECT)]

    u32 = ctypes.WinDLL("user32", use_last_error=True)
    # La minimiza la propia ventana, que tiene el foco: así lo devuelve a la del usuario (desde afuera no se puede)
    resultado = ctypes.c_size_t()
    u32.SendMessageTimeoutW(wintypes.HWND(hwnd), _WM_SYSCOMMAND, _SC_MINIMIZE, 0, _SMTO_ABORTIFHUNG, 1000,
                            ctypes.byref(resultado))
    area = wintypes.RECT()
    u32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(area), 0)
    u = Ubicacion()
    u.length = ctypes.sizeof(Ubicacion)
    u32.GetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(u))
    u.flags, u.showCmd, u.rcNormalPosition = _WPF_RESTORETOMAXIMIZED, _SW_SHOWMINNOACTIVE, area
    u32.SetWindowPlacement(wintypes.HWND(hwnd), ctypes.byref(u))


class Vigia:
    """Minimiza las ventanas propias que aparecen mientras corre; `minimizo` dice si actuó."""

    def __init__(self, listar: Callable[[], Dict[int, bool]], minimizar: Callable[[int], None]):
        self._listar, self._minimizar = listar, minimizar
        self._previas = set(listar())
        self._nuevas: set = set()
        self._hasta: Optional[float] = None
        self._parar = threading.Event()
        self.minimizo = False

    def revisar(self) -> None:
        for hwnd, minimizada in self._listar().items():
            if hwnd in self._previas:
                continue
            self._nuevas.add(hwnd)
            if not minimizada:
                self._minimizar(hwnd)
                self.minimizo = True

    def correr(self) -> None:
        while not self._parar.is_set():
            try:
                self.revisar()
            except Exception:  # noqa: BLE001 — es solo cómo se ve la ventana
                logger.debug("[Radar] No se pudo minimizar una ventana de Edge", exc_info=True)
                return
            if self._hasta is not None and time.monotonic() >= self._hasta:
                return
            self._parar.wait(INTERVALO_S)

    def terminar_en(self, segundos: float) -> None:
        self._hasta = time.monotonic() + segundos


@contextmanager
def abrir_minimizada(listar: Optional[Callable[[], Dict[int, bool]]] = None,
                     minimizar: Optional[Callable[[int], None]] = None, cola_s: float = COLA_S) -> Iterator[Vigia]:
    """Durante el bloque (y `cola_s` después) toda ventana propia nueva de Edge queda minimizada sin tomar el foco."""
    if listar is None and sys.platform != "win32":
        yield Vigia(dict, lambda h: None)
        return
    try:
        vigia = Vigia(listar or _ventanas_propias, minimizar or _minimizar)
    except Exception:  # noqa: BLE001 — sin Win32 Edge se abre igual (y se minimiza por CDP)
        logger.debug("[Radar] No se pudieron listar las ventanas de Edge", exc_info=True)
        yield Vigia(dict, lambda h: None)
        return
    hilo = threading.Thread(target=vigia.correr, name="ventanas-edge", daemon=True)
    hilo.start()
    try:
        yield vigia
    finally:
        try:
            vigia.revisar()
        except Exception:  # noqa: BLE001 — es solo cómo se ve la ventana
            logger.debug("[Radar] No se pudo minimizar una ventana de Edge", exc_info=True)
        vigia.terminar_en(cola_s)
