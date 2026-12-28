"""Settings and saved readings held in Android's private, non-backed-up storage."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import time_ns
from uuid import uuid4

from heocr_desktop import engine, models

KINDS = ("modern", "auto", "oldprint", "literature", "pointed")
LANGS = ("heb", "heb+eng")
RESULT_ID = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class Choices:
    kind: str = models.DEFAULT
    language: str = "heb"
    handwriting: bool = False
    handwriting_auto_line: bool = False

    def can_try_handwriting_first(self):
        return self.kind == models.DEFAULT and self.language == "heb" and engine.supports_auto_line()

    def engine_options(self):
        return {"model": self.kind if self.language == "heb" else None, "ocr_lang": self.language}


@dataclass(frozen=True)
class Saved:
    id: str
    name: str
    created: int
    text: bool
    photo: bool


def write_json(path, value):
    target = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    temporary = Path(target.name)
    try:
        with target:
            json.dump(value, target, ensure_ascii=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def read_choices(root, *, android=False):
    """Android defaults to Print first. Explicit choices from older versions take priority."""
    try:
        state = json.loads((root / "reading.json").read_text("utf-8"))
        kind = state.get("kind")
        language = state.get("language")
    except (OSError, ValueError, AttributeError):
        return Choices(handwriting=android)
    handwriting = state.get("handwriting", android) is True
    return Choices(kind if kind in KINDS else models.DEFAULT, language if language in LANGS else "heb",
                   handwriting, state.get("handwriting") is True and state.get("handwriting_auto_line") is True)


def save_choices(root, choices):
    root.mkdir(parents=True, exist_ok=True)
    write_json(root / "reading.json",
               {"kind": choices.kind, "language": choices.language, "handwriting": choices.handwriting,
                "handwriting_auto_line": choices.handwriting_auto_line})


class SavedReadings:
    def __init__(self, root):
        self.root = root / "saved-readings"

    def save(self, name, text, photo=None, *, replaces=None):
        """Keep a reading. ``replaces``: a kept one of the same document, whose text and name change in their place."""
        self.root.mkdir(parents=True, exist_ok=True)
        before = self.get(replaces) if replaces else None
        if before is not None:
            folder = self.folder(replaces)
            staged = folder / "text.new"
            staged.write_text(text, "utf-8")
            staged.replace(folder / "text.txt")
            write_json(folder / "details.json", {"name": name, "created": before.created})
            return replaces
        key = uuid4().hex
        with TemporaryDirectory(dir=self.root, prefix=".pending-") as work:
            stage = Path(work) / key
            stage.mkdir()
            (stage / "text.txt").write_text(text, "utf-8")
            if photo is not None:
                shutil.copyfile(photo, stage / "photo")
            write_json(stage / "details.json", {"name": name, "created": time_ns()})
            stage.rename(self.root / key)
        return key

    def folder(self, key):
        if not RESULT_ID.fullmatch(key):
            raise ValueError("invalid saved reading id")
        return self.root / key

    def get(self, key):
        folder = self.folder(key)
        try:
            details = json.loads((folder / "details.json").read_text("utf-8"))
            text, photo = (folder / "text.txt").is_file(), (folder / "photo").is_file()
            return Saved(key, str(details["name"]), int(details["created"]), text, photo) if text or photo else None
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def entries(self):
        if not self.root.is_dir():
            return []
        items = [reading for child in self.root.iterdir()
                 if RESULT_ID.fullmatch(child.name) and (reading := self.get(child.name))]
        return sorted(items, key=lambda item: item.created, reverse=True)

    def size(self):
        if not self.root.is_dir():
            return 0
        return sum(path.stat().st_size for folder in self.root.iterdir() if RESULT_ID.fullmatch(folder.name)
                   for path in folder.iterdir() if path.name in ("text.txt", "photo", "details.json"))

    def delete(self, key, part):
        folder = self.folder(key)
        (folder / {"text": "text.txt", "photo": "photo"}[part]).unlink(missing_ok=True)
        if self.get(key) is None and folder.is_dir():
            shutil.rmtree(folder)

    def clear(self):
        if not self.root.is_dir():
            return
        for folder in self.root.iterdir():
            if folder.is_dir() and (RESULT_ID.fullmatch(folder.name) or folder.name.startswith(".pending-")):
                shutil.rmtree(folder)
