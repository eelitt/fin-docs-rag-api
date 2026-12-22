import logging
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from fin_docs_rag.adapters.entra import _metadata_url, entra_sign_in

CLIENT = "client-id"
SCOPE = "api://api-client-id/documents.access"
AUTHORITY = "https://contoso.ciamlogin.com/tenant"
ISSUER = "https://tenant-id.ciamlogin.com/tenant-id/v2.0"
PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC = PRIVATE.public_key()
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()


def _token(private=PRIVATE, **overrides) -> str:
    claims = {
        "oid": "oid-1",
        "email": "a@example.com",
        "aud": CLIENT,
        "scp": "documents.access",
        "iss": ISSUER,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    for key, value in overrides.items():
        if value is None:
            claims.pop(key, None)
        else:
            claims[key] = value
    return jwt.encode(claims, private, algorithm="RS256")


def _patch(monkeypatch, key=PUBLIC) -> None:
    monkeypatch.setattr(
        "fin_docs_rag.adapters.entra._metadata",
        lambda authority: (ISSUER, "https://keys.example/jwks"),
    )
    monkeypatch.setattr("fin_docs_rag.adapters.entra._key", lambda jwks_uri, token: key)


def test_a_checked_token_stores_the_oid_and_email(monkeypatch):
    _patch(monkeypatch)
    headers = {
        "Authorization": f"Bearer {_token()}",
        "x-subject": "s11-live",
        "x-email": "other@example.com",
    }
    assert entra_sign_in(headers, CLIENT, AUTHORITY, SCOPE) == ("oid-1", "a@example.com")


def test_emails_list_is_the_email_when_the_email_claim_is_absent(monkeypatch):
    _patch(monkeypatch)
    token = _token(email=None, emails=["c@example.com"])
    assert entra_sign_in({"Authorization": f"Bearer {token}"}, CLIENT, AUTHORITY, SCOPE) == (
        "oid-1",
        "c@example.com",
    )


def test_the_placeholder_user_mail_uses_preferred_username_when_that_contains_an_at(monkeypatch):
    _patch(monkeypatch)
    token = _token(email="user.mail", preferred_username="a@example.com")
    listed = _token(email=None, emails=["user.mail"], preferred_username="c@example.com")
    missing = _token(email="user.mail", preferred_username="not-an-email")
    assert entra_sign_in({"Authorization": f"Bearer {token}"}, CLIENT, AUTHORITY, SCOPE) == (
        "oid-1",
        "a@example.com",
    )
    assert entra_sign_in({"Authorization": f"Bearer {listed}"}, CLIENT, AUTHORITY, SCOPE) == (
        "oid-1",
        "c@example.com",
    )
    assert entra_sign_in({"Authorization": f"Bearer {missing}"}, CLIENT, AUTHORITY, SCOPE) == ("oid-1", "")


def test_preferred_username_is_not_an_email(monkeypatch):
    _patch(monkeypatch)
    token = _token(email=None, preferred_username="b@example.com")
    assert entra_sign_in({"authorization": f"Bearer {token}"}, CLIENT, AUTHORITY, SCOPE) == ("oid-1", "")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Basic abc"},
        {"x-subject": "s11-live", "x-email": "a@example.com"},
    ],
)
def test_a_missing_token_is_no_user(monkeypatch, headers):
    def fail(authority):
        raise AssertionError(authority)

    monkeypatch.setattr("fin_docs_rag.adapters.entra._metadata", fail)
    assert entra_sign_in(headers, CLIENT, AUTHORITY, SCOPE) is None


def test_unset_entra_returns_no_user_and_does_not_read_the_header_subject(monkeypatch):
    def fail(authority):
        raise AssertionError(authority)

    monkeypatch.setattr("fin_docs_rag.adapters.entra._metadata", fail)
    headers = {
        "x-subject": "s11-live",
        "x-email": "a@example.com",
        "Authorization": f"Bearer {_token()}",
    }
    assert entra_sign_in(headers, "", AUTHORITY, SCOPE) is None
    assert entra_sign_in(headers, CLIENT, "", SCOPE) is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "other-client"},
        {"scp": None},
        {"scp": "documents.access.other"},
        {"scp": ["documents.access"]},
        {"iss": "https://login.microsoftonline.com/other/v2.0"},
        {"exp": datetime(2020, 1, 1, tzinfo=timezone.utc)},
        {"oid": None},
        {"oid": ""},
        {"exp": None},
    ],
)
def test_a_rejected_token_is_no_user(monkeypatch, overrides):
    _patch(monkeypatch)
    token = _token(**overrides)
    assert entra_sign_in({"Authorization": f"Bearer {token}"}, CLIENT, AUTHORITY, SCOPE) is None


def test_a_bad_signature_is_no_user(monkeypatch):
    _patch(monkeypatch, key=OTHER)
    assert entra_sign_in({"Authorization": f"Bearer {_token()}"}, CLIENT, AUTHORITY, SCOPE) is None


def test_a_rejected_token_is_not_logged(monkeypatch, caplog):
    _patch(monkeypatch, key=OTHER)
    token = _token()
    with caplog.at_level(logging.DEBUG):
        assert entra_sign_in({"Authorization": f"Bearer {token}"}, CLIENT, AUTHORITY, SCOPE) is None
    assert token not in caplog.text
    assert "Authorization" not in caplog.text


def test_metadata_url_points_at_the_v2_document():
    assert (
        _metadata_url("https://contoso.ciamlogin.com/tenant/")
        == "https://contoso.ciamlogin.com/tenant/v2.0/.well-known/openid-configuration"
    )
    assert (
        _metadata_url("https://contoso.ciamlogin.com/tenant/v2.0")
        == "https://contoso.ciamlogin.com/tenant/v2.0/.well-known/openid-configuration"
    )
