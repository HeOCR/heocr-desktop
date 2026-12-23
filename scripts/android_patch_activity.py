#!/usr/bin/env python3
"""After ``briefcase create android``: adapt Briefcase's generated Android project.

- **A document shared while HeOCR is open reaches Python.** The activity runs as ``singleTask``
  (pyproject.toml), so Android hands a new share or "Open with" to the running activity through
  ``onNewIntent``. Briefcase's MainActivity does not forward that, and ``getIntent()`` keeps the launch
  intent. The override keeps the newest intent; the app reads it when its window regains focus
  (``heocr_mobile.app.HeOCR.on_focus``).
- **A document is read once.** When Android restarts the activity after it had closed the app in the background, and
  the user returns from Recents, ``getIntent()`` is again the intent that first opened it. The document was
  read then, and the permission to open it may be gone, so ``onRestoreInstanceState`` drops that intent. It runs
  before ``onNewIntent``, so a new share is kept.
- **System Back reaches Python** (design/android/SPEC.md, section 3.5). Toga has no Back hook on
  Android; ``onBackPressed`` asks ``heocr_mobile.back.pressed()`` first, and does Android's own Back
  (leave the app) only when the app did not handle it.

- **Camera and file share use the installed package's FileProvider**. Briefcase uses the
  distribution's hyphenated ID in the provider authority, while Toga's camera and Android's
  package manager use the installed ID with underscores.

    python scripts/android_patch_activity.py

- **The theme, the text size and split screen do not restart the app.** Android would build the activity again at Home,
  and a reading or its result would be gone from the screen. The activity takes these changes itself
  (``heocr_mobile.app.HeOCR.configuration_changed``).

Register the app's private CameraX activity in the generated manifest.

Safe to run twice: it changes nothing once the override is there.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTIVITY = ROOT / "build" / "heocr_mobile" / "android" / "gradle" / "app" / "src" / "main" / "java" / "org" / "beeware" / "android" / "MainActivity.java"
MANIFEST = ACTIVITY.parents[4] / "AndroidManifest.xml"
TEMPLATE_PROVIDER = 'android:authorities="io.github.heocr.heocr-mobile.fileprovider"'
PACKAGE_PROVIDER = 'android:authorities="${applicationId}.fileprovider"'
CAMERA_NAME = "io.github.heocr.camera.ScanActivity"
CAMERA = f'''        <activity
            android:name="{CAMERA_NAME}"
            android:exported="false"
            android:screenOrientation="portrait"
            android:theme="@style/Theme.AppCompat.NoActionBar" />
'''
TEMPLATE_CHANGES = 'android:configChanges="orientation|screenSize|screenLayout|keyboardHidden"'
CHANGES = ('android:configChanges="orientation|screenSize|smallestScreenSize|screenLayout|keyboard|keyboardHidden'
           '|navigation|uiMode|fontScale|density"')
MARK = "// HeOCR: keep the newest intent"
BACK_MARK = "// HeOCR: System Back goes to Python first"
OVERRIDE = f"""
    {MARK} (a share or "Open with" while the app is open), for Python to read.
    @Override
    protected void onNewIntent(Intent intent) {{
        super.onNewIntent(intent);
        setIntent(intent);
    }}

    // Restarted by Android: the first launch's document was read then. Runs before onNewIntent.
    @Override
    protected void onRestoreInstanceState(android.os.Bundle state) {{
        super.onRestoreInstanceState(state);
        setIntent(new Intent());
    }}

    {BACK_MARK}: close the sheet, or go to the previous screen, before leaving the app.
    @Override
    public void onBackPressed() {{
        boolean handled = false;
        try {{
            handled = com.chaquo.python.Python.getInstance().getModule("heocr_mobile.back").callAttr("pressed").toBoolean();
        }} catch (Exception e) {{
            android.util.Log.w("HeOCR", "Back: " + e);
        }}
        if (!handled) {{
            super.onBackPressed();
        }}
    }}
"""


def main() -> None:
    original_manifest = MANIFEST.read_text("utf-8")
    manifest = original_manifest
    if manifest.count(TEMPLATE_PROVIDER) == 1 and PACKAGE_PROVIDER not in manifest:
        manifest = manifest.replace(TEMPLATE_PROVIDER, PACKAGE_PROVIDER)
    elif manifest.count(PACKAGE_PROVIDER) != 1:
        sys.exit("Review the template's FileProvider authority before patching")
    if manifest.count(TEMPLATE_CHANGES) == 1:
        manifest = manifest.replace(TEMPLATE_CHANGES, CHANGES)
    elif manifest.count(CHANGES) != 1:
        sys.exit("Review the template's configChanges before patching")
    if CAMERA_NAME not in manifest:
        if manifest.count("    </application>") != 1:
            sys.exit("Review the template's application element before adding the camera")
        manifest = manifest.replace("    </application>", CAMERA + "    </application>")
    if manifest != original_manifest:
        MANIFEST.write_text(manifest, "utf-8")
        print("patched:", MANIFEST.relative_to(ROOT))
    source = ACTIVITY.read_text("utf-8")
    if MARK in source:
        print("already patched:", ACTIVITY.relative_to(ROOT))
        return
    for method in ("void onNewIntent(", "void onRestoreInstanceState(", "void onBackPressed("):
        if method in source:
            sys.exit(f"MainActivity already defines {method.split()[1]}; review the template before patching")
    if "import android.content.Intent;" not in source:
        source = source.replace("package org.beeware.android;", "package org.beeware.android;\n\nimport android.content.Intent;", 1)
    end = source.rstrip().rfind("}")
    ACTIVITY.write_text(source[:end] + OVERRIDE + source[end:], "utf-8")
    print("patched:", ACTIVITY.relative_to(ROOT))


if __name__ == "__main__":
    main()
