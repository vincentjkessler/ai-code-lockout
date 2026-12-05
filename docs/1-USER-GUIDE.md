# 1. User guide (Windows)

Lockout stops an AI from changing work you've already finished. Your AI can still read a locked file. To change it, the AI has to show you the change and you press a key.

## Set it up

1. Download the installer from the official [Releases](https://github.com/vincentjkessler/ai-code-lockout/releases/latest) page (Free) or your purchase receipt (Pro). Our Windows installers are currently unsigned; Windows may warn about an unknown publisher. For the Free release, compare its SHA-256 against the release notes. A matching hash is not an independent safety guarantee. Read [Behind the work](../README.md#behind-the-work) before deciding whether to run it; if you are not comfortable, do not install it.
2. Pick the folder where your projects live. Click **Install**, then **Yes** on the Windows box.
3. Close and reopen your AI apps so they notice Lockout.

Nothing is locked yet. There is no PIN or password to remember. To get a newer version, run the newer Setup file and click **Update**. Your locks stay.

## A normal day

1. Your AI finishes something and you try it. It works.
2. **Save a copy** of it, so you can always come back to this moment.
3. **Lock** the files nobody should touch again.
4. Later, an AI wants to change one. You see the exact lines, before and after. Press yes or no. The file stays locked either way.

## Saving a copy and locking are different

| | What it does | Use it when |
|---|---|---|
| **Save a copy** | Remembers how things are right now. Files stay open. | Something works today |
| **Lock** | Makes the AI ask before changing the file | It's finished and you don't want it touched |

Save often. Lock little. A project that changes all day needs saved copies much more than locks.

## What to lock, and what to leave open

**Good to lock:** sign-in, checkout, prices, the part that took you a week to get right, your logo, finished artwork.

**Leave open:** changelogs, to-do lists, notes, logs, databases, anything your app rebuilds by itself, and anything you're still working on. If you lock one of these, every AI gets stuck on it.

Locking a folder leaves those everyday files open for you. If you pick one by name, Lockout still locks it, because you asked. (**Next update.**) Locked some before that? **Settings & Help → Find Them** lists them and offers to leave them open.

## The six pages of the app

| Page | What it's for |
|---|---|
| **My Projects & Locks** | See what's locked. Lock files or a folder, unlock, save a copy, bring one back. |
| **What Changed** | What each AI request really did, including side effects you didn't ask for. Undo one part. |
| **Saved Copies & Bring Back** | Every saved copy. Bring back one feature, a whole project, or deleted files. |
| **Your Stats & Time Saved** | Counts and an estimate of time saved. You can change how it adds up. |
| **What Lockout Did** | Every lock, unlock, yes, no and stopped change. |
| **Settings & Help** | Everything below. |

## Seeing what was tested (**next update**)

Go to **Saved Copies & Bring Back**. Inside each project there's a 🧪 **Tests** row. Open it to see, for each part of your app, what the AI tested and how, in plain words:

- **What we wanted to know**, **how it was tested**, **what happened**, what was **not** tested, and how to **try it yourself**.
- **A green tick** means Lockout ran the check itself and saw it pass. A red cross means it saw it fail.
- **A white tick** means the AI says it passed. Lockout didn't see it happen.

**Have Lockout Run the Checks** shows you the exact commands first and asks before anything runs. A row is empty until your AI writes its tests down. Ask it to "save the tests to Lockout".

## Answering a popup

| Key | Meaning |
|---|---|
| **Num +** | Yes |
| **Num −** | No, or not now |
| **Num \*** | Change how long (when opening a whole file) |
| **Num /** or **Alt+Shift+L** | Jump to the popup that's waiting |

No number pad? Click **Choose my keys** on any popup, or click the buttons. If you're typing when a popup arrives, it leaves the keyboard alone, also when you pause. Mouse over it or press Num / when you're ready. (**Next update** for the pausing part.)

### What each popup looks like (**next update**)

Every kind has its own shape, so you know how careful to be before you read a word. See [the popups](2-POPUPS.md). On the red stop sign, **hold** Num + or the Yes button for a second and a half. A quick tap does nothing.

## Opening a file for bigger work

Pick the files, press **Unlock**, and choose how long: 15 minutes, 1 hour, 4 hours, or until you lock it again. Two things to know:

- **A file an AI asked to open locks itself again after 15 minutes without a change.** A file you opened yourself stays open for the time you chose. (**Next update.** Today both lock early.)
- **Lock Open Files Again** closes everything at once.

## Bringing in a copy you downloaded (**next update**)

Use this when Lovable, Bolt, v0, a friend or your other PC gives you a zip of your project.

1. **Settings & Help → Check a Download**. Pick the zip, then the project it belongs to.
2. You see what's new, what changed, and where **your own copy is newer**. Those aren't ticked, and neither are private settings files.
3. Tick what you want and press **Bring in**. Files you don't tick stay exactly as they are. Locked files still ask you.
4. What got replaced is kept, and one button undoes it all.

Nothing in the download is ever run.

## Other locks

- **Protect part of a file:** lock the finished half and keep working on the rest.
- **Human Only:** a second AI can never approve a change here. Only you can.
- **Secret files** (`.env`, keys): Claude Code only sees the names inside. Other AIs may still be able to read the file. See [honest limits](4-HOW-IT-WORKS-AND-LIMITS.md).

## Settings worth knowing

- **Instructions for My AI:** copy this into your AI once. It prevents most mix-ups.
- **See What Was Sent:** which AIs got a short note about your locks, and whether they used it. (**Next update.**) Claude and Cursor get the note by themselves when a new chat starts.
- **Look for Keys:** finds passwords and private keys sitting in ordinary files. The keys are never shown. (**Next update.**)
- **Skip Files I Don't Need to Lock:** stops suggestions for those files. It doesn't unlock a file that's already locked.
- **Save offers:** when you write something like "sign-in works" to your AI, a corner note offers to save a copy of it. Ignore it and it goes away. (**Next update.**)
- **Quiet Autopilot:** saves working copies with a corner notice. It never locks or unlocks anything by itself.
- **Let a Second AI Review Changes:** off until you turn it on. It gives an opinion on the popup. You still press yes.
- **Alerts on My Phone:** a message when Lockout stops something.
- **Ask Before Replacing Shared Work:** asks you before saved history on GitHub is overwritten.

## Removing it

**Settings & Help → Remove Lockout → Yes.** Every file is unlocked and stays as it is. Do this **before** you reinstall Windows or move the drive to another PC. Otherwise the locks stay on the files with nothing there to open them.
