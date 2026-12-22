"""Tests para verificar el selector unificado de modelos de Antigravity CLI y propagación de --effort."""
import pytest
from fastapi.testclient import TestClient
from server import app
from core.bridge import AntigravityBridge


@pytest.fixture
def client():
    return TestClient(app)


def test_build_command_includes_effort_flag():
    """_build_command pide el modelo con el esfuerzo en el nombre, sin --effort."""
    bridge = AntigravityBridge(model="gemini-4-hydrogen-high", effort="high")
    cmd = bridge._build_command("test prompt", json_mode=True)

    assert "--model" in cmd
    model_idx = cmd.index("--model")
    assert cmd[model_idx + 1] == "gemini-4-hydrogen-high"

    assert "--effort" not in cmd  # el esfuerzo va en el nombre del modelo


def test_build_command_respects_custom_effort():
    """_build_command debe propagar un nivel de esfuerzo personalizado como 'low' o 'medium' en modelos compatibles."""
    bridge = AntigravityBridge(model="gemini-4-hydrogen-high", effort="medium")
    cmd = bridge._build_command("otro prompt", json_mode=False)

    assert cmd[cmd.index("--model") + 1] == "gemini-4-hydrogen-medium" and "--effort" not in cmd

    # En modelos que no soportan --effort en el CLI (ej: Claude), no debe enviarse flag --effort
    bridge_claude = AntigravityBridge(model="claude-sonnet-4-6", effort="medium")
    cmd_claude = bridge_claude._build_command("otro prompt", json_mode=False)
    assert "--effort" not in cmd_claude
