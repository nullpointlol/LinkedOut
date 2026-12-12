"""Modelos de Claude con el CLI de Claude Code."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from core import bridge as modulo
from core.bridge import AntigravityBridge, CuotaAgotada


def _salida(resultado, error=False):
    return json.dumps({"type": "result", "is_error": error, "result": resultado, "session_id": "s1",
                       "duration_ms": 1500, "usage": {"input_tokens": 10, "cache_creation_input_tokens": 1000,
                                                      "cache_read_input_tokens": 5, "output_tokens": 20}}).encode()


def _fingir(monkeypatch, stdout, capturado):
    async def crear(*cmd, **kwargs):
        capturado["cmd"] = cmd
        proc = MagicMock()
        proc.returncode = 0

        async def comunicar(entrada=None):
            capturado["stdin"] = entrada
            return stdout, b""
        proc.communicate = AsyncMock(side_effect=comunicar)
        return proc
    monkeypatch.setattr(modulo, "_crear_proceso", crear)
    monkeypatch.setattr(AntigravityBridge, "_ruta_claude", staticmethod(lambda: Path("fake/claude.exe")))


@pytest.mark.asyncio
async def test_haiku_corre_con_claude_sin_herramientas_y_devuelve_el_json(monkeypatch):
    capturado = {}
    _fingir(monkeypatch, _salida('```json\n{"puesto": "Analista"}\n```'), capturado)
    b = AntigravityBridge(model="claude-haiku-5-5")
    assert await b._ejecutar_prompt("Pedido con texto de terceros") == {"puesto": "Analista"}
    cmd = capturado["cmd"]
    assert cmd[0].endswith("claude.exe") and cmd[cmd.index("--model") + 1] == "claude-haiku-5-5"
    assert cmd[cmd.index("--tools") + 1] == "" and "--safe-mode" in cmd and "--dangerously-skip-permissions" not in cmd
    assert "Pedido con texto de terceros" not in cmd and capturado["stdin"] == "Pedido con texto de terceros".encode()
    assert b.last_telemetry["total_tokens"] == 1035 and b.last_telemetry["duration_seconds"] == 1.5


@pytest.mark.asyncio
async def test_haiku_en_modo_texto_devuelve_el_texto(monkeypatch):
    _fingir(monkeypatch, _salida("Hola"), {})
    assert await AntigravityBridge(model="claude-haiku-5-5")._ejecutar_prompt("x", json_mode=False) == "Hola"


@pytest.mark.asyncio
@pytest.mark.parametrize("mensaje", ["Claude AI usage limit reached|1765000000",
                                     "You've hit your 5-hour limit · resets 12:30pm (America/Argentina/Buenos_Aires)",
                                     "You've hit your weekly limit · resets Mon 9am"])
async def test_limite_de_uso_de_claude_es_falta_de_cuota(monkeypatch, mensaje):
    _fingir(monkeypatch, _salida(mensaje, error=True), {})
    with pytest.raises(CuotaAgotada):
        await AntigravityBridge(model="claude-haiku-5-5")._ejecutar_prompt("x")


def test_los_modelos_de_claude_se_ofrecen_y_se_aceptan(monkeypatch):
    from fastapi.testclient import TestClient
    import server
    monkeypatch.setattr(AntigravityBridge, "active_model", AntigravityBridge.active_model)
    monkeypatch.setattr(AntigravityBridge, "active_effort", AntigravityBridge.active_effort)
    info = AntigravityBridge().get_model_info()
    assert "claude-haiku-5-5" in info["available_models"]
    r = TestClient(server.app).post("/api/model-config", json={"model": "claude-haiku-5-5", "effort": "high"})
    assert r.status_code == 200 and r.json()["display_name"] == "Claude Haiku 5.5"


@pytest.mark.asyncio
async def test_el_esfuerzo_llega_al_cli(monkeypatch):
    capturado = {}
    _fingir(monkeypatch, _salida('{"v": "si"}'), capturado)
    await AntigravityBridge(model="claude-sonnet-5-5", effort="low")._ejecutar_prompt("Pedido")
    assert capturado["cmd"][capturado["cmd"].index("--effort") + 1] == "low"


def test_claude_sin_esfuerzo_pedido_va_en_medio():
    assert AntigravityBridge(model="claude-sonnet-5-5").effort == "medium"


def test_cada_llamada_a_claude_queda_registrada_con_su_etapa(tmp_path, monkeypatch):
    import json
    from core import bridge as b, paths
    monkeypatch.setattr(paths, "DATA_DIR", tmp_path)
    salida = json.dumps({"type": "result", "session_id": "s", "duration_ms": 1500, "total_cost_usd": 0.01,
                         "usage": {"input_tokens": 10, "cache_read_input_tokens": 900, "output_tokens": 60}})
    with b.etapa("veredicto"):
        b.AntigravityBridge(model="claude-sonnet-5-5")._record_telemetry(salida, effort="low")
    fila = json.loads((tmp_path / b.ARCHIVO_LLAMADAS).read_text(encoding="utf-8"))
    assert fila["etapa"] == "veredicto" and fila["effort"] == "low"
    assert (fila["entrada"], fila["cache_lectura"], fila["salida"]) == (10, 900, 60)
