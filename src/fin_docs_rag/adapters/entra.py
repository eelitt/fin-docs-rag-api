import json
from collections.abc import Mapping
from urllib.request import urlopen

import jwt
from jwt import PyJWKClient

_metadata_cache: dict[str, tuple[str, str]] = {}
_key_clients: dict[str, PyJWKClient] = {}


def entra_sign_in(
    headers: Mapping[str, str],
    client_id: str,
    authority: str,
) -> tuple[str, str] | None:
    if not client_id or not authority:
        return None
    token = _bearer(headers)
    if token is None:
        return None
    try:
        claims = _decode(token, client_id, authority)
    except Exception:
        return None
    return _identity(claims)


def _bearer(headers: Mapping[str, str]) -> str | None:
    raw = ""
    for key, value in headers.items():
        if key.lower() == "authorization" and isinstance(value, str):
            raw = value
            break
    scheme, _, token = raw.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or token == "" or " " in token:
        return None
    return token


def _identity(claims: Mapping[str, object]) -> tuple[str, str] | None:
    subject = claims.get("oid")
    if not isinstance(subject, str) or subject == "":
        return None
    email = _address(claims.get("email")) or _address(claims.get("emails"))
    if email.casefold() == "user.mail":
        named = _address(claims.get("preferred_username"))
        if "@" in named:
            return subject, named
        return None
    if email:
        return subject, email
    return None


def _address(value: object) -> str:
    if isinstance(value, str) and value != "":
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item != "":
                return item
    return ""


def _decode(token: str, client_id: str, authority: str) -> dict:
    issuer, jwks_uri = _metadata(authority)
    return jwt.decode(
        token,
        _key(jwks_uri, token),
        algorithms=["RS256"],
        audience=client_id,
        issuer=issuer,
        options={"require": ["exp", "iss", "aud"]},
    )


def _metadata(authority: str) -> tuple[str, str]:
    cached = _metadata_cache.get(authority)
    if cached is not None:
        return cached
    with urlopen(_metadata_url(authority), timeout=10) as response:
        payload = json.load(response)
    found = (payload["issuer"], payload["jwks_uri"])
    _metadata_cache[authority] = found
    return found


def _metadata_url(authority: str) -> str:
    base = authority.rstrip("/")
    if base.endswith("/v2.0"):
        return f"{base}/.well-known/openid-configuration"
    return f"{base}/v2.0/.well-known/openid-configuration"


def _key(jwks_uri: str, token: str):
    client = _key_clients.get(jwks_uri)
    if client is None:
        client = PyJWKClient(jwks_uri)
        _key_clients[jwks_uri] = client
    return client.get_signing_key_from_jwt(token).key
