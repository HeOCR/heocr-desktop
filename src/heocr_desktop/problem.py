"""User-initiated reports. The only inputs from the window are two strings."""

from __future__ import annotations

import hashlib
import http.client
import json
import platform
import re
import secrets
import ssl

import truststore

from heocr_desktop import engine


def details(version: str) -> dict[str, str]:
    mac = platform.mac_ver()[0]
    return {
        "product": "desktop", "version": version,
        "system": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}",
        "processor": platform.machine() or "unknown",
    }


class Sender:
    """Keep only a fingerprint and random ID for the current unconfirmed draft, in memory."""

    def __init__(self):
        self._pending = None

    def send(self, message: str, email: str, version: str) -> str | None:
        if not isinstance(message, str) or not isinstance(email, str):
            return None
        message, email = message.strip(), email.strip()
        if not message or len(message) > 4000 or len(email) > 254:
            return None
        payload = dict(details(version), message=message)
        if email:
            payload["email"] = email
        fingerprint = hashlib.sha256(json.dumps(payload).encode()).digest()
        if not self._pending or self._pending[0] != fingerprint:
            self._pending = (fingerprint, secrets.token_hex(16))
        payload["id"] = self._pending[1]
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(body) > 16384:
            return None
        number = _post(body)
        if number == payload["id"][:12].upper():
            self._pending = None
            return number
        return None


def _post(body: bytes) -> str | None:
    """One bounded HTTPS POST. Never redirect or automatically retry."""
    connection = None
    try:
        with engine.report_connection():
            context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            connection = http.client.HTTPSConnection(engine.REPORT_HOST, 443, timeout=10, context=context)
            connection.request("POST", "/v1/report", body=body, headers={
                "Content-Type": "application/json", "User-Agent": "HeOCR-Desktop"})
            response = connection.getresponse()
            if response.status != 201:
                return None
            raw = response.read(257)
            if len(raw) > 256:
                return None
            receipt = json.loads(raw)
            number = receipt.get("number") if isinstance(receipt, dict) else None
            return number if isinstance(number, str) and re.fullmatch("[0-9A-F]{12}", number) else None
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        if connection:
            connection.close()
