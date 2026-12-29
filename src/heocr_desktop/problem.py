"""User-initiated reports. The only inputs from the window are two strings."""

from __future__ import annotations

import json
import platform
import re
import subprocess

from heocr_desktop import updates

ENDPOINT = "https://donate.heocr.org/v1/report"


def details(version: str) -> dict[str, str]:
    mac = platform.mac_ver()[0]
    return {
        "product": "desktop", "version": version,
        "system": f"macOS {mac}" if mac else f"{platform.system()} {platform.release()}",
        "processor": platform.machine() or "unknown",
    }


def send(message: str, email: str, version: str, report_id: str) -> str | None:
    """Use the updater's fixed system curl outside the offline OCR process. No redirect or retry."""
    if not isinstance(message, str) or not isinstance(email, str):
        return None
    message, email = message.strip(), email.strip()
    if not message or len(message) > 4000 or len(email) > 254:
        return None
    payload = dict(details(version), id=report_id, message=message)
    if email:
        payload["email"] = email
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(body) > 16384:
            return None
        result = subprocess.run(
            [updates.curl(), "-q", "--silent", "--fail", "--proto", "=https", "--noproxy", "*",
             "--max-time", "10", "--max-filesize", "256", "--user-agent", "HeOCR-Desktop",
             "--header", "Content-Type: application/json", "--data-binary", "@-",
             "--write-out", "%{http_code}", ENDPOINT],
            input=body, capture_output=True, timeout=12, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.stdout[-3:] != b"201" or len(result.stdout) > 259:
            return None
        receipt = json.loads(result.stdout[:-3])
        number = receipt.get("number") if isinstance(receipt, dict) else None
        return number if isinstance(number, str) and re.fullmatch("[0-9A-F]{12}", number) else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        return None
