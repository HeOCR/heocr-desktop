"""HeOCR desktop: drag a document in, get its Hebrew text and structure out. Offline."""

import os

# Newer ONNX Runtime builds start telemetry at import, before the Windows API call.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

__version__ = "0.4.28"
