/* TDS Expert on a computer: stands in for the phone app's native side (App.tsx in tds-expert-app), so the app's own
   screens run full screen in a browser, with the same locked data and the same password:
   - the password is asked once per computer (the key stays in this browser; "Lock the app" removes it);
   - data updates: manifest.json and changes/ of this repository, sealed and opened by the page with the key; they are
     kept in this browser, so the app opens with the latest data also without a connection;
   - Copilot and Claude open in a window next to the app with the question and the data copied: browsers don't let one
     site type into another, so the person pastes them there (Ctrl+V, then Enter). Claude gets the question typed in
     from the link (claude.ai/new?q=) and only the data is pasted. A panel at the bottom left says what to do and can
     copy again;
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
    lastCheck = Date.now();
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
  /* 17 Dec 2026: a computer keeps the app open for days, and until now it looked for new data only when it started, so
     a renewed certificate published at noon was not seen until the next day. It now also looks when its window comes
     back to the front (at most every 15 minutes), when the connection comes back, and every hour while it is open. New
     data redraws every tab: Products, Certificates, 3D showroom and Data checks. */
  var lastCheck = 0, started = false, AGAIN_MS = 15 * 60 * 1000, EVERY_MS = 60 * 60 * 1000;
  function backgroundCheck() {
    checkUpdate().then(function (r) {
      if (r.overlay) send({ type: "update", overlay: r.overlay, checkedAt: r.checkedAt });
      else if (r.checkedAt && !r.offline) send({ type: "updateStatus", state: "none", checkedAt: r.checkedAt });
    });
  }
  function checkAgain(wait) {
    if (!started || document.visibilityState === "hidden" || Date.now() - lastCheck < wait) return;
    backgroundCheck();
  }
  document.addEventListener("visibilitychange", function () { checkAgain(AGAIN_MS); });
  window.addEventListener("focus", function () { checkAgain(AGAIN_MS); });
  window.addEventListener("online", function () { checkAgain(0); });
  setInterval(function () { checkAgain(EVERY_MS - 60 * 1000); }, 5 * 60 * 1000);

  /* Copying has to happen while this window still has the focus: once the Copilot or Claude window opens, the browser
     refuses to write to the clipboard (that was why nothing was pasted before 2 Dec 2026). So the text is copied at
     once and synchronously, and only then the other window opens. */
  function copyNow(t) {
    var ok = false, ta = null, had = document.activeElement;
    try {
      ta = document.createElement("textarea"); ta.value = t; ta.setAttribute("readonly", "");
      ta.style.cssText = "position:fixed;top:0;left:0;width:2px;height:2px;padding:0;border:0;opacity:0";
      document.body.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, t.length);
      ok = document.execCommand("copy");
    } catch (e) { ok = false; }
    if (ta) ta.remove();
    try { if (had && had.focus && had !== document.body) had.focus({ preventScroll: true }); } catch (e) { }
    return ok;
  }
  function copyText(t) {
    if (copyNow(t)) return Promise.resolve(true);
    try { if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(t).then(function () { return true; }, function () { return false; }); } catch (e) { }
    return Promise.resolve(false);
  }
  function copy(t) { copyText(t); }
  /* Copilot and Claude: a window on the right part of the screen, next to the app, reused for the next question */
  function side(url, name) {
    var sw = screen.availWidth || 1440, sh = screen.availHeight || 900;
    var w = Math.min(sw, Math.max(520, Math.round(sw * 0.46)));
    var left = (screen.availLeft || 0) + sw - w, top = screen.availTop || 0;
    var win = null;
    try { win = window.open(url, name, "popup=yes,width=" + w + ",height=" + sh + ",left=" + left + ",top=" + top); } catch (e) { win = null; }
    if (win) { try { win.focus(); } catch (e) { } return true; }
    try { win = window.open(url, "_blank"); } catch (e) { win = null; }
    return !!win;
  }
  /* what was handed over last, per service, so "Open Copilot" / "Copy again" give it again */
  var last = {};
  var T = {
    en: {
      copilot: "Copilot", claude: "Claude",
      copied: function (s, n) { return "Copied for " + s + " (" + n + " characters)."; },
      copiedQ: function (s, n) { return "Claude has your question, and the data sheet data is copied (" + n + " characters)."; },
      blocked: function (s) { return "The browser did not let the app copy. Click Copy, then go to the " + s + " window."; },
      steps: function (s) { return "In the " + s + " window: click the message box, press Ctrl+V, then Enter."; },
      stepsQ: "In the Claude window: click at the end of your question, press Ctrl+V (Claude attaches the data as pasted text), then Enter.",
      signin: function (s) { return "The first time, sign in to " + s + " in that window."; },
      again: "Copy again", copyBtn: "Copy", open: function (s) { return "Open " + s; }, shorter: "Copy a shorter version",
      shorterTip: "If Copilot cuts the text off, paste this shorter version (the best matches and part of the catalogue).",
      close: "Close", done: "Copied"
    },
    el: {
      copilot: "Copilot", claude: "Claude",
      copied: function (s, n) { return "Αντιγράφηκε για το " + s + " (" + n + " χαρακτήρες)."; },
      copiedQ: function (s, n) { return "Το Claude έχει ήδη την ερώτησή σας και τα στοιχεία των δελτίων αντιγράφηκαν (" + n + " χαρακτήρες)."; },
      blocked: function (s) { return "Ο browser δεν επέτρεψε την αντιγραφή. Πατήστε Αντιγραφή και μετά πηγαίνετε στο παράθυρο του " + s + "."; },
      steps: function (s) { return "Στο παράθυρο του " + s + ": κάντε κλικ στο πλαίσιο μηνύματος, πατήστε Ctrl+V και μετά Enter."; },
      stepsQ: "Στο παράθυρο του Claude: κάντε κλικ στο τέλος της ερώτησης, πατήστε Ctrl+V (το Claude επισυνάπτει τα στοιχεία ως κείμενο) και μετά Enter.",
      signin: function (s) { return "Την πρώτη φορά, συνδεθείτε στο " + s + " σε εκείνο το παράθυρο."; },
      again: "Αντιγραφή ξανά", copyBtn: "Αντιγραφή", open: function (s) { return "Άνοιγμα " + s; }, shorter: "Αντιγραφή συντομότερης εκδοχής",
      shorterTip: "Αν το Copilot κόβει το κείμενο, επικολλήστε αυτή τη συντομότερη εκδοχή (οι καλύτερες αντιστοιχίες και μέρος του καταλόγου).",
      close: "Κλείσιμο", done: "Αντιγράφηκε"
    }
  };
  function tr() { return T[lang()] || T.en; }
  function num(n) { try { return n.toLocaleString(lang() === "el" ? "el-GR" : "en-GB"); } catch (e) { return String(n); } }
  function el(tag, css, text) { var e = document.createElement(tag); if (css) e.style.cssText = css; if (text != null) e.textContent = text; return e; }
  var BTN = "border:1px solid var(--line,#d8d8d8);background:var(--card,#fff);color:var(--ink,#222);border-radius:999px;padding:7px 13px;font:600 13px/1.2 Commissioner,system-ui,sans-serif;cursor:pointer";
  var BTN1 = "border:0;background:var(--accent,#b72d2d);color:#fff;border-radius:999px;padding:8px 14px;font:600 13px/1.2 Commissioner,system-ui,sans-serif;cursor:pointer";
  /* a panel in the app window (left side, so the Copilot / Claude window on the right does not cover it) */
  function banner(name, ok) {
    var x = last[name]; if (!x) return;
    var t = tr(), s = t[name === "tds-claude" ? "claude" : "copilot"];
    var old = document.getElementById("tdsAiBar"); if (old) old.remove();
    var b = el("div", "position:fixed;left:16px;bottom:16px;z-index:80;max-width:min(440px,calc(100vw - 32px));background:var(--paper,#fff);color:var(--ink,#222);border:1px solid var(--line,#d8d8d8);border-left:5px solid " + (ok ? "#2e7d32" : "var(--accent,#b72d2d)") + ";border-radius:14px;padding:14px 16px 12px;box-shadow:0 18px 44px -14px rgba(0,0,0,.45);font:14px/1.45 Commissioner,system-ui,sans-serif");
    b.id = "tdsAiBar"; b.setAttribute("role", "status");
    var x1 = el("button", "position:absolute;top:6px;right:8px;border:0;background:none;color:inherit;font:20px/1 system-ui;cursor:pointer;padding:4px 6px", "×");
    x1.type = "button"; x1.setAttribute("aria-label", t.close); x1.onclick = function () { b.remove(); };
    var h = el("div", "font-weight:700;margin:0 22px 4px 0", ok ? (x.q ? t.copiedQ(s, num(x.copy.length)) : t.copied(s, num(x.copy.length))) : t.blocked(s));
    var st = el("div", "font-weight:600;color:var(--accent,#b72d2d);margin:6px 0 2px", x.q ? t.stepsQ : t.steps(s));
    var si = el("div", "font-size:12.5px;opacity:.75;margin-bottom:10px", t.signin(s));
    var acts = el("div", "display:flex;flex-wrap:wrap;gap:8px");
    var c = el("button", ok ? BTN : BTN1, ok ? t.again : t.copyBtn); c.type = "button";
    c.onclick = function () { copyText(x.copy).then(function (y) { if (y) { c.textContent = t.done + " ✓"; setTimeout(function () { c.textContent = t.again; }, 2500); } }); };
    var o = el("button", ok ? BTN1 : BTN, t.open(s)); o.type = "button";
    o.onclick = function () { copyNow(x.copy); side(x.url, name); };
    acts.appendChild(c); acts.appendChild(o);
    if (x.short) {
      var sh = el("button", BTN, t.shorter); sh.type = "button"; sh.title = t.shorterTip;
      sh.onclick = function () { copyText(x.short).then(function (y) { if (y) { sh.textContent = t.done + " ✓"; setTimeout(function () { sh.textContent = t.shorter; }, 2500); } }); };
      acts.appendChild(sh);
    }
    b.appendChild(x1); b.appendChild(h); b.appendChild(st); b.appendChild(si); b.appendChild(acts);
    document.body.appendChild(b);
  }
  /* Claude: claude.ai fills a new chat from ?q=, so the question is typed for the person and only the data is pasted.
     Copilot cannot be filled from a link (Microsoft turned that off), so everything is pasted there. */
  var Q_MAX = 1800;
  function openAi(url, name, m) {
    var text = String(m.text || "");
    if (text) {
      var x = { url: url, copy: m.data ? text + "\n\n" + m.data : text, short: m.short ? String(m.short) : "", q: "" };
      if (name === "tds-claude" && m.data) {
        var q = String(m.question || text.split("\n\n")[0] || "").trim();
        var link = url + "?q=" + encodeURIComponent(q + "\n\n" + (lang() === "el" ? "(Τα στοιχεία των δελτίων TDS και οι οδηγίες για την απάντηση είναι στο κείμενο που επικόλλησα.)" : "(The TDS data and how to answer are in the pasted text.)"));
        if (q && link.length <= Q_MAX * 3) { x.url = link; x.q = q; }
      }
      last[name] = x;
    }
    var cur = last[name];
    if (!cur) { side(url, name); return; }
    var ok = copyNow(cur.copy);
    if (ok) { side(cur.url, name); banner(name, true); return; }
    /* the synchronous copy was refused: try the clipboard API before the other window takes the focus */
    copyText(cur.copy).then(function (y) { side(cur.url, name); banner(name, y); });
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
          started = true;
          backgroundCheck();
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
