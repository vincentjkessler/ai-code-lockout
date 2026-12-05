# 3. When Lockout gets in the way

Lockout should act only when it needs to. This page lists every way we know of that it has stopped, or could stop, work it shouldn't.

## Quick answers

| What you see | What to do |
|---|---|
| An AI can't write in a changelog, notes or to-do file | Unlock that file and choose **until relocked**. It shouldn't be locked. |
| An AI says it was blocked but nothing is really locked | Ask it which file and what message. Match it with the lists below. |
| An AI is waiting and you see no popup | Press **Num /** or **Alt+Shift+L** |
| It says "permission denied" | The file may really be locked. Look for it in **My Projects & Locks**, then tell the AI: "Send Lockout the exact change." |
| Everything is refused and nothing asks | Protection may have stopped. See [Fix a problem](5-FIX-A-PROBLEM.md). |

## Why it happened

Lockout has two parts. **The wall** is Windows itself refusing to change a locked file. **The tripwire** reads a command before an AI runs it, so you get a nice popup instead of an error. Nearly all the mistakes came from the tripwire, because it was guessing from *words*. If a command mentioned "changelog" and "delete", it could stop it, even when they had nothing to do with each other.

The new tripwire works out what a command will actually do, and to which file. When it can't tell, it steps aside and lets the wall decide. Only secret files stay strict.

We replayed about 24,770 real commands saved from past AI chats. The old one would have stopped 1,072. The new one stops 492: 243 that publish or erase something, 239 that touch a locked file, 8 that would turn Lockout off, and 2 that need admin rights.

## Fixed in the next update

These stop happening once you install the next build.

| # | What got stopped by mistake | What happens now |
|---|---|---|
| 1 | Editing the changelog in one project because another project's changelog was locked | It checks the full address of the file, not just its name |
| 2 | Moving into a folder first, then working there | It follows which folder the command is in |
| 3 | Closing any program at all, such as a stuck server or a cache job | Only closing Lockout itself is stopped |
| 4 | **Searching for** or **writing about** words like "guard", "stop" or "deploy" | Looking and writing are fine |
| 5 | Reading Lockout's own folder, or writing a manual that mentions it | Fine. Changing that folder isn't. |
| 6 | Making a backup beside a locked file | Fine, because the locked file doesn't change |
| 7 | Reading a locked file and writing the result somewhere else | Fine |
| 8 | "Deploy" or "publish" inside a note, a save message or a piece of code | Only a command that really publishes asks you |
| 9 | Sending work to GitHub the normal way, then deleting a temporary file in the same command | Only replacing shared history asks |
| 10 | A branch whose name ends in `-f` | No longer mistaken for "force" |
| 11 | Clearing out a build folder | Fine. Clearing a whole project still asks. |
| 12 | Plug-ins that only **look at** what's online, or make a page only you can see | No question |
| 13 | `process.env` in code, example files such as `.env.example`, and secret files in other projects | Only the real locked secret file is guarded |
| 14 | "Another AI is working on this file" warnings on a shared changelog | Shared files are skipped |
| 15 | Locking a folder also locked its changelog, logs, databases and tool settings | Left open, and listed in **What Lockout Did** |
| 16 | "Save and lock" doing the same thing | Left open |
| 17 | Saving a note or manual that mentions a secret file such as `.env` | Text being saved is just text. Opening the real file is still stopped. |

| 18 | Saving a guide that mentions "sudo" and Lockout was treated as an admin command | Text being saved asks for nothing. Saving it **and running it** in one go is still stopped. |

**Counts that started over.** Publish popups were filed under "All Projects", and requests from before the counters existed were never counted. The next update gives each publish request its real project and adds the old requests back from Lockout's own log. No number goes down.

**If it ever happens again, Lane says so.** Lane compares the numbers with Lockout's log every minute. It also catches grey circles, files that closed too early, and an old Lockout still running. Look at the top of `Lane\scope-monitor\STATUS.md`.

The same update also closes a gap the other way. In Cursor on Windows, an invisible mark at the start of each message made the tripwire **let everything through**. The wall still held.

## Can still happen

We can't remove all of these, because some are Lockout doing its job at a bad moment.

### With Git and other tools

| Situation | What you'd see | What to do |
|---|---|---|
| Pulling, merging, switching branch, stashing or rebasing when it needs to change a locked file | Git stops partway with "permission denied" or "unable to unlink" | Open those files first, do the Git step, lock again. If it already stopped, open the files and have your AI run `git status` before anything else. |
| A formatter, version bumper, installer or build step that rewrites a locked file | The tool fails or skips the file | Open the file, or tell the tool to skip it. If a tool rewrites it every time, don't lock it. |
| An edit by an app Lockout has no plug-in for | Plain "access denied" and no popup | Connect the app, or open the file yourself |

**Next update:** Claude and Cursor are told **before** a pull, merge, branch switch, stash or rebase that it would hit a locked file, and which one. Then the AI asks you first instead of getting stuck halfway.

### With folders

| Situation | What you'd see | What to do |
|---|---|---|
| Renaming or moving a project with locked files | The old folder comes back with only the locked files in it | Unlock the project, move it, lock it in its new place |
| Deleting a folder with locked files | Some files stay | Unlock it first |
| Moving the drive to another PC, or reinstalling Windows | Files stay locked with nothing to open them | Use **Remove Lockout** first |

### With time

| Situation | What you'd see | What to do |
|---|---|---|
| You chose 4 hours but the file locked sooner | Until the next update, every open file locks after 15 minutes without a change. After it, only files an AI asked to open do. | Choose **until relocked** |
| Another chat edited the same file in the last 5 minutes | "Wet paint", and the AI can't edit it yet, even if the other chat is finished | Wait until the next update is in. It removes this hold completely. |
| You were away from the PC | Most requests end after 30 minutes. Saving a copy or going back waits an hour. Offers to lock wait about a day. | Ask the AI to send it again |
| The AI stopped waiting after about 3 minutes | It may say it was refused | Answer the popup anyway, then tell the AI to check the result |

### With one change

| Situation | What you'd see | What to do |
|---|---|---|
| The file changed after the AI prepared its edit | The edit is refused, on purpose | The AI reads the file again and resends |
| A change over 4 MB, or a picture, sound or other non-text file | It can't be shown line by line | Open the file for a while |
| Your project's own check takes over 60 seconds | Counted as broken | Give Lockout a shorter check |
| The second AI has run out of usage | No opinion on the popup | Decide yourself |

### With Lockout itself

| Situation | What you'd see | What to do |
|---|---|---|
| Protection has stopped running | Files stay locked, nobody can approve | Open Lockout and turn protection on |
| The popup is behind another window or on another tab | The AI seems stuck | **Num /** or **Alt+Shift+L** |
| You added a file to the skip list after locking it | It's still locked | Unlock it too |
| A changelog was locked **before** the next update | Still locked | **Settings & Help → Find Them** |
| The Pro code stops working | Pro tools pause. Locks stay. | Enter the code again |
| An admin script that mentions Lockout | It asks | Read it, then say yes or no |
| Locking a folder on a Mac, with the old Mac version | Changelogs and logs still get locked | Install the new Mac zip, or unlock those files by hand |

## Found a new one?

Open **What Lockout Did**, pick the item and press **Copy support details**. Every wrong block becomes a permanent test, so the same one can't quietly come back. The tests live in `tests/test_only_when_needed.py`.
