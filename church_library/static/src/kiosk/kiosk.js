/** @odoo-module ignore **/
/* Parish Library kiosk: plain script, no framework. A USB or Bluetooth
 * scanner types like a keyboard and ends with Enter. */
function libraryKiosk() {
    "use strict";

    const IDLE_MS = 45000;
    const root = document.getElementById("o_library_kiosk");
    if (!root) {
        return;
    }
    const token = root.dataset.token;
    const base = "/library/kiosk/" + token;
    const state = { step: "start", card: null, email: null, buffer: "", lastKey: 0, idle: null, stream: null };

    function $(sel, el) {
        return (el || root).querySelector(sel);
    }
    function $$(sel, el) {
        return Array.from((el || root).querySelectorAll(sel));
    }

    async function rpc(path, params) {
        const res = await fetch(base + path, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ jsonrpc: "2.0", method: "call", params: params || {} }),
        });
        const data = await res.json();
        if (data.error) {
            throw new Error((data.error.data && data.error.data.message) || "Something went wrong.");
        }
        return data.result;
    }

    function show(step) {
        state.step = step;
        $$(".o_lk_step").forEach((s) => s.classList.toggle("d-none", s.dataset.step !== step));
        const input = $(`[data-step="${step}"] input`);
        if (input) {
            input.focus();
        }
        touch();
    }

    function reset() {
        state.card = null;
        state.email = null;
        $('[data-field="items"]').innerHTML = "";
        $$("form").forEach((f) => f.reset());
        closeCamera();
        show("start");
    }

    function touch() {
        clearTimeout(state.idle);
        if (state.step !== "start") {
            state.idle = setTimeout(reset, IDLE_MS);
        }
    }

    let toastTimer = null;
    function toast(text, isError) {
        const el = $("#o_lk_toast");
        el.textContent = text;
        el.classList.toggle("o_lk_error", !!isError);
        el.classList.remove("d-none");
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.add("d-none"), isError ? 6000 : 4000);
    }

    function setText(field, value) {
        $$(`[data-field="${field}"]`).forEach((el) => (el.textContent = value));
    }

    function hint(result) {
        if (result.remaining === null || result.remaining === undefined) {
            return "Scan each book you are taking.";
        }
        if (result.remaining <= 0) {
            return "You have as many books as you may borrow at one time.";
        }
        return `Scan each book you are taking. You may take ${result.remaining} more today.`;
    }

    function addItem(result, label, cls) {
        const row = document.createElement("div");
        row.className = "o_lk_item";
        const main = document.createElement("div");
        main.className = "flex-grow-1";
        const title = document.createElement("div");
        title.className = "fw-bold";
        title.textContent = result.title;
        const serial = document.createElement("div");
        serial.className = "text-muted small";
        serial.textContent = "Copy " + result.serial;
        main.append(title, serial);
        const side = document.createElement("div");
        side.className = "text-end " + cls;
        side.textContent = label;
        row.append(main, side);
        $('[data-field="items"]').append(row);
    }

    async function scan(code) {
        code = (code || "").trim();
        if (!code) {
            return;
        }
        touch();
        let result;
        try {
            result = await rpc("/scan", { code: code, card: state.card });
        } catch (e) {
            toast(e.message, true);
            return;
        }
        if (result.kind === "card") {
            state.card = result.card;
            $('[data-field="items"]').innerHTML = "";
            setText("name", result.name);
            setText("hint", hint(result));
            show("person");
        } else if (result.kind === "borrowed") {
            addItem(result, "Borrowed, due " + result.due, "text-success fw-bold");
            setText("hint", hint(result));
        } else if (result.kind === "returned") {
            if (state.card) {
                addItem(result, "Returned. Thank you.", "text-muted");
                setText("hint", hint(result));
            } else {
                toast(`Thank you. "${result.title}" is returned.`);
            }
        } else {
            toast(result.message, true);
        }
    }

    // Keyboard-wedge scanners: collect fast keystrokes outside text fields.
    document.addEventListener("keydown", (ev) => {
        if (ev.target.closest && ev.target.closest("input, textarea")) {
            return;
        }
        const now = Date.now();
        if (now - state.lastKey > 300) {
            state.buffer = "";
        }
        state.lastKey = now;
        if (ev.key === "Enter") {
            const code = state.buffer;
            state.buffer = "";
            if (state.step === "start" || state.step === "person" || state.step === "printed") {
                scan(code);
            }
            ev.preventDefault();
        } else if (ev.key.length === 1) {
            state.buffer += ev.key;
        }
    });

    // Camera scanning where the browser can read barcodes (Chrome on Android and tablets).
    const canUseCamera = "BarcodeDetector" in window && navigator.mediaDevices;
    if (canUseCamera) {
        $$(".o_lk_camera").forEach((b) => b.classList.remove("d-none"));
    }
    async function openCamera() {
        const box = $("#o_lk_video");
        const video = $("video", box);
        try {
            state.stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        } catch {
            toast("The camera is not available.", true);
            return;
        }
        video.srcObject = state.stream;
        await video.play();
        box.classList.remove("d-none");
        const detector = new window.BarcodeDetector();
        const tick = async () => {
            if (!state.stream) {
                return;
            }
            try {
                const codes = await detector.detect(video);
                if (codes.length) {
                    const value = codes[0].rawValue;
                    closeCamera();
                    scan(value);
                    return;
                }
            } catch {
                // keep trying
            }
            requestAnimationFrame(tick);
        };
        tick();
    }
    function closeCamera() {
        if (state.stream) {
            state.stream.getTracks().forEach((t) => t.stop());
            state.stream = null;
        }
        $("#o_lk_video").classList.add("d-none");
    }

    function printCard(url) {
        const frame = $("#o_lk_print");
        frame.onload = () => {
            setTimeout(() => {
                try {
                    frame.contentWindow.focus();
                    frame.contentWindow.print();
                } catch {
                    window.open(url, "_blank");
                }
            }, 600);
        };
        frame.src = url;
    }

    root.addEventListener("click", (ev) => {
        const btn = ev.target.closest("[data-action]");
        if (!btn) {
            return;
        }
        const action = btn.dataset.action;
        if (action === "reset") {
            reset();
        } else if (action === "signup") {
            show("signup");
        } else if (action === "camera") {
            openCamera();
        } else if (action === "camera-close") {
            closeCamera();
        }
    });

    $('[data-form="signup"]').addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const form = ev.target;
        const button = $("button", form);
        button.disabled = true;
        try {
            const res = await rpc("/signup", { name: form.name.value, email: form.email.value });
            if (!res.ok) {
                toast(res.message, true);
                return;
            }
            state.email = res.email;
            setText("masked", res.masked);
            show("code");
        } catch (e) {
            toast(e.message, true);
        } finally {
            button.disabled = false;
        }
    });

    $('[data-form="code"]').addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const form = ev.target;
        try {
            const res = await rpc("/verify", { email: state.email, code: form.code.value });
            if (!res.ok) {
                toast(res.message, true);
                form.code.select();
                return;
            }
            setText("name", res.name);
            show("printed");
            printCard(res.card_url);
        } catch (e) {
            toast(e.message, true);
        }
    });

    root.addEventListener("input", touch);

    const date = $("#o_lk_date");
    date.textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });

    show("start");
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", libraryKiosk);
} else {
    libraryKiosk();
}
