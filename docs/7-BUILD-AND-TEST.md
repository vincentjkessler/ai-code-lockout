# 7. Building and testing

## What each file does

| File | Job |
|---|---|
| `app/guard.ps1`, `app/common.ps1` | The guard and the locks. Windows PowerShell 5.1, runs as SYSTEM. |
| `claude_hook.py` | The tripwire for Claude Code |
| `lockout_shell.py` (**next update**) | Works out what a command will really do |
| `lockout.py` | Commands, and the parts everything shares |
| `lockout_mcp.py`, `lockout_mcp_setup.py` | The plug-in for other AI apps, and connecting it |
| `lockout_app.pyw`, `lockout_approver.pyw`, `lockout_ui.py`, `lockout_tray.py` | The window, the popups, shared looks, the clock icon |
| `lockout_blackbox.py`, `lockout_receipt.py`, `lockout_diff.py`, `lockout_trail.py`, `lockout_stats.py` | Saved copies, What Changed, before/after, request history, stats |
| `lockout_faces.py` | The five popup shapes (next update) |
| `lockout_notes.py`, `lockout_keys.py`, `lockout_git.py` | Notes for AIs and save offers, finding private keys, checking a Git step first (next update) |
| `lockout_cursor.py` | The same tripwire for Cursor (next update) |
| `lockout_incoming.py` | Checking a downloaded copy (next update) |
| `lockout_admin.py` | Asks Windows for admin rights for three settings only (next update) |
| `lockout_dc.py` | Watches Desktop Commander |
| `pro/` | Pro only: second AI, saved copies, part-of-file locks |
| `mac/` | The Mac version |
| `browser/` | Early test of the browser helper. Not released. |
| `packaging/` | Makes the installer |

## Test

```powershell
python tests\run_all.py
```

```powershell
python tests\test_only_when_needed.py
```

The second one holds the wrong blocks we know about, plus things that **must** still be stopped. Some window tests depend on timing and can fail on a busy PC. Run a failed one alone before deciding it's broken, and write down the true numbers.

`tests\test_nothing_cut_off.py` opens every page and the small windows at four Windows scalings and looks for words that don't fit. Run it after any change to the window. Use `Table` (in `lockout_ui.py`) for every new table and `sized(win, w, h)` for every new window, and it mostly takes care of itself.

The Mac tests run in Linux: `python tests\run_mac_tests.py`. They don't replace trying it on a real Mac. The Mac guard reads the everyday-file list straight from `lockout_shell.py`.

## Change the tripwire safely

1. Add the real command that was wrongly stopped (or wrongly let through) to `tests/test_only_when_needed.py`. Watch it fail.
2. Fix `lockout_shell.py`. Ask "what will this do, to which file?" Never match a lone word.
3. If it can't be sure, let it go and leave it to Windows. Secret files are the exception.
4. The everyday-file list is in **two** places: `lockout_shell.py` and `app/common.ps1`. A test checks that they agree.

## Build

```powershell
python packaging\build_exe.py
```

**First run every check.** `tests\run_all.py` writes `_work\last-test-run.json`, a note of exactly which files it checked. Lane complains if a program file changes after that.

This makes `dist\AI-Code-Lockout-Setup.exe`. It stops if a private name or key is in the files. Then check the finished program itself:

```powershell
python tests\test_frozen.py
```

## Before releasing

- [ ] Full tests run, true numbers written in the changelog
- [ ] Installed over the previous version with **Update**, and old locks still there
- [ ] One of each popup answered by a person
- [ ] A locked file refused, a changelog **not** refused
- [ ] Removed cleanly, and files can be edited afterwards
- [ ] Guide 3 updated if anything was found
- [ ] No claim on the website that guide 4 doesn't back up

`packaging/build_exe.py` makes the Pro installer. With `--free` it makes the free one, without the Pro files.

Signing is on hold. The steps are in `packaging/SIGNING.md`. The public copy is made by `packaging/export_public.py` and leaves out `pro/`.
