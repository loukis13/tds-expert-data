/* TDS Expert laptop preview: stands in for the phone app's native side (App.tsx in tds-expert-app), so the phone
   screens run in a browser exactly as in the app. Same messages as the app:
   - init: the phone settings and the key remembered for this browser tab (the password is asked once per tab);
   - data updates: manifest.json and changes/ of this repository, sealed, opened by the page with the key;
   - copy, open, PDF (the browser's print window, where it can be saved as PDF);
   - Copilot and Claude: a new browser tab, with the question and the data copied (on a phone they open in the app).
   Built into docs/preview/app.html by tools/build-preview.py. */
(function () {
  var q = new URLSearchParams(location.search);
  var OS = q.get("os") === "android" ? "android" : "ios";
  var DATA_URL = "https://raw.githubusercontent.com/loukis13/tds-expert-data/main/";
  var KEY = "tds-preview-key";
  var settings = {
    platform: OS,
    version: "__VERSION__",
    claudeUrl: "https://claude.ai/artifact/CnwDiBrXKpD5J7hRpCtzbD",
    insets: OS === "ios" ? { top: 59, bottom: 34 } : { top: 32, bottom: 20 }
  };
  window.TDS_APP = Object.assign({ inbox: [], receive: function (m) { this.inbox.push(m); } }, settings);

  var overlay = null;
  function send(m) { if (window.TDS_APP && window.TDS_APP.receive) window.TDS_APP.receive(m); }
  function reply(id, ok, value) { send(ok ? { type: "reply", id: id, ok: true, value: value } : { type: "reply", id: id, ok: false, error: value }); }
  function frame(m) { try { if (window.parent && window.parent !== window) window.parent.postMessage(Object.assign({ tdsPreview: 1 }, m), location.origin); } catch (e) {} }
  function key(v) {
    try {
      if (v === undefined) return sessionStorage.getItem(KEY);
      if (v) sessionStorage.setItem(KEY, v); else sessionStorage.removeItem(KEY);
    } catch (e) { return null; }
    return null;
  }

  function sealed(x, kind) {
    return !!x && typeof x === "object" && x.v === 1 && x.kind === kind && typeof x.version === "string"
      && typeof x.epk === "string" && typeof x.nonce === "string" && typeof x.ct === "string";
  }
  function getText(path) {
    return fetch(DATA_URL + path, { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(path + " " + r.status); return r.text(); });
  }
  /* the same as applyManifest in the app (src/updates.ts) */
  async function applyManifest(cur, man) {
    cur = cur || { v: 2, sync: null, files: [] };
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
      if (r.changed) { overlay = r.bundle; return { overlay: overlay, checkedAt: at }; }
      return { checkedAt: at };
    } catch (e) {
      return { offline: true };
    }
  }

  function copy(t) { try { navigator.clipboard.writeText(t).catch(function () {}); } catch (e) {} }
  function openAi(name, url, m) {
    var text = String(m.text || "");
    if (text) copy(m.data ? text + "\n\n" + m.data : text);
    window.open(url, "_blank", "noopener");
    if (text) frame({ ai: name });
  }
  function print(m) {
    var w = window.open("", "_blank");
    if (!w) { reply(m.id, false, { code: "failed" }); return; }
    w.document.open(); w.document.write(String(m.html || "")); w.document.close();
    setTimeout(function () { try { w.focus(); w.print(); } catch (e) {} }, 500);
    reply(m.id, true, { ok: true });
  }

  var NO_COPILOT_SIGN_IN = { configured: false, signedIn: false, name: "", email: "" };
  window.ReactNativeWebView = {
    postMessage: function (raw) {
      var m;
      try { m = JSON.parse(raw); } catch (e) { return; }
      switch (m.type) {
        case "ready":
          send(Object.assign({ type: "init" }, settings, { sk: key() || null, overlay: overlay, checkedAt: "" }));
          break;
        case "loaded":
          frame({ loaded: 1 });
          checkUpdate().then(function (r) {
            if (r.overlay) send({ type: "update", overlay: r.overlay, checkedAt: r.checkedAt });
            else if (r.checkedAt) send({ type: "updateStatus", state: "none", checkedAt: r.checkedAt });
          });
          break;
        case "unlocked": if (typeof m.sk === "string") key(m.sk); break;
        case "forget": key(null); if (m.reload) location.reload(); break;
        case "open": if (/^https?:\/\//i.test(m.url || "")) window.open(m.url, "_blank", "noopener"); break;
        case "copy": copy(String(m.text || "")); break;
        case "pdf": print(m); break;
        case "checkUpdate": checkUpdate().then(function (r) { reply(m.id, true, r); }); break;
        case "sheet": frame({ sheet: !!m.open }); break;
        case "copilotStatus":
        case "copilotSignOut": reply(m.id, true, NO_COPILOT_SIGN_IN); break;
        case "copilotSignIn":
        case "copilotAsk": reply(m.id, false, { code: "not_configured", message: "Not set up" }); break;
        case "copilotWeb": openAi("Copilot", "https://m365.cloud.microsoft/chat", m); break;
        case "claudeWeb": openAi("Claude", "https://claude.ai/new", m); break;
      }
    }
  };
})();
