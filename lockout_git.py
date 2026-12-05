"""Before a Git step that would change a locked file: say so first.

Pull, merge, switch, rebase, stash and reset rewrite many files at once. When one of them is locked, Windows refuses it and
Git stops halfway, which is hard to untangle. This works out beforehand which files a step would rewrite."""
import os, re, subprocess
import lockout_shell as sh

STEPS = {"pull", "merge", "rebase", "checkout", "switch", "stash", "reset", "cherry-pick", "revert"}
CONTROL = {"--abort", "--continue", "--quit", "--skip", "--help", "-h"}


def git(repo, *args, timeout=8):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_OPTIONAL_LOCKS="0")
    try:
        r = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, stdin=subprocess.DEVNULL, creationflags=0x08000000 if sh.WIN else 0)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def rewrites(repo, verb, args):
    """Files (relative to the top of the repo) this Git step would rewrite. [] = none, or can't tell."""
    if any(a in CONTROL for a in args) or "--" in args:
        return []
    words = [sh.unquote(a) for a in args if not a.startswith("-") or a == "-"]
    flags = [a for a in args if a.startswith("-") and a != "-"]
    real = lambda t: bool(t) and not t.startswith("-") and git(repo, "rev-parse", "--verify", "--quiet", t + "^{commit}") is not None
    names = lambda *a: [x for x in (git(repo, "diff", "--name-only", "--no-renames", *a) or "").splitlines() if x]
    if verb == "pull":
        if git(repo, "fetch", "--quiet", *words, timeout=25) is None:
            return []
        t = "FETCH_HEAD" if words else "@{u}"
        if not real(t):
            return []
        return names("HEAD", t) if any(f.startswith(("--rebase", "-r")) for f in flags) else names(f"HEAD...{t}")
    if verb == "merge":
        return [f for t in words if real(t) for f in names(f"HEAD...{t}")]
    if verb == "rebase":
        t = words[0] if words else "@{u}"
        return names("HEAD", t) if real(t) else []
    if verb in ("checkout", "switch"):
        if any(f in ("-b", "-B", "-c", "-C", "--orphan") for f in flags):
            words = words[1:]
        t = "@{-1}" if words[:1] == ["-"] else (words[0] if words else "")
        return names("HEAD", t) if len(words) == 1 and real(t) else []
    if verb == "stash":
        if not words or words[0] in ("push", "save"):
            return names("HEAD")
        if words[0] in ("pop", "apply"):
            return [x for x in (git(repo, "stash", "show", "--name-only", *words[1:2]) or "").splitlines() if x]
        return []
    if verb == "reset":
        t = words[0] if words else "HEAD"
        return names(t) if any(f in ("--hard", "--merge", "--keep") for f in flags) and real(t) else []
    if verb in ("cherry-pick", "revert"):
        return [x for t in words if real(t) for x in (git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", t) or "").splitlines() if x]
    return []


def locked_hits(cmd, cwd, keys):
    """-> (the git step, [locked files it would rewrite]) or (None, [])."""
    if not keys or not re.search(r"\bgit\b", cmd or "", re.I):
        return None, []
    for pc in sh.parse(cmd, sh.norm(cwd) if cwd else None)[0]:
        for s in pc.stages:
            verb = s.git_verb() if s.prog == "git" and len(s.words) > 1 else ""
            if verb not in STEPS:
                continue
            here = pc.cwd
            if "-C" in s.words[:-1]:
                here = sh.resolve(s.words[s.words.index("-C") + 1], pc.cwd, {})
            if not here or not os.path.isdir(here):
                continue
            up = git(here, "rev-parse", "--show-cdup")
            if up is None:
                continue
            top = os.path.normpath(os.path.join(here, up.strip()))      # as the person sees it, even through a folder link
            tops = {sh.norm(top), sh.norm(os.path.realpath(top))}
            if not any(k.startswith(t.rstrip("\\/") + os.sep) for k in keys for t in tops):
                continue
            low = [w.lower() for w in s.words]
            args = s.words[low.index(verb) + 1:]
            hits = []
            for f in rewrites(here, verb, args):
                hit = next((k for t in tops for k in [sh.norm(os.path.join(t, f))] if k in keys), None)
                if hit and hit not in hits:
                    hits.append(hit)
            if hits:
                return f"git {verb}", hits
    return None, []


def message(step, hits, cli):
    show = "\n".join("- " + h for h in hits[:8]) + (f"\n- and {len(hits) - 8} more" if len(hits) > 8 else "")
    paths = " ".join(f'"{h}"' for h in hits[:20])
    return (f"AI Code Lockout: '{step}' would change {len(hits)} locked file(s), so it would stop halfway. Nothing was started.\n{show}\n"
            f"Ask the user to open them first, in one request:\n  {cli} ask-unlock {paths} --by Claude --why \"{step} needs to update them\"\n"
            "If they say yes, run the Git step, then carry on. The files lock again by themselves.")
