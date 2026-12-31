"""The model menu (docs/plan-models.md): choices, bundled models, what was used, and what Save writes."""

import io
import json
import os
import zipfile
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from heocr_desktop import batch, exports, models

PINS = {
    "files": {
        key: {"name": f"HeOCR {key}", "repo": f"HeOCR/heocr-{key}", "doi": "10.5281/zenodo.1",
              "derived_from": "Rivok Full", "file": f"{key}.traineddata", "heocr_name": models.HEOCR_NAME[key]}
        for key in models.CHOICES if key != models.AUTO
    }
}


@pytest.fixture
def no_models(tmp_path, monkeypatch):
    import heocr.models

    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "models")
    # Whatever the installed heocr bundles (one model before 0.4.14, all four since): the test's folder decides.
    monkeypatch.setattr(heocr.models, "bundled_dir", lambda: tmp_path / "heocr-package")
    # Hide any installed companion packages too.
    monkeypatch.setattr(heocr.models, "companion_dir", lambda package: None, raising=False)
    monkeypatch.delenv("HEOCR_DESKTOP_MODELS", raising=False)
    return tmp_path / "models"


@pytest.fixture
def four_models(no_models):
    no_models.mkdir()
    (no_models / "models.json").write_text(json.dumps(PINS), "utf-8")
    for pin in PINS["files"].values():
        (no_models / f"{pin['heocr_name']}.traineddata").write_bytes(b"weights")
    return no_models


def test_the_menu_is_off_until_all_four_models_ship(no_models, monkeypatch):
    assert not models.enabled() and models.bundled() == {}
    no_models.mkdir()
    (no_models / "models.json").write_text(json.dumps(PINS), "utf-8")
    (no_models / "heocr_phist_measured.traineddata").write_bytes(b"one of four")
    assert not models.enabled()
    monkeypatch.setenv("HEOCR_DESKTOP_MODELS", "1")
    assert models.enabled()


def test_choices_map_to_heocrs_selectors_and_point_its_cache_at_the_bundle(four_models, monkeypatch):
    monkeypatch.delenv("HEOCR_MODELS", raising=False)
    assert models.enabled()
    assert [models.ocr_model(c) for c in models.CHOICES] == [
        "auto", "modern-documents", "modern-literature", "old-print", "pointed"]
    assert os.environ["HEOCR_MODELS"] == str(four_models)
    assert models.normalise("anything else") == models.DEFAULT == models.normalise(None) == "modern"


def test_the_starting_choice_passes_heocrs_own_default(four_models):
    """0.4.14 (lead 12-12): the starting choice reads as a plain ``heocr.extract`` does, so heocr's default may pick
    the old-print, literature or pointed model for a line; the explicit selector is kept for the smoke's comparison."""
    from heocr.api import DEFAULT_MODEL

    assert models.ocr_model(models.DEFAULT) is DEFAULT_MODEL
    assert models.ocr_model(None) is DEFAULT_MODEL
    assert type(models.explicit_ocr_model(models.DEFAULT)) is str
    assert models.explicit_ocr_model(models.DEFAULT) == "modern-documents"


def test_without_the_bundle_heocrs_own_cache_is_left_alone(no_models, monkeypatch):
    monkeypatch.setenv("HEOCR_MODELS", "/somewhere/else")
    assert models.ocr_model("pointed") == "pointed"
    assert os.environ["HEOCR_MODELS"] == "/somewhere/else"


def _doc(record):
    return SimpleNamespace(to_dict=lambda: record)


def test_used_reads_heocrs_route_then_the_components():
    route = {"mode": "auto", "domain": "old-print", "model": "heocr_phist_measured", "reason": "probe"}
    assert models.used(_doc({"options": {"ocr": {"model_route": route}}})) == {
        "model": "heocr_phist_measured", "route_reason": "probe", "domain": "old-print",
        "unavailable": None, "choice": "oldprint"}
    fallback = {"mode": "auto", "domain": "pointed", "model": "heb", "reason": "probe", "unavailable": "heocr_pointed"}
    used = models.used(_doc({"options": {"ocr": {"model_route": fallback}}}))
    assert used["model"] == "heb" and used["unavailable"] == "heocr_pointed" and used["choice"] is None
    record = {"producer": {"components": {"tesseract:heocr_pointed.traineddata": "sha256:x", "tesseract:eng.traineddata": "y"}}}
    assert models.used(_doc(record))["model"] == "heocr_pointed"


def test_the_read_with_line_names_the_version_model_reason_and_any_fallback():
    info = {"model": "heocr_phist_measured", "route_reason": "probe"}
    assert models.read_with_line(info, "0.4.0", "auto") == "Read with HeOCR 0.4.0, model heocr_phist_measured (automatic: probe)."
    assert models.read_with_line(info, "0.4.0", "oldprint") == "Read with HeOCR 0.4.0, model heocr_phist_measured."
    fell = {"model": "heb", "route_reason": "probe", "unavailable": "heocr_pointed"}
    assert models.read_with_line(fell, "0.4.0", "auto") == (
        "Read with HeOCR 0.4.0, model heb (automatic: probe). heocr_pointed was not available, so stock heb read it.")


def _docx() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
        z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>גינה</w:t></w:r></w:p><w:sectPr/></w:body></w:document>')
    return out.getvalue()


def test_markdown_word_and_json_carry_the_line_plain_text_does_not(monkeypatch):
    monkeypatch.setattr(exports, "has_docx", lambda: True)
    original = _docx()
    doc = SimpleNamespace(text="גינה", markdown="# גינה", to_dict=lambda: {"text": "גינה"}, to_docx=lambda: original)
    note = {"line": "Read with HeOCR 0.4.0, model heocr_phist_measured (automatic: <probe> & lexicon).",
            "choice": "auto", "model": "heocr_phist_measured", "route_reason": "<probe> & lexicon"}
    assert exports.export(doc, "txt", note) == exports.export(doc, "txt")
    assert exports.export(doc, "md", note).decode().endswith("\n\n" + note["line"] + "\n")
    record = json.loads(exports.export(doc, "json", note))
    assert record["app"]["model"] == "heocr_phist_measured" and record["app"]["route_reason"] == "<probe> & lexicon"
    assert exports.export(doc, "docx") == original
    saved = exports.export(doc, "docx", note)
    with zipfile.ZipFile(io.BytesIO(saved)) as word, zipfile.ZipFile(io.BytesIO(original)) as base:
        assert word.read("word/document.xml") == base.read("word/document.xml")
        core = ET.fromstring(word.read("docProps/core.xml"))
        assert core.findtext("{http://purl.org/dc/elements/1.1/}description") == note["line"]
        assert b'<Types xmlns=' in word.read("[Content_Types].xml")
        assert b'<Relationships xmlns=' in word.read("_rels/.rels")
        types = ET.fromstring(word.read("[Content_Types].xml"))
        part = types.find("{*}Override[@PartName='/docProps/core.xml']")
        assert part.get("ContentType") == "application/vnd.openxmlformats-package.core-properties+xml"
        rels = ET.fromstring(word.read("_rels/.rels"))
        link = rels.find("{*}Relationship[@Target='docProps/core.xml']")
        assert link.get("Type") == "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
    with zipfile.ZipFile(io.BytesIO(exports._docx_with_line(saved, "Another note"))) as word:
        assert word.namelist().count("docProps/core.xml") == 1
        core = ET.fromstring(word.read("docProps/core.xml"))
        assert core.findtext("{*}description") == note["line"] + "\nAnother note"


def test_the_folder_report_lists_each_files_model():
    items = [{"name": "a.pdf", "kind": "ok", "unread": 0, "pages": 1, "model": "heocr_phist_measured", "route_reason": "probe"},
             {"name": "b.png", "kind": "ok", "unread": 0, "pages": 1, "model": "heocr_pointed", "route_reason": None}]
    report = batch._report_bytes(items, 2, False, "en").decode("utf-8-sig")
    assert '- "a.pdf": heocr_phist_measured (probe)' in report and '- "b.png": heocr_pointed' in report
    without = batch._report_bytes([{**i, "model": None} for i in items], 2, False, "en").decode("utf-8-sig")
    assert "heocr_phist_measured" not in without


def test_smoke_accepts_heocr_fallback_only_for_readers_not_shipped():
    from heocr_desktop.smoke import line_reader_problem

    pointed = SimpleNamespace(name="heocr_lines_pointed", sha256="p" * 64)
    printed = SimpleNamespace(name="heocr_lines_print", sha256="q" * 64)
    shipped = {"heocr_lines_print": printed}
    fallback = {"line_reader:heocr_lines_print": "sha256:" + "q" * 64, "line_reader:heocr-reader-print-v1.1": "sha256:" + "q" * 64}
    assert line_reader_problem(pointed, fallback, ["heocr_lines_pointed"], shipped)[1] is None
    assert line_reader_problem(pointed, fallback, [], shipped)[1] == "missing pinned line reader heocr_lines_pointed"
    assert "not a shipped pinned reader" in line_reader_problem(
        pointed, {"line_reader:heocr_lines_print": "sha256:" + "x" * 64}, ["heocr_lines_pointed"], shipped)[1]
    assert "does not ship" in line_reader_problem(
        pointed, {"line_reader:heocr_lines_pointed": "sha256:" + "p" * 64}, ["heocr_lines_pointed"], shipped)[1]
    assert line_reader_problem(pointed, {}, ["heocr_lines_pointed"], shipped)[1] == "no line reader in place of heocr_lines_pointed"
    assert line_reader_problem(printed, fallback, ["heocr_lines_pointed"], shipped) == ("sha256:" + "q" * 64, None)
    assert line_reader_problem(pointed, {"line_reader:heocr-reader-pointed-v1.0": "sha256:" + "p" * 64},
                               ["heocr_lines_pointed"], shipped)[1].endswith("['heocr-reader-pointed-v1.0']")
