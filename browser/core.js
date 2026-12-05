// AI Code Lockout Watch: the pure logic (no page access), shared by the page script and the tests.
(function (root) {
  const MARK = "\u{1F512} Lockout";
  // past/ongoing edit words an AI uses when it reports what it touched
  const VERBS = /\b(edit(ed|ing)?|creat(ed|ing)|modif(ied|ying)|updat(ed|ing)|chang(ed|ing)|wrote|writing|rewr(ote|iting|itten)|delet(ed|ing)|remov(ed|ing)|renam(ed|ing)|mov(ed|ing)|replac(ed|ing)|refactor(ed|ing)|overwr(ote|iting|itten)|fix(ed|ing)|added)\b/i;

  function projectKey(href) {
    const u = new URL(href);
    const p = u.pathname.split("/").filter(Boolean);
    let id;
    if (/lovable/.test(u.host)) { const i = p.indexOf("projects"); id = i >= 0 ? p[i + 1] : p[0]; }
    else if (/bolt/.test(u.host)) { id = p[0] === "~" ? p[1] : p[0]; }
    else if (/v0\./.test(u.host)) { const i = p.indexOf("chat"); id = i >= 0 ? p[i + 1] : p[0]; }
    else { id = p.slice(0, 2).join("/"); }
    return u.host + "/" + (id || "home");
  }

  function normalize(f) { return String(f || "").trim().replace(/\\/g, "/").replace(/^\.?\//, ""); }
  function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

  // "src/pages/Login.tsx" matches that full path, or "Login.tsx" said on its own
  // (but NOT "src/other/Login.tsx", which is a different file).
  function fileRe(f) {
    f = normalize(f);
    const base = f.split("/").pop();
    const alts = [f];
    if (base && base !== f) alts.push(base);
    return new RegExp("(^|[^\\w./-])(" + alts.map(escapeRe).join("|") + ")(?![\\w-]|\\.\\w)", "i");
  }

  // Which locked files does this piece of AI text say it changed?
  function findHits(text, locks) {
    text = String(text || "");
    if (!text || text.includes(MARK)) return [];          // our own reminder / our own messages
    if (!VERBS.test(text)) return [];                      // just mentioned, not changed
    return (locks || []).filter((f) => normalize(f) && fileRe(f).test(text));
  }

  function buildReminder(locks) {
    return "\n\n" + MARK + ": these files are finished and locked. Do NOT edit, rewrite, rename, move or delete them: " +
      locks.map(normalize).join(", ") +
      ". If a change to one is truly needed, stop and ask me first, saying exactly what you would change.";
  }

  function buildUndoAsk(file) {
    return MARK + ": you just changed " + normalize(file) + ", which is locked. Undo exactly that change and put " +
      normalize(file) + " back the way it was before your last message. Don't change anything else.";
  }

  const api = { MARK, projectKey, normalize, fileRe, findHits, buildReminder, buildUndoAsk };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.LockoutCore = api;
})(typeof self !== "undefined" ? self : this);
