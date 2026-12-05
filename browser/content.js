// AI Code Lockout Watch: runs on the AI builder's page.
// 1) A small lock badge + panel where you list your finished files (per project).
// 2) Before each message you send, it adds a "don't touch these files" reminder for the AI.
// 3) It watches what the AI says it changed; if a locked file shows up, a red alert pops up at once.
(() => {
  if (window.__aiclWatch) return;
  window.__aiclWatch = true;
  const C = window.LockoutCore;
  const store = (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) || null;
  const send = (m) => { try { chrome.runtime.sendMessage(m); } catch (e) {} };

  let key = C.projectKey(location.href);
  let locks = [];
  let settings = { remind: true };
  let catches = [];
  const startedAt = Date.now();
  const QUIET_MS = 5000;                 // ignore the chat history that loads when the page opens
  const lastAlert = new Map();           // file -> time (one alert per file per 30 s)
  const seenUnits = new WeakMap();       // element -> Set(files already alerted)
  let lastEditable = null;

  // ---------- storage ----------
  const K = () => ({ locks: "locks:" + key, catches: "catches:" + key });
  function load() {
    if (!store) return render();
    store.get([K().locks, K().catches, "settings"], (r) => {
      locks = r[K().locks] || [];
      catches = r[K().catches] || [];
      settings = Object.assign({ remind: true }, r.settings || {});
      render();
    });
  }
  function save() {
    if (!store) return;
    store.set({ [K().locks]: locks, [K().catches]: catches.slice(-20), settings });
  }

  // ---------- UI (inside a shadow root so the site's styles can't touch it) ----------
  const host = document.createElement("div");
  host.id = "aicl-watch";
  host.style.cssText = "all:initial;position:fixed;z-index:2147483647;left:14px;bottom:14px;";
  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `
  <style>
    *{box-sizing:border-box;font:13px/1.4 system-ui,"Segoe UI",sans-serif}
    .badge{display:flex;align-items:center;gap:6px;background:#10241a;color:#c8f7d8;border:1px solid #2e7d4f;border-radius:999px;padding:6px 12px;cursor:pointer;box-shadow:0 4px 14px #0006;user-select:none}
    .badge.off{background:#2a2a2a;color:#bbb;border-color:#555}
    .badge.bad{background:#5c1010;color:#fff;border-color:#ff6b6b}
    .panel{position:absolute;left:0;bottom:44px;width:340px;background:#15181c;color:#e8eaed;border:1px solid #333;border-radius:12px;padding:14px;box-shadow:0 10px 30px #000a;display:none}
    .panel.open{display:block}
    h3{margin:0 0 4px;font-size:15px;font-weight:600}
    .sub{color:#9aa0a6;font-size:12px;margin-bottom:10px}
    ul{list-style:none;margin:0 0 10px;padding:0;max-height:180px;overflow:auto}
    li{display:flex;justify-content:space-between;align-items:center;background:#1f2328;border-radius:8px;padding:6px 8px;margin-bottom:4px;word-break:break-all}
    li button{background:none;border:none;color:#9aa0a6;cursor:pointer;font-size:14px;margin-left:8px}
    li button:hover{color:#ff6b6b}
    .empty{color:#9aa0a6;font-style:italic;padding:4px 0 10px}
    .row{display:flex;gap:6px}
    input[type=text]{flex:1;background:#0f1114;color:#e8eaed;border:1px solid #444;border-radius:8px;padding:7px 9px}
    .btn{background:#2e7d4f;color:#fff;border:none;border-radius:8px;padding:7px 12px;cursor:pointer;font-weight:600}
    .btn.grey{background:#3c4043}
    .btn.red{background:#d93025}
    label{display:flex;gap:8px;align-items:flex-start;margin-top:10px;color:#cfd3d7;cursor:pointer}
    .note{margin-top:10px;color:#9aa0a6;font-size:11.5px}
    .alert{position:fixed;left:50%;top:18px;transform:translateX(-50%);width:min(520px,92vw);background:#5c1010;color:#fff;border:2px solid #ff6b6b;border-radius:14px;padding:16px 18px;box-shadow:0 12px 40px #000c}
    .alert h4{margin:0 0 6px;font-size:16px}
    .alert p{margin:0 0 10px}
    .alert code{background:#0004;border-radius:4px;padding:1px 5px;font-family:Consolas,monospace}
    .alert .row{flex-wrap:wrap}
  </style>
  <div class="panel" id="panel">
    <h3>\u{1F512} AI Code Lockout Watch</h3>
    <div class="sub" id="proj"></div>
    <ul id="list"></ul>
    <div class="row">
      <input type="text" id="add" placeholder="Finished file, e.g. src/pages/Login.tsx">
      <button class="btn" id="addBtn">Lock</button>
    </div>
    <label><input type="checkbox" id="remind"> Remind the AI before every message I send not to touch these files</label>
    <div class="note">This watches and warns. It can't physically stop the AI on this website, because your files live on the site's computers. When it catches a change, it helps you undo it right away.</div>
  </div>
  <div class="badge" id="badge" title="AI Code Lockout Watch"></div>
  <div id="alerts"></div>`;
  const $ = (id) => shadow.getElementById(id);

  function render() {
    $("proj").textContent = "Project: " + key;
    const list = $("list");
    list.innerHTML = "";
    if (!locks.length) list.innerHTML = '<div class="empty">No locked files yet. Add the files that already work.</div>';
    locks.forEach((f, i) => {
      const li = document.createElement("li");
      li.textContent = f;
      const x = document.createElement("button");
      x.textContent = "✕"; x.title = "Unlock (stop watching this file)";
      x.onclick = () => { locks.splice(i, 1); save(); render(); };
      li.appendChild(x);
      list.appendChild(li);
    });
    $("remind").checked = !!settings.remind;
    const b = $("badge");
    const recent = catches.filter((c) => Date.now() - c.at < 10 * 60 * 1000).length;
    b.className = "badge" + (recent ? " bad" : locks.length ? "" : " off");
    b.textContent = recent ? `\u{1F512} ${recent} locked-file change${recent > 1 ? "s" : ""} caught` :
      locks.length ? `\u{1F512} ${locks.length} locked · watching` : "\u{1F512} Lockout: add files";
  }

  function addLock() {
    const f = C.normalize($("add").value);
    if (f && !locks.includes(f)) { locks.push(f); save(); }
    $("add").value = "";
    render();
  }
  $("addBtn").onclick = addLock;
  $("add").addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") addLock(); });
  $("remind").onchange = () => { settings.remind = $("remind").checked; save(); };
  $("badge").onclick = () => $("panel").classList.toggle("open");

  function mount() { if (!host.isConnected && document.body) document.body.appendChild(host); }
  mount();

  // ---------- the chat box ----------
  const isEditable = (el) => el && el.nodeType === 1 && !host.contains(el) &&
    (el.tagName === "TEXTAREA" || el.isContentEditable);
  document.addEventListener("focusin", (e) => { const t = e.composedPath()[0]; if (isEditable(t)) lastEditable = t; }, true);

  function chatBox() {
    if (lastEditable && lastEditable.isConnected) return lastEditable;
    const all = [...document.querySelectorAll('textarea, [contenteditable="true"]')]
      .filter((el) => isEditable(el) && el.offsetParent !== null);
    return all.sort((a, b) => b.getBoundingClientRect().bottom - a.getBoundingClientRect().bottom)[0] || null;
  }
  const boxText = (el) => (el.tagName === "TEXTAREA" ? el.value : el.innerText) || "";

  function addText(el, text, replace) {
    el.focus();
    if (el.tagName === "TEXTAREA") {
      const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
      setter.call(el, (replace ? "" : el.value) + text);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    } else {
      const sel = getSelection();
      const r = document.createRange();
      r.selectNodeContents(el);
      if (!replace) r.collapse(false);
      sel.removeAllRanges(); sel.addRange(r);
      document.execCommand("insertText", false, text);
    }
  }

  function needsReminder(el) {
    if (!settings.remind || !locks.length || !el) return false;
    const t = boxText(el);
    return t.trim() && !t.includes(C.MARK);
  }

  function sendButtonFor(el) {
    const scope = el.closest("form") || el.parentElement?.parentElement?.parentElement || document;
    return scope.querySelector('button[type="submit"]') ||
      [...scope.querySelectorAll("button")].find((b) => /send|submit/i.test((b.getAttribute("aria-label") || "") + " " + (b.title || "") + " " + b.textContent));
  }

  // Enter in the chat box: add the reminder, then send it on.
  document.addEventListener("keydown", (e) => {
    if (!e.isTrusted || e.key !== "Enter" || e.shiftKey || e.isComposing) return;
    const el = e.composedPath()[0];
    if (!isEditable(el) || !needsReminder(el)) return;
    e.preventDefault(); e.stopImmediatePropagation();
    addText(el, C.buildReminder(locks));
    setTimeout(() => {
      el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true }));
      setTimeout(() => { if (boxText(el).includes(C.MARK)) { const b = sendButtonFor(el); if (b) b.click(); } }, 400);
    }, 60);
  }, true);

  // Clicking the site's Send button: same thing.
  document.addEventListener("click", (e) => {
    if (!e.isTrusted) return;
    const btn = e.composedPath()[0]?.closest?.("button");
    const el = chatBox();
    if (!btn || !el || host.contains(btn) || sendButtonFor(el) !== btn || !needsReminder(el)) return;
    e.preventDefault(); e.stopImmediatePropagation();
    addText(el, C.buildReminder(locks));
    setTimeout(() => btn.click(), 60);
  }, true);

  // ---------- the watchdog ----------
  const pending = new Set();
  let timer = null;
  function unitFor(node) {
    let el = node.nodeType === 1 ? node : node.parentElement;
    if (!el || host.contains(el) || el.closest('textarea, [contenteditable="true"], input')) return null;
    while (el.parentElement && el.parentElement !== document.body && (el.parentElement.innerText || "").length < 1500) el = el.parentElement;
    return el;
  }
  function scan() {
    timer = null;
    if (!locks.length) { pending.clear(); return; }
    const units = new Set();
    pending.forEach((n) => { const u = unitFor(n); if (u) units.add(u); });
    pending.clear();
    if (Date.now() - startedAt < QUIET_MS) return;
    units.forEach((u) => {
      const hits = C.findHits(u.innerText, locks);
      if (!hits.length) return;
      const seen = seenUnits.get(u) || new Set();
      hits.forEach((f) => {
        if (seen.has(f)) return;
        seen.add(f);
        if (Date.now() - (lastAlert.get(f) || 0) < 30000) return;
        lastAlert.set(f, Date.now());
        alertFor(f, u);
      });
      seenUnits.set(u, seen);
    });
  }
  new MutationObserver((muts) => {
    mount();
    for (const m of muts) {
      if (m.type === "characterData") pending.add(m.target);
      m.addedNodes.forEach((n) => pending.add(n));
    }
    if (!timer) timer = setTimeout(scan, 400);
  }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });

  function alertFor(file, unit) {
    catches.push({ file, at: Date.now(), text: (unit.innerText || "").slice(0, 200) });
    save(); render();
    send({ type: "caught", file, site: location.host });
    const a = document.createElement("div");
    a.className = "alert";
    a.setAttribute("role", "alert");
    a.innerHTML = `<h4>⚠️ The AI just changed a locked file</h4>
      <p><code></code> is marked as finished, and the AI says it changed it.</p>
      <p>To undo it: click <b>Ask the AI to put it back</b> and press Send. Or use the site's own version history to restore the version from before this message.</p>
      <div class="row">
        <button class="btn red" data-a="undo">Ask the AI to put it back</button>
        <button class="btn grey" data-a="show">Show me the message</button>
        <button class="btn grey" data-a="ok">Dismiss</button>
      </div>`;
    a.querySelector("code").textContent = file;
    a.onclick = (e) => {
      const act = e.target.getAttribute && e.target.getAttribute("data-a");
      if (act === "undo") { const el = chatBox(); if (el) addText(el, C.buildUndoAsk(file), true); a.remove(); }
      if (act === "show") { unit.scrollIntoView({ behavior: "smooth", block: "center" }); unit.style.outline = "3px solid #ff6b6b"; setTimeout(() => (unit.style.outline = ""), 6000); }
      if (act === "ok") a.remove();
    };
    $("alerts").appendChild(a);
  }

  // ---------- keep up with the page ----------
  if (store) chrome.storage.onChanged.addListener(() => load());
  if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.onMessage) {
    chrome.runtime.onMessage.addListener((m) => { if (m && m.type === "toggle-panel") { mount(); $("panel").classList.toggle("open"); } });
  }
  let lastHref = location.href;
  setInterval(() => {                    // single-page apps change project without reloading
    if (location.href !== lastHref) {
      lastHref = location.href;
      const k = C.projectKey(location.href);
      if (k !== key) { key = k; load(); }
    }
  }, 1000);
  window.__aiclTest = { setLocks: (l) => { locks = l; render(); }, scanNow: scan, state: () => ({ key, locks, catches, settings }) };
  load();
})();
