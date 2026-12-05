# 5. Fix a problem

## An AI can't change a file

Try these in order. Stop when it works.

1. Press **Num /**. A popup may be waiting.
2. Open **My Projects & Locks** and look for the file. If it isn't there, the file isn't locked. Check [the list of wrong blocks](3-WHEN-LOCKOUT-GETS-IN-THE-WAY.md).
3. If it's there, tell the AI: *"This file is locked. Send Lockout the exact change and wait for my answer."*
4. If it needs lots of changes, select the file, press **Unlock** and choose a time.

## Nothing asks and everything is refused

Protection has probably stopped. Your files are still locked. Open Lockout and turn protection on. If it won't start, restart the PC and open it again. If it still won't, run the Setup file and click **Update**.

## Popups don't appear, or the keys don't work

- Check the small Lockout icon beside the Windows clock.
- Make sure **Num Lock** is on. On a laptop, click **Choose my keys** on a popup.
- If a clock or counter sits on top of other windows, add it under **Choose Which Windows Can Cover a Request**.

## The five colored circles are all grey

Windows draws color emoji in one flat color inside this kind of app. The **next update** draws real colored circles.

## Something was changed or deleted

- **One wrong change:** What Changed → pick it → undo that part.
- **Deleted files:** Saved Copies & Bring Back → **Bring Back Deleted Files**. It tells you if some can't be recovered.
- **A whole feature broke:** Saved Copies & Bring Back → pick the copy → **Bring Back Selected**. Newer files are moved aside, not deleted.
- **An edit Lockout stopped but you wanted:** Settings & Help → **See Stopped Changes**.

## Git stopped halfway

Don't run more Git commands yet. Unlock the files it named, then ask your AI: *"Run git status, tell me in plain words where it stopped, and don't throw anything away."* Finish the step, then lock again.

## A folder came back after I moved it

It should only hold the locked files. Check that the new folder has everything, unlock the project, then delete the leftover.

## The new version doesn't seem different

Close Lockout and your AI apps fully, run the new Setup file, click **Update**, then reopen them. Building a new Setup file changes nothing until you run it.

## Asking for help

**What Lockout Did** → pick the item → **Copy support details**. It leaves out your file contents.
