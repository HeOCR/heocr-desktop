"""Load the identifiers used by both iOS targets and the archive tools."""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "ios/identity.json"
BUNDLE_ID = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class Identity:
    team_id: str | None
    bundle_id: str
    share_bundle_id: str
    app_group: str

    def __post_init__(self):
        if self.team_id is not None and not re.fullmatch(r"[A-Z0-9]{10}", self.team_id):
            raise ValueError("team_id must be an Apple Developer Team ID or null")
        if not BUNDLE_ID.fullmatch(self.bundle_id) or not BUNDLE_ID.fullmatch(self.share_bundle_id):
            raise ValueError("Both iOS bundle IDs must use reverse DNS notation")
        if not self.share_bundle_id.startswith(self.bundle_id + "."):
            raise ValueError("The Share extension bundle ID must start with the app bundle ID followed by a dot")
        if not self.app_group.startswith("group.") or not BUNDLE_ID.fullmatch(self.app_group[6:]):
            raise ValueError("app_group must be a reverse DNS identifier prefixed with group.")


def load_identity():
    path = Path(os.environ.get("HEOCR_IOS_CONFIG") or DEFAULT_CONFIG).expanduser()
    return Identity(**json.loads(path.read_text(encoding="utf-8")))
