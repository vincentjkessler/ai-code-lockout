<p align="center"><img src="lockout_icon.png" width="96" alt="AI Code Lockout icon"></p>

# AI Code Lockout (AICL)

**Your code. Your permission. Your control.**

Windows file protection for vibe coders and AI-assisted software developers. Keep finished work readable while restricting ordinary programs from modifying locked files without your approval.

[Download the free Windows app](https://github.com/vincentjkessler/ai-code-lockout/releases/latest) · [Get Pro — $19](https://kesslerian40.gumroad.com/l/ajjiz) · [Website](https://vincentjkessler.github.io/ai-code-lockout/) · [User guide](docs/1-USER-GUIDE.md)

![Windows 10 and 11](https://img.shields.io/badge/Windows-10%20%7C%2011-3574B9) ![MIT license](https://img.shields.io/badge/Free%20edition-MIT-547C62) ![Beta](https://img.shields.io/badge/Status-Beta-D08136)

## See the approval workflow

![Animated walkthrough of existing AICL popup screenshots](docs/pictures/approval-walkthrough.gif)

*Animated screenshot walkthrough, not live application footage.* [Static screenshot](docs/pictures/ALL-POPUPS-1-first-look.png)

[See the expanded details](docs/pictures/ALL-POPUPS-2-details.png) · [Understand the five popup types](docs/2-POPUPS.md)

1. Test a feature and identify files that are finished.
2. Lock those files; keep active work and generated files unlocked.
3. Review a proposed change and its exact before/after lines.
4. Approve or reject it. Keep independent backups.

## Get started

- **Windows 10/11:** download the free installer from [Releases](https://github.com/vincentjkessler/ai-code-lockout/releases/latest). Python is not required for the packaged app.
- The installer is currently unsigned. Compare its SHA-256 with the release notes before deciding whether to run it.
- Start with a disposable project and follow the [user guide](docs/1-USER-GUIDE.md).
- For AI integration instructions, see [For AIs](docs/6-FOR-AIS.md).

## Choose your edition


| What you can do | Free | Pro |
|---|---|---|
| Lock finished files, so Windows itself refuses changes to them | ✔ | ✔ |
| Popups you answer with one key, and the exact lines before you say yes | ✔ | ✔ |
| Undo the last change an AI made to a locked file | ✔ | ✔ |
| Works with Claude, Codex, ChatGPT, Cursor, Windsurf and Gemini on your PC | ✔ | ✔ |
| The Tests list: what your AI tested, and how, in plain words | ✔ | ✔ |
| Live Work: which files an AI is working on right now | ✔ | ✔ |
| Check a Download: see what a zip would change before it touches your project | ✔ | ✔ |
| Bring back deleted files | ✔ | ✔ |
| Save a copy of what works, one feature or the whole project, and go back to it | | ✔ |
| Have a second AI check each change | | ✔ |
| Lock only the finished part of a file | | ✔ |
| Hide secret files, so Claude sees the names in them but not the values | | ✔ |
| Get asked before anything is published | | ✔ |
| Find private keys in the wrong place, also right before you publish | | ✔ |
| Check that features still work after a change | | ✔ |
| Alerts on your phone | | ✔ |
| Undo one part of a change and keep the rest | | ✔ |


The free edition includes an installer and MIT-licensed source. Pro is a separate installer with additional features; its proprietary components are not included in this repository.

**Founding launch:** AICL Pro is $19 (regular price $39). Add ConcertedAI Pro for $10 where offered at checkout. The combined offer is $29. The first 500 qualifying paying customers across both products and the bundle receive Bedz free when it launches, while the shared allocation lasts. A bundle or upgrade does not award a duplicate entitlement.

## How protection works

Windows permissions restrict ordinary processes. A privileged guard handles approved changes; AI integrations can submit proposals for human review. The permission barrier and integration helpers are distinct.

Read the [architecture and honest limits](docs/4-HOW-IT-WORKS-AND-LIMITS.md) before relying on protection. AICL is not a sandbox, malware detector, backup replacement or protection for remote-hosted copies. Elevated programs can bypass Windows restrictions; integrations and some Pro safeguards have narrower coverage. Keep your own backups.

## Build from source

On Windows, from the repository root:

```powershell
pip install pyinstaller cryptography pillow
python packaging/build_exe.py --free
```

See the [build guide](docs/7-BUILD-AND-TEST.md) for architecture and maintainer checks. The full internal test suite and Pro source are not distributed here. Public releases link to their GitHub build and SHA-256; this is not a claim of bit-for-bit reproducible builds.

## Documentation

| Guide | Purpose |
|---|---|
| [User guide](docs/1-USER-GUIDE.md) | Setup and everyday work |
| [Popups](docs/2-POPUPS.md) | Review decisions |
| [Troubleshooting locks](docs/3-WHEN-LOCKOUT-GETS-IN-THE-WAY.md) | Resolve interrupted work |
| [Architecture and limits](docs/4-HOW-IT-WORKS-AND-LIMITS.md) | Understand trust boundaries |
| [Fix a problem](docs/5-FIX-A-PROBLEM.md) | Troubleshoot |
| [For AIs](docs/6-FOR-AIS.md) | Integration |
| [Build and test](docs/7-BUILD-AND-TEST.md) | Developer reference |
| [Free vs Pro](docs/13-FREE-AND-PRO.md) | Edition details |

## Help improve AICL

Report reproducible bugs through [Issues](https://github.com/vincentjkessler/ai-code-lockout/issues). Include Windows version, AICL version, expected and actual behavior, and sanitized logs. Never share credentials or private project content. See [contributing](CONTRIBUTING.md).

Free edition: [MIT license](LICENSE).

**Vesslerware · Precision instruments for AI-assisted software development.**
