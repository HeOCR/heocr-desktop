"""Diagnostic only: what the page route's reads returned (status codes and counts, never text)."""
import time

EVENTS = []


def install():
    from heocr import handwriting_page

    cls = handwriting_page.HandwritingPageReader
    if getattr(cls, "_diag", False):
        return
    original = cls.read

    def read(self, doc, image, *, mapped_only=False):
        started = time.monotonic()
        try:
            status, lines = original(self, doc, image, mapped_only=mapped_only)
        except BaseException as exc:  # noqa: BLE001
            EVENTS.append({"read_raised": type(exc).__name__})
            raise
        last = self.last
        EVENTS.append({"status": status, "lines": len(lines), "mapped_only": mapped_only, "rectify": bool(self.config.rectify),
                       "size": list(image.size), "seconds": round(time.monotonic() - started, 1),
                       "load_failed": self.load_failed, "load_error": self.load_error,
                       "detected": getattr(last, "lines_detected", None), "skipped": len(getattr(last, "lines_skipped", []) or []),
                       "failed": len(getattr(last, "lines_failed", []) or []), "unread_time": len(getattr(last, "lines_unread_time", []) or []),
                       "seg_s": round(getattr(last, "seconds_segment", 0) or 0, 1), "read_s": round(getattr(last, "seconds_read", 0) or 0, 1),
                       "rectification": self.rectification})
        return status, lines

    cls.read = read
    cls._diag = True
