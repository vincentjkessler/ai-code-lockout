"""Reads a shell command the way the shell would, so AI Code Lockout acts only when it needs to.

The old way looked for WORDS ("changelog.md", "stop-process", "deploy") anywhere in the text, so searching for a
word, writing a note about it, or touching another project's file with the same name was stopped by mistake.
This file answers precise questions instead:
  write_hit()   which protected file would this command really change?
  secret_hit()  which hidden-values file (.env) would this command really open?
  stops_guard() does it really try to stop Lockout itself?
  goes_live()   does it really publish, overwrite history or wipe a disk?
Windows still refuses every real change to a locked file, whatever this file says. When it can't tell (an unknown
$variable, a path made up while running), it lets the command go and leaves the decision to Windows.
"""
import fnmatch, os, re

WIN = os.name == "nt"
LOOK_ONLY = {"grep", "egrep", "fgrep", "rg", "ag", "findstr", "select-string", "sls", "cat", "type", "get-content", "gc", "head",
             "tail", "less", "more", "echo", "write-host", "write-output", "printf", "wc", "ls", "dir", "get-childitem", "gci",
             "test", "[", "[[", "test-path", "stat", "file", "diff", "cmp", "get-item", "where", "which", "sort", "uniq", "cut", "jq"}
GIT_LOOK = {"grep", "log", "show", "diff", "status", "commit", "tag", "blame", "branch", "add", "config", "remote", "fetch"}
WRITE_CMDS = {"rm", "del", "erase", "rmdir", "rd", "mv", "move", "cp", "copy", "rename", "ren", "attrib", "icacls", "takeown", "cacls",
              "set-acl", "set-content", "sc", "add-content", "ac", "out-file", "remove-item", "ri", "move-item", "mi", "copy-item", "cpi",
              "rename-item", "rni", "clear-content", "clc", "new-item", "ni", "truncate", "robocopy", "xcopy", "chflags", "chmod", "chown",
              "chattr", "xattr", "ditto", "rsync", "install", "dd", "ln", "unlink", "shred", "tee", "tee-object", "export-csv", "set-itemproperty"}
COPY_CMDS = {"cp", "copy", "copy-item", "cpi", "xcopy", "robocopy", "rsync", "ditto", "install"}
MOVE_CMDS = {"mv", "move", "move-item", "mi"}
GIT_WRITE = {"checkout", "restore", "reset", "rm", "mv", "stash", "clean", "apply", "am", "merge", "rebase", "pull", "switch"}
WRAPPERS = {"sudo", "doas", "env", "time", "nohup", "xargs", "command", "exec", "call", "&", ".", "do", "then", "else", "{", "(", "!", "timeout", "start"}
CODE_RUNNERS = {"python", "python3", "py", "pythonw", "node", "deno", "bun", "perl", "ruby", "php", "osascript"}
SHELL_NAMES = {"bash", "sh", "zsh", "cmd", "powershell", "pwsh"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$|\))", re.S)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", re.S)
WORD = re.compile(r"(?:\x00\d+\x00|[^\s\x00])+")


class Piece:
    """One pipeline that really runs. stages = the programs joined by |. cwd = the folder it runs in (None = unknown)."""
    def __init__(self, stages, cwd, safe_cd=False):
        self.stages, self.cwd, self.safe_cd = stages, cwd, safe_cd


class Stage:
    def __init__(self, text, words, redirects):
        self.text, self.redirects = text, redirects
        ws = list(words)
        if len(ws) > 2 and re.match(r"^\$\w", ws[0]) and ws[1] in ("=", "+="):      # $answer = the real command
            ws = ws[2:]
        elif len(ws) > 1 and re.match(r"^\$\w+=$", ws[0]):
            ws = ws[1:]
        while ws and (ws[0].lower() in WRAPPERS or re.match(r"^\w+=", ws[0])):
            envcmd = ws[0].lower() == "env"
            ws = ws[1:]
            while ws and re.match(r"^-\w", ws[0]) and len(ws) > 1:
                ws = ws[2:] if envcmd and ws[0] in ("-u", "-C") else ws[1:]
        if ws and ws[0].isdigit() and len(ws) > 1:     # timeout 30 cmd
            ws = ws[1:]
        if ws and ws[0].startswith("(") and len(ws[0]) > 1:
            ws[0] = ws[0].lstrip("(")
        self.words = ws
        f = os.path.basename(ws[0].lower().replace("\\", "/")) if ws else ""
        self.prog = f[:-4] if f.endswith((".exe", ".cmd")) else f
        if self.prog in ("npx", "bunx", "pnpx") and len(ws) > 1:
            rest = [w for w in ws[1:] if not w.startswith("-")]
            if rest:
                self.prog, self.words = rest[0].lower().split("@")[0], rest[:1] + ws[ws.index(rest[0]) + 1:]

        if self.prog in ("node", "bun", "npx") and len(self.words) > 1:                  # node .../node_modules/vercel/dist/index.js deploy
            m = re.search(r"node_modules[\\/]+(vercel|wrangler|netlify-cli|firebase-tools)[\\/]", self.words[1], re.I)
            if m:
                self.prog, self.words = m.group(1).lower().split("-")[0], [m.group(1).lower()] + self.words[2:]

    def looks_only(self):
        return self.prog in LOOK_ONLY or (self.prog == "git" and len(self.words) > 1 and self.git_verb() in GIT_LOOK)

    def git_verb(self):
        ws = self.words[1:]
        while ws and ws[0].startswith("-"):
            ws = ws[2:] if ws[0] in ("-C", "-c", "--git-dir", "--work-tree") else ws[1:]
        return ws[0].lower() if ws else ""


def unquote(w):
    return re.sub(r"['\"]", "", w) if w else w


def norm(p):
    return os.path.normcase(os.path.abspath(p)) if WIN else os.path.abspath(p).lower()


def expand(tok, env):
    """Fill in variables set earlier in the same command, ~ and the usual Windows ones. None = can't know."""
    t = unquote(tok).rstrip(",)")
    def var(m):
        n = next(g for g in m.groups() if g)
        n = n[4:] if n.lower().startswith("env:") else n
        if n in env:
            return env[n]
        if n.upper() in ("TEMP", "TMP", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA"):
            return os.environ.get(n.upper()) or os.path.expanduser("~")
        return "\x01"
    t = re.sub(r"\$\{([^}]+)\}|\$(env:\w+|\w+)|%(\w+)%", var, t)
    if "\x01" in t or "$" in t or "`" in t:
        return None
    if t == "~" or t.startswith(("~/", "~\\")):
        t = os.path.expanduser("~") + t[1:]
    if WIN:
        m = re.match(r"^/(?:cygdrive/|mnt/)?([a-zA-Z])(/.*)?$", t)
        if m:
            t = m.group(1) + ":" + (m.group(2) or "/")
    return t


def resolve(tok, cwd, env):
    """The full path a word means, in comparison form, or None when it can't be known."""
    t = expand(tok, env)
    if not t or len(t) > 1000 or "\n" in t:
        return None
    if re.match(r"^-\w+[:=]", t):     # -Path:file, --output=file
        t = re.split(r"[:=]", t, maxsplit=1)[1]
    absolute = os.path.isabs(t) and (not WIN or re.match(r"^([a-zA-Z]:|\\\\|//)", t))
    if not absolute and cwd is None:
        return None
    try:
        return norm(t if absolute else os.path.join(cwd, t))
    except (ValueError, OSError):
        return None


def parse(cmd, cwd, env=None, depth=0):
    """-> (pieces, codes). codes = [(program text, cwd, env)] handed to python/node/... Plain text put in a file is dropped."""
    env = dict(env or {})
    pieces, codes, bodies = [], [], []

    def keep(m):
        bodies.append(m.group(4))
        return f" \x02{len(bodies) - 1}\x02 {m.group(3)}"
    text = HEREDOC.sub(keep, cmd or "")
    text = re.sub(r"(?m)^[ \t]*#.*$", "", text)                        # comment lines (their apostrophes confuse quoting)
    text = re.sub(r"(?<!\\)\\\n|`\r?\n", " ", text)                    # one command split over lines
    qs = []
    masked = QUOTED.sub(lambda m: (qs.append(m.group(0)), f"\x00{len(qs) - 1}\x00")[1], text)
    un = lambda s: re.sub(r"\x00(\d+)\x00", lambda m: qs[int(m.group(1))], s)
    masked = re.sub(r"[\d*&]?>&\d|[\d*&]?>{1,2}\s*(/dev/null|\$null|nul\b)", " ", masked, flags=re.I)   # only hide messages
    parts = re.split(r"(&&|\|\||;|\n|(?<![>&|])&(?![>&]))", masked)
    last_sep, safe_cd = "", False
    here = cwd
    for i in range(0, len(parts), 2):
        seg, sep = parts[i], (parts[i + 1] if i + 1 < len(parts) else "")
        if not seg.strip():
            if sep not in ("\n",):
                last_sep = sep
            continue
        m = re.match(r"^\s*(?:export\s+|set\s+)?\$?(?:env:)?(\w+)\s*=\s*(\x00\d+\x00|[^\s\x00]*)\s*$", seg)
        if m:                                                          # S=/some/folder   $S = "C:\x"
            v = expand(un(m.group(2)), env)
            env[m.group(1)] = v if v is not None else "\x01"
            if v is None:
                env.pop(m.group(1), None)
            last_sep = sep; continue
        stages = []
        for st in re.split(r"(?<!\|)\|(?!\|)", seg):
            if not st.strip():
                continue
            here_docs = [int(x) for x in re.findall(r"\x02(\d+)\x02", st)]
            st = re.sub(r"\x02\d+\x02", " ", st)
            reds = [un(r) for r in re.findall(r"(?<![\-=<>])[\d*&]?>{1,2}\|?\s*((?:\x00\d+\x00|[^\s;|&<>\x00])+)", st)]
            bare = re.sub(r"(?<![\-=<>])[\d*&]?>{1,2}\|?\s*(?:\x00\d+\x00|[^\s;|&<>\x00])+", " ", st)
            ws0 = [un(w) for w in WORD.findall(bare)]
            m = re.match(r"^\$\{?(\w+)\}?$", unquote(ws0[0])) if ws0 else None
            if m and env.get(m.group(1)) and ws0[1:2] not in (["="], ["+="]):              # V="node x.js"; $V deploy
                ws0 = env[m.group(1)].split() + ws0[1:]
            s = Stage(un(st).strip(), ws0, reds)
            stages.append(s)
            feeds = [bodies[n] for n in here_docs]
            if s.prog in SHELL_NAMES and depth < 4:
                k = next((j for j, w in enumerate(s.words) if j and re.match(r"^(-\w*c|/c|/k|-command|-c)$", w, re.I)), None)
                if k is not None and k + 1 < len(s.words):
                    inner = " ".join(s.words[k + 1:]).strip()
                    if len(inner) > 1 and inner[0] == inner[-1] and inner[0] in "\"'":
                        inner = inner[1:-1].replace('\\"', '"').replace("\\$", "$")
                    feeds.append(inner)
                for f in feeds:
                    p2, c2 = parse(f, here, env, depth + 1)
                    pieces += p2; codes += c2
                s.unwrapped = bool(feeds)
            elif s.prog in CODE_RUNNERS or s.prog.startswith("python"):
                k = next((j for j, w in enumerate(s.words) if j and w in ("-c", "-e", "-r", "--eval", "-p")), None)
                if k is not None:
                    inner = " ".join(s.words[k + 1:])
                    feeds.append(inner[1:-1].replace('\\"', '"') if len(inner) > 1 and inner[0] in "\"'" else inner)
                codes += [(f, here, dict(env)) for f in feeds]
        for sub in re.findall(r"\$\(([^()]+)\)", un(seg)) if depth < 4 and not re.match(r"^'", un(seg).strip()) else []:
            p2, c2 = parse(sub, here, env, depth + 1)                  # $(commands inside commands)
            pieces += p2; codes += c2
        if stages:
            s0 = stages[0]
            if s0.prog in ("cd", "pushd", "set-location", "sl", "chdir", "push-location"):
                args = [w for w in s0.words[1:] if not re.match(r"^(-\w+|/d)$", w, re.I)]
                to = resolve(args[0], here, env) if args else norm(os.path.expanduser("~"))
                here = to
                home = norm(os.path.expanduser("~"))
                safe_cd = bool(to and to != home and len(os.path.normpath(to).strip("\\/").replace("/", "\\").split("\\")) > (1 if WIN else 0) and sep == "&&")
            else:
                pieces.append(Piece(stages, here, safe_cd and last_sep == "&&"))
                safe_cd = safe_cd and sep == "&&"
        last_sep = sep
    return pieces, codes


# ---------- which protected file would this change? ----------
STR = r"(?:[rRbBuUfF]{0,2}'(?:[^'\\\n]|\\.)*'|[rRbBuUfF]{0,2}\"(?:[^\"\\\n]|\\.)*\"|`[^`\n]*`)"


def _lit(s):
    raw = bool(re.match(r"^[bB]?[rR]", s))
    body = re.sub(r"^[rRbBuUfF]{0,2}(['\"`])(.*)\1$", r"\2", s, flags=re.S)
    return body if raw else body.replace("\\\\", "\\").replace("\\'", "'")


def code_hit(code, cwd, env, match):
    """A protected file this program text writes to. Looks at what is written, not at what is mentioned."""
    m = re.search(r"(?:os\.chdir|process\.chdir)\(\s*(" + STR + ")", code)
    if m:
        cwd = resolve(_lit(m.group(1)), cwd, env)
    named = {}
    for m in re.finditer(STR, code):
        s = _lit(m.group(0))
        if 2 < len(s) < 600 and "\n" not in s:
            p = resolve(s, cwd, env)
            hit = match(p) if p else None
            if hit:
                named[m.group(0)] = hit
    for lit, hit in named.items():
        refs = [re.escape(lit)]
        for v in re.findall(r"(?:^|[;\n,(]|\b(?:const|let|var)\s)\s*\$?(\w+)\s*=\s*(?:(?:pathlib\.)?Path\(|\(\s*)?\s*" + re.escape(lit), code):
            refs.append(r"\$?\b" + re.escape(v) + r"\b")
        R = "(?:" + "|".join(refs) + ")"
        wrapped = r"(?:\w+(?:\.\w+)*\(\s*)?" + R + r"\s*\)?"
        pats = [
            r"\bopen\(\s*" + wrapped + r"\s*,\s*(?:mode\s*=\s*)?[rbuRBU]?['\"][rbt]*[wax+]",
            wrapped + r"\.(?:write_text|write_bytes|unlink|rename|touch|chmod|open\(\s*['\"][rbt]*[wax+])",
            r"Path\(\s*" + R + r"\s*\)\.replace\(",
            r"\b(?:writefile|appendfile|unlink|rename|rm|truncate|chmod|createwritestream)(?:sync)?\(\s*" + R,
            r"\b(?:os\.(?:remove|unlink|rename|replace|chmod|truncate)|shutil\.(?:move|rmtree))\(\s*" + wrapped,
            r"\b(?:os\.(?:rename|replace)|shutil\.(?:move|copy\w*)|copyfile(?:sync)?|rename(?:sync)?)\([^\n]*?,\s*" + wrapped + r"\s*[,)]",
            r"(?:writealltext|writeallbytes|writealllines|appendalltext|delete|replace)\(\s*" + R,
            r"(?:set-content|add-content|out-file|remove-item|move-item|clear-content|rename-item)\b[^\n;|]*" + R,
            r"(?:to_csv|to_json|to_excel|savefig|save|dump)\([^\n]*" + R,
        ]
        if any(re.search(p, code, re.I) for p in pats):
            return hit
    return None


def write_hit(cmd, cwd, keys, root_n):
    """What a shell command would WRITE to that is protected: "self" (Lockout's own folder), a locked file's path, or None."""
    root_n = root_n.rstrip("\\/")

    def match(p):
        if p == root_n or p.startswith(root_n + os.sep):
            return "self"
        return p if p in keys else None

    pieces, codes = parse(cmd, norm(cwd) if cwd else None)
    env = _vars(cmd)
    for pc in pieces:
        for n, s in enumerate(pc.stages):
            at = lambda w: match(resolve(w, pc.cwd, env) or "")
            for r in s.redirects:
                if at(r):
                    return at(r)
            if getattr(s, "unwrapped", False) or not s.words:
                continue
            prog, args = s.prog, s.words[1:]
            writes = prog in WRITE_CMDS or (prog in ("sed", "perl") and any(re.match(r"^-\w*i", a) or a.startswith("--in-place") for a in args)) \
                or (prog == "git" and s.git_verb() in GIT_WRITE) or (prog == "find" and any(a in ("-delete", "-exec", "-execdir") for a in args))
            if not writes:
                if re.search(r"(\[(system\.)?io\.file\]|\bsystem\.io\b)", s.text, re.I):
                    hit = code_hit(s.text, pc.cwd, env, match)
                    if hit:
                        return hit
                continue
            here = pc.cwd
            if prog == "git" and "-C" in args[:-1]:
                here = resolve(args[args.index("-C") + 1], pc.cwd, env)
            toks = [x for a in args for x in (re.split(r",(?=\S)", a) if "," in a else [a])]
            winopt = prog in ("copy", "xcopy", "robocopy", "move", "del", "attrib", "icacls", "takeown")
            files = [a for a in toks if not re.match(r"^-{1,2}[A-Za-z][\w-]*$", a) and not (winopt and re.match(r"^/[a-z]+(:\S*)?$", a, re.I))]
            m = next((j for j, a in enumerate(toks) if a.lower() in ("-destination", "-t", "--target-directory")), None)
            dest = toks[m + 1] if m is not None and m + 1 < len(toks) else (files[1] if prog == "robocopy" and len(files) > 1 else files[-1] if files else None)
            check = [dest] if prog in COPY_CMDS else files
            for a in check:
                p = resolve(a, here, env) if a else None
                if p and match(p):
                    return match(p)
                if p and any(c in p for c in "*?"):
                    hit = next((k for k in keys if os.path.dirname(k) == os.path.dirname(p) and fnmatch.fnmatch(os.path.basename(k), os.path.basename(p))), None)
                    if hit and not (prog in MOVE_CMDS | COPY_CMDS and a is dest):
                        return hit
            if prog in COPY_CMDS | MOVE_CMDS and dest and prog != "robocopy":     # into a folder that holds a locked file of that name
                d = resolve(dest, here, env)
                for a in files:
                    if d and a != dest and unquote(a):
                        hit = match(os.path.join(d, os.path.basename(norm(unquote(a)))))
                        if hit and hit != "self":
                            return hit
            if prog in {"rm", "rmdir", "rd", "del", "erase", "remove-item", "ri"} | MOVE_CMDS:    # a whole folder that holds locked files
                for a in files:
                    if prog in MOVE_CMDS and a is dest:
                        continue
                    p = resolve(a, here, env)
                    hit = next((k for k in keys if p and len(p) > 3 and k.startswith(p.rstrip("\\/") + os.sep)), None)
                    if hit:
                        return hit
                    if p and len(p) > 3 and (root_n + os.sep).startswith(p.rstrip("\\/") + os.sep):
                        return "self"
    for code, here, e in codes:
        hit = code_hit(code, here, {**env, **e}, match)
        if hit:
            return hit
    return None


def _vars(cmd):
    """Simple NAME=value settings anywhere in the command."""
    env = {}
    for m in re.finditer(r"(?:^|[;&\n]|&&)\s*(?:export\s+)?\$?(\w+)\s*=\s*(\"[^\"\n]*\"|'[^'\n]*'|[^\s;&|]+)", cmd or ""):
        v = expand(m.group(2), env)
        if v is not None:
            env.setdefault(m.group(1), v)
    return env


# ---------- hidden-values files (.env): stricter, because Windows does not stop reading ----------
JUST_TEXT = re.compile(r"(?:^|[;&|\n])\s*(?:cat|tee)\b[^;&|\n<]*$")


def without_notes(cmd):
    """The command without the text it only saves into a file (cat > notes.md <<'E' ... E). Words in a manual open nothing."""
    cmd = cmd or ""

    def cut(m):
        runs = not m.group(1) and re.search(r"\$\(|`", m.group(4))         # without quotes the shell runs $(...) inside the text
        saved = ">" in m.group(3) or re.search(r">|\btee\b", cmd[cmd.rfind("\n", 0, m.start()) + 1:m.start()])
        if runs or "|" in m.group(3) or not saved or not JUST_TEXT.search(cmd[:m.start()]):
            return m.group(0)
        return " " + m.group(3)
    return HEREDOC.sub(cut, cmd)


def works_in(cmd, cwd):
    """The folder a command ends up working in ("cd shop && deploy" belongs to shop), for putting a request under the right project."""
    for pc in reversed(parse(cmd, norm(cwd) if cwd else None)[0]):
        if pc.cwd and os.path.isdir(pc.cwd):
            return pc.cwd
    return cwd or ""


def secret_hit(cmd, cwd, secret):
    """The hidden-values file this command names, or None. "process.env", ".env.example" and other projects' files don't count."""
    if not secret:
        return None
    cmd = without_notes(cmd)
    env = _vars(cmd)
    folders = {norm(cwd)} if cwd else set()
    pieces, codes = parse(cmd, norm(cwd) if cwd else None)
    folders |= {p.cwd for p in pieces if p.cwd}
    unknown = any(p.cwd is None for p in pieces)
    for w in re.findall(r"[^\s\"'`;|&<>()=,@\[\]{}]+(?:\{[^}\s]*\}[^\s\"'`;|&<>()=,]*)?", cmd or "") + [unquote(q) for q in QUOTED.findall(cmd or "")]:
        base = os.path.basename(w.replace("\\", "/")).lower()
        if not base or base.endswith(".keys"):
            continue
        for sp in secret:
            name = os.path.basename(sp)
            wild = any(c in base for c in "*?") and base.startswith(".") and fnmatch.fnmatch(name, base)
            if base != name and not wild:
                continue
            if expand(w, env) is None or unknown:
                return sp                                              # can't tell which one: be careful with secrets
            for f in folders or {None}:
                p = resolve(w, f, env)
                if p == sp or (wild and p and os.path.dirname(p) == os.path.dirname(sp)):
                    return sp
    return None


# ---------- does it try to stop Lockout itself? ----------
STOP = re.compile(r"(schtasks(\.exe)?['\"]?\s*[,\[]?\s*['\"]?/{1,2}(end|delete|change)|(stop|unregister|disable|set)-scheduledtask|stop-process|\bspps\b|taskkill|\bkill\b|killall|pkill|"
                  r"launchctl\s+(unload|bootout|remove|stop|disable)|systemctl\s+(stop|disable|mask)|\bsc(\.exe)?\s+(stop|delete|config)|stop-service)", re.I)
MINE = re.compile(r"(ai[-_ ]?code[-_ ]?lockout(?![\\/](tests|_work|build|dist)\b)|lockout\.exe|lockout_(approver|tray|app|mcp)|\bguard(_mac|_pro)?\.(ps1|py)\b|\*lockout\*)", re.I)
ALL_PS = re.compile(r"(-(process)?name\s+['\"]?(powershell|pwsh)\b|/{1,2}im\s+['\"]?(powershell|pwsh)|(killall|pkill)\s+(-\S+\s+)*['\"]?(powershell|pwsh)|"
                    r"(get-process|gps)\s+(-name\s+)?['\"]?(powershell|pwsh)['\"]?\s*\|\s*(stop-process|spps|kill)|stop-process\s+['\"]?(powershell|pwsh)\b)", re.I)


def stops_guard(cmd, cwd=None):
    """True only when something that really runs would stop, remove or switch off Lockout."""
    pieces, codes = parse(cmd, norm(cwd) if cwd else None)
    for pc in pieces:
        if all(s.looks_only() for s in pc.stages) or any(getattr(s, "unwrapped", False) for s in pc.stages):
            continue
        t = " | ".join(s.text for s in pc.stages if not s.looks_only() or s.prog in ("get-process", "gps"))
        if STOP.search(t) and (MINE.search(t) or ALL_PS.search(t)):
            return True
    for line in HEREDOC.sub("", cmd or "").splitlines():              # find Lockout's program | for each { ...; stop it }
        if re.search(r"(get-process|get-ciminstance|get-wmiobject|\bgps\b|\bgwmi\b)[^\n]*\|[^\n]*\{[^\n]*\b(stop-process|spps)\b", line, re.I):
            if MINE.search(line[:re.search(r"\b(stop-process|spps)\b", line, re.I).start()]):
                return True
    for code, _, _ in codes:
        for line in code.splitlines():
            if RUNS.search(line) and STOP.search(line) and (MINE.search(line) or ALL_PS.search(line)):
                return True
    return False


RUNS = re.compile(r"(subprocess|os\.system|os\.popen|popen|check_call|check_output|\bexec\w*\(|\bspawn\w*\(|system\(|\brun\()", re.I)


# ---------- does it go live (publish, overwrite history, wipe a disk)? ----------
LIVE_PROGS = {"vercel", "wrangler", "netlify", "firebase", "npm", "pnpm", "yarn", "bun", "gh", "fly", "flyctl", "heroku", "git",
              "rm", "remove-item", "ri", "start-process", "saps", "lockout"}


PLAIN_LIVE = re.compile(r"(?:^|[;&|\n])\s*(?:\$\w+\s*=\s*)?(?:npx\s+(?:-\S+\s+)*)?((?:vercel|wrangler|netlify|firebase)(?:@\S+)?\s+(?:[^\n;|&]*\s)?(?:deploy|promote|publish|--prod)\b)", re.I)


def goes_live(cmd, pattern, cwd=None):
    """The part of the command that goes live, or None. `pattern` is the list of going-live commands."""
    pieces, codes = parse(cmd, norm(cwd) if cwd else None)
    for pc in pieces:
        for s in pc.stages:
            if s.looks_only() or getattr(s, "unwrapped", False):
                continue
            t = " ".join(unquote(w) if s.prog in ("start-process", "saps") else w for w in s.words) or s.text
            if s.prog not in LIVE_PROGS:
                continue
            t = re.sub(r"^\S+", s.prog, t) if s.prog not in ("start-process", "saps") else t
            m = pattern.search(t)
            if not m:
                continue
            if s.prog == "rm" and pc.safe_cd and re.search(r"\s\*$", m.group(0).rstrip()):
                continue                                               # cd build && rm -rf *   (only that folder)
            return t
    for code, _, _ in codes:
        for line in code.splitlines():
            if RUNS.search(line):
                m = pattern.search(re.sub(r"['\"],\s*['\"]", " ", line))
                if m:
                    return m.group(0)
    m = PLAIN_LIVE.search(HEREDOC.sub("", cmd or ""))                 # odd quoting (a path ending in \\" ) must not hide a deploy
    return m.group(1) if m else None


# ---------- files that change all day (logs, changelogs, chat data, settings other tools write) ----------
LIVING_NAMES = re.compile(r"^(changelog|changes|history|release[-_ ]?notes|todo|to-do|notes|journal|worklog|devlog|status|progress|handoff|scratch|"
                          r"open-jobs.*|last-work|where-am-i)(\.(md|txt|rst|markdown))?$|"
                          r"^(package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock|cargo\.lock|"
                          r"composer\.lock|gemfile\.lock|go\.sum|next-env\.d\.ts|\.lockout-tests\.json|launch\.json|settings\.local\.json|\.ds_store|thumbs\.db|desktop\.ini)$", re.I)
LIVING_EXT = re.compile(r"\.(log|tmp|temp|bak|swp|pid|lock|tsbuildinfo|sqlite3?|db|db-wal|db-shm|db-journal|sqlite-wal|sqlite-shm|pyc)$", re.I)
LIVING_DIRS = {".claude", ".cursor", ".codex", ".gemini", ".vscode", ".idea", "_chats", "logs", ".lane", "tmp", "temp", "coverage"}


def is_living(path, root=""):
    """True for files that people and tools write to all day. Locking one of these is what jams other jobs."""
    p = str(path).replace("\\", "/"); name = os.path.basename(p)
    r = str(root).replace("\\", "/").rstrip("/")
    inner = p[len(r):] if r and p.lower().startswith(r.lower() + "/") else ""
    return bool(LIVING_NAMES.match(name) or LIVING_EXT.search(name) or any(d.lower() in LIVING_DIRS for d in inner.split("/")[:-1]))
