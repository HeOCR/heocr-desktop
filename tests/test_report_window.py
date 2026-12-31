"""Exercise real buttons in an offscreen Mac web view. Never open a URL or write the system clipboard."""

import sys
import time

import pytest

from heocr_desktop import app, i18n, report

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Native Mac WebKit")


@pytest.fixture
def page(monkeypatch):
    from AppKit import NSApplication, NSApplicationActivationPolicyProhibited
    from Foundation import NSDate, NSMakeRect, NSRunLoop
    from WebKit import WKWebView, WKWebViewConfiguration, WKWebsiteDataStore

    def wait(condition):
        deadline = time.monotonic() + 15
        while not condition():
            assert time.monotonic() < deadline, "WebKit timeout"
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.02))

    def js(script):
        result = []
        web.evaluateJavaScript_completionHandler_(script, lambda value, error: result.append((value, error)))
        wait(lambda: result)
        value, error = result[0]
        assert error is None, error
        return value

    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyProhibited)
    config = WKWebViewConfiguration.new()
    config.setWebsiteDataStore_(WKWebsiteDataStore.nonPersistentDataStore())
    web = WKWebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, 720, 520), config)
    assert web.window() is None
    monkeypatch.setattr(app, "app_version", lambda: "1.2.3")
    monkeypatch.setattr(report, "system", lambda: "Example OS 12")
    web.loadHTMLString_baseURL_(app.page_html("he"), None)
    wait(lambda: not web.isLoading())
    js("""
        const el = id => document.getElementById(id);
        const copied = [], opened = [];
        window.pywebview = {api: {
          report_problem: async how => { opened.push(how); return true; },
          third_party: async () => "", set_language: () => {}
        }};
        Object.defineProperty(navigator, "clipboard", {value: {writeText: async text => copied.push(text)}});
        document.execCommand = () => { throw Error("Unexpected clipboard access"); };
        void 0;
    """)
    return js


def test_handwriting_guidance_and_one_caution_across_views(page):
    assert page("document.querySelector('.lede').textContent.includes('כתב יד')")
    page("""
        function reading(routes) {
          heocr.started({name: 'note.jpg'});
          pywebview.api.result = async () => ({
            kind: 'ok', routes, pages: 1, seconds: 1, ocr_available: true,
            html: '<p>שלום</p>', text: 'שלום', markdown: 'שלום'
          });
          heocr.finished({kind: 'ok'});
        }
        reading({ocr: 1});
    """)
    for view in ("formatted", "text", "markdown"):
        page(f"""document.querySelector('[data-view="{view}"]').click()""")
        assert page("el('ocr-caution').getClientRects().length && el('ocr-caution').textContent.includes('כתב יד')")
        assert page(f"el('doc-{view}').textContent") == "שלום"
    page("el('lang').click()")
    assert page("el('ocr-caution').textContent.includes('handwriting')")
    page("reading({text_layer: 1})")
    assert page("el('ocr-caution').hidden")


def test_report_buttons_and_accepted_but_blank_mail_handoff(page):
    page("heocr.action('report')")
    assert page("el('report').open && !el('about').open && opened.length === 0")
    assert page("el('report-address').textContent") == report.EMAIL
    assert page("el('report-text').textContent") == report.draft("he", "1.2.3")[1]
    page("el('report-alternative').open = true; el('report-copy-address').click()")
    page("el('report-copy-text').click()")
    assert list(page("copied")) == [report.EMAIL, report.draft("he", "1.2.3")[1]]
    assert page("el('report-status').textContent") == i18n.STRINGS["he"]["copied"]
    page("el('report-mail').click()")
    assert page("el('report-status').textContent") == i18n.STRINGS["he"]["report_hint"]
    page("el('report-gmail').click(); el('report-page').click()")
    assert list(page("opened")) == ["mail", "gmail", "page"]
    assert page("el('report').open")
    page("pywebview.api.report_problem = async () => false; el('report-mail').click()")
    assert page("el('report-status').textContent") == i18n.STRINGS["he"]["report_hint"]
    page("el('report-gmail').click()")
    assert page("el('report-status').textContent") == i18n.STRINGS["he"]["report_gmail_failed"]


def test_find_text_on_either_keyboard_layout_without_moving_or_changing_the_reading(page):
    page("""
        const original = "גַּן גן גן־ירק";
        pywebview.api.result = async () => ({
          kind: "ok", routes: {ocr: 1}, pages: 12, seconds: 1, ocr_available: true,
          html: '<div class="page-break" data-n="1">1</div><p class="block">' + original + '</p>' +
            '<p class="block">עוד שורה</p>'.repeat(60) + '<div class="page-break" data-n="2">2</div>' +
            '<table><tr><td>גָן</td></tr></table>', text: original, markdown: original
        });
        heocr.started({name: "דף.pdf"});
        heocr.finished({kind: "ok"});
        function key(name, options = {}) {
          document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, ...options}));
        }
        function find(value) {
          el("find-query").value = value;
          el("find-query").dispatchEvent(new Event("input"));
        }
    """)
    page("""
        el("reader").scrollTop = 220;
        const before = el("reader").scrollTop;
        const html = document.querySelector(".block").innerHTML;
        key("כ", {code: "KeyF", metaKey: true});
    """)
    assert page('document.activeElement === el("find-query") && before > 0')
    page('find("גן")')
    assert page('el("find-count").textContent') == "1 מתוך 4"
    assert page('document.querySelector("mark").textContent') == "גַּן"
    page('key("Enter", {shiftKey: true})')
    assert page('el("find-count").textContent') == "4 מתוך 4"
    assert page('document.querySelector("td mark").textContent') == "גָן"
    assert page('document.querySelector("#index [aria-current]").textContent') == "2"
    page('el("find-next").click(); key("Enter"); el("find-prev").click(); el("lang").click()')
    assert page('el("find-count").textContent') == "1 of 4"
    page('find("גָּן")')
    assert page('el("find-count").textContent') == "1 of 4"
    page('find("גן־ירק")')
    assert page('el("find-count").textContent') == "1 of 1"
    page('find("<img>")')
    assert page('el("find-next").disabled && !document.querySelector("mark,img")')
    page('find("גן"); el("copy").click(); key("Escape")')
    assert page('copied[0] === original && document.querySelector(".block").innerHTML === html')
    assert page('el("find-bar").hidden && el("reader").scrollTop === before')
    page('heocr.action("text"); heocr.action("find"); find("גן")')
    assert page('el("find-count").textContent') == "1 of 3"
    page('heocr.action("close")')
    assert page('el("find-query").value === "" && !document.querySelector("mark")')


def test_from_about_after_switching_language_with_clipboard_denied(page):
    page("""
        el('lang').click(); el('about-open').click(); el('report-open').click();
        navigator.clipboard.writeText = async () => { throw Error("Denied"); };
        document.execCommand = command => {
          const area = el("report").querySelector("textarea[readonly]");
          copied.push(area.value.slice(area.selectionStart, area.selectionEnd));
          return command === "copy";
        };
        void 0;
    """)
    assert page("el('about').open && el('report').open && opened.length === 0")
    page("el('report-alternative').open = true; el('report-copy-address').click()")
    page("el('report-copy-text').click()")
    assert list(page("copied")) == [report.EMAIL, report.draft("en", "1.2.3")[1].replace("\r\n", "\n")]
    assert page("el('report-status').textContent") == i18n.STRINGS["en"]["copied"]
    page("document.execCommand = () => false; el('report-copy-text').click()")
    assert page("el('report-status').textContent") == i18n.STRINGS["en"]["report_copy_failed"]
    page("el('report-close').click()")
    assert page("el('about').open && !el('report').open")


def test_send_only_on_press_no_double_send_and_keep_text_on_failure(page):
    page("""
        const attempts = [];
        let finish;
        pywebview.api.send_report = (text, email) => new Promise(resolve => {
          attempts.push([text, email]); finish = resolve;
        });
        heocr.action('report');
        el('report-message').value = 'מונה חסר';
        el('report-message').dispatchEvent(new Event('input'));
        el('report-email').value = 'reader@example.org';
        void 0;
    """)
    assert page("attempts.length === 0 && !el('report-alternative').open")
    page("el('report-send').click(); el('report-send').click()")
    assert page("attempts.length === 1 && el('report-send').disabled")
    assert list(page("attempts[0]")) == ["מונה חסר", "reader@example.org"]
    page("finish(null)")
    assert page("el('report-alternative').open && !el('report-send').disabled")
    assert page("el('report-email').value") == "reader@example.org"
    assert page("el('report-message').value") == "מונה חסר"
    page("el('report-copy-text').click()")
    assert page("copied[0].startsWith('מונה חסר') && !copied[0].includes('@')")
    page("el('report-send').click(); finish('123456789ABC')")
    assert page("attempts.length === 2 && el('report-form').hidden && !el('report-message').value")
    assert "123456789ABC" in page("el('report-result').textContent")


@pytest.mark.parametrize("language", ["he", "en"])
def test_file_extension_follows_hebrew_stem_without_changing_the_name(page, language):
    if language == "en":
        page("el('lang').click()")
    page("heocr.started({name: 'מכתב 12.pdf'})")
    assert page("el('work-name').textContent") == "מכתב 12.pdf"
    # Measure the rendered positions, including in the English interface.
    assert page("""(() => {
        const name = el('work-name'), suffix = document.createRange();
        suffix.selectNodeContents(name.lastChild);
        return suffix.getBoundingClientRect().left >= name.firstChild.getBoundingClientRect().right - 1;
    })()""")
    page("heocr.batchFile({name: 'נספח', index: 2, total: 3})")
    assert page("el('work-name').textContent === 'נספח' && el('work-name').dir === 'auto'")
    page("heocr.finished({kind: 'cancelled'})")


@pytest.mark.parametrize("language", ["he", "en"])
def test_excel_options_follow_keyboard_and_window_language(page, language):
    if language == "en":
        page("el('lang').click()")
    page("""
        const saves = [];
        pywebview.api.save = async (...args) => {saves.push(args); return null;};
        pywebview.api.result = async () => ({
            kind: 'ok', routes: {ocr: 1}, pages: 1, seconds: 1, ocr_available: true,
            html: '<p>Garden</p>', text: 'Garden', markdown: 'Garden',
            formats: ['docx','xlsx','txt'], excel_page_text: true
        });
        const key = (key, shiftKey = false) => document.activeElement.dispatchEvent(
            new KeyboardEvent('keydown', {key, shiftKey, cancelable: true, bubbles: true}));
        heocr.started({name: 'sample.pdf'});
        heocr.finished({kind: 'ok'});
    """)
    page("heocr.action('saveAs'); key('ArrowDown'); document.activeElement.click()")
    assert page("el('excel-options').open && document.activeElement === el('excel-context')")
    assert page("el('excel-context').checked && !saves.length")
    assert page("el('excel-hint').textContent") == i18n.text(language, "excel_hint")
    assert page("el('excel-options').scrollWidth <= el('excel-options').clientWidth")
    page("key('Tab', true)")
    assert page("document.activeElement.value === 'cancel'")
    page("key('Tab'); el('excel-context').click(); key('Tab')")
    assert page("document.activeElement.value === 'save' && !el('excel-context').checked")
    page("document.activeElement.click()")
    assert page("JSON.stringify(saves)") == '[["xlsx",false]]'
    assert page("document.activeElement === el('save')")
    page("heocr.action('saveAs'); key('ArrowDown'); document.activeElement.click()")
    assert page("el('excel-context').checked")
    page("heocr.action('save'); key('Enter')")
    assert page("JSON.stringify(saves)") == '[["xlsx",false],["xlsx",true]]'
    page("heocr.action('saveAs'); key('ArrowDown'); document.activeElement.click(); key('Tab',true); document.activeElement.click()")
    assert page("!el('excel-options').open && saves.length === 2")
