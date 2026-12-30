from __future__ import annotations

import socket

import pytest

from platform_app.auth import normalize_token
from platform_app.launcher import (
    DEFAULT_DESKTOP_PORT,
    DEFAULT_LAN_PORT,
    create_runtime,
    default_port,
    load_or_create_token,
    local_url_for,
    resolve_binding,
    save_token,
    validate_port,
)


def _free_port() -> int:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])
    finally:
        probe.close()


def test_token_file_roundtrip_and_validation(svc):
    path = svc.data_dir.parent / "access-token.txt"
    token = load_or_create_token(path)
    assert len(normalize_token(token)) == 16
    assert load_or_create_token(path) == token

    save_token("my custom token", path)
    assert load_or_create_token(path) == "my custom token"
    with pytest.raises(ValueError):
        save_token("short", path)


def test_binding_rules_and_port_validation():
    assert resolve_binding("desktop") == ("127.0.0.1", False)
    assert resolve_binding("desktop", "localhost") == ("localhost", False)
    assert resolve_binding("lan") == ("0.0.0.0", True)
    assert resolve_binding("lan", "127.0.0.1") == ("127.0.0.1", True)
    with pytest.raises(ValueError):
        resolve_binding("desktop", "0.0.0.0")
    with pytest.raises(ValueError):
        resolve_binding("lan", "::1")

    assert default_port("desktop") == DEFAULT_DESKTOP_PORT
    assert default_port("lan") == DEFAULT_LAN_PORT
    assert validate_port("9000") == 9000
    for invalid in (80, 0, 70000, "not-a-port"):
        with pytest.raises(ValueError):
            validate_port(invalid)
    assert local_url_for("0.0.0.0", 8765) == "http://127.0.0.1:8765"


def test_runtime_factory_enables_auth_only_for_lan(svc):
    desktop = create_runtime("desktop", _free_port(), svc.data_dir)
    try:
        assert desktop.auth_required is False
        assert desktop.auth_manager is None
        assert desktop.token is None
    finally:
        desktop.server.server_close()

    lan = create_runtime(
        "lan",
        _free_port(),
        svc.data_dir,
        token="TEST-TOKEN-1234",
        host="127.0.0.1",
    )
    try:
        assert lan.auth_required is True
        assert lan.auth_manager is not None
        assert lan.auth_manager.verify_token("TEST-TOKEN-1234") is True
    finally:
        lan.server.server_close()
