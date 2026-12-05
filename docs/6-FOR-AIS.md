# 6. Instructions for AIs

The person can paste the short version from **Settings & Help → Instructions for My AI**.

## Rules

1. Locked files can be read. Never try to get around a lock, change Windows permissions or stop Lockout.
2. To change a locked file, send the exact change. Don't ask to open the whole file unless many parts change.
3. Put several files for one job in **one** request. Don't send a stream of popups.
4. Wait for the answer. If your wait ends first, look up the result before asking again.
5. If Lockout says it made the change, read the file before editing again. Don't make the change twice.
6. Offer to lock only finished work the person has tried. Never offer changelogs, notes, logs, databases or files that get rebuilt.
7. If a changelog or other everyday file is locked, offer to open it for good (`--minutes 0`).
8. Ask before anything goes live, replaces shared history or deletes a project.
9. Before a Git pull, merge, branch switch, stash or rebase, check whether it touches locked files (`git-check`). Ask to open them first.
10. Say what you want in the person's own words. They may not read code.

## Plug-in tools

| Tool | Use it to |
|---|---|
| `lockout_status` | See what's locked |
| `lockout_health` | Check that Lockout is installed and watching |
| `lockout_propose_edit` | Change a locked file. Needs `path`, `why`, and `edits` or `content`. |
| `lockout_ask_unlock` | Open files for a while. Needs `paths` and `why`. |
| `lockout_offer_lock` | Offer a finished file for locking |
| `lockout_lock_section` | Offer to protect part of a file |
| `lockout_seal_features` | Offer to save copies of working features |
| `lockout_save_tests` | Write down what you tested, the steps, and what you did not test |
| `lockout_list_seals` | List a project's saved copies |
| `lockout_go_live` | Ask before publishing. Run the command only if allowed. |
| `lockout_git_check` | Before a Git step: would it hit a locked file? (next update) |
| `lockout_check` | Run the project's own checks |
| `lockout_result` | Find out what happened to a request |

## Commands

Put `python <folder>\lockout.py` in front of these.

| Command | What it does |
|---|---|
| `status`, `log 20` | What's locked, recent activity |
| `propose-edit <file> --old "…" --new "…" --why "…" --by "<you>"` | Send one exact change. For long text use `--old-file` and `--new-file`. For a whole new file use `--content-file`. `--all` changes every match. |
| `ask-unlock <files> --why "…" --minutes 60` | Open files. `--minutes 0` means until relocked. `--lease-feature "<name>"` locks them again when that feature is saved. |
| `lock <files> --note "…"` | Offer to lock. `--secret` for keys. |
| `lock-section <file> <name> --lines 120-180` | Offer to protect part of a file |
| `seal <folder> --name "…"` | Offer a saved copy. `--no-lock` saves without locking. |
| `seal-features <folder> <list.json>` | Offer one saved copy per feature |
| `save-tests <folder> <list.json>`, `tests <folder>` | Write down what you tested, or list it |
| `seals`, `rewind <folder> --seal <name>` | List copies, offer to go back to one |
| `check <folder>` | Run the project's checks |
| `go-live "<command>"` | Ask before publishing |
| `gate-repo <folder>` | Ask before GitHub history is replaced |
| `blackbox status`, `blackbox scan`, `blackbox restore <folder>` | Automatic saved copies |
| `nolock <file>` | Stop suggesting this file |
| `git-check "<git command>"` | Would this Git step hit a locked file? (next update) |
| `find-keys <folder>` | Private keys in ordinary files. Names and places only. (next update) |
| `open-everyday` | Locked changelogs, logs and databases, with an offer to open them (next update) |
| `compare-download <zip> <folder>` | What a downloaded copy would change. Brings nothing in. (next update) |
| `result <file or number>` | What happened to a request |
| `ai-note` | Print the short instructions |

Only the person can approve. No command answers a popup.

## Writing down what you tested

The person may not read code, so tests are written as a short story anyone can follow. They show up in Lockout under **Saved Copies & Bring Back**, in **Tests**. Example:

```json
{"tests": [{"part": "Checkout", "question": "Does the total include tax?",
  "steps": ["I put one $10 mug in the cart.", "I opened checkout and read the total."],
  "result": "The total was $10.83.", "outcome": "passed",
  "not_tested": ["Orders shipped outside Texas"],
  "try_it": ["Add the mug to the cart.", "Open checkout. The total should be $10.83."], "check": "checkout total"}]}
```

`outcome` is `passed`, `failed` or `not tested`. Only list steps you really did. Lockout shows this as "Claude says it passed". If `check` names a check in `.lockout.json`, the person can have Lockout run that check itself.

## Project checks

A `.lockout.json` in the project can list commands that prove a feature still works. Each should finish within 60 seconds.
