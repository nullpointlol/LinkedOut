"""Las ventanas propias de Edge que aparecen se minimizan sin tocar las que ya estaban."""
import sys
import time

import pytest

from core import ventanas_edge


def test_minimiza_solo_las_ventanas_nuevas_y_visibles():
    ventanas = {1: False}
    minimizadas = []
    with ventanas_edge.abrir_minimizada(lambda: dict(ventanas), minimizadas.append, cola_s=0) as vigia:
        ventanas.update({2: False, 3: True})
    time.sleep(0.2)
    assert minimizadas[:1] == [2] and set(minimizadas) == {2} and vigia.minimizo


def test_sin_ventanas_nuevas_no_actua():
    minimizadas = []
    with ventanas_edge.abrir_minimizada(lambda: {1: False}, minimizadas.append, cola_s=0) as vigia:
        pass
    assert minimizadas == [] and not vigia.minimizo


def test_un_error_de_windows_no_frena_la_apertura():
    def falla():
        raise OSError("sin user32")
    with ventanas_edge.abrir_minimizada(falla, lambda h: None) as vigia:
        pass
    assert not vigia.minimizo


@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_en_windows_lista_sin_fallar():
    assert isinstance(ventanas_edge._ventanas_propias(), dict)
