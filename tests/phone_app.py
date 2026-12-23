"""The phone app without a phone: HeOCR's own logic, started over a stand-in for Toga and Android."""

import importlib
import sys
from types import ModuleType, SimpleNamespace


class WebView:
    """Records what the app shows and runs."""

    def __init__(self, **_):
        self._impl = SimpleNamespace(native=None)
        self.pages, self.scripts = [], []

    def set_content(self, _url, page):
        self.pages.append(page)

    def evaluate_javascript(self, code, on_result=None):
        self.scripts.append(code)


def start(monkeypatch, tmp_path):
    """HeOCR after its own ``startup()``, on Android, with an empty cache and no saved readings."""
    toga, style = ModuleType("toga"), ModuleType("toga.style")
    toga.App, toga.WebView, toga.style = object, WebView, style
    toga.MainWindow = lambda **_: SimpleNamespace(show=lambda: None)
    style.Pack = lambda **_: None
    monkeypatch.setitem(sys.modules, "toga", toga)
    monkeypatch.setitem(sys.modules, "toga.style", style)
    monkeypatch.delitem(sys.modules, "heocr_mobile.app", raising=False)
    module = importlib.import_module("heocr_mobile.app")
    device = module.device
    for name in ("prepare", "allow_zoom", "keep_awake", "style_system_bars"):
        monkeypatch.setattr(device, name, lambda *_: None)
    monkeypatch.setattr(device, "private_storage", lambda: tmp_path / "private")
    monkeypatch.setattr(device, "language", lambda: "en")
    monkeypatch.setattr(device, "configure_webview", lambda *_: 100)
    monkeypatch.setattr(device, "night", lambda _: False)
    app = module.HeOCR()
    app.formal_name, app.version = "HeOCR", "0"
    app.paths = SimpleNamespace(cache=tmp_path / "cache")
    app.paths.cache.mkdir()
    app._impl = SimpleNamespace(native=SimpleNamespace(getSupportActionBar=lambda: None),
                                _listener=SimpleNamespace())
    app.startup()
    return app, module
