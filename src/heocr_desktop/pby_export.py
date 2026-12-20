"""Export a HeOCR reading to Word in Project Ben-Yehuda (פב"י) digitisation format.

The input is the ``heocr_document.v1`` record the app already holds (a heocr ``Document`` or its
``to_dict()``). The output is a ``.docx`` built with the standard library only: no network, no model.

The typographic rules, the paragraph and footnote handling and the DOCX structure follow
scan2word by Boris Segal (a Project Ben-Yehuda volunteer), re-implemented here in Python:
scan2word rules and DOCX logic by Boris Segal, MIT. See NOTICE and docs/pby-export-RULES.md.

    export_pby_docx(reading, out_path=None, options=None) -> bytes
    export_pby_docx_with_report(reading, out_path=None, options=None) -> (bytes, list[str])

``options`` (all optional): ``{"poetry": "auto" | "off" | "all"}`` (default ``"auto"``).
The report lists, in Hebrew, what needs a manual check (foreign letters marked yellow,
footnotes without a reference in the text, ...).
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape

__all__ = ["export_pby_docx", "export_pby_docx_with_report", "pby_available", "tidy"]

CREDIT = "scan2word rules and DOCX logic by Boris Segal, MIT"


def pby_available() -> bool:
    return True


# --------------------------------------------------------------------------- text rules (tidy)

_HE = "[\u05d0-\u05ea]"
_NQ = "[\u0591-\u05c7]"  # niqqud and cantillation marks
_RASHI_ON, _RASHI_OFF = "\ue002", "\ue003"
_NOTE_BASE = 0xF0000  # one private-use character per footnote reference while the text is processed
_NOTE_RX = re.compile("[\U000f0000-\U000ffffd]")

_RX_DASH_AFTER_HE = re.compile("(" + _HE + _NQ + "*)-(?=[\u05d0-\u05ea0-9A-Za-z])")
_RX_DASH_BEFORE_HE = re.compile("(?<=[0-9A-Za-z])-(?=[\u05d0-\u05ea])")
_RX_NUM_RANGE = re.compile(r"\d+(?:[-\u2013]\d+)+")
_RX_LEAD_DASH = re.compile(r"^[-\u2013]\s*(?=[^\s\d])")
_RX_EN_DASH = re.compile(r"(\S)\s*\u2013\s*(?=\S)")
_RX_UNLIGATE = re.compile("[\ufb1d-\ufb4f]")
_RX_MARKS = re.compile(_HE + _NQ + "{2,}")
_RX_MARK_REPEAT = re.compile("(" + _NQ + r")\1+")
_RX_SPACES = re.compile("[\t\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_RX_CTRL = re.compile("[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b\u2060\ufeff\u00ad]")
_RX_BIDI = re.compile("[\u200e\u200f\u202a-\u202e]")
_RX_HYPHEN_SPACE = re.compile("([\u05d0-\u05ea][\u0591-\u05c7]*)-\\s+(?=[\u05d0-\u05ea])")
_RX_PREFIX_HYPHEN = re.compile("(?<![\u05d0-\u05ea\u0591-\u05c7])([\u05d0-\u05ea][\u0591-\u05c7]*)[-\u05be](?=[\u05d0-\u05ea]{2})")


def _fix_dashes(t: str) -> str:
    t = re.sub("[\u2010\u2011\u2012\u2212]", "-", t)
    t = _RX_DASH_AFTER_HE.sub("\\1\u05be", t)
    t = _RX_DASH_BEFORE_HE.sub("\u05be", t)
    t = re.sub(r"\s+-\s+", " \u2013 ", t)

    def num_range(m: re.Match) -> str:
        parts = re.split("[-\u2013]", m.group(0))
        return parts[0] + "\u2013" + parts[1] if len(parts) == 2 else m.group(0)

    t = _RX_NUM_RANGE.sub(num_range, t)
    t = _RX_LEAD_DASH.sub("\u2013 ", t)

    def en_dash(m: re.Match) -> str:
        after = t_now[m.end() : m.end() + 1]
        return m.group(1) + ("\u2013" if m.group(1).isdigit() and after.isdigit() else " \u2013 ")

    t_now = t
    t = _RX_EN_DASH.sub(en_dash, t)
    return re.sub(r"\s*\u05be\s*", "\u05be", t)


def _simplify(t: str) -> str:
    t = re.sub("[\u201c\u201d\u201e\u201f\u2033\u05f4]", '"', t)
    t = re.sub("[\u2018\u2019\u201a\u201b\u2032\u05f3]", "'", t)
    t = t.replace("\u2026", "...")
    t = re.sub("[\u2014\u2015]", "\u2013", t)
    return _RX_CTRL.sub("", t)


def _unligate(t: str) -> str:
    t = _RX_UNLIGATE.sub(lambda m: unicodedata.normalize("NFKD", m.group(0)), t)
    t = _RX_MARKS.sub(lambda m: unicodedata.normalize("NFD", m.group(0)), t)
    return _RX_MARK_REPEAT.sub("\\1", t)


def tidy(text: Any) -> str:
    """Boris's typographic clean-up: one line, straight quotes, Hebrew maqaf and en dash, no space
    before closing punctuation, split words rejoined, presentation forms split into letter + mark."""
    t = "" if text is None else str(text)
    t = t.replace("<r>", _RASHI_ON).replace("</r>", _RASHI_OFF)
    t = _simplify(_unligate(t))
    t = _RX_BIDI.sub("", t)
    t = re.sub(r"\s*\n\s*", " ", t)
    t = _RX_SPACES.sub(" ", t)
    t = re.sub(" {2,}", " ", t)
    t = _RX_HYPHEN_SPACE.sub("\\1", t)  # a word cut at a line end with a hyphen
    t = _RX_PREFIX_HYPHEN.sub("\\1", t)
    t = _fix_dashes(t)
    t = re.sub(r" +([,.;:!?)\]}])", r"\1", t)
    t = re.sub(r"([(\[{]) +", r"\1", t)
    t = re.sub(" {2,}", " ", t).strip()
    return re.sub(r"(\S) \u2013(?= )", "\\1\u00a0\u2013", t)  # a hard space before the en dash


# Foreign letters that stand for a Hebrew letter inside a mostly-Hebrew word (Arabic, Cyrillic, Latin look-alikes).
_FOR2HE = {
    **{"ا": "א", "أ": "א", "إ": "א", "آ": "א", "ٱ": "א", "ب": "ב", "پ": "פ", "ت": "ת", "ح": "ח", "د": "ד", "ر": "ר",
       "ز": "ז", "ش": "ש", "ص": "צ", "ط": "ט", "ع": "ע", "ف": "פ", "ق": "ק", "ك": "כ", "ک": "כ", "ل": "ל", "م": "מ",
       "ن": "נ", "ه": "ה", "ہ": "ה", "ھ": "ה", "و": "ו", "ؤ": "ו", "ي": "י", "ى": "י", "ی": "י", "ئ": "י", "گ": "ג",
       "چ": "צ"},
    **{"б": "ב", "г": "ג", "д": "ד", "з": "ז", "и": "י", "й": "י", "л": "ל", "м": "מ", "н": "נ", "о": "ו", "п": "פ",
       "р": "ר", "у": "ו", "ф": "פ", "ц": "צ", "ш": "ש"},
    **{"u": "ו", "o": "ו", "i": "י", "y": "י", "m": "מ", "n": "נ", "d": "ד", "b": "ב", "r": "ר", "p": "פ", "g": "ג",
       "z": "ז", "h": "ה"},
}
_FINAL = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}
_FORLET = re.compile("[a-zA-Z\u0370-\u058f\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
_WORD = re.compile("[\u0590-\u05ffa-zA-Z\u0370-\u058f\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]+")


def fix_foreign_letters(text: str) -> str:
    """Inside a word that is mostly Hebrew, replace an unambiguous look-alike letter of another script."""

    def word(m: re.Match) -> str:
        w = m.group(0)
        he = sum(1 for c in w if "\u05d0" <= c <= "\u05ea")
        fo = sum(1 for c in w if _FORLET.match(c))
        if not fo or he <= fo:
            return w
        src = list(w)
        out = []
        for c in src:
            n = unicodedata.normalize("NFKC", c)
            low = n.lower()
            if n in _FOR2HE:
                out.append(_FOR2HE[n])
            elif low in _FOR2HE:
                out.append(_FOR2HE[low])
            elif c == "\u0640":
                out.append("")
            else:
                out.append(c)
        k = len(src) - 1
        while k >= 0 and not ("\u05d0" <= out[k] <= "\u05ea") and not _FORLET.match(out[k] or " "):
            k -= 1
        if k >= 0 and out[k] in _FINAL and out[k] != src[k]:
            out[k] = _FINAL[out[k]]
        return "".join(out)

    return _WORD.sub(word, text)


# --------------------------------------------------------------------------- runs and suspect characters

_LTR = re.compile(
    "[A-Za-z\u00c0-\u024f][A-Za-z0-9\u00c0-\u024f]*(?:[ .,:;/'\u2019&@%+\\-\u2013_()]+[A-Za-z0-9\u00c0-\u024f]+)*"
)
_FS = ((0x370, 0x58F), (0x600, 0x6FF), (0x750, 0x77F), (0x900, 0xDFF), (0xE00, 0xE7F), (0x10A0, 0x10FF))
_ALLOWED = (
    (0x20, 0x7E), (0xA0, 0xA0), (0xA7, 0xA7), (0xA9, 0xA9), (0xAE, 0xAE), (0xB0, 0xB1), (0xB7, 0xB7),
    (0xC0, 0x24F), (0x370, 0x3FF), (0x400, 0x4FF), (0x590, 0x5FF), (0x600, 0x6FF), (0x750, 0x77F),
    (0x2013, 0x2013), (0x2022, 0x2023), (0x2043, 0x2043), (0x2219, 0x2219), (0x25A0, 0x25FF),
    (0x200C, 0x200D), (0x200F, 0x200F), (0x20AA, 0x20AA), (0x20AC, 0x20AC),
)


def _in(c: str, ranges) -> bool:
    o = ord(c)
    return any(a <= o <= b for a, b in ranges)


def _is_he(c: str) -> bool:
    return "\u0590" <= c <= "\u05ff"


def suspect_flags(t: str) -> list[bool]:
    """Per character: a letter of a foreign script stuck to Hebrew, or a character outside the allowed set."""
    n = len(t)
    flags = [not _in(c, _ALLOWED) for c in t]
    i = 0
    while i < n:
        if _in(t[i], _FS):
            j = i
            while j < n and _in(t[j], _FS):
                j += 1
            if (i > 0 and _is_he(t[i - 1])) or (j < n and _is_he(t[j])):
                for k in range(i, j):
                    flags[k] = True
            i = j
        else:
            i += 1
    return flags


# --------------------------------------------------------------------------- the reading

_DROPPED_ROLES = ("header", "footer", "navigation", "notes", "comment")
_SUP_DIGITS = "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"


@dataclass
class _Note:
    mark: str
    text: str
    page: int
    note_id: str | None = None
    kind: str = "footnote"
    anchored: bool = False


@dataclass
class _Item:
    kind: str  # para | heading | item | verse | table
    text: str = ""
    page: int = 0
    level: int = 1
    rows: list = field(default_factory=list)
    stanzas: list = field(default_factory=list)  # verse: list of list[str]
    bbox: list | None = None
    note_refs: list | None = None
    continues: bool = False


def _as_record(reading: Any) -> dict:
    if isinstance(reading, dict):
        return reading
    to_dict = getattr(reading, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    raise TypeError("reading must be a heocr_document.v1 record (dict) or a heocr Document")


def _page_of(block: dict) -> int:
    page = block.get("page")
    return page if isinstance(page, int) else 0


def _lines_of(block: dict) -> list[dict]:
    return [ln for ln in (block.get("lines") or []) if isinstance(ln, dict) and str(ln.get("text", "")).strip()]


def _box_ok(box) -> bool:
    return isinstance(box, (list, tuple)) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)


def _split_stanzas(lines: list[dict]) -> list[list[str]]:
    """Group a block's lines into stanzas: a vertical gap clearly larger than the line pitch ends one."""
    if len(lines) < 2 or not all(_box_ok(ln.get("bbox")) for ln in lines):
        return [[ln["text"] for ln in lines]]
    tops = [ln["bbox"][1] for ln in lines]
    pitches = sorted(b - a for a, b in zip(tops, tops[1:]) if b > a)
    if not pitches:
        return [[ln["text"] for ln in lines]]
    median = pitches[len(pitches) // 2]
    out: list[list[str]] = [[lines[0]["text"]]]
    for prev, ln in zip(lines, lines[1:]):
        if ln["bbox"][1] - prev["bbox"][1] > 1.6 * median:
            out.append([])
        out[-1].append(ln["text"])
    return out


def _looks_like_verse(block: dict, page_width: float) -> bool:
    """Short lines that mostly stop well before the page's text width, and a few of them."""
    lines = _lines_of(block)
    if len(lines) < 3 or page_width <= 0 or not all(_box_ok(ln.get("bbox")) for ln in lines):
        return False
    widths = [ln["bbox"][2] - ln["bbox"][0] for ln in lines[:-1]]
    short = sum(1 for w in widths if w < 0.8 * page_width)
    return short >= 0.7 * len(widths)


def _cell_text(cell: Any) -> str:
    return str(cell.get("text", "")) if isinstance(cell, dict) else str(cell)


def _collect(record: dict, mode: str, report: list[str]) -> tuple[list[_Item], list[_Note]]:
    blocks = [b for b in record.get("blocks", []) if isinstance(b, dict)]
    widest: dict[int, float] = {}
    for b in blocks:
        if b.get("role", "body") in _DROPPED_ROLES + ("footnote", "endnote") or b.get("kind") not in ("text", "list_item"):
            continue
        for ln in _lines_of(b):
            if _box_ok(ln.get("bbox")):
                p = _page_of(b)
                widest[p] = max(widest.get(p, 0.0), ln["bbox"][2] - ln["bbox"][0])
    items: list[_Item] = []
    notes: list[_Note] = []
    skipped_figures: set[int] = set()
    for b in blocks:
        role, kind = b.get("role", "body"), b.get("kind", "text")
        page = _page_of(b)
        if role in ("footnote", "endnote"):
            if kind == "table":
                text = " ".join(_cell_text(c) for row in b.get("cells", []) for c in row)
            else:
                text = str(b.get("text", ""))
            mark = str(b.get("label") or b.get("note_id") or "")
            if text.strip():
                notes.append(_Note(mark=mark, text=text, page=page, note_id=b.get("note_id"), kind=role))
            continue
        if role in _DROPPED_ROLES:
            continue
        if kind == "figure":
            skipped_figures.add(page)
            continue
        if kind == "table":
            rows = [[_cell_text(c) for c in row] for row in b.get("cells", [])]
            spans = [[(c.get("colspan", 1) if isinstance(c, dict) else 1) for c in row] for row in b.get("cells", [])]
            if rows:
                items.append(_Item("table", page=page, rows=[(r, s) for r, s in zip(rows, spans)]))
            continue
        text = str(b.get("text", ""))
        label = b.get("label")
        if label and kind == "list_item":
            text = f"{label} {text}"
        if not text.strip():
            continue
        if kind == "heading":
            items.append(_Item("heading", text, page, level=min(max(int(b.get("level") or 1), 1), 3), bbox=b.get("bbox")))
            continue
        item = _Item("item" if kind == "list_item" else "para", text, page, bbox=b.get("bbox"), note_refs=b.get("note_refs"))
        if kind == "text" and mode != "off":
            verse = mode == "all" and (len(_lines_of(b)) >= 2 or "\n" in text)
            verse = verse or (mode == "auto" and _looks_like_verse(b, widest.get(page, 0.0)))
            if verse:
                lines = _lines_of(b)
                item.kind = "verse"
                item.stanzas = _split_stanzas(lines) if lines else [[s for s in text.split("\n") if s.strip()]]
        items.append(item)
    if skipped_figures:
        report.append("תמונות לא הועתקו (עמודים " + ", ".join(str(p + 1) for p in sorted(skipped_figures)) + ")")
    return items, notes


def _ends_open(text: str) -> bool:
    t = _NOTE_RX.sub("", str(text)).strip()
    t = re.sub(r"\*+\s*$", "", t).strip()
    return bool(t) and not re.search("[.!?:;\u2026\"\u05f4'\u2019)\\]]$", t)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub("[^\u05d0-\u05ea0-9A-Za-z ]", "", tidy(s))).strip()


def _drop_pull_quotes(items: list[_Item]) -> list[_Item]:
    """A short paragraph that repeats, word for word, a sentence of a longer paragraph on the same page."""
    out = []
    for x in items:
        if x.kind == "para":
            n = _norm(x.text)
            if 20 <= len(n) <= 250 and any(
                y is not x and y.kind == "para" and y.page == x.page and len(_norm(y.text)) > len(n) and n in _norm(y.text)
                for y in items
            ):
                continue
        out.append(x)
    return out


def _join_flow(items: list[_Item]) -> list[_Item]:
    """A paragraph that stops mid-sentence continues in the next block when that block starts a new
    page or a new column (its top is above the previous block's top)."""
    out: list[_Item] = []
    for x in items:
        prev = out[-1] if out else None
        if (
            prev is not None
            and prev.kind == "para"
            and x.kind == "para"
            and _ends_open(prev.text)
            and not re.match(r"\s*[\u25a0\u2022]", x.text)
            and (
                x.page != prev.page
                or (_box_ok(x.bbox) and _box_ok(prev.bbox) and x.bbox[1] < prev.bbox[1])
            )
        ):
            prev.text = prev.text.rstrip() + " " + x.text.lstrip()
            continue
        out.append(x)
    return out


def _attach_notes(items: list[_Item], notes: list[_Note], report: list[str]) -> None:
    """Put one private-use marker in the text at each footnote's reference. A note with no reference
    in the text is anchored at the end of the last paragraph of its page, and reported."""
    by_page: dict[int, list[int]] = {}
    for i, n in enumerate(notes):
        by_page.setdefault(n.page, []).append(i)

    def marker(i: int) -> str:
        notes[i].anchored = True
        return chr(_NOTE_BASE + i)

    for item in items:
        if item.kind not in ("para", "item", "heading"):
            continue
        pending = [i for i in by_page.get(item.page, []) if not notes[i].anchored]
        if not pending:
            continue
        text = item.text
        # 1. references recorded by the reader (offset into the text, id of the note)
        for ref in sorted(item.note_refs or [], key=lambda r: -int(r.get("offset", 0))):
            hit = next((i for i in pending if not notes[i].anchored and notes[i].note_id is not None
                        and str(ref.get("id")) == str(notes[i].note_id)), None)
            if hit is not None and 0 <= int(ref["offset"]) <= len(text):
                off = int(ref["offset"])
                text = text[:off] + marker(hit) + text[off:]
        # 2. [^mark] in the text, then a superscript number after a word
        for i in pending:
            if notes[i].anchored or not notes[i].mark:
                continue
            tag = f"[^{notes[i].mark}]"
            if tag in text:
                text = text.replace(tag, marker(i), 1)
                continue
            if not notes[i].mark.isdigit():
                continue
            sup = "".join(_SUP_DIGITS[int(d)] for d in notes[i].mark)
            m = re.search("(?<=[\u05d0-\u05ea\u0591-\u05c7.,;:!?\"')])" + sup, text)
            if m:
                text = text[: m.start()] + marker(i) + text[m.end():]
        item.text = text
    # the rest: anchored at the end of the page's last paragraph
    for page, idx in by_page.items():
        left = [i for i in idx if not notes[i].anchored]
        if not left:
            continue
        host = next((it for it in reversed(items) if it.page == page and it.kind in ("para", "item", "heading")), None)
        for i in left:
            if host is not None:
                host.text += marker(i)
        report.append(f"עמוד {page + 1}: לא נמצאה בגוף הטקסט הפניה להערת שוליים " + (f"{notes[left[0]].mark} " if notes[left[0]].mark else "")
                      + ("ההערה צורפה בסוף העמוד" if host is not None else "ההערה צורפה בסוף המסמך"))


# --------------------------------------------------------------------------- DOCX writer

_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_RASHI_FONT = '<w:rFonts w:ascii="Noto Rashi Hebrew" w:hAnsi="Noto Rashi Hebrew" w:cs="Noto Rashi Hebrew"/>'
_NUM_RX = re.compile(r"^\s*\{(\d{1,4})\}\s*")
_NUM_W = 680


class _Writer:
    def __init__(self, notes: list[_Note], report: list[str]):
        self.notes = notes
        self.report = report
        self.used: list[int] = []  # note indexes in the order their references were written
        self.suspects: dict[str, set[int]] = {}
        self.page = 0

    # runs
    def _r(self, t: str, rpr: str, ltr: bool, hl: bool) -> str:
        if hl:
            rpr = rpr.replace("<w:vertAlign", '<w:highlight w:val="yellow"/><w:vertAlign') if "<w:vertAlign" in rpr else rpr + '<w:highlight w:val="yellow"/>'
        tail = '<w:lang w:val="en-US"/>' if ltr else "<w:rtl/>"
        return f'<w:r><w:rPr>{rpr}{tail}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'

    def _raw(self, t: str, rpr: str, ltr: bool, force: bool = False) -> str:
        flags = [True] * len(t) if force else suspect_flags(t)
        out, i = "", 0
        while i < len(t):
            j = i
            while j < len(t) and flags[j] == flags[i]:
                j += 1
            seg = t[i:j]
            if flags[i]:
                for ch in set(seg):
                    self.suspects.setdefault(ch, set()).add(self.page)
            out += self._r(seg, rpr, ltr, flags[i])
            i = j
        return out or self._r("", rpr, ltr, False)

    def run(self, t: str, rpr: str = "") -> str:
        out, i = "", 0
        for m in _LTR.finditer(t):
            if m.start() > i:
                out += self._raw(t[i : m.start()], rpr, False)
            glued = bool(re.match("[\u05d0-\u05ea]", t[m.start() - 1 : m.start()] or " ")) or bool(
                re.match("[\u05d0-\u05ea]", t[m.end() : m.end() + 1] or " ")
            )
            out += self._raw("\u200f", rpr, False) + self._raw(m.group(0), rpr, True, glued) + self._raw("\u200f", rpr, False)
            i = m.end()
        if i < len(t) or not out:
            out += self._raw(t[i:], rpr, False)
        return out

    def note_ref(self, idx: int) -> str:
        self.used.append(idx)
        return (f'<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/><w:rtl/></w:rPr>'
                f'<w:footnoteReference w:id="{len(self.used)}"/></w:r>')

    def inline(self, page: int, text: str, rpr: str = "", fx: str = "") -> str:
        """Tidy text -> runs: ``**bold**``, ``<r>Rashi</r>``, footnote reference markers."""
        self.page = page + 1
        t = _tidy_keep(text)
        out, bold, rashi = [], False, False
        for k, seg in enumerate(t.split("**")):
            if k:
                bold = not bold
            base = ("<w:b/><w:bCs/>" if (bold or fx == "b") else "") + ("<w:i/><w:iCs/>" if fx == "i" else "") + rpr
            for part in re.split("([\ue002\ue003])", seg):
                if part == _RASHI_ON:
                    rashi = True
                    continue
                if part == _RASHI_OFF:
                    rashi = False
                    continue
                r1 = (_RASHI_FONT if rashi else "") + base
                for piece in re.split("(" + _NOTE_RX.pattern + ")", part):
                    if not piece:
                        continue
                    if _NOTE_RX.fullmatch(piece):
                        idx = ord(piece) - _NOTE_BASE
                        if idx < len(self.notes) and idx not in self.used:
                            out.append(self.note_ref(idx))
                        continue
                    out.append(self.run(piece, r1))
        return "".join(out)

    def plain(self, text: str) -> str:
        """Footnote text: tidied, no Rashi tags, bold kept."""
        t = _tidy_keep(text).replace(_RASHI_ON, "").replace(_RASHI_OFF, "")
        t = _NOTE_RX.sub("", t)
        out, bold = [], False
        for k, seg in enumerate(t.split("**")):
            if k:
                bold = not bold
            if seg:
                out.append(self.run(seg, "<w:b/><w:bCs/>" if bold else ""))
        return "".join(out)


def _tidy_keep(text: str) -> str:
    """tidy() that leaves footnote markers alone (they are private-use, never touched) and Rashi tags."""
    return tidy(text)


def _para(content: str, style: str = "", jc: str = "", spacing: int | None = None, shade: bool = False, ind: str = "") -> str:
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if shade:
        ppr += '<w:shd w:val="clear" w:color="auto" w:fill="E2F0D9"/>'
    ppr += "<w:bidi/>"
    if spacing is not None:
        ppr += f'<w:spacing w:after="{spacing}"/>'
    ppr += ind or '<w:ind w:left="0" w:right="0" w:firstLine="0"/>'
    if jc:
        ppr += f'<w:jc w:val="{jc}"/>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{content}</w:p>"


def _styles() -> str:
    return (
        _XML + f"<w:styles {_NS}><w:docDefaults><w:rPrDefault><w:rPr>"
        '<w:rFonts w:ascii="Narkisim" w:hAnsi="Narkisim" w:cs="Narkisim"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
        '<w:lang w:bidi="he-IL"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:bidi/><w:spacing w:after="120"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr><w:bidi/></w:pPr></w:style>'
        + "".join(
            f'<w:style w:type="paragraph" w:styleId="Heading{n}"><w:name w:val="heading {n}"/><w:basedOn w:val="Normal"/>'
            f'<w:next w:val="Normal"/><w:uiPriority w:val="9"/><w:qFormat/><w:pPr><w:keepNext/><w:bidi/>'
            f'<w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="{n - 1}"/></w:pPr>'
            f'<w:rPr><w:b/><w:bCs/><w:sz w:val="{36 - 4 * n}"/><w:szCs w:val="{36 - 4 * n}"/></w:rPr></w:style>'
            for n in (1, 2, 3)
        )
        + '<w:style w:type="paragraph" w:styleId="FootnoteText"><w:name w:val="footnote text"/><w:basedOn w:val="Normal"/>'
        '<w:uiPriority w:val="99"/><w:pPr><w:bidi/><w:spacing w:after="0"/></w:pPr><w:rPr><w:sz w:val="20"/><w:szCs w:val="20"/></w:rPr></w:style>'
        '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/><w:uiPriority w:val="99"/>'
        '<w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style></w:styles>'
    )


def _table(w: _Writer, item: _Item) -> str:
    cols = max(1, max(sum(s) for _, s in item.rows))
    borders = "".join(f'<w:{s} w:val="single" w:sz="4"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    out = (f'<w:tbl><w:tblPr><w:bidiVisual/><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{borders}</w:tblBorders></w:tblPr>'
           f'<w:tblGrid>{"<w:gridCol/>" * cols}</w:tblGrid>')
    for cells, spans in item.rows:
        out += "<w:tr>"
        for text, span in zip(cells, spans):
            grid = f'<w:tcPr><w:gridSpan w:val="{span}"/></w:tcPr>' if span > 1 else ""
            out += f"<w:tc>{grid}{_para(w.inline(item.page, text))}</w:tc>"
        out += "</w:tr>"
    return out + "</w:tbl>" + _para("")


def _body(w: _Writer, items: list[_Item]) -> list[str]:
    body: list[str] = []
    numbered = any(
        _NUM_RX.match(line) for it in items if it.kind == "verse" for st in it.stanzas for line in st
    )
    for it in items:
        if it.kind == "table":
            body.append(_table(w, it))
        elif it.kind == "heading":
            if tidy(it.text):
                body.append(_para(w.inline(it.page, it.text, fx="b"), f"Heading{it.level}"))
        elif it.kind == "verse":
            for st in it.stanzas:
                lines = [ln for ln in st if tidy(ln)]
                for k, line in enumerate(lines):
                    gap = 240 if k == len(lines) - 1 else 0
                    m = _NUM_RX.match(line)
                    if not numbered:
                        body.append(_para(w.inline(it.page, line), spacing=gap))
                        continue
                    t = w.inline(it.page, _NUM_RX.sub("", line) if m else line)
                    if m:
                        body.append(_para(w.run(m.group(1)) + "<w:r><w:tab/></w:r>" + t, spacing=gap,
                                          ind=f'<w:ind w:left="{_NUM_W}" w:right="0" w:hanging="{_NUM_W}"/>'))
                    else:
                        body.append(_para(t, spacing=gap, ind=f'<w:ind w:left="{_NUM_W}" w:right="0" w:firstLine="0"/>'))
        elif tidy(it.text) or _NOTE_RX.search(it.text):
            body.append(_para(w.inline(it.page, it.text), jc="both" if it.kind == "para" else ""))
    return body


def _package(body: list[str], w: _Writer) -> bytes:
    ct = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

    def rels(rows):
        return (_XML + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="{i}" Type="{rel}{t}" Target="{g}"/>' for i, t, g in rows) + "</Relationships>")

    notes_xml = "".join(
        f'<w:footnote w:id="{k + 1}">'
        + _para('<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr><w:footnoteRef/></w:r>' + w.run(" ") + w.plain(w.notes[idx].text), "FootnoteText")
        + "</w:footnote>"
        for k, idx in enumerate(w.used)
    )
    files = {
        "[Content_Types].xml": _XML + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{ct}document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{ct}styles+xml"/>'
        f'<Override PartName="/word/footnotes.xml" ContentType="{ct}footnotes+xml"/>'
        f'<Override PartName="/word/settings.xml" ContentType="{ct}settings+xml"/></Types>',
        "_rels/.rels": rels([("r1", "officeDocument", "word/document.xml")]),
        "word/_rels/document.xml.rels": rels([("s", "styles", "styles.xml"), ("f", "footnotes", "footnotes.xml"), ("t", "settings", "settings.xml")]),
        "word/settings.xml": _XML + f'<w:settings {_NS}><w:footnotePr><w:footnote w:id="-1"/><w:footnote w:id="0"/></w:footnotePr></w:settings>',
        "word/styles.xml": _styles(),
        "word/footnotes.xml": _XML + f'<w:footnotes {_NS}><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        f'<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>{notes_xml}</w:footnotes>',
        "word/document.xml": _XML + f'<w:document {_NS}><w:body>{"".join(body)}'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/><w:bidi/></w:sectPr></w:body></w:document>',
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


# --------------------------------------------------------------------------- API


def export_pby_docx_with_report(reading: Any, out_path: Any = None, options: dict | None = None) -> tuple[bytes, list[str]]:
    """The Word file's bytes for a reading, and what needs a manual check (Hebrew lines)."""
    options = options or {}
    mode = options.get("poetry", "auto")
    if mode not in ("auto", "off", "all"):
        raise ValueError("options['poetry'] must be 'auto', 'off' or 'all'")
    record = _as_record(reading)
    report: list[str] = []
    items, notes = _collect(record, mode, report)

    for it in items:  # foreign look-alike letters inside Hebrew words
        if it.kind == "table":
            it.rows = [([fix_foreign_letters(c) for c in cells], spans) for cells, spans in it.rows]
        elif it.kind == "verse":
            it.stanzas = [[fix_foreign_letters(ln) for ln in st] for st in it.stanzas]
        else:
            it.text = fix_foreign_letters(it.text)
    for n in notes:
        n.text = fix_foreign_letters(n.text)

    items = _drop_pull_quotes(items)
    items = _join_flow(items)
    _attach_notes(items, notes, report)

    w = _Writer(notes, report)
    body = _body(w, items)
    for i, n in enumerate(notes):  # a note whose page has no text at all: appended at the end
        if i not in w.used:
            body.append(_para(w.run(f"(הערה מעמוד {n.page + 1}) ") + w.note_ref(i)))
            report.append(f"עמוד {n.page + 1}: הערת שוליים בלי טקסט בעמוד, צורפה בסוף המסמך")
    if w.suspects:
        pages = sorted({p for s in w.suspects.values() for p in s})
        report.append("נמצאו תווים חריגים " + ("בעמודים " if len(pages) > 1 else "בעמוד ") + ", ".join(map(str, pages)) + ". החריגים סומנו בצהוב")
    for u in record.get("unread", []) or []:
        page = u.get("page")
        report.append(("עמוד %d: " % (page + 1) if isinstance(page, int) else "") + "חלק מהטקסט לא נקרא (" + str(u.get("reason", "")) + ")")
    data = _package(body, w)
    if out_path is not None:
        with open(out_path, "wb") as fh:
            fh.write(data)
    return data, report


def export_pby_docx(reading: Any, out_path: Any = None, options: dict | None = None) -> bytes:
    """The Ben-Yehuda-format Word file's bytes; also written to ``out_path`` when given."""
    return export_pby_docx_with_report(reading, out_path, options)[0]
