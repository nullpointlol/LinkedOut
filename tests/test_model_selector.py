import pytest
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from core.bridge import AntigravityBridge, DEFAULT_MODEL
from server import app


def test_el_puente_sin_modelo_usa_el_activo():
    assert AntigravityBridge().model == AntigravityBridge.active_model


def test_bridge_build_command_includes_disable_slash_commands():
    bridge = AntigravityBridge()
    cmd = bridge._build_command("hola mundo", json_mode=True)

    assert "--disable-slash-commands" in cmd
    assert "--model" in cmd
    assert "gemini-4-hydrogen-high" in cmd
    assert "--dangerously-skip-permissions" in cmd
    assert "--output-format" in cmd
    assert "json" in cmd


def test_bridge_set_active_model():
    bridge = AntigravityBridge()
    bridge.set_active_model("gemini-4-hydrogen-medium")
    assert bridge.model == "gemini-4-hydrogen-medium"
    assert bridge.effort == "medium"

    cmd = bridge._build_command("prueba", json_mode=False)
    assert "gemini-4-hydrogen-medium" in cmd

    # Volver al default
    bridge.set_active_model("gemini-4-hydrogen-high")
    assert bridge.model == "gemini-4-hydrogen-high"
    assert bridge.effort == "high"
