"""A token path through a symbolic link is named as the problem.

garminconnect refuses such a path, and ``Garmin.login`` reports that like a
rejected token, so the advice used to be a new login that could not help.
"""

import os
from unittest.mock import patch

import pytest
from garminconnect.client import Client

import garmin_mcp
from garmin_mcp import auth_cli, token_utils

pytestmark = pytest.mark.skipif(os.name != "posix", reason="needs symlinks")

REASON = "Token path must not be a symlink"


@pytest.fixture
def linked_store(tmp_path, monkeypatch):
    """A token directory reached through a link that root does not own."""
    real = tmp_path / "real" / "tokens"
    real.mkdir(parents=True)
    (real / "garmin_tokens.json").write_text(
        '{"di_token": "a", "di_refresh_token": "b", "di_client_id": "c"}'
    )
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "real")
    if os.geteuid() == 0:
        os.lchown(link, 65534, 65534)
    monkeypatch.delenv("GARMINTOKENS", raising=False)
    return str(link / "tokens")


def test_a_path_without_links_is_no_problem(tmp_path):
    assert token_utils.token_path_problem(str(tmp_path / "tokens")) == ""


@pytest.mark.parametrize("credentials", [(None, None), ("a@example.com", "secret")])
def test_server_names_the_link_and_spends_no_password_login(
    linked_store, tmp_path, capsys, credentials
):
    with patch.object(Client, "login") as password_login:
        garmin = garmin_mcp.init_api(
            *credentials, tokenstore=linked_store, tokenstore_base64=str(tmp_path / "b64")
        )

    err = capsys.readouterr().err
    assert garmin is None
    assert REASON in err
    assert "rejected them" not in err
    assert "--force-reauth" not in err
    password_login.assert_not_called()


def test_cli_authenticate_stops_before_asking_for_a_password(linked_store, tmp_path, capsys):
    with patch.object(auth_cli, "get_credentials") as credentials:
        result = auth_cli.authenticate(linked_store, str(tmp_path / "b64"))

    assert result is False
    assert REASON in capsys.readouterr().err
    credentials.assert_not_called()


def test_cli_names_the_link_when_saving_is_refused(tmp_path, capsys):
    """The path turns into a link between the first check and the save."""
    with (
        patch.object(auth_cli, "get_credentials", return_value=("a@example.com", "secret")),
        patch.object(auth_cli, "token_path_problem", side_effect=["", "the link problem"]),
        patch.object(Client, "login", return_value=(None, None)),
        patch.object(Client, "dump", side_effect=ValueError(REASON)),
    ):
        result = auth_cli.authenticate(
            str(tmp_path / "tokens"), str(tmp_path / "b64"), force_reauth=True
        )

    assert result is False
    assert "the link problem" in capsys.readouterr().err


@pytest.mark.parametrize("command", [auth_cli.verify_tokens, auth_cli.diagnose_tokens])
def test_cli_checks_name_the_link_and_suggest_no_new_login(linked_store, capsys, command):
    result = command(linked_store, False)

    out = capsys.readouterr().out
    assert result is False
    assert REASON in out
    assert "--force-reauth" not in out
