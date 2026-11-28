"""The model menu (docs/plan-models.md): choices, bundled models, what was used, and what Save writes."""

import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from heocr_desktop import batch, exports, models

PINS = {
    "files": {
        key: {"name": f"HeOCR {key}", "repo": f"HeOCR/heocr-{key}", "doi": "10.5281/zenodo.1",
              "derived_from": "Rivok Full", "file": f"{models.OCR_MODEL[key]}.traineddata"}
        for key in models.CHOICES if key != models.AUTO
    }
}


@pytest.fixture
def no_models(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "models")
    monkeypatch.delenv("HEOCR_DESKTOP_MODELS", raising=False)
    return tmp_path / "models"


@pytest.fixture
def four_models(no_models):
    no_models.mkdir()
    (no_models / "models.json").write_text(json.dumps(PINS), "utf-8")
    for pin in PINS["files"].values():
        (no_models / pin["file"]).write_bytes(b"weights")
    return no_models


def test_the_menu_is_off_until_all_four_models_ship(no_models, monkeypatch):
    assert not models.enabled() and models.bundled() == {}
    no_models.mkdir()
    (no_models / "models.json").write_text(json.dumps(PINS), "utf-8")
    (no_models / "phist_v2.traineddata").write_bytes(b"one of four")
    assert not models.enabled()
    monkeypatch.setenv("HEOCR_DESKTOP_MODELS", "1")
    assert models.enabled()


def test_choices_map_to_heocr_values_and_bundled_paths(four_models):
    assert models.enabled()
    assert models.ocr_model("auto") == "auto"
    assert models.ocr_model("oldprint") == str(four_models / "phist_v2.traineddata")
    assert models.normalise("anything else") == models.AUTO == models.normalise(None)


def test_a_manual_choice_without_bundled_file_uses_heocrs_name(no_models):
    assert models.ocr_model("pointed") == "heocr_pointed"


def test_used_reads_the_record_fields_then_the_components():
    doc = SimpleNamespace(model="/x/models/phist_v2.traineddata", route_reason="old_print_probe", to_dict=dict)
    assert models.used(doc) == {"model": "phist_v2", "route_reason": "old_print_probe", "choice": "oldprint"}
    record = {"producer": {"components": {"tesseract:heocr_pointed.traineddata": "sha256:x", "tesseract:eng.traineddata": "y"}}}
    doc = SimpleNamespace(to_dict=lambda: record)
    assert models.used(doc) == {"model": "heocr_pointed", "route_reason": None, "choice": "pointed"}


def test_the_read_with_line_names_the_version_model_and_automatic_reason():
    info = {"model": "phist_v2", "route_reason": "old_print_probe"}
    assert models.read_with_line(info, "0.4.0", "auto") == "Read with HeOCR 0.4.0, model phist_v2 (automatic: old_print_probe)."
    assert models.read_with_line(info, "0.4.0", "oldprint") == "Read with HeOCR 0.4.0, model phist_v2."


def _docx() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>גינה</w:t></w:r></w:p><w:sectPr/></w:body></w:document>')
    return out.getvalue()


def test_markdown_word_and_json_carry_the_line_plain_text_does_not(monkeypatch):
    monkeypatch.setattr(exports, "has_docx", lambda: True)
    doc = SimpleNamespace(text="גינה", markdown="# גינה", to_dict=lambda: {"text": "גינה"}, to_docx=_docx)
    note = {"line": "Read with HeOCR 0.4.0, model phist_v2 (automatic: <probe> & lexicon).",
            "choice": "auto", "model": "phist_v2", "route_reason": "<probe> & lexicon"}
    assert exports.export(doc, "txt", note) == exports.export(doc, "txt")
    assert exports.export(doc, "md", note).decode().endswith("\n\n" + note["line"] + "\n")
    record = json.loads(exports.export(doc, "json", note))
    assert record["app"]["model"] == "phist_v2" and record["app"]["route_reason"] == "<probe> & lexicon"
    xml = zipfile.ZipFile(io.BytesIO(exports.export(doc, "docx", note))).read("word/document.xml").decode()
    assert "automatic: &lt;probe&gt; &amp; lexicon" in xml
    assert xml.index("lexicon") < xml.index("<w:sectPr")  # inside the body, before the section properties
    assert exports.export(doc, "docx") == _docx()  # without the menu, heocr's file as it is


def test_the_folder_report_lists_each_files_model():
    items = [{"name": "a.pdf", "kind": "ok", "unread": 0, "pages": 1, "model": "phist_v2", "route_reason": "old_print_probe"},
             {"name": "b.png", "kind": "ok", "unread": 0, "pages": 1, "model": "heocr_pointed", "route_reason": None}]
    report = batch._report_bytes(items, 2, False, "en").decode("utf-8-sig")
    assert '- "a.pdf": phist_v2 (old_print_probe)' in report and '- "b.png": heocr_pointed' in report
    without = batch._report_bytes([{**i, "model": None} for i in items], 2, False, "en").decode("utf-8-sig")
    assert "phist_v2" not in without
