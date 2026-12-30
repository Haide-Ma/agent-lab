from __future__ import annotations

import pytest

from platform_app.auth import AuthManager, generate_token, normalize_token


def test_token_generation_normalization_and_session_revocation():
    token = generate_token()
    assert len(normalize_token(token)) == 16
    auth = AuthManager("test-token-1234")
    assert auth.verify_token("TEST TOKEN 1234") is True
    assert auth.verify_token("wrong-token-1234") is False

    with pytest.raises(ValueError):
        AuthManager("short")

    session = auth.issue_session()
    assert auth.verify_session(session) is True
    auth.revoke_session(session)
    assert auth.verify_session(session) is False


def test_session_expiry_and_token_rotation_revoke_everyone():
    now = [1000.0]
    auth = AuthManager(
        "test-token-1234",
        ttl_seconds=60,
        clock=lambda: now[0],
    )
    session = auth.issue_session()
    assert auth.verify_session(session) is True
    now[0] += 61
    assert auth.verify_session(session) is False

    session = auth.issue_session()
    new_token = auth.rotate_token()
    assert auth.verify_session(session) is False
    assert auth.verify_token(new_token) is True
    assert auth.verify_token("test-token-1234") is False


def test_login_throttle_counts_failures_and_resets_after_window():
    now = [10.0]
    auth = AuthManager(
        "test-token-1234",
        max_login_failures=2,
        login_window_seconds=30,
        monotonic=lambda: now[0],
    )
    assert auth.login_retry_after() == 0
    auth.record_login_failure()
    auth.record_login_success()
    assert auth.login_retry_after() == 0

    auth.record_login_failure()
    auth.record_login_failure()
    assert auth.login_retry_after() == 30
    now[0] += 31
    assert auth.login_retry_after() == 0
