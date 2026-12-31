"""Every screen of the Android app as one self-contained HTML page (design/android, SPEC sections 7 to 9).

The markup is the design's (``design/android/tools/make_screens.py``), filled with the app's own values.
Strings come from ``ui_strings.json``, a copy of ``design/android/strings/strings.json``: the maintainer
reviewed and approved every Hebrew string in it on 2026-11-19. Counts, times and versions reuse the
desktop's reviewed strings (``heocr_desktop.i18n``), and file names, sizes and versions are data.

Every action is a link with an app address (``heocr:open``, ``heocr:copy``…). The app intercepts the
navigation and runs the action (``heocr_mobile.app.HeOCR.navigate``). The page has no script and loads
nothing: the stylesheet carries the two typefaces as data URIs (``font-src data:``).
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from html import escape
from pathlib import Path

from heocr_desktop import i18n, render, report
from heocr_mobile import result_image

HERE = Path(__file__).resolve().parent
# design/android/css/app-standalone.css: tokens, the embedded fonts, the result view and every screen.
CSS = (HERE / "app.css").read_text("utf-8")
CSP = "default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src data:"
IOS_CSS = (HERE / "ios.css").read_text("utf-8")
UI = json.loads((HERE / "ui_strings.json").read_text("utf-8"))

# ------------------------------------------------------------------ icons (design/android/icons/in-app)
ICONS = {
    "camera": ('<path d="M3 8h4l1.5-3h7L17 8h4v11H3z"/><rect x="9" y="10.5" width="6" height="6"/>', False),
    "open-file": ('<path d="M3 5h7l2 3h9v11H3z"/>', False),
    "sample": ('<path d="M5 3h14v18H5z"/><rect x="8" y="7" width="8" height="5"/><path d="M8 16h8"/>', False),
    "copy": ('<path d="M9 9h11v11H9z"/><path d="M15 9V4H4v11h5"/>', False),
    "share": ('<path d="M8 11l8-4M8 13l8 4"/><rect x="3" y="9.5" width="5" height="5"/><rect x="16" y="3.5" width="5" height="5"/><rect x="16" y="15.5" width="5" height="5"/>', False),
    "table-file": ('<rect x="3" y="4" width="18" height="16" rx="1"/><path d="M3 9h18M3 14h18M10 9v11"/>', False),
    "word-doc": ('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M8.5 11.5l1.3 5.5 2.2-4 2.2 4 1.3-5.5"/>', False),
    "text-file": ('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 15h6M9 18h3"/>', False),
    "info": ('<rect x="3.5" y="3.5" width="17" height="17"/><path d="M12 11v6"/><path d="M12 7v1"/>', False),
    "close": ('<path d="M6 6l12 12M18 6L6 18"/>', False),
    "warning": ('<path d="M12 3.5L21.5 20h-19z"/><path d="M12 10v4.5"/><path d="M12 17v.5"/>', False),
    "check": ('<path d="M4.5 12.5l5 5L19.5 7"/>', False),
    "diagnostics": ('<path d="M9 5H5v16h14V5h-4"/><rect x="9" y="3" width="6" height="4"/><path d="M8 14h2.5l1.5-3 2 6 1.5-3H16"/>', False),
    "back": ('<path d="M20 12H5M11 6l-6 6 6 6"/>', True),
    "more": ('<rect x="10.5" y="4" width="3" height="3" class="f"/><rect x="10.5" y="10.5" width="3" height="3" class="f"/><rect x="10.5" y="17" width="3" height="3" class="f"/>', False),
    "external": ('<path d="M11 5H5v14h14v-6"/><path d="M14 4h6v6M20 4l-9 9"/>', True),
    "private": ('<rect x="5" y="10" width="14" height="10"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>', False),
    "image-file": ('<rect x="3.5" y="4.5" width="17" height="15"/><path d="M3.5 16l5-5 4 4 3-3 5 5"/><rect x="14" y="7.5" width="3" height="3"/>', False),
    "chevron": ('<path d="M9 5l7 7-7 7"/>', True),
    "settings": ('<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><rect x="13" y="4.5" width="4" height="5"/>'
                 '<rect x="7" y="14.5" width="4" height="5"/>', False),
    "split": ('<rect x="3.5" y="3.5" width="17" height="17"/><path d="M3.5 12h17M7 7.5h4M7 16h10"/>', False),
    "next-page": ('<path d="M4 12h15M13 6l6 6-6 6"/>', True),
    "text-lines": ('<path d="M4 6h16M4 12h16M4 18h11"/>', False),
    "json": ('<path d="M9 4H7v6l-2 2 2 2v6h2m6-16h2v6l2 2-2 2v6h-2"/>', False),
    "sun-low": ('<path d="M3 18h18M6 15a6 6 0 0 1 12 0M12 3v3m-7 2 2 2m10 0 2-2"/>', False),
    "blur": ('<path d="M5 4h14v16H5zM9 9h6m-7 3h8m-7 3h6"/>', False),
    "lightbulb": ('<path d="M9 17h6m-5 4h4M9 15a5 5 0 1 1 6 0v2H9z"/>', False),
    "retry": ('<path d="M19 12a7 7 0 1 1-2.05-4.95"/><path d="M19 4v5h-5"/>', False),
}

MARK = ('<svg viewBox="0 0 48 48" aria-hidden="true"><rect x="7" y="7" width="34" height="34" class="lg-box"/>'
        + "".join(f'<rect x="{x}" y="{y}" width="6" height="6" class="lg-h"/>' for x, y in ((4, 4), (38, 4), (4, 38), (38, 38)))
        + '<path d="M16 18H32V32.5M16 24.5V32.5" class="lg-ink"/></svg>')

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".heic", ".heif", ".avif"}


def ico(name: str, cls: str = "") -> str:
    inner, flip = ICONS[name]
    c = "ico" + (" flip" if flip else "") + (" " + cls if cls else "")
    return f'<svg class="{c}" viewBox="0 0 24 24" aria-hidden="true">{inner}</svg>'


# ------------------------------------------------------------------ the iPhone's look
IOS = sys.platform == "ios"
# The iPhone design's SF Symbols, by the brand icon each replaces. The symbol images come from iOS itself.
SF_SYMBOLS = {"back": "chevron.backward", "settings": "gearshape", "copy": "doc.on.doc", "share": "square.and.arrow.up",
              "split": "rectangle.split.1x2", "more": "ellipsis.circle", "chevron": "chevron.forward"}
symbols: dict[str, str] = {}  # brand icon -> data URI, filled by the app at launch
text_percent = 100  # the phone's text size (Dynamic Type), as a percentage of iOS's default
LARGE_TEXT = 165  # iOS's first accessibility size


def bar_icon(name: str, cls: str = "") -> str:
    """The SF Symbol for a bar, or the brand icon where iOS gave none."""
    if name not in symbols:
        return ico(name, cls)
    flip = " flip" if ICONS[name][1] else ""
    return f'<span class="sf sf-{name}{flip}{" " + cls if cls else ""}" aria-hidden="true"></span>'


def ios_head() -> tuple[str, str]:
    """The iPhone's stylesheet and body classes."""
    masks = "".join(f'.sf-{name}{{-webkit-mask-image:url("{uri}");mask-image:url("{uri}")}}' for name, uri in symbols.items())
    size = f"html{{-webkit-text-size-adjust:{text_percent}%;text-size-adjust:{text_percent}%}}"
    return IOS_CSS + masks + size, "ios ax" if text_percent >= LARGE_TEXT else "ios"


def ios_nav(lead: str, title: str, trail: str = "") -> str:
    return (f'<header class="ios-nav"><div class="bar"><span class="lead">{lead}</span>'
            f'<span class="title">{title}</span><span class="trail">{trail}</span></div></header>')


def ios_back(t: dict, back: str) -> str:
    return f'<a class="ios-btn" href="heocr:{back}" role="button">{bar_icon("back", "back-chevron")}{t["back"]}</a>'


def ios_gear(t: dict) -> str:
    return f'<a class="ios-btn" href="heocr:settings" role="button" aria-label="{t["settings"]}">{bar_icon("settings")}</a>'


LOCKUP = f'<span class="lockup">{MARK}<span class="ltr">He<b>OCR</b></span></span>'


def group(rows: str) -> str:
    """Rows of one setting: an inset group on the iPhone."""
    return f'<div class="group">{rows}</div>' if IOS else rows


def strings(lang: str) -> dict:
    """The approved interface strings for ``he`` or ``en``. Values may hold inline markup (strong, bdi)."""
    return UI[lang]


# The app's screens never zoom (one CSS pixel per dp, whatever the WebView's own heuristics decide); the
# reading itself can be pinch-zoomed up to five times, never below its width.
VIEWPORT_FIXED = "width=device-width, initial-scale=1, minimum-scale=1, maximum-scale=1, user-scalable=no"
VIEWPORT_ZOOM = "width=device-width, initial-scale=1, minimum-scale=1, maximum-scale=5"
VIEWPORT_IOS = ", viewport-fit=cover"  # else the home indicator's safe area reads as zero


def html(lang: str, body: str, zoom: bool = False, body_class: str = "") -> str:
    direction = "rtl" if lang == "he" else "ltr"
    css, viewport = CSS, VIEWPORT_ZOOM if zoom else VIEWPORT_FIXED
    if IOS:
        extra, ios_class = ios_head()
        css, viewport, body_class = css + extra, viewport + VIEWPORT_IOS, f"{ios_class} {body_class}"
    return (
        f'<!doctype html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="{viewport}">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
        f'<style>{css}</style></head><body class="app {body_class}">{body}</body></html>'
    )


# ------------------------------------------------------------------ pieces
def appbar_home(t: dict, reading: bool = False) -> str:
    if IOS:  # a reading's only way out is Cancel, where Back would be
        if reading:
            return ios_nav(f'<a class="ios-btn" href="heocr:cancel" role="button">{t["cancel"]}</a>', LOCKUP)
        return ios_nav("", f'<a href="heocr:home" role="button" aria-label="HeOCR">{LOCKUP}</a>', ios_gear(t))
    return (f'<header class="appbar"><a class="lockup" href="heocr:home" role="button" aria-label="HeOCR">{MARK}<span class="ltr">He<b>OCR</b></span></a>'
            f'<span class="spacer"></span><a class="iconbtn" href="heocr:settings" role="button" aria-label="{t["settings"]}">{ico("settings")}</a></header>')


def appbar_back(t: dict, title: str, file: bool = False, about: bool = True, back: str = "home", settings: bool = False) -> str:
    if IOS:
        return ios_nav(ios_back(t, back), f"<bdi>{title}</bdi>", ios_gear(t) if settings else "")
    end = f'<a class="iconbtn" href="heocr:about" role="button" aria-label="{t["about"]}">{ico("info")}</a>' if about else ""
    if settings:
        end = f'<a class="iconbtn" href="heocr:settings" role="button" aria-label="{t["settings"]}">{ico("settings")}</a>'
    cls = "title fname" if file else "title"
    return (f'<header class="appbar"><a class="iconbtn" href="heocr:{back}" role="button" aria-label="{t["back"]}">{ico("back")}</a>'
            f'<span class="{cls}"><bdi>{title}</bdi></span>{end}</header>')


def size_text(size: int | None) -> str:
    if not size:
        return ""
    if size < 1024 * 1024:
        return f"{max(1, round(size / 1024))} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def file_name(name: str) -> str:
    """Keep a file extension after a Hebrew stem, including one ending in a number."""
    stem, dot, suffix = name.rpartition(".")
    # A camera reading can be titled with its first line of text instead of a file name.
    if IOS or not stem or not suffix.isalnum() or not any(unicodedata.bidirectional(c) in ("R", "AL") for c in stem):
        return escape(name)
    return f'<bdi dir="ltr"><bdi>{escape(stem)}</bdi>{dot}{escape(suffix)}</bdi>'


def file_card(name: str, size: int | None, chip: str = "") -> str:
    suffix = Path(name).suffix.lower()
    icon = "image-file" if suffix in IMAGE_SUFFIXES else "text-file"
    meta = " · ".join(x for x in (escape(suffix.lstrip(".").upper()), f'<span class="num">{size_text(size)}</span>' if size else "") if x)
    return (f'<div class="file">{ico(icon)}<div><div class="name" dir="auto">{file_name(name)}</div>'
            f'<div class="meta"><bdi dir="ltr">{meta}</bdi></div>{chip}</div></div>')


def scan() -> str:
    lines = "<i></i>" * 9
    return f'<div class="hero scan" aria-hidden="true"><div class="sheet-lines">{lines}<div class="read">{lines}</div><div class="cursor"></div></div></div>'


def segments(done: int, total: int) -> str:
    count = min(max(total, 1), 60)
    completed = done * count // total if total else 0
    return "".join('<i class="done"></i>' if i < completed else '<i class="now"></i>' if i == completed else "<i></i>" for i in range(count))


def elapsed_text(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


# ------------------------------------------------------------------ screens
def home(t: dict, lang: str, recent=(), *, handwriting=False) -> str:
    """Start screen with the camera, pickers and any locally saved readings."""
    tip = " " + t["handwriting_tip"] if handwriting else ""
    if recent:
        rows = "".join(
            f'<a class="row" href="heocr:view-saved?value={item.id}-{"text" if item.text else "photo"}" role="button">'
            f'{ico("image-file" if item.photo else "text-file")}<div><strong dir="auto">{file_name(item.name)}</strong></div>'
            f'{ico("chevron")}</a>' for item in recent
        )
        history = (f'<section><h2 class="sectionhead">{t["recent"]}</h2><div class="rows">{rows}</div>'
                   f'<a class="btn quiet" href="heocr:saved-readings" role="button">{t["s_saved_results"]}</a></section>')
    else:
        history = f'<p class="muted">{t["first_run"]}</p>'
    return html(lang, appbar_home(t) + f'''
<main class="screen start">
<div class="band"><h1><span class="bb">{t["tagline"]}</span></h1><p class="lede">{t["lede"]}{tip}</p></div>
<a class="hero capture" href="heocr:photo" role="button">{ico("camera", "lg")}<strong>{t["shoot"]}</strong></a>
<div class="ways">
<a class="btn secondary" href="heocr:gallery" role="button">{ico("image-file")}{t["gallery"]}</a>
<a class="btn secondary" href="heocr:open" role="button">{ico("open-file")}{t["openfile"]}</a>
</div>
<p class="start-privacy">{ico("private")}<span><strong>{t["private_a"]}</strong> {t["private_b"]}</span></p>
<div class="facts">
<div class="fact">{ico("text-file")}<p><strong>{t["reads_a"]}</strong><span>{t["reads_b"]}</span></p></div>
</div>
<a class="btn quiet sample" href="heocr:sample" role="button">{ico("sample")}{t["sample"]}</a>
{history}
</main>''')


def reading_status(t: dict, d: dict, shared: bool, done: int, total: int, *, finishing: bool = False) -> str:
    if finishing:
        return d["finishing"]
    if total > 1:
        return d["page_of"].format(done=min(done + 1, total), total=total)
    if shared and total == 0:
        return t["starting"]
    return d["reading"]


def reading(t: dict, d: dict, lang: str, name: str, size: int | None, shared: bool,
            done: int = 0, total: int = 0, seconds: float = 0, *, preparing=False) -> str:
    """Show the reading screen once, with a meter the bridge updates in place."""
    count = escape(t["preparing"] if preparing else reading_status(t, d, shared, done, total))
    values = f' aria-valuemax="{total}" aria-valuenow="{done}" aria-valuetext="{count}"' if total else ""
    chip = f'<div class="chips" style="margin-top: 6px"><span class="chip ok">{ico("check", "sm")}{t["shared_chip"]}</span></div>' if shared else ""
    title = t["shared_title"] if shared else t["reading_title"]
    sub = f'<p class="muted">{t["shared_sub"]}</p>' if shared else ""
    hint = "" if shared else f'<p class="muted" style="font-size: 14.5px">{t["reading_hint"]}</p>'
    footer = "" if IOS else (f'<footer class="actionbar"><a class="btn secondary" href="heocr:cancel" role="button">'
                             f'{ico("close")}{t["cancel"]}</a></footer>')
    return html(lang, appbar_home(t, reading=True) + f'''
<main class="screen">
<h2>{title}</h2>
{file_card(name, size, chip)}
{sub}
{scan()}
<div class="progress"><div class="count"><strong id="reading-status" role="status">{count}</strong><span class="num" id="elapsed" aria-label="{t["elapsed"]}">{elapsed_text(seconds)}</span></div>
<div class="pages" id="reading-meter" role="progressbar" aria-labelledby="reading-status" aria-valuemin="0"{values}>{segments(done, total)}</div></div>
{hint}
</main>
{footer}''')


_PLACEHOLDER = re.compile(r'(<(\w+)[^>]*?data-i18n="(\w+)"(?: data-n="(\d+)")?[^>]*>)(</\2>)')


def document(doc, d: dict, ocr_note: str | None, annotations=None) -> str:
    """The rendered document, with the desktop's ``data-i18n`` labels filled in."""
    body = render.document_html(doc, annotations)

    def fill(match: re.Match) -> str:
        text = d.get(match.group(3), "")
        if match.group(4):
            text = text.format(n=match.group(4))
        return f"{match.group(1)}{escape(text)}{match.group(5)}"

    body = _PLACEHOLDER.sub(fill, body)
    note = f'<p class="note" dir="auto">{escape(ocr_note)}</p>' if ocr_note else ""
    return f'<article class="doc" dir="{render.document_direction(doc.text)}">{note}{body}</article>'


def more_sheet(t: dict, formats: list[str]) -> str:
    def row(icon, a, b, href):
        return f'<a class="row" href="heocr:{href}" role="button">{ico(icon)}<div><strong>{a}</strong><span>{b}</span></div></a>'

    # On the iPhone, saving is a choice in the share sheet itself ("Save to Files").
    rows = row("word-doc", t["save_word"], t["sh_docx_sub"], "save-docx") if "docx" in formats and not IOS else ""
    if "xlsx" in formats and not IOS:
        rows += row("table-file", t["save_xlsx"], t["save_xlsx_sub"], "save-xlsx")
    if "txt" in formats and not IOS:
        rows += row("text-file", t["save_txt"], t["save_txt_sub"], "save-txt")
    return (f'<section class="sheet" id="more" role="dialog" aria-label="{t["sheet_title"]}">'
            f'<div class="grip"></div><h2>{t["sheet_title"]}</h2>'
            + rows
            + row("diagnostics", t["diag"], t["diag_sub"], "diagnostics")
            + row("back", t["another"], t["another_sub"], "home") + "</section>"
            f'<a class="scrim" href="heocr:dismiss" role="button" aria-label="{t["close"]}"></a>')


def share_sheet(t, formats):
    if IOS:
        return ""  # iOS's own action sheet (ios_device.choose)
    rows = [("share-text", "text-lines", "sh_text", "")]
    for kind, icon in (("txt", "text-file"), ("docx", "word-doc"), ("json", "json")):
        if kind in formats:
            rows.append((f"share-{kind}", icon, f"sh_{kind}", f'<span class="format">.{kind}</span>'))
    content = "".join(
        f'<a class="row" href="heocr:{action}" role="button">{ico(icon)}'
        f'<div><strong>{t[key]}</strong><span>{t[key + "_sub"]}</span></div>{tag}</a>'
        for action, icon, key, tag in rows
    )
    return (f'<section class="sheet" id="share" role="dialog" aria-label="{t["share_t"]}">'
            f'<div class="grip"></div><h2>{t["share_t"]}</h2>{content}'
            f'<p class="share-note">{t["sh_note"]}</p></section>'
            f'<a class="scrim" href="heocr:dismiss" role="button" aria-label="{t["close"]}"></a>')


def ios_toolbar(t, with_image, side):
    def item(action, icon, label, pressed=""):
        return (f'<a href="heocr:{action}" role="button" aria-label="{label}"{pressed}>{bar_icon(icon)}'
                f'<span class="lbl">{label}</span></a>')

    items = item("copy", "copy", t["copy_all"]) + item("share", "share", t["share"])
    if with_image:
        items += item("side", "split", t["side"], f' aria-pressed="{str(side).lower()}"')
    return f'<footer class="ios-toolbar"><div class="items">{items}{item("more", "more", t["more"])}</div></footer>'


def result_actions(t, with_image=False, side=False):
    if IOS:
        return ios_toolbar(t, with_image, side)
    compare = (f'<a class="iconlabel" href="heocr:side" role="button" aria-pressed="{str(side).lower()}">'
               f'{ico("split")}{t["side"]}</a>') if with_image else ""
    return (f'<footer class="actionbar result-actions"><a class="btn" href="heocr:copy" role="button">'
            f'{ico("copy")}{t["copy_all"]}</a><div class="result-tools">'
            f'<a class="iconlabel" href="heocr:share" role="button">{ico("share")}{t["share"]}</a>{compare}'
            f'<a class="iconbtn framed" href="heocr:more" role="button" aria-label="{t["more"]}">{ico("more")}</a>'
            '</div></footer>')


def ocr_caution(t, ocr):
    """Stay outside the selectable document and the lines used for comparison."""
    return f'<p class="unsure-note">{t["ocr_caution"]}</p>' if ocr and not IOS else ""


def check_reason(reason):
    # Use only the record's reason codes. Detail may include document text or diagnostics.
    if reason.startswith(("table_cell_", "table_row_", "table_figure_")):
        return "check_cell"
    if reason in ("number_possibly_missed", "digit_boxes_unsure"):
        return "check_number"
    if reason.startswith("image_region_"):
        return "check_picture"
    return "check_missing"


def check_pages(t, doc):
    """One link per affected page. A page index need not be its position in Compare."""
    if IOS or not getattr(doc, "unread", None):
        return ""
    positions = {page.index: i for i, page in enumerate(result_image.pages_for(doc))}
    reasons = {}
    for part in doc.unread:
        reasons.setdefault(part.page, []).append(part)
    items = []
    for index, parts in reasons.items():
        if index is None:
            items.append(t["check_scan" if positions else "check_original"])
            continue
        why = " ".join(dict.fromkeys(t[check_reason(part.reason)] for part in parts))
        if index in positions:
            if any(not part.bbox for part in parts):
                why += " " + t["check_scan"]
            label = t["check_page"].format(page=index + 1)
            items.append(f'{why}<a class="btn secondary block" role="button" href="heocr:side?page={positions[index]}">{label}</a>')
        else:
            items.append(t["check_on_page"].format(page=index + 1) + " · " + why + " " + t["check_original"])
    rows = [f'<div class="unsure-note">{item}</div>' for item in items]
    if len(rows) > 3:
        return f'{rows[0]}<details><summary>{t["check_more"]}</summary>{"".join(rows[1:])}</details>'
    return "".join(rows)


def result(t, d, lang, doc, name, pages, ocr, formats, annotations, model=None, automatic=False):
    chips = []
    if pages:
        chips.append(t["pages_1"] if pages == 1 else t["pages_n"].format(n=pages))
    if model:
        chips.append(escape(model) + (f' · {t["automatic_used"]}' if automatic else ""))
    if ocr:
        chips.append("OCR")
    chips_html = "".join(f'<span class="chip">{c}</span>' for c in chips)
    article = document(doc, d, None, annotations)
    note = f'<p class="unsure-note">{t["unsure_note"]}</p>' if annotations.marks else ""
    return html(lang, appbar_back(t, file_name(name), file=True, settings=True) + f'''
<main class="screen result">
<div class="chips">{chips_html}</div>
{check_pages(t, doc)}{ocr_caution(t, ocr)}{note}{article}
</main>
{result_actions(t, bool(result_image.pages_for(doc)))}{share_sheet(t, formats)}{more_sheet(t, formats)}''', zoom=True, body_class="has-toolbar" if IOS else "")


def box_style(box):
    x, y, width, height = box
    return f"left:{x:.4f}%;top:{y:.4f}%;width:{width:.4f}%;height:{height:.4f}%"


def unsure_sheet(t, mark, index, picture, can_compare):
    crop = (f'<figure class="unsure-crop"><img alt="{t["side_source"]}" src="{picture[0]}">'
            f'<span class="line-box active" style="{box_style(picture[1])}"></span></figure>') if picture else ""
    link = (f'<a class="btn" href="heocr:side?mark={index}" role="button">{t["show_in_img"]}</a>'
            if can_compare else "")
    return (f'<section class="sheet open" id="explanation" role="dialog" aria-label="{t["why_t"]}">'
            f'<div class="grip"></div><h2>{t["why_t"]}</h2><div class="why">{crop}'
            f'<p>{t["read_as"]} <strong><bdi>{escape(mark.text)}</bdi></strong></p>'
            f'<p>{t[mark.reason]} {t["why_check"] if picture else ""}</p><div class="why-actions">{link}'
            f'<a class="btn secondary" href="heocr:dismiss" role="button">{t["got_it"]}</a></div></div></section>'
            f'<a class="scrim" href="heocr:dismiss" role="button" aria-label="{t["close"]}"></a>')


def side(t, lang, name, formats, pages, page, image, lines, selected, unread=()):
    ocr = getattr(page, "route", None) == "ocr"
    position = pages.index(page) if page in pages else 0
    pager = []
    for delta, label, icon in ((-1, "side_prev", "back"), (1, "side_next", "next-page")):
        if 0 <= position + delta < len(pages):
            pager.append(f'<a class="iconbtn" href="heocr:side?page={position + delta}" role="button" '
                         f'aria-label="{t[label]}">{ico(icon)}</a>')
        else:
            pager.append("")
    count = t["side_page"].format(page=page.index + 1, total=max(p.index for p in pages) + 1)
    header = (f'<header class="appbar"><a class="iconbtn" href="heocr:back" role="button" '
              f'aria-label="{t["back"]}">{ico("back")}</a><span class="title fname"><bdi>{file_name(name)}</bdi></span>'
              f'<div class="pager">{pager[0]}<bdi>{count}</bdi>{pager[1]}</div></header>')
    if IOS:
        header = ios_nav(ios_back(t, "back"), f"<bdi>{escape(name)}</bdi>",
                         f'<div class="pager">{pager[0]}<bdi>{count}</bdi>{pager[1]}</div>')
    boxes = "".join(f'<span class="line-box" data-line="{index}" style="{box_style(line.box)}"></span>'
                    for index, line in enumerate(lines) if line.box)
    warning = ""
    if unread and not IOS:
        # Missing text has no matching line. Never outline the nearest line in its place.
        parts = [part for part in unread if part.page == page.index]
        regions = [result_image.box_on_page(part.bbox, page) for part in parts] if image else []
        for box in dict.fromkeys(regions):
            if box:
                boxes += (f'<span class="unread-box" aria-hidden="true" style="{box_style(box)};'
                          'position:absolute;pointer-events:none;outline:3px dashed #b53a00;box-shadow:0 0 0 4px white"></span>')
        hints = []
        if any(regions):
            hints.append(t["check_box"])
        if None in regions or (not parts and any(part.page is None for part in unread)):
            hints.append(t["check_scan"])
        if hints:
            warning = f'<p class="unsure-note">{" ".join(hints)}</p>'
    rows = "".join(f'<p dir="auto" class="side-line" data-line="{index}">{escape(line.text)}</p>'
                   for index, line in enumerate(lines))
    source = (f'<div id="page-image" style="aspect-ratio:{image.width}/{image.height}">'
              f'<img alt="{t["side_source"]}" src="{result_image.image_uri(image)}">{boxes}</div>'
              if image else f'<p class="side-unavailable">{t["side_unavailable"]}</p>')
    return html(lang, header + f'''
<main class="side-view" data-selected="{selected}">
<section id="image-pane" aria-label="{t["side_source"]}">{source}</section>
<div id="split-control" role="separator" tabindex="0" aria-label="{t["side_split"]}"
     aria-valuemin="20" aria-valuemax="75" aria-valuenow="44"></div>
<section id="text-pane" tabindex="0" aria-label="{t["side_text"]}">{warning}{ocr_caution(t, ocr)}{rows}</section>
</main>{result_actions(t, True, side=True)}{share_sheet(t, formats)}{more_sheet(t, formats)}''', body_class="side-screen has-toolbar" if IOS else "side-screen")


def toast(text: str, sub: str = "", low: bool = False, action: tuple[str, str] | None = None) -> str:
    """A confirmation (8.10), inserted into the page from outside and removed after 4 seconds (8 with an
    action). ``action`` is (label, app address), e.g. Open for the saved file."""
    small = f'<small dir="auto">{sub}</small>' if sub else ""
    cls = "toast low" if low else "toast"
    link = f'<a href="heocr:{action[1]}" role="button">{action[0]}</a>' if action else ""
    return f'<div class="{cls}" role="status" id="toast">{ico("check")}<div>{text}{small}</div>{link}</div>'


def desktop_copy(d: dict, lang: str, key: str) -> str:
    """Render shared desktop copy and mark any English fallback for the web view."""
    if key in d:
        return escape(d[key])
    return f'<span lang="en" dir="ltr">{escape(i18n.text(lang, key))}</span>'


# Problem states (8.11): engine kind -> (strings, icon, primary, secondary).
def problem(t, d, lang, kind, photo=False, body=None, *, file=None, picture=None, image=False, doc=None):
    home_action = ("home", "back", t["home_btn"])
    pick_file = ("open", "open-file", t["uf_a"])
    pick_picture = ("gallery", "image-file", t["nt_s"])
    retake = ("photo", "camera", t["retake_one"]) if photo else pick_picture
    if kind == "needs_converter":
        title, text, icon = t["p2_t"], t["p2_b"], "word-doc"
        hint, primary, secondary = t["p2_h"], ("open", "open-file", t["p2_a"]), home_action
    elif kind == "partial":
        title, text, icon = t["p4_t"], body, "warning"
        hint = t["p4_h"] if IOS else ("" if getattr(doc, "unread", None) else t["check_original"])
        primary = ("next", "text-file", t["p4_a"])
        secondary = ("retry", "retry", t["p4_s"])
    elif kind == "empty":
        title, icon = t["nt_t"], "camera" if image or photo else "text-file"
        text = t["nt_b"] if image or photo else desktop_copy(d, lang, "empty")
        hint = t["nt_h"] if image or photo else ""
        primary = ("photo", "camera", t["nt_a"]) if image or photo else pick_file
        secondary = pick_picture if image or photo else home_action
    elif kind in ("dark", "blurred"):
        if kind == "dark":
            title, text, hint, icon = t["dk_t"], t["dk_body"], t["dk_tip"], "sun-low"
        else:
            title, text, hint, icon = t["bl_t"], t["bl_body"], t["bl_hint"], "blur"
        primary, secondary = retake, ("read-anyway", "text-file", t["dk_s"])
    else:
        title, text, icon = t["uf_t"], (body if body else t["uf_b"]), "warning"
        hint, primary, secondary = t["uf_h"], pick_file, home_action

    def button(entry, secondary=False):
        action, name, label = entry
        css = "btn secondary block" if secondary else "btn block"
        return f'<a class="{css}" href="heocr:{action}" role="button">{ico(name)}{label}</a>'

    shot = (f'<img class="problem-photo" src="{picture}" alt="{t["photo_hint"]}">' if picture
            else f'<div class="mark">{ico(icon)}</div>')
    card = file_card(*file) if file and kind in ("unreadable", "unsupported", "error", "needs_converter") else ""
    tip = (f'<aside class="photo-tip">{ico("lightbulb")}<div><strong>{t["dk_tip_t"]}</strong><p>{hint}</p></div></aside>'
           if hint and kind in ("dark", "blurred") else f'<p class="hint">{hint}</p>' if hint else "")
    return html(lang, appbar_home(t) + f'''
<main class="screen problem">
{shot}<h2 role="alert">{title}</h2>{f'<p>{text}</p>' if text else ''}{card}{tip}{check_pages(t, doc) if kind == "partial" else ""}
<div class="stack">{button(primary)}{button(secondary, secondary=True)}</div>
</main>''')



MODEL_DOIS = ("10.5281/zenodo.24372349", "10.5281/zenodo.24372352")


def about(t: dict, lang: str, versions: dict[str, str], back: str = "home") -> str:
    """7 About: privacy, accuracy, the versions and licences of this build, help."""
    def lic(a, b, sub=""):
        s = f"<span>{sub}</span>" if sub else ""
        return f'<div class="row"><div><strong>{a}</strong>{s}</div><span class="end"><bdi dir="ltr">{b}</bdi></span></div>'

    items = "".join(f"<li>{x}</li>" for x in t["what_items"])
    policy_url = "https://heocr.org/privacy" if lang == "he" else "https://heocr.org/en/privacy"
    report_url = report.PAGE["he" if lang == "he" else "en"]
    policy_label = "מדיניות הפרטיות" if lang == "he" else "Privacy policy"
    dois = " · ".join(f'<bdi dir="ltr">{x}</bdi>' for x in MODEL_DOIS)
    kv = (f'<dt>{t["v_app"]}</dt><dd><bdi dir="ltr">{escape(versions["app"])}</bdi></dd>'
          f'<dt><bdi dir="ltr">heocr</bdi></dt><dd><bdi dir="ltr">{escape(versions["heocr"])}</bdi></dd>'
          f'<dt><bdi dir="ltr">Tesseract</bdi></dt><dd><bdi dir="ltr">{escape(versions["tesseract"])}</bdi></dd>')
    return html(lang, appbar_back(t, t["about"], about=False, back=back) + f'''
<main class="screen">
<div class="band"><h1><span class="bb">{t["about_title"]}</span></h1><p class="lede">{t["about_body"]}</p></div>
<p class="sectionhead">{t["privacy_h"]}</p>
<div class="fact" style="border: 0; padding: 0">{ico("private")}<p>{t["privacy"]}</p></div>
<a class="row" href="{policy_url}">{ico("external")}<div><strong>{policy_label}</strong></div></a>
<p class="sectionhead">{t["accuracy_h"]}</p>
<p>{t["accuracy"]}</p>
<p class="sectionhead">{t["version_h"]}</p>
<dl class="kv">{kv}</dl>
<p class="sectionhead">{t["licences_h"]}</p>
<div class="rows">
{lic('<bdi dir="ltr">heocr</bdi>', "Apache-2.0")}
{lic('<bdi dir="ltr">Tesseract OCR</bdi>', "Apache-2.0")}
{lic(t["lic_models"], "Apache-2.0", t["lic_models_sub"] + "<br>" + dois)}
{lic(t["lic_fonts"], "OFL 1.1", '<bdi dir="ltr">Noto Sans Hebrew, JetBrains Mono</bdi>')}
<a class="row" href="heocr:licences" role="button"><div><strong>{t["lic_all"]}</strong></div>{ico("chevron", "sm")}</a>
</div>
<p class="sectionhead">{t["report"]}</p>
<p>{t["report_what"]}</p>
<div class="rows">
<a id="report-problem" class="row" href="{report_url}">{ico("external")}<div><strong>{t["report_page"]}</strong><span>{t["site_sub"]}</span></div></a>
<a class="row" href="heocr:report" role="button">{ico("external")}<div><strong>{t["report_mail"]}</strong></div></a>
</div>
<p class="sectionhead">{t["help_h"]}</p>
<div class="rows">
<a class="row" href="https://heocr.org">{ico("external")}<div><strong><bdi dir="ltr">heocr.org</bdi></strong><span>{t["site_sub"]}</span></div></a>
<a id="copy-technical-details" class="row" href="heocr:diagnostics" role="button">{ico("diagnostics")}<div><strong>{t["diag"]}</strong><span>{t["diag_sub"]}</span></div></a>
</div>
<details class="what"><summary>{t["what"]}</summary><ul>{items}</ul><p>{t["what_not"]}</p></details>
</main>''')


def licences(t: dict, lang: str, markdown: str) -> str:
    """The full licence list (THIRD_PARTY_LICENSES.md), in the document style: headings, lists, text."""
    out, para, items = [], [], []

    def flush():
        if para:
            out.append(f'<p dir="ltr">{" ".join(para)}</p>')
            para.clear()
        if items:
            out.append('<ul dir="ltr">' + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in markdown.splitlines():
        line = escape(raw.strip())
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"`([^`]+)`", r"<code>\1</code>", line)
        if not line or line.startswith("|---") or line.startswith("| ---"):
            flush()
        elif m := re.match(r"(#{1,4}) (.*)", line):
            flush()
            level = min(len(m.group(1)) + 1, 4)
            out.append(f'<h{level} dir="ltr">{m.group(2)}</h{level}>')
        elif m := re.match(r"[-*] (.*)", line):
            if para:
                flush()
            items.append(m.group(1))
        else:
            if items:
                flush()
            para.append(line.replace("|", " "))
    flush()
    return html(lang, appbar_back(t, t["lic_all"], about=False, back="about") + f'<main class="screen result"><article class="doc" dir="ltr">{"".join(out)}</article></main>', zoom=True)


def settings(t, lang, choices, model_files, free, saved_size, can_set_locale):
    from heocr_mobile.preferences import KINDS, LANGS

    def radio(action, value, title, hint, checked, enabled=True):
        element = "a" if enabled else "div"
        attrs = f' href="heocr:{action}?value={value}"' if enabled else ' aria-disabled="true"'
        return (f'<{element} class="choice"{attrs} role="radio" aria-checked="{str(checked).lower()}">'
                f'<span class="radio" aria-hidden="true"></span><div><strong>{title}</strong>'
                f'<span>{hint}</span></div></{element}>')

    names = dict(zip(KINDS, (title for title, _ in t["kinds"])))
    names.update({
        "heb": t["model_heb"], "eng": t["model_eng"],
        "photo_detector": t["model_photo_detector"], "photo_orientation": t["model_photo_orientation"],
        "handwriting": t["model_handwriting"],
    })
    available = {key for key, _ in model_files}
    bilingual = choices.language == "heb+eng"
    kinds = "".join(
        radio("set-kind", key, title, hint if key in available or key == "auto" else t["model_missing"],
              choices.kind == key, not bilingual and (key in available or key == "auto"))
        for key, (title, hint) in zip(KINDS, t["kinds"])
    )
    languages = "".join(
        radio("set-reading-language", key, title, hint, choices.language == key)
        for key, (title, hint) in zip(LANGS, t["langs"])
    )
    handwriting = ""
    if "handwriting" in available:
        off = radio("set-handwriting", "off", t["handwriting_off"], t["handwriting_off_hint"], not choices.handwriting)
        can_try_first = choices.can_try_handwriting_first()
        first = can_try_first and choices.handwriting and choices.handwriting_auto_line
        on = radio("set-handwriting", "on", t["handwriting_on"], t["handwriting_on_hint"],
                   choices.handwriting and not first)
        auto = ""
        if can_try_first:
            auto = radio("set-handwriting", "auto", t["handwriting_auto"], t["handwriting_auto_hint"], first)
        handwriting = (f'<section role="radiogroup" aria-labelledby="handwriting-label">'
                       f'<h2 class="sectionhead" id="handwriting-label">{t["model_handwriting"]}</h2>'
                       f'{group(off + on + auto)}</section>')
    models = "".join(
        f'<div class="model"><div><strong>{names[key]}</strong><span>Apache-2.0 · {t["model_bundled"]}</span>'
        f'</div><bdi dir="ltr">{size_text(size)}</bdi></div>' for key, size in model_files
    )
    locale = (f'<a class="row" href="heocr:app-language" role="button"><div><strong>{t["app_lang"]}</strong>'
              f'<span>{t["app_lang_sub"]}</span></div>{ico("chevron")}</a>') if can_set_locale else ""
    summary = t["saved_results_summary"].format(size=f'<bdi dir="ltr">{size_text(saved_size) or "0 KB"}</bdi>')
    mode = f'<p class="muted">{t["stock_mode"]}</p>' if bilingual else ""
    if IOS:
        mode = f'<p class="group-foot">{t["stock_mode"] if bilingual else t["kinds_foot"]}</p>'
    app_rows = (f'<a class="row" href="heocr:saved-readings" role="button"><div><strong>{t["s_saved_results"]}</strong>'
                f'<span>{summary}</span></div>{ico("chevron")}</a>\n'
                f'{locale}<a class="row" id="settings-about" href="heocr:about" role="button"><div><strong>{t["about_row"]}</strong>\n'
                f'<span>{t["about_row_sub"]}</span></div>{ico("chevron")}</a>')
    return html(lang, appbar_back(t, t["settings"], about=False, back="back") + f'''
<main class="screen settings">
<section role="radiogroup" aria-labelledby="kind-label"><h2 class="sectionhead" id="kind-label">{t["s_kind"]}</h2>{group(kinds)}{mode}</section>
<section role="radiogroup" aria-labelledby="language-label"><h2 class="sectionhead" id="language-label">{t["s_lang"]}</h2>{group(languages)}</section>
{handwriting}<section><h2 class="sectionhead">{t["s_models"]}</h2>{group(models)}
<p class="storage">{t["storage"]}<bdi dir="ltr">{size_text(free) or "0 KB"}</bdi></p></section>
<section><h2 class="sectionhead">{t["s_app"]}</h2><div class="{"group" if IOS else "rows"}">
{app_rows}</div></section>
</main>''', body_class="grouped" if IOS else "")


def saved_readings(t, lang, readings, confirm=False):
    cards = []
    for item in readings:
        actions = []
        for part, exists in (("text", item.text), ("photo", item.photo)):
            if exists:
                actions.append(f'<a class="btn quiet" href="heocr:view-saved?value={item.id}-{part}" role="button">'
                               f'{t["saved_" + part]}</a>')
                actions.append(f'<a class="btn quiet" href="heocr:delete-saved?value={item.id}-{part}" role="button">'
                               f'{t["delete_" + part]}</a>')
        cards.append(f'<article class="saved-reading"><h2 dir="auto">{file_name(item.name)}</h2>'
                     f'<div class="stack">{"".join(actions)}</div></article>')
    if confirm:
        controls = (f'<p role="alert">{t["delete_confirm"]}</p><div class="stack">'
                    f'<a class="btn" href="heocr:clear-saved" role="button">{t["delete_all"]}</a>'
                    f'<a class="btn secondary" href="heocr:saved-readings" role="button">{t["cancel"]}</a></div>')
    elif cards:
        controls = f'<a class="btn secondary{" danger" if IOS else ""}" href="heocr:confirm-clear-saved" role="button">{t["delete_all"]}</a>'
    else:
        controls = f'<p>{t["saved_empty"]}</p>'
    return html(lang, appbar_back(t, t["s_saved_results"], about=False, back="back")
                + f'<main class="screen settings">{controls}{"".join(cards) if not confirm else ""}</main>',
                body_class="grouped" if IOS else "")


def saved_reading(t, lang, name, *, text=None, photos=()):
    if text is not None:
        content = f'<p class="saved-text" dir="auto">{escape(text)}</p>'
    elif photos:
        content = "".join(f'<img class="saved-photo" alt="{t["saved_photo"]}{f" {n}/{len(photos)}" if len(photos) > 1 else ""}" src="{photo}">'
                          for n, photo in enumerate(photos, 1))
    else:
        content = f'<p>{t["photo_unavailable"]}</p>'
    return html(lang, appbar_back(t, file_name(name), file=True, about=False, back="back")
                + f'<main class="screen settings">{content}</main>')
