"""Google sign-in, using the authorization code flow with PKCE."""

import base64
import hashlib
import json
import time
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105


class GoogleError(Exception):
    pass


class Google(Protocol):
    def exchange(self, code: str, verifier: str, redirect_uri: str) -> dict[str, Any]: ...


def authorize_url(client_id: str, redirect_uri: str, state: str, nonce: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return f"{AUTHORIZE_URL}?" + urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )


class GoogleClient:
    def __init__(self, client_id: str, client_secret: str):
        self._client_id, self._client_secret = client_id, client_secret

    def exchange(self, code: str, verifier: str, redirect_uri: str) -> dict[str, Any]:
        """Swap the code for the person's identity claims.

        The token comes straight from Google over TLS, so its signature does not need checking
        (OpenID Connect Core 3.1.3.7). The caller still checks who it is for.
        """
        try:
            response = httpx.post(
                TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": verifier,
                },
                timeout=15,
            )
            response.raise_for_status()
            payload = response.json()["id_token"].split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
            raise GoogleError("Google did not accept the sign-in") from error
        if claims.get("exp", 0) < time.time():
            raise GoogleError("The sign-in has expired")
        return claims
