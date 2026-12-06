/* Installed into the app's own comparison page by its WebView load handler. */
(() => {
    const view = document.querySelector(".side-view");
    if (!view || view.dataset.ready) return;
    view.dataset.ready = "true";
    const image = document.querySelector("#image-pane");
    const page = document.querySelector("#page-image");
    const text = document.querySelector("#text-pane");
    const split = document.querySelector("#split-control");
    const rows = Array.from(text.querySelectorAll(".side-line"));
    const boxes = new Map(Array.from(image.querySelectorAll(".line-box"), box => [Number(box.dataset.line), box]));
    const landscape = matchMedia("(orientation: landscape)");
    const rtl = document.documentElement.dir === "rtl";
    let active = -1;
    let zoom = 1;
    let scheduled = false;

    function fit() {
        if (!page) return;
        const img = page.querySelector("img");
        const ratio = img.naturalWidth / img.naturalHeight;
        if (!ratio) return;
        const width = Math.max(1, Math.min(image.clientWidth - 16, (image.clientHeight - 16) * ratio));
        page.style.width = `${width * zoom}px`;
    }

    function focusLine(index, scrollText = false) {
        if (!rows[index]) return;
        rows[active]?.classList.remove("active");
        boxes.get(active)?.classList.remove("active");
        active = index;
        rows[index].classList.add("active");
        const box = boxes.get(index);
        if (box) {
            box.classList.add("active");
            const frame = image.getBoundingClientRect();
            const pos = box.getBoundingClientRect();
            if (pos.top < frame.top || pos.bottom > frame.bottom || pos.left < frame.left || pos.right > frame.right) {
                image.scrollBy(pos.left + pos.width / 2 - frame.left - frame.width / 2,
                               pos.top + pos.height / 2 - frame.top - frame.height / 2);
            }
        }
        if (scrollText) {
            const frame = text.getBoundingClientRect();
            text.scrollTop += rows[index].getBoundingClientRect().top - frame.top - frame.height / 3;
        }
    }

    // Track the line nearest the top third while the text moves.
    text.addEventListener("scroll", () => {
        if (scheduled) return;
        scheduled = true;
        requestAnimationFrame(() => {
            scheduled = false;
            if (!rows.length) return;
            const frame = text.getBoundingClientRect();
            const target = frame.top + frame.height / 3;
            let lo = 0;
            let hi = rows.length - 1;
            while (lo < hi) {
                const mid = (lo + hi) >> 1;
                if (rows[mid].getBoundingClientRect().bottom < target) lo = mid + 1;
                else hi = mid;
            }
            if (lo !== active) focusLine(lo);
        });
    }, {passive: true});
    text.addEventListener("click", event => {
        const row = event.target.closest("[data-line]");
        if (row && !getSelection()?.toString()) focusLine(Number(row.dataset.line));
    });

    function resize(percent) {
        percent = Math.round(Math.max(20, Math.min(75, percent)));
        view.style.setProperty("--image-share", `${percent}%`);
        split.setAttribute("aria-valuenow", percent);
        fit();
    }

    split.addEventListener("pointerdown", event => split.setPointerCapture(event.pointerId));
    split.addEventListener("pointermove", event => {
        if (!split.hasPointerCapture(event.pointerId)) return;
        const frame = view.getBoundingClientRect();
        const fraction = landscape.matches ?
            (rtl ? frame.right - event.clientX : event.clientX - frame.left) / frame.width :
            (event.clientY - frame.top) / frame.height;
        resize(fraction * 100);
    });
    split.addEventListener("keydown", event => {
        const delta = {ArrowUp: -5, ArrowDown: 5, ArrowLeft: rtl ? 5 : -5, ArrowRight: rtl ? -5 : 5}[event.key];
        if (delta === undefined) return;
        event.preventDefault();
        resize(Number(split.getAttribute("aria-valuenow")) + delta);
    });

    const fingers = new Map();
    let moved = false;
    let distance = 0;
    function span() {
        const [a, b] = fingers.values();
        return b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
    }
    image.addEventListener("pointerdown", event => {
        if (!page) return;
        image.setPointerCapture(event.pointerId);
        if (!fingers.size) moved = false;
        fingers.set(event.pointerId, {x: event.clientX, y: event.clientY});
        distance = span();
        if (distance) moved = true;
    });
    image.addEventListener("pointermove", event => {
        const prior = fingers.get(event.pointerId);
        if (!prior) return;
        const dx = event.clientX - prior.x;
        const dy = event.clientY - prior.y;
        if (Math.hypot(dx, dy) > 2) moved = true;
        fingers.set(event.pointerId, {x: event.clientX, y: event.clientY});
        const next = span();
        if (distance > 0 && next > 0) {
            const rect = page.getBoundingClientRect();
            const oldWidth = rect.width;
            const [a, b] = fingers.values();
            const x = (a.x + b.x) / 2;
            const y = (a.y + b.y) / 2;
            zoom = Math.max(1, Math.min(5, zoom * next / distance));
            fit();
            const updated = page.getBoundingClientRect();
            image.scrollBy(updated.left + (x - rect.left) * updated.width / oldWidth - x,
                           updated.top + (y - rect.top) * updated.width / oldWidth - y);
        } else {
            image.scrollBy(-dx, -dy);
        }
        distance = next;
    });
    image.addEventListener("pointerup", event => {
        fingers.delete(event.pointerId);
        distance = span();
        if (moved) return;
        const target = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-line]");
        if (target && image.contains(target)) focusLine(Number(target.dataset.line), true);
    });
    image.addEventListener("pointercancel", event => {
        fingers.delete(event.pointerId);
        distance = span();
    });
    image.addEventListener("load", fit, true);
    new ResizeObserver(fit).observe(image);
    fit();
    focusLine(Number(view.dataset.selected), true);
})();
