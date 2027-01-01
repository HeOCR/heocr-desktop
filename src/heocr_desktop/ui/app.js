(function () {
  "use strict";
  var BOOT = window.HEOCR_BOOT || { language: "he", strings: { he: {} } };
  var lang = BOOT.language in BOOT.strings ? BOOT.language : "he";
  var modelSize = null;
  var current = null; // the last result
  var view = "formatted";
  var zoom = 10;
  var working = false;
  var readingStarted;
  var elapsedTimer;
  var progress = null;
  var batchPosition = null;
  var batchResult = null;
  var choosingFolder = false;
  var currentMessage;
  var readingId = 0;
  var indexRows = [];
  var activeIndexRow = null;
  document.body.classList.add(BOOT.platform === "darwin" ? "mac" : "win");

  function $(id) { return document.getElementById(id); }
  function textLanguage(key) {
    return (BOOT.strings[lang] || {})[key] === undefined ? "en" : lang;
  }
  function t(key, vars) {
    var s = (BOOT.strings[textLanguage(key)] || {})[key];
    if (s === undefined) s = key;
    if (vars) Object.keys(vars).forEach(function (k) { s = s.split("{" + k + "}").join(String(vars[k])); });
    return s;
  }
  function setText(el, key, vars) {
    var value = key ? t(key, vars) : "";
    if (el.textContent !== value) el.textContent = value;
    var language = key ? textLanguage(key) : "";
    if (el.lang !== language) {
      if (language) el.lang = language;
      else el.removeAttribute("lang");
    }
  }
  function api() { return (window.pywebview && window.pywebview.api) || null; }

  function labelModelOffer() {
    setText($("model-question"), modelSize ? "model_question" : "model_local", { mb: modelSize });
    setText($("model-download"), modelSize ? "model_download" : "model_apply");
  }

  function applyLanguage() {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "he" ? "rtl" : "ltr";
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      var key = el.getAttribute("data-i18n");
      var n = el.getAttribute("data-n");
      setText(el, key, n !== null ? { n: n } : null);
    });
    document.querySelectorAll("[data-label]").forEach(function (el) {
      el.setAttribute("aria-label", t(el.dataset.label));
    });
    if (modelSize !== null) labelModelOffer();
    if (working) showProgress(progress);
    if (currentMessage) localizeMessage();
    if (batchResult) localizeBatch();
    setShortcutTitles();
    if (!$("find-bar").hidden) findStatus();
    fillModelOptions();
    $("about-version").textContent = t("version", { v: BOOT.version, h: BOOT.heocr, t: BOOT.tesseract });
    if (current) {
      showChips(current);
      indexRows.forEach(function (row) {
        if (row.pageLabel) row.label.textContent = row.target.textContent;
      });
    }
  }

  function show(name) {
    if (name !== "result") closeFind();
    setSaveMenu(false);
    hideToast();
    ["start", "reading", "result", "message", "batch"].forEach(function (v) {
      document.body.classList.toggle("is-" + v, v === name);
    });
  }

  var toastTimer;
  function hideToast() {
    clearTimeout(toastTimer);
    if ($("toast").contains(document.activeElement) && current) $("save").focus();
    document.body.classList.remove("toast-on");
  }

  // Isolate the stem so the dot and extension follow even a Hebrew name ending in digits.
  // Keep the actual name intact for selection and for the file-type badge.
  function fileName(node, value) {
    var dot = value.lastIndexOf(".");
    if (dot <= 0 || dot === value.length - 1) {
      node.dir = "auto";
      node.textContent = value;
      return;
    }
    var stem = document.createElement("bdi");
    stem.textContent = value.slice(0, dot);
    node.dir = "ltr";
    node.replaceChildren(stem, value.slice(dot));
  }

  function toast(text, saved) {
    hideToast();
    $("toast-label").textContent = text;
    fileName($("toast-name"), saved ? saved.name : "");
    $("toast-name").parentElement.hidden = !saved;
    var reveal = $("toast-reveal");
    reveal.hidden = !(saved && saved.reveal);
    reveal.onclick = reveal.hidden ? null : function () {
      if (api()) api().reveal_saved(saved.reveal);
      hideToast();
    };
    document.body.classList.add("toast-on");
    toastTimer = setTimeout(hideToast, reveal.hidden ? 4000 : 8000);
  }

  function chip(text) {
    var el = document.createElement("span");
    el.className = "chip";
    el.textContent = text;
    return el;
  }

  // The model menu (docs/plan-models.md): Automatic or one of the four, shown only when the app
  // ships the models (BOOT.model_menu). The choice is not remembered between launches.
  var MODEL_MENU = BOOT.model_menu || [];

  function fillModelOptions() {
    if (!MODEL_MENU.length) return;
    var pick = $("model-select");
    var keep = pick.value || BOOT.model_default || "modern";
    pick.textContent = "";
    MODEL_MENU.forEach(function (key) {
      var option = document.createElement("option");
      option.value = key;
      option.textContent = t("model_" + key);
      pick.appendChild(option);
    });
    pick.value = keep;
    var again = $("again-select");
    again.textContent = "";
    var first = document.createElement("option");
    first.value = "";
    first.textContent = t("read_again_with");
    again.appendChild(first);
    MODEL_MENU.forEach(function (key) {
      var option = document.createElement("option");
      option.value = key;
      option.textContent = t("model_" + key);
      again.appendChild(option);
    });
    $("model-pick").hidden = false;
  }

  function modelChip(r) {
    if (!r.chose) return null;
    var label = t("model_" + r.chose);
    if (r.chose === "auto") label += ": " + (r.model_choice ? t("model_" + r.model_choice) : (r.model || "?"));
    var el = chip(label);
    if (r.route_reason) el.title = r.route_reason;
    return el;
  }

  function showChips(r) {
    var box = $("chips");
    box.textContent = "";
    if (r.pages) box.appendChild(chip(r.pages === 1 ? t("page") : t("pages", { n: r.pages })));
    var routeBox = $("routes");
    routeBox.textContent = "";
    var routes = r.routes || {};
    var names = { text_layer: "route_text_layer", ocr: "route_ocr", none: "route_none" };
    var shown = false;
    Object.keys(routes).forEach(function (k) {
      var label = names[k] ? t(names[k]) : k;
      // The page count only when there is more than one page: "OCR (12)".
      routeBox.appendChild(chip(label + (r.pages > 1 ? " (" + routes[k] + ")" : "")));
      shown = true;
    });
    if (!shown) {
      var sources = r.sources || {};
      var office = Object.keys(sources).some(function (s) { return s !== "ocr"; });
      if (office) routeBox.appendChild(chip(t("route_office")));
      if (sources.ocr) routeBox.appendChild(chip(t("route_ocr")));
    }
    box.appendChild(chip(t("seconds", { s: r.seconds })));
    var used = modelChip(r);
    if (used) routeBox.appendChild(used);
    $("again-select").hidden = !(MODEL_MENU.length && r.chose);
    $("how").hidden = !routeBox.childElementCount;
    var notes = $("notes");
    notes.textContent = "";
    function note(text) {
      var notice = document.createElement("div");
      notice.className = "notice";
      var body = document.createElement("p");
      body.append(text);
      notice.appendChild(body);
      return notes.appendChild(notice);
    }
    if (!r.ocr_available) note(t("no_ocr"));
    (r.notes || []).forEach(function (n) { note(t("note_" + n)); });
    if (r.unread) {
      var partial = note(t(r.unread === 1 ? "unread_1" : "unread_n", { n: r.unread }));
      addChecks(partial, r.checks, $("work-name").textContent);
    }
    notes.hidden = !notes.childElementCount;
  }

  function addChecks(parent, groups, name) {
    if (!groups || !groups.length) return;
    var list = document.createElement("ul");
    list.className = "checks";
    list.tabIndex = 0;
    list.setAttribute("aria-label", t("check_list") + " · " + name);
    groups.forEach(function (group) {
      var row = document.createElement("li");
      var why = Array.from(new Set(group.parts.map(function (part) { return t(part.key); }))).join(" ");
      if (group.token) {
        var button = document.createElement("button");
        button.className = "linkbtn";
        setText(button, "check_page", group);
        button.setAttribute("aria-haspopup", "dialog");
        button.onclick = function () { compare(group, name); };
        row.append(button, " ");
        if (group.parts.some(function (part) { return !part.box; })) why += " " + t("check_scan");
        button.setAttribute("aria-label", button.textContent + " · " + name + " · " + why);
      } else {
        if (group.page) row.append(t("check_on_page", group) + " · ");
        why += " " + t("check_original");
      }
      row.append(why);
      list.appendChild(row);
    });
    parent.appendChild(list);
  }

  var request = 0;
  async function compare(group, name) {
    var id = ++request;
    var dialog = $("compare"), scan = $("scan"), hint = $("compare-hint");
    var file = document.createElement("bdi");
    fileName(file, name);
    $("compare-title").replaceChildren(t("check_on_page", group) + " · ", file);
    setText(hint, "check_loading");
    $("comparison").hidden = true;
    dialog.showModal();
    var page;
    try { page = await api().preview(group.token); } catch (_) { page = null; }
    if (id !== request || !dialog.open) return;
    if (!page) { setText(hint, "check_failed"); return; }
    var picture = document.createElement("img");
    picture.alt = t("check_on_page", group);
    scan.replaceChildren(picture);
    var regions = group.parts.filter(function (part) { return part.box; });
    regions.forEach(function (part, index) {
      var box = part.box, mark = document.createElement("span");
      ["left", "top", "width", "height"].forEach(function (key, i) { mark.style[key] = box[i] + "%"; });
      mark.tabIndex = 0;
      mark.setAttribute("role", "img");
      mark.setAttribute("aria-label", t("check_region", {
        n: index + 1, page: group.page, x: Math.round(box[0]), y: Math.round(box[1])
      }) + " " + t(part.key));
      scan.appendChild(mark);
    });
    var hints = [];
    if (regions.length) hints.push(t("check_box"));
    if (regions.length < group.parts.length) hints.push(t("check_scan"));
    hint.textContent = hints.join(" ");
    $("page-text").textContent = page.text || t("check_empty");
    $("comparison").hidden = false;
    $("page-text").scrollTop = $("scan-pane").scrollTop = 0;
    picture.onload = function () {
      if (id === request && dialog.open && regions.length) {
        scan.querySelector("span").scrollIntoView({block: "nearest"});
      }
    };
    picture.src = page.image;
  }

  function setIndexCurrent(row) {
    if (row === activeIndexRow) return;
    if (activeIndexRow) activeIndexRow.button.removeAttribute("aria-current");
    activeIndexRow = row;
    if (row) row.button.setAttribute("aria-current", "true");
  }

  function updateIndexCurrent() {
    if ($("index").hidden || !indexRows.length) return;
    var reader = $("reader");
    var bounds = reader.getBoundingClientRect();
    var cutoff = bounds.top + 36;
    // A centred hit can be on a different page than the top line of the viewport.
    if (activeHit) {
      var rect = activeHit.getBoundingClientRect();
      if (rect.bottom >= bounds.top && rect.top <= bounds.bottom) cutoff = rect.top;
    }
    // Rows are in document order, so a scroll needs only a few position lookups.
    var low = 0;
    var high = indexRows.length;
    while (low < high) {
      var mid = Math.floor((low + high) / 2);
      if (indexRows[mid].target.getBoundingClientRect().top <= cutoff) low = mid + 1;
      else high = mid;
    }
    setIndexCurrent(indexRows[Math.max(0, low - 1)]);
  }

  function buildIndex() {
    var index = $("index");
    index.textContent = "";
    indexRows = [];
    activeIndexRow = null;
    var doc = $("doc-formatted");
    var sections = [];
    var section = { headings: [] };
    Array.prototype.forEach.call(doc.children, function (node) {
      if (node.classList.contains("page-break")) {
        if (section.page || section.headings.length) sections.push(section);
        section = { page: node, headings: [] };
      } else if (/^H[1-6]$/.test(node.tagName) && node.textContent.trim()) {
        section.headings.push(node);
      }
    });
    sections.push(section);
    if (sections.length === 1 && !section.headings.length) return;

    var label = document.createElement("div");
    label.className = "lab";
    label.dataset.i18n = "index";
    index.appendChild(label);
    function addRow(target, heading, number, sub) {
      var button = document.createElement("button");
      button.type = "button";
      if (sub) button.className = "sub";
      if (number) {
        var num = document.createElement("span");
        num.className = "num";
        num.textContent = number;
        button.appendChild(num);
      }
      var caption = document.createElement("span");
      caption.dir = "auto";
      caption.textContent = heading ? heading.textContent : target.textContent;
      button.appendChild(caption);
      var row = { target: target, button: button, label: caption, pageLabel: !heading };
      button.addEventListener("click", function () {
        var reader = $("reader");
        reader.scrollTop += target.getBoundingClientRect().top - reader.getBoundingClientRect().top - 22;
        setIndexCurrent(row);
      });
      indexRows.push(row);
      index.appendChild(button);
    }
    sections.forEach(function (part) {
      var headings = part.headings;
      if (part.page) addRow(part.page, headings[0], headings.length ? part.page.dataset.n : "", false);
      headings.slice(part.page ? 1 : 0).forEach(function (heading) {
        addRow(heading, heading, "", Boolean(part.page));
      });
    });
  }

  // Find in the active view. Never include page labels, notices or the hidden views.
  var hits = [], hit = -1, origin = 0, activeHit = null, restoreHit = null;
  function unmark() {
    if (restoreHit) restoreHit();
    restoreHit = activeHit = null;
  }

  function closeFind() {
    if ($("find-bar").hidden) return;
    unmark();
    hits = [];
    $("find-query").value = "";
    $("find-bar").hidden = true;
    $("find").setAttribute("aria-expanded", "false");
    $("reader").scrollTop = origin;
    updateIndexCurrent();
    $("find").focus({ preventScroll: true });
  }

  function openFind() {
    if (!current) return;
    if ($("find-bar").hidden) {
      origin = $("reader").scrollTop;
      $("find-bar").hidden = false;
      $("find").setAttribute("aria-expanded", "true");
      findText();
    }
    $("find-query").focus();
    $("find-query").select();
  }

  function findStatus() {
    $("find-prev").disabled = $("find-next").disabled = !hits.length;
    $("find-count").textContent = hits.length ? t("find_count", { i: hit + 1, n: hits.length }) :
      ($("find-query").value.trim() ? t("find_none") : "");
  }

  function moveHit(step) {
    unmark();
    if (hits.length) {
      hit = (hit + step + hits.length) % hits.length;
      var match = hits[hit], node = match.node;
      var mark = document.createElement("mark");
      mark.textContent = node.data.slice(match.start, match.end);
      var tail = node.splitText(match.end);
      node.deleteData(match.start, match.end - match.start);
      tail.before(mark);
      restoreHit = function () {
        node.appendData(mark.textContent + tail.data);
        mark.remove();
        tail.remove();
      };
      activeHit = mark;
      mark.scrollIntoView({ block: "center", inline: "nearest" });
    } else {
      $("reader").scrollTop = origin;
    }
    updateIndexCurrent();
    findStatus();
  }

  // Keep punctuation such as maqaf. Offsets include trailing combining marks
  // so a highlight never separates a vowel from its base letter.
  var points = /[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7]/g;
  function findText() {
    unmark();
    hits = [];
    hit = 0;
    var query = $("find-query").value.trim().replace(points, "").toLowerCase();
    if (query) {
      var walker = document.createTreeWalker($("doc-" + view), NodeFilter.SHOW_TEXT);
      for (var node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.parentElement.closest("[data-i18n]")) continue;
        var plain = node.data.replace(points, "").toLowerCase();
        var pos = plain.indexOf(query);
        if (pos < 0) continue;
        var offsets = [];
        if (plain.length !== node.length) {
          for (var i = 0; i < node.length; i++) {
            var folded = node.data[i].replace(points, "").toLowerCase();
            for (var j = 0; j < folded.length; j++) offsets.push(i);
          }
          offsets.push(node.length);
        }
        for (; pos >= 0; pos = plain.indexOf(query, pos + query.length)) {
          hits.push({ node: node, start: offsets.length ? offsets[pos] : pos,
            end: offsets.length ? offsets[pos + query.length] : pos + query.length });
        }
      }
    }
    moveHit(0);
  }

  function setView(name) {
    closeFind();
    view = name;
    document.querySelectorAll("[data-view]").forEach(function (b) {
      b.setAttribute("aria-selected", String(b.dataset.view === name));
    });
    $("doc-formatted").hidden = name !== "formatted";
    $("doc-text").hidden = name !== "text";
    $("doc-markdown").hidden = name !== "markdown";
    $("reader").scrollTop = 0;
    var hasIndex = name === "formatted" && indexRows.length > 0;
    $("index").hidden = !hasIndex;
    $("result-split").classList.toggle("has-index", hasIndex);
    if (hasIndex) setIndexCurrent(indexRows[0]);
  }

  function render(r) {
    current = r;
    fileName($("result-name"), $("work-name").textContent);
    ["doc-formatted", "doc-text", "doc-markdown"].forEach(function (id) { $(id).dir = r.direction || "auto"; });
    $("doc-formatted").innerHTML = r.html; // built by Python from the record, every text escaped
    $("ocr-caution").hidden = !(r.ocr_blocks || (r.routes && r.routes.ocr) || (r.sources && r.sources.ocr));
    $("doc-text").textContent = r.text;
    $("doc-markdown").textContent = r.markdown;
    // Save offers what the installed heocr can write: Word first when it can.
    var formats = r.formats || ["txt", "md", "json"];
    document.querySelectorAll("[data-save]").forEach(function (b) { b.hidden = formats.indexOf(b.getAttribute("data-save")) < 0; });
    buildIndex();
    applyLanguage(); // fills the page and section labels inside the document
    show("result");
    setView("formatted");
  }

  var messages = {
    needs_converter: { title: "m_unsupported_t", mark: "converter", body: "needs_converter" },
    unsupported: { title: "unsupported_title", mark: "warning", body: "unsupported", hint: "drop_hint" },
    unreadable: { title: "m_damaged_t", mark: "warning", body: "unreadable" },
    batch_read_error: { title: "batch_read_error", mark: "warning" },
    error: { title: "m_damaged_t", mark: "warning", body: "error" },
    empty: { title: "m_empty_t", mark: "image", body: "empty", hint: "m_empty_hint" },
    cancelled: { title: "m_cancelled_t", mark: "stopped", body: "nothing_saved", retry: true }
  };

  function localizeMessage() {
    var state = currentMessage.state;
    var progress = currentMessage.progress;
    setText($("message-title"), state.title);
    setText($("message-text"), progress ? "m_cancelled_b" : state.body, progress);
    $("message-text").hidden = !progress && !state.body;
    $("message-hint").textContent = state.hint ? t(state.hint) : "";
  }

  function message(kind, stopped, hint) {
    current = null;
    var state = messages[kind] || messages.unreadable;
    if (hint) state = Object.assign({}, state, { body: hint });
    currentMessage = { state: state, progress: stopped && stopped.total && stopped.done > 0 ? stopped : null };
    fileName($("message-name"), $("work-name").textContent);
    document.querySelectorAll("[data-message-mark]").forEach(function (icon) {
      icon.toggleAttribute("hidden", icon.dataset.messageMark !== state.mark);
    });
    $("message-hint").hidden = !state.hint;
    $("message-retry").hidden = !state.retry;
    $("message-again").classList.toggle("primary", !state.retry);
    localizeMessage();
    show("message");
    $("message-title").focus();
  }

  function localizeBatch() {
    var result = batchResult;
    var title = result.cancelled ? "m_cancelled_t" : "batch_done";
    setText($("batch-title"), title);
    setText($("batch-summary"), result.total ? "batch_saved" : "batch_empty", result);
    $("batch-name").textContent = result.name;
    $("batch-directory").hidden = !result.directory;
    $("batch-directory").firstElementChild.textContent = result.directory || "";
    $("batch-report-error").hidden = !result.report_error;
    $("batch-reveal").hidden = !result.reveal;
    var list = $("batch-items");
    list.replaceChildren();
    list.hidden = !result.items.length;
    result.items.forEach(function (item) {
      var row = document.createElement("li");
      var name = document.createElement("bdi");
      fileName(name, item.name);
      row.appendChild(name);
      var detail = document.createElement("small");
      if (item.output) {
        var output = document.createElement("bdi");
        fileName(output, item.output);
        detail.appendChild(output);
        if (item.unread) {
          detail.append(" · " + t(item.unread === 1 ? "unread_1" : "unread_n", { n: item.unread }));
        }
      } else {
        var state = messages[item.kind] || messages.error;
        var key = item.kind === "batch_write_error" ? "batch_write_error" : (item.hint || state.body || state.title);
        detail.dir = "auto";
        setText(detail, key);
      }
      row.appendChild(detail);
      addChecks(row, item.checks, item.name);
      list.appendChild(row);
    });
  }

  function showElapsed() {
    var seconds = Math.floor((Date.now() - readingStarted) / 1000);
    $("work-elapsed").textContent = Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }

  function showProgress(p) {
    var status = "reading";
    var total = p && p.total > 0 ? p.total : 0;
    if (p && p.stage === "pages") status = total ? "page_of" : "page_n_progress";
    if (p && p.stage === "finishing") status = "finishing";
    var label = t(status, p && { done: total ? Math.min(p.done + 1, total) : p.done + 1, total: total });
    if ($("work-status").textContent !== label) $("work-status").textContent = label;
    $("work-batch").hidden = !batchPosition;
    setText($("work-batch"), batchPosition ? "batch_file" : null, batchPosition);
    var type = $("work-name").textContent.match(/\.([^.]+)$/);
    var meta = type ? type[1].toUpperCase() : "";
    if (total) meta += (meta ? " · " : "") + (total === 1 ? t("page") : t("pages", { n: total }));
    $("work-meta").textContent = meta;
    // Fit long PDFs into one row while preserving individual segments for short readings.
    var count = Math.min(total || 1, 60);
    var done = status === "finishing" ? count : total ? Math.floor(p.done * count / total) : 0;
    // Inside the page: the step, and the lines read when heocr counts them. heocr may go over a page several times, a
    // quick pass and then a slow one: each count has its own bar, so the bar always says what the count says.
    var step = p && p.stage === "pages" && p.step ? p.step : null;
    var lines = step && p.lines > 0 ? p.lines : 0;
    $("work-step").hidden = !step;
    $("step-name").textContent = step ? t("step_" + step) : "";
    $("step-lines").textContent = lines ? t("line_of", { line: Math.min(p.line + 1, lines), lines: lines }) : "";
    var share = lines ? Math.min(p.line / lines, 1) : 0;
    if (lines) label += ", " + $("step-lines").textContent;
    var meter = $("meter");
    if (total) {
      meter.setAttribute("aria-valuemin", "0");
      meter.setAttribute("aria-valuemax", String(total));
      meter.setAttribute("aria-valuenow", String(p.done));
      meter.setAttribute("aria-valuetext", label);
    } else {
      ["aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-valuetext"].forEach(function (attr) {
        meter.removeAttribute(attr);
      });
    }
    while (meter.childElementCount > count) meter.lastElementChild.remove();
    while (meter.childElementCount < count) meter.appendChild(document.createElement("i"));
    Array.prototype.forEach.call(meter.children, function (segment, i) {
      var now = i === Math.min(done, count - 1);
      // One segment stands for several pages in a long PDF: only its own share of the page is filled. Without a count it pulses.
      var filled = now && lines && status !== "finishing";
      segment.className = i < done ? "done" : filled ? "now lines" : now ? "now" : "";
      if (filled) {
        var within = total > count ? p.done * count / total - done + share * count / total : share;
        segment.style.setProperty("--read", (100 * within).toFixed(1) + "%");
      }
    });
  }

  // -- called by Python ------------------------------------------------------------------
  window.heocr = {
    installerReady: function () {
      if ($("automatic-install").checked && $("update-check").checked) toast(t("installer_ready"));
    },
    modelOffer: function (info) {
      modelSize = info.mb;
      labelModelOffer();
      $("model-offer").hidden = !$("update-check").checked || $("model-policy").value === "off";
    },
    modelsReady: function () {
      $("model-offer").hidden = true;
      $("model-rollback").hidden = false;
      $("model-restart").hidden = false;
      toast(t("model_restart"));
    },
    updateAvailable: function (info) {
      $("update-version").textContent = info.version;
      $("update").hidden = !$("update-check").checked;
    },
    started: function (p) {
      if ($("compare").open) $("compare").close();
      readingId++;
      working = true;
      current = null;
      currentMessage = null;
      batchResult = null;
      batchPosition = null;
      progress = null;
      fileName($("work-name"), p.name);
      readingStarted = Date.now();
      clearInterval(elapsedTimer);
      elapsedTimer = setInterval(showElapsed, 1000);
      showElapsed();
      showProgress(null);
      show("reading");
      $("cancel").focus();
    },
    batchFile: function (p) {
      batchPosition = p;
      fileName($("work-name"), p.name);
      progress = null;
      showProgress(null);
    },
    progress: function (p) {
      if (!working) return;
      progress = p;
      showProgress(p);
    },
    finished: function (p) {
      working = false;
      clearInterval(elapsedTimer);
      if (p.kind === "batch") {
        batchResult = p;
        localizeBatch();
        show("batch");
        $("batch-title").focus();
        return;
      }
      if (p.kind !== "ok") { message(p.kind, p.kind === "cancelled" ? p : null, p.hint); return; }
      var finishedId = readingId;
      api().result().then(function (result) {
        if (readingId === finishedId && result.kind === "ok") render(result);
      });
    },
    dropFailed: function () { if (!working) message("unreadable"); }
  };

  // -- user actions ----------------------------------------------------------------------
  async function copyText(text, dialog) {
    var copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (_) {
      // Local web views may deny the Clipboard API. Outside a modal the page is inert,
      // so the temporary selection must live inside the active dialog.
      var focus = document.activeElement;
      var area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      (dialog || document.body).appendChild(area);
      try {
        area.select();
        copied = document.execCommand("copy");
      } catch (_) {
        copied = false;
      } finally {
        area.remove();
        focus.focus({ preventScroll: true });
      }
    }
    if (dialog) $("report-status").textContent = t(copied ? "copied" : "report_copy_failed");
    else if (copied) toast(t("copied"));
  }

  function availableFormats() {
    return Array.from($("save-menu").querySelectorAll("[data-save]:not([hidden])"));
  }

  function setSaveMenu(open, returnFocus) {
    document.body.classList.toggle("menu-open", open);
    $("save").setAttribute("aria-expanded", String(open));
    if (open) {
      var first = availableFormats()[0];
      if (first) first.focus();
    } else if (returnFocus) {
      $("save").focus();
    }
  }

  function closeFile() {
    if (working || (!current && !currentMessage && !batchResult)) return;
    current = null;
    currentMessage = null;
    batchResult = null;
    show("start");
    $("open").focus();
  }

  function openFile() {
    if (!working && api()) api().open_file();
  }

  function openFolder() {
    if (working || choosingFolder || !api()) return;
    choosingFolder = true;
    api().open_folder().then(function (name) {
      if (!name || working) return;
      var dialog = $("batch-confirm");
      dialog.returnValue = "";
      $("batch-confirm-name").textContent = name;
      dialog.showModal();
    }).finally(function () { choosingFolder = false; });
  }

  function saveFile(format) {
    if (!current || !api()) return;
    var result = current;
    api().save(format).then(function (saved) {
      if (saved && current === result) toast(t("saved"), saved);
    });
  }

  function copyAll() {
    if (current) copyText(view === "markdown" ? current.markdown : current.text);
  }

  function selectAll() {
    var selection = window.getSelection();
    var range = document.createRange();
    var doc = $("doc-" + view);
    $("reader").focus({ preventScroll: true });
    range.selectNodeContents(doc);
    selection.removeAllRanges();
    selection.addRange(range);
  }

  function openAbout() {
    var dialog = $("about");
    if (dialog.open) return;
    var pre = $("third-party");
    if (!pre.textContent && api()) api().third_party().then(function (s) { pre.textContent = s; });
    dialog.showModal();
    document.body.classList.add("about-open");
  }

  function setZoom(tenths) {
    if (!current) return;
    zoom = Math.max(8, Math.min(20, tenths));
    $("reader").style.setProperty("--doc-zoom", String(zoom / 10));
    $("zoom-value").textContent = zoom * 10 + "%";
    $("zoom-out").disabled = zoom === 8;
    $("zoom-in").disabled = zoom === 20;
    updateIndexCurrent();
  }

  function openProjectLink(link) {
    if (api()) api().open_project_link(link);
  }

  var sendingReport = false;
  function openReport() {
    if ($("report-form").hidden && !$("report-result").dataset.unseen) {
      $("report-form").hidden = false;
      $("report-alternative").hidden = false;
      $("report-result").textContent = "";
    }
    delete $("report-result").dataset.unseen;
    $("report-details").textContent = t("report_details", BOOT.report_details);
    $("report-address").textContent = BOOT.report_address;
    $("report-text").textContent = BOOT.report_text[lang];
    $("report-status").textContent = "";
    $("report-send").disabled = sendingReport || !$("report-message").value.trim();
    $("report").showModal();
  }

  async function sendReport(event) {
    event.preventDefault();
    var message = $("report-message"), email = $("report-email"), send = $("report-send");
    if (sendingReport || $("report-form").hidden || !message.value.trim()) return;
    sendingReport = true;
    send.disabled = message.readOnly = email.readOnly = true;
    send.textContent = t("report_sending");
    var result = $("report-result");
    result.textContent = "";
    var number;
    try {
      number = await api().send_report(message.value, email.value);
    } catch (_) {
      // No automatic retries: the response could have been lost after storage.
    } finally {
      sendingReport = false;
      send.disabled = message.readOnly = email.readOnly = false;
      send.textContent = t("report_send");
    }
    if (number) {
      $("report-form").reset();
      $("report-form").hidden = $("report-alternative").hidden = true;
      $("report-alternative").open = false;
      result.textContent = t("report_sent", { number: "\u2066" + number + "\u2069" });
      if ($("report").open) $("report-close").focus();
      else result.dataset.unseen = "1";
    } else {
      result.textContent = t("report_failed");
      $("report-alternative").open = true;
      if ($("report").open) result.scrollIntoView({ block: "nearest" });
    }
  }

  async function reportProblem(how) {
    // Even a successful OS handoff can leave the user looking at an empty browser tab.
    $("report-status").textContent = how === "mail" ? t("report_hint") : "";
    var opened = api() && await api().report_problem(how);
    if (!opened && (how === "gmail" || how === "page")) {
      $("report-status").textContent = t(how === "gmail" ? "report_gmail_failed" : "report_page_failed");
    }
  }

  // Native menus and keyboard shortcuts share the web view's screen guards.
  var actions = {
    find: openFind,
    open: openFile,
    openFolder: openFolder,
    close: closeFile,
    save: function () {
      var first = availableFormats()[0];
      if (current && first) {
        setSaveMenu(false);
        saveFile(first.dataset.save);
      }
    },
    saveAs: function () { if (current) setSaveMenu(true); },
    copy: function () {
      var selected = window.getSelection().toString();
      if (selected) copyText(selected);
    },
    copyAll: copyAll,
    selectAll: function () { if (current) selectAll(); },
    formatted: function () { if (current) setView("formatted"); },
    text: function () { if (current) setView("text"); },
    markdown: function () { if (current) setView("markdown"); },
    larger: function () { setZoom(zoom + 1); },
    smaller: function () { setZoom(zoom - 1); },
    actual: function () { setZoom(10); },
    language: function () { $("lang").click(); },
    website: function () { openProjectLink("website"); },
    github: function () { openProjectLink("github"); },
    report: openReport,
    about: openAbout
  };

  window.heocr.action = function (name) {
    if ($("report").open || $("batch-confirm").open || $("compare").open) return;
    if ($("about").open && name !== "report") return;
    if (Object.prototype.hasOwnProperty.call(actions, name)) actions[name]();
  };

  var mac = BOOT.platform === "darwin";
  function setShortcutTitles() {
    var mod = mac ? "⌘" : "Ctrl+";
    var shift = mac ? "⇧" : "Shift+";
    function title(id, key, shortcut) {
      $(id).title = t(key) + " (" + shortcut + ")";
    }
    title("open", "open", mod + "O");
    title("find", "find_text", mod + "F");
    title("again", "open", mod + "O");
    title("copy", "copy_all", (mac ? shift + mod : mod + shift) + "C");
    title("save", "save", mod + "S");
    title("zoom-in", "zoom_in", mod + "+");
    title("zoom-out", "zoom_out", mod + "−");
    title("cancel", "cancel", "Esc");
    title("about-close", "close", "Esc");
    document.querySelectorAll("[data-view]").forEach(function (button, i) {
      button.title = button.textContent + " (" + mod + (i + 1) + ")";
    });
  }

  function keyboard(event) {
    if (event.isComposing || $("report").open || $("about").open || $("batch-confirm").open || $("compare").open) return;
    var menuOpen = document.body.classList.contains("menu-open");
    if (event.key === "Escape") {
      if (menuOpen) setSaveMenu(false, true);
      else if (!$("find-bar").hidden) closeFind();
      else if (working && api()) api().cancel();
      else return;
      event.preventDefault();
      return;
    }
    if (event.key === "ArrowDown" && event.target === $("save") && !menuOpen) {
      event.preventDefault();
      setSaveMenu(true);
      return;
    }
    if (menuOpen && $("save-menu").contains(event.target)) {
      var buttons = availableFormats();
      var index = buttons.indexOf(event.target);
      var next = {
        ArrowDown: (index + 1) % buttons.length,
        ArrowUp: (index + buttons.length - 1) % buttons.length,
        Home: 0,
        End: buttons.length - 1
      }[event.key];
      if (next !== undefined) {
        event.preventDefault();
        buttons[next].focus();
        return;
      }
      if (event.key === "Tab") setSaveMenu(false, true);
    }
    var modifier = mac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (!modifier || event.altKey) return;
    var key = event.key.toLowerCase();
    if (key === "a" && event.target === $("find-query")) return;
    if (event.code === "KeyF") key = "f"; // Hebrew keyboard layout
    var zoomShortcut = { "+": "larger", "=": "larger", "-": "smaller", "−": "smaller", "0": "actual" }[key];
    var shortcut = zoomShortcut || (event.shiftKey ? { s: "saveAs", c: "copyAll" }[key] :
      { f: "find", o: "open", s: "save", w: "close", a: "selectAll", "1": "formatted", "2": "text", "3": "markdown" }[key]);
    // The web view handles the system copy shortcut and keeps the selection's logical order.
    if (shortcut) {
      event.preventDefault();
      if (!event.repeat) window.heocr.action(shortcut);
    }
  }

  function bind() {
    $("find").addEventListener("click", openFind);
    $("find-close").addEventListener("click", closeFind);
    $("find-prev").addEventListener("click", function () { moveHit(-1); });
    $("find-next").addEventListener("click", function () { moveHit(1); });
    $("find-query").addEventListener("input", findText);
    $("find-query").addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        moveHit(event.shiftKey ? -1 : 1);
      }
    });
    $("reader").addEventListener("scroll", updateIndexCurrent, { passive: true });
    $("zoom-in").addEventListener("click", actions.larger);
    $("zoom-out").addEventListener("click", actions.smaller);
    $("open").addEventListener("click", openFile);
    $("open-folder").addEventListener("click", openFolder);
    $("compare").addEventListener("close", function () {
      if (this.open) return;
      $("scan").replaceChildren();
      $("page-text").textContent = "";
    });
    $("batch-again").addEventListener("click", openFolder);
    $("batch-close").addEventListener("click", closeFile);
    $("batch-reveal").addEventListener("click", function () {
      if (batchResult && batchResult.reveal && api()) api().reveal_saved(batchResult.reveal);
    });
    $("batch-confirm").addEventListener("close", function () {
      if (this.returnValue === "read" && !working && api()) api().start_folder();
    });
    $("again").addEventListener("click", openFile);
    $("message-again").addEventListener("click", openFile);
    $("model-select").addEventListener("change", function () {
      if (api()) api().set_model(this.value);
    });
    $("again-select").addEventListener("change", function () {
      var choice = this.value;
      this.value = "";
      if (choice && !working && api()) {
        $("model-select").value = choice;
        api().read_again(choice);
      }
    });
    $("message-retry").addEventListener("click", function () {
      if (!working && api()) api().retry();
    });
    $("cancel").addEventListener("click", function () { if (api()) api().cancel(); });
    $("copy").addEventListener("click", copyAll);
    $("save").addEventListener("click", function () {
      setSaveMenu($("save").getAttribute("aria-expanded") !== "true");
    });
    document.addEventListener("click", function (event) {
      if (!event.target.closest(".menuwrap")) setSaveMenu(false);
    });
    document.addEventListener("focusin", function (event) {
      if (!event.target.closest(".menuwrap")) setSaveMenu(false);
    });
    document.addEventListener("keydown", keyboard);
    document.querySelectorAll("[data-save]").forEach(function (b) {
      b.addEventListener("click", function () {
        setSaveMenu(false, true);
        saveFile(b.dataset.save);
      });
    });
    document.querySelectorAll("[data-view]").forEach(function (b) {
      b.addEventListener("click", function () { setView(b.dataset.view); });
    });
    $("lang").addEventListener("click", function () {
      lang = lang === "he" ? "en" : "he";
      applyLanguage();
      if (api()) api().set_language(lang);
    });
    $("model-policy").value = BOOT.model_policy || "ask";
    $("model-rollback").hidden = !BOOT.can_rollback;
    $("model-policy").disabled = !BOOT.updates;
    $("model-policy").addEventListener("change", async function () {
      if (api()) this.value = await api().model_policy(this.value);
      if (this.value === "off") $("model-offer").hidden = true;
    });
    $("model-rollback").addEventListener("click", async function () {
      if (api() && await api().rollback_models()) {
        this.hidden = true;
        $("model-restart").hidden = false;
      }
    });
    $("model-dismiss").addEventListener("click", function () { $("model-offer").hidden = true; });
    ["download", "always"].forEach(function (kind) {
      $("model-" + kind).addEventListener("click", async function () {
        if (!api()) return;
        $("model-offer").hidden = true;
        if (kind === "always") $("model-policy").value = await api().model_policy("always");
        if (await api().install_models()) window.heocr.modelsReady();
      });
    });
    $("automatic-install").checked = BOOT.automatic_install === true;
    $("automatic-install").disabled = !BOOT.updates;
    $("automatic-install").addEventListener("change", async function () {
      if (api()) this.checked = await api().set_automatic_install(this.checked);
    });
    $("update-check").checked = BOOT.updates === true;
    $("update-check").addEventListener("change", async function () {
      if (!this.checked) {
        $("update").hidden = true;
        $("model-offer").hidden = true;
      }
      $("automatic-install").disabled = !this.checked;
      $("model-policy").disabled = !this.checked;
      if (api()) this.checked = await api().set_updates(this.checked);
    });
    ["download", "notes"].forEach(function (action) {
      $("update-" + action).addEventListener("click", function () {
        if (api()) api().open_update(action);
      });
    });
    $("update-hide").addEventListener("click", function () { $("update").hidden = true; });
    $("about-open").addEventListener("click", openAbout);
    document.querySelectorAll("[data-project-link]").forEach(function (button) {
      button.addEventListener("click", function () { openProjectLink(button.dataset.projectLink); });
    });
    $("report-form").addEventListener("submit", sendReport);
    $("report-message").addEventListener("input", function () {
      $("report-send").disabled = !this.value.trim();
    });
    $("report-open").addEventListener("click", openReport);
    $("report-close").addEventListener("click", function () { $("report").close(); });
    ["address", "text"].forEach(function (field) {
      $("report-copy-" + field).addEventListener("click", function () {
        var text = $("report-" + field).textContent;
        var message = $("report-message").value.trim();
        if (field === "text" && message) text = message + "\n\n" + $("report-details").textContent;
        copyText(text, $("report"));
      });
    });
    ["mail", "gmail", "page", "privacy"].forEach(function (how) {
      $("report-" + how).addEventListener("click", function () { reportProblem(how); });
    });
    $("about-close").addEventListener("click", function () { $("about").close(); });
    $("about").addEventListener("close", function () { document.body.classList.remove("about-open"); });
    // The web view paints the veil; the native drop handler receives the full path.
    var depth = 0;
    function isFileDrag(event) {
      return event.dataTransfer && Array.from(event.dataTransfer.types).includes("Files");
    }
    function showDropVeil(visible) {
      document.body.classList.toggle("is-dragging", visible);
    }
    function clearDropVeil() {
      depth = 0;
      showDropVeil(false);
    }
    window.addEventListener("dragenter", function (event) {
      if (!isFileDrag(event)) return;
      event.preventDefault();
      depth++;
      showDropVeil(true);
    }, true);
    window.addEventListener("dragover", function (event) {
      // Keep links and files from navigating the app's single local page.
      event.preventDefault();
      if (isFileDrag(event)) showDropVeil(true);
    }, true);
    window.addEventListener("dragleave", function () {
      depth = Math.max(0, depth - 1);
      if (!depth) clearDropVeil();
    }, true);
    window.addEventListener("drop", function (event) {
      event.preventDefault();
      clearDropVeil();
    }, true);
    window.addEventListener("blur", clearDropVeil);
  }

  (BOOT.models || []).forEach(function (model) {
    var row = document.createElement("div");
    var label = document.createElement("span");
    label.dir = "ltr";
    label.textContent = model.name + (model.origin ? " · " + model.origin : "");
    var licence = document.createElement("span");
    licence.className = "end ltr";
    licence.textContent = model.licence;
    row.append(label, licence);
    $("models").appendChild(row);
  });
  applyLanguage();
  bind();
})();
