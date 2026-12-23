"""A share is handled once: not again when Android restarts the activity with the intent that first opened it."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from heocr_mobile import device

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "android_patch_activity.py"
HISTORY = 0x00100000


def test_an_intent_replayed_from_recents_carries_no_new_document(monkeypatch):
    Intent = SimpleNamespace(ACTION_SEND="SEND", ACTION_VIEW="VIEW", ACTION_SEND_MULTIPLE="SEND_MULTIPLE", EXTRA_STREAM="stream",
                             FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY=HISTORY)
    monkeypatch.setattr(device, "_jclass", lambda _: Intent)

    def intent(flags):
        return SimpleNamespace(getAction=lambda: "SEND", getFlags=lambda: flags, getParcelableExtra=lambda _: "uri")

    assert device.incoming_uris(intent(1)) == ["uri"]
    assert device.incoming_uris(intent(1 | HISTORY)) == []


def test_a_restored_activity_drops_its_old_intent(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("android_patch_activity", SCRIPT)
    patch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(patch)
    activity, manifest = tmp_path / "MainActivity.java", tmp_path / "AndroidManifest.xml"
    activity.write_text("package org.beeware.android;\n\npublic class MainActivity {\n}\n")
    manifest.write_text(f"<manifest>\n    <application>\n{patch.TEMPLATE_PROVIDER}\n{patch.TEMPLATE_CHANGES}\n    </application>\n</manifest>\n")
    for name, value in (("ROOT", tmp_path), ("ACTIVITY", activity), ("MANIFEST", manifest)):
        monkeypatch.setattr(patch, name, value)
    patch.main()
    patch.main()  # safe to run twice
    assert "uiMode|fontScale" in manifest.read_text() and patch.TEMPLATE_CHANGES not in manifest.read_text()
    java = activity.read_text()
    restore = java[java.index("void onRestoreInstanceState(android.os.Bundle state)"):]
    assert "setIntent(new Intent());" in restore[:restore.index("}")]
