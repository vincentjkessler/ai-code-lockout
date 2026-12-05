# AI Code Lockout

**Stop AIs from breaking code that already works.**

Lock your finished files. Every AI on your Windows PC can still read them, and Windows itself refuses the change until you say yes.

- **Free app:** [download it here](https://github.com/vincentjkessler/ai-code-lockout/releases/latest). No Python needed.
- **Pro:** $19, once. [Get Pro](https://kesslerian40.gumroad.com/l/ajjiz)
- **Website:** [vincentjkessler.github.io/ai-code-lockout](https://vincentjkessler.github.io/ai-code-lockout/)

## Free and Pro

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

## Good to know

- It's a Windows beta. Keep your own backups.
- It doesn't protect files you left open, or code living on Lovable's, Bolt's or Replit's servers.
- Anything you give Windows admin rights can get past it. Only press Yes on a Windows prompt you started.
- [How it works and honest limits](docs/4-HOW-IT-WORKS-AND-LIMITS.md) has the full list. New here? Start with the [user guide](docs/1-USER-GUIDE.md).

**Why does Windows say "unknown publisher"?** The app isn't signed yet. Signing puts a legal name on every copy, and we're a small studio that stays in the background. So don't take our word for it: the code of the free app is public, GitHub builds it in the open, and each release lists its fingerprint (SHA-256) so you can check your copy is the real one.

## The code

This is the free app, under the MIT license. The Pro parts and the test suite aren't in here. To build it yourself on Windows:

```
pip install pyinstaller cryptography pillow
python packaging/build_exe.py --free
```
