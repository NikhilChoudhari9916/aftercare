"""Short-lived confirmation of the exact entry previewed, without storing a pending report."""

import base64
import hashlib
import hmac
import json
import secrets
from time import time

from app.config import Settings
from app.memory.records import EntryIn

# In development a restart invalidates pending previews; production already requires this secret.
_PROCESS_KEY = secrets.token_bytes(32)


def _key(settings: Settings) -> bytes:
    return settings.login_state_secret.encode() if settings.login_state_secret else _PROCESS_KEY


def _digest(entry: EntryIn) -> str:
    return hashlib.sha256(entry.model_dump_json().encode()).hexdigest()


def issue_preview(
    entry: EntryIn,
    patient_id: str,
    user_id: str,
    tier: int,
    revision: str | None,
    settings: Settings,
) -> str:
    payload = json.dumps(
        {
            "patient": patient_id,
            "user": user_id,
            "digest": _digest(entry),
            "tier": tier,
            "revision": revision,
            "nonce": secrets.token_hex(16),
            "expires": int(time()) + settings.memory_preview_seconds,
        },
        sort_keys=True,
    ).encode()
    encoded = base64.urlsafe_b64encode(payload).decode()
    signature = hmac.new(_key(settings), encoded.encode(), hashlib.sha256).hexdigest()
    return encoded + "." + signature


def verify_preview(
    token: str,
    entry: EntryIn,
    patient_id: str,
    user_id: str,
    revision: str | None,
    settings: Settings,
) -> dict:
    try:
        encoded, signature = token.split(".")
        expected = hmac.new(_key(settings), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(encoded))
        if (
            payload["patient"] != patient_id
            or payload["user"] != user_id
            or payload["digest"] != _digest(entry)
            or payload["revision"] != revision
            or payload["expires"] <= time()
            or payload["tier"] not in (1, 2, 3)
        ):
            raise ValueError
        return payload
    except (ValueError, KeyError, TypeError):
        raise ValueError("Please review this entry again before confirming it.") from None
