/* TDS Expert on a computer: stands in for the phone app's native side (App.tsx in tds-expert-app), so the app's own
   screens run full screen in a browser, with the same locked data and the same password:
   - the password is asked once per computer (the key stays in this browser; "Lock the app" removes it);
   - data updates: manifest.json and changes/ of this repository, sealed and opened by the page with the key; they are
     kept in this browser, so the app opens with the latest data also without a connection;
   - Copilot and Claude open in a window next to the app with the question and the data copied: browsers don't let one
     site type into another, so the person pastes them there (Ctrl+V, then Enter);
   - PDF: the browser's print window, where it can be saved as PDF;
   - the browser can install it as an app (its own window and icon); the page works offline after the first visit.
   Built into docs/app/index.html by tools/build-preview.py. */
(function () {
  var DATA_URL = window.TDS_DATA_URL || "https://raw.githubusercontent.com/loukis13/tds-expert-data/main/";
  var COPILOT = "https://m365.cloud.microsoft/chat", CLAUDE = "https://claude.ai/new";
  var KEY = "tds-app-key", BUNDLE = "tds-app-bundle", CHECKED = "tds-app-checked";
  var settings = {
    platform: "web",
    version: "__VERSION__",
    claudeUrl: "https://claude.ai/artifact/CnwDiBrXKpD5J7hRpCtzbD",
    insets: { top: 0, bottom: 0 }
  };
  window.TDS_APP = Object.assign({ inbox: [], receive: function (m) { this.inbox.push(m); } }, settings);

  function ls(k, v) {
    try {
      if (v === undefined) return localStorage.getItem(k);
      if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v);
    } catch (e) { }
    return null;
  }
  var overlay = null;
  try { overlay = JSON.parse(ls(BUNDLE) || "null"); } catch (e) { overlay = null; }

  function send(m) { if (window.TDS_APP && window.TDS_APP.receive) window.TDS_APP.receive(m); }
  function reply(id, ok, value) { send(ok ? { type: "reply", id: id, ok: true, value: value } : { type: "reply", id: id, ok: false, error: value }); }
  function sealed(x, kind) {
    return !!x && typeof x === "object" && x.v === 1 && x.kind === kind && typeof x.version === "string"
      && typeof x.epk === "string" && typeof x.nonce === "string" && typeof x.ct === "string";
  }
  function getText(path) {
    return fetch(DATA_URL + path, { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(path + " " + r.status); return r.text(); });
  }
  /* the same as applyManifest in the app (src/updates.ts) */
  async function applyManifest(cur, man) {
    cur = cur && cur.v === 2 && Array.isArray(cur.files) ? cur : { v: 2, sync: null, files: [] };
    if (!man || man.v !== 2 || !Array.isArray(man.files)) return { bundle: cur, changed: false };
    var next = { v: 2, sync: cur.sync, files: cur.files.slice() };
    var have = new Set(next.files.map(function (f) { return f.version; })), changed = false;
    for (var i = 0; i < man.files.length; i++) {
      var f = man.files[i];
      if (!f || typeof f.file !== "string" || typeof f.version !== "string" || have.has(f.version) || !/^changes\/[A-Za-z0-9._-]+\.json$/.test(f.file)) continue;
      var env = JSON.parse(await getText(f.file));
      if (!sealed(env, "changes") || env.version !== f.version) throw new Error("Unexpected data file " + f.file);
      next.files.push({ file: f.file, version: f.version, env: env });
      have.add(f.version);
      changed = true;
    }
    if (sealed(man.sync, "sync") && man.sync.version !== (next.sync && next.sync.version)) { next.sync = man.sync; changed = true; }
    return { bundle: changed ? next : cur, changed: changed };
  }
  async function checkUpdate() {
    try {
      var man = JSON.parse(await getText("manifest.json?t=" + Date.now()));
      var r = await applyManifest(overlay, man), at = new Date().toISOString();
      ls(CHECKED, at);
      if (r.changed) { overlay = r.bundle; ls(BUNDLE, JSON.stringify(overlay)); return { overlay: overlay, checkedAt: at }; }
      return { checkedAt: at };
    } catch (e) {
      return { offline: true, checkedAt: ls(CHECKED) || "" };
    }
  }

  function copy(t) {
    try { if (navigator.clipboard && navigator.clipboard.writeText) { navigator.clipboard.writeText(t).catch(fallback); return; } } catch (e) { }
    fallback();
    function fallback() {
      try {
        var ta = document.createElement("textarea"); ta.value = t; ta.setAttribute("readonly", "");
        ta.style.position = "fixed"; ta.style.top = "0"; ta.style.opacity = "0";
        document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
      } catch (e) { }
    }
  }
  /* Copilot and Claude: a window on the right part of the screen, next to the app, reused for the next question */
  function side(url, name) {
    var sw = screen.availWidth || 1440, sh = screen.availHeight || 900;
    var w = Math.min(sw, Math.max(520, Math.round(sw * 0.46)));
    var left = (screen.availLeft || 0) + sw - w, top = screen.availTop || 0;
    var win = null;
    try { win = window.open(url, name, "popup=yes,width=" + w + ",height=" + sh + ",left=" + left + ",top=" + top); } catch (e) { win = null; }
    if (win) { try { win.focus(); } catch (e) { } return; }
    window.open(url, "_blank");
  }
  function openAi(url, name, m) {
    var text = String(m.text || "");
    if (text) copy(m.data ? text + "\n\n" + m.data : text);
    side(url, name);
  }
  function print(m) {
    var w = window.open("", "_blank");
    if (!w) { reply(m.id, false, { code: "failed" }); return; }
    w.document.open(); w.document.write(String(m.html || "")); w.document.close();
    setTimeout(function () { try { w.focus(); w.print(); } catch (e) { } }, 500);
    reply(m.id, true, { ok: true });
  }

  var NO_COPILOT_SIGN_IN = { configured: false, signedIn: false, name: "", email: "" };
  window.ReactNativeWebView = {
    postMessage: function (raw) {
      var m;
      try { m = JSON.parse(raw); } catch (e) { return; }
      switch (m.type) {
        case "ready":
          send(Object.assign({ type: "init" }, settings, { sk: ls(KEY) || null, overlay: overlay, checkedAt: ls(CHECKED) || "" }));
          break;
        case "loaded":
          checkUpdate().then(function (r) {
            if (r.overlay) send({ type: "update", overlay: r.overlay, checkedAt: r.checkedAt });
            else if (r.checkedAt && !r.offline) send({ type: "updateStatus", state: "none", checkedAt: r.checkedAt });
          });
          break;
        case "unlocked": if (typeof m.sk === "string") ls(KEY, m.sk); break;
        case "forget": ls(KEY, null); if (m.reload) location.reload(); break;
        case "open":
          if (/^https?:\/\//i.test(m.url || "")) window.open(m.url, "_blank", "noopener");
          else if (/^mailto:/i.test(m.url || "")) location.href = m.url;
          break;
        case "copy": copy(String(m.text || "")); break;
        case "pdf": print(m); break;
        case "checkUpdate": checkUpdate().then(function (r) { reply(m.id, true, r); }); break;
        case "copilotStatus":
        case "copilotSignOut": reply(m.id, true, NO_COPILOT_SIGN_IN); break;
        case "copilotSignIn":
        case "copilotAsk": reply(m.id, false, { code: "not_configured", message: "Not set up" }); break;
        case "copilotWeb": openAi(COPILOT, "tds-copilot", m); break;
        case "claudeWeb": openAi(CLAUDE, "tds-claude", m); break;
      }
    }
  };

  /* works offline after the first visit, and can be installed as an app */
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("sw.js").catch(function () { }); });
  }
  var offer = null;
  function lang() { try { return JSON.parse(localStorage.getItem("tdsx:lang") || '"en"') === "el" ? "el" : "en"; } catch (e) { return "en"; } }
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    offer = e;
    if (document.getElementById("tdsInstall")) return;
    var b = document.createElement("button");
    b.id = "tdsInstall"; b.type = "button";
    b.textContent = lang() === "el" ? "Εγκατάσταση ως εφαρμογή" : "Install as an app";
    b.style.cssText = "position:fixed;left:16px;bottom:16px;z-index:70;border:0;border-radius:999px;padding:10px 16px;font:600 14px/1.2 Commissioner,system-ui,sans-serif;background:var(--ink,#434343);color:var(--paper,#fff);box-shadow:0 10px 28px -10px rgba(0,0,0,.5);cursor:pointer";
    b.onclick = function () {
      if (!offer) { b.remove(); return; }
      offer.prompt();
      Promise.resolve(offer.userChoice).then(function () { offer = null; b.remove(); });
    };
    document.body.appendChild(b);
  });
  window.addEventListener("appinstalled", function () { var b = document.getElementById("tdsInstall"); if (b) b.remove(); });
})();
