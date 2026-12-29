"""Report a problem: a letter to copy or open in a mail app or Gmail. They read it, fill it in and send it themselves.

It includes the app's version, the system and three questions. Nothing of a document goes in: no text, no file name and
no path. That is why this module takes only a language, a version and, on phones, the system's name.
"""

from __future__ import annotations

import platform
from urllib.parse import quote, urlencode

EMAIL = "heocrproject@gmail.com"
PAGE = {"he": "https://heocr.org/report", "en": "https://heocr.org/en/report"}  # for a computer with no mail program

_LETTER = {
    "he": ("בעיה באפליקציית HeOCR", (
        "מה עשיתם?", "", "מה קרה?", "", "מה ציפיתם שיקרה?", "",
        "נא לא לצרף מסמכים פרטיים.")),
    "en": ("A problem in the HeOCR app", (
        "What did you do?", "", "What happened?", "", "What did you expect to happen?", "",
        "Please don't attach private documents.")),
}


def system() -> str:
    mac = platform.mac_ver()[0]
    return f"macOS {mac} {platform.machine()}" if mac else f"{platform.system()} {platform.release()} {platform.machine()}"


def draft(language: str, version: str, on: str | None = None) -> tuple[str, str]:
    """One subject and body for the preview, clipboard and both compose links."""
    subject, lines = _LETTER["en" if language == "en" else "he"]
    return subject, "\r\n".join((*lines, "", f"HeOCR {version}", on or system()))


def letter(language: str, version: str, on: str | None = None) -> str:
    """Keep the encoded link under Windows' roughly 2,000 characters. Mail apps need %20 for spaces."""
    subject, body = draft(language, version, on)
    return f"mailto:{EMAIL}?subject={quote(subject, safe='')}&body={quote(body, safe='')}"


def gmail(language: str, version: str) -> str:
    subject, body = draft(language, version)
    query = urlencode({"view": "cm", "fs": "1", "to": EMAIL, "su": subject, "body": body}, quote_via=quote)
    return "https://mail.google.com/mail/?" + query
