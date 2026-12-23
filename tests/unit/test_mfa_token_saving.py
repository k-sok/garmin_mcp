"""An MFA login keeps its tokens when the profile cannot be loaded afterwards.

Runs the real garminconnect login, resume, dump and load; only the SSO
exchange and the API calls are faked.
"""

import json
import time
from unittest.mock import patch

import pytest
from garminconnect import GarminConnectConnectionError
from garminconnect.client import Client

import garmin_mcp
from garmin_mcp import auth_cli


@pytest.fixture
def mfa_with_failing_profile(monkeypatch):
    """Valid MFA completion; every API request then answers with ``status``."""

    def arrange(status):
        def login(self, email, password, prompt_mfa=None, return_on_mfa=False):
            self._mfa_pending = True
            return "needs_mfa", {"flow": "ios"}

        def complete_mfa(self, code):
            self.di_token = "access"
            self.di_refresh_token = "refresh"
            self.di_client_id = "client"

        def connectapi(self, path, **kwargs):
            raise GarminConnectConnectionError(f"API Error {status}")

        monkeypatch.setattr(Client, "login", login)
        monkeypatch.setattr(Client, "_complete_mfa", complete_mfa)
        monkeypatch.setattr(Client, "connectapi", connectapi)
        monkeypatch.setattr(time, "sleep", lambda _seconds: None)
        monkeypatch.delenv("GARMINTOKENS", raising=False)

    return arrange


def _saved_refresh_token(store):
    return json.loads((store / "garmin_tokens.json").read_text())["di_refresh_token"]


@pytest.mark.parametrize("status", [503, 429])
def test_cli_keeps_the_tokens_when_the_profile_fails_after_mfa(
    mfa_with_failing_profile, tmp_path, capsys, status
):
    mfa_with_failing_profile(status)
    store = tmp_path / "tokens"

    with (
        patch.object(auth_cli, "get_credentials", return_value=("a@example.com", "secret")),
        patch.object(auth_cli, "get_mfa", return_value="123456"),
    ):
        result = auth_cli.authenticate(str(store), str(tmp_path / "b64"), force_reauth=True)

    err = capsys.readouterr().err
    assert result is False
    assert _saved_refresh_token(store) == "refresh"
    assert "OAuth tokens were saved" in err
    assert "No new login is needed" in err


@pytest.mark.parametrize("status", [503, 429])
def test_server_keeps_the_tokens_when_the_profile_fails_after_mfa(
    mfa_with_failing_profile, monkeypatch, tmp_path, capsys, status
):
    mfa_with_failing_profile(status)
    monkeypatch.setattr(garmin_mcp, "get_mfa", lambda: "123456")
    store = tmp_path / "tokens"

    garmin = garmin_mcp.init_api(
        "a@example.com",
        "secret",
        tokenstore=str(store),
        tokenstore_base64=str(tmp_path / "b64"),
    )

    err = capsys.readouterr().err
    assert garmin is None
    assert _saved_refresh_token(store) == "refresh"
    assert f"OAuth tokens were saved to '{store}'" in err
