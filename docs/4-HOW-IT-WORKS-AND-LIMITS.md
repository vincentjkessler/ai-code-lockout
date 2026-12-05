# 4. How it works, and its honest limits

## The pieces

| Piece | In everyday words |
|---|---|
| **The wall** | Windows marks the file so ordinary programs can read it but not change, move or delete it. AI apps normally run as ordinary programs. |
| **The guard** | A small background service with more rights than your AIs. Only it can open a file, and only after a real yes. It puts back anything that gets changed anyway. |
| **The popup** | Runs with admin rights, so ordinary programs can't click it or type into it. That's why no PIN is needed. |
| **The tripwire** | For Claude Code, and for Cursor in the next update. Looks at what's about to happen and turns a locked edit into a popup instead of an error. |
| **The plug-in** | Lets other AI apps ask properly: propose a change, offer a lock, ask to publish. |
| **The vault** | Saved copies, kept outside your projects where ordinary programs can't change them. |

When an AI sends a change, the guard reads the real file, works out the before and after itself, and shows you that. The AI can't show you one thing and write another.

**If the guard stops,** Windows starts it again within a minute. If that doesn't work, a window on top of everything tells you, with a **Start it again** button. Your locked files stay locked meanwhile. The same window warns you if Lockout's own program files aren't the ones you installed.

**What the guard refuses:** a folder swapped for a shortcut while it's working, programs that call and never finish talking, and more than 200 requests waiting at once. An AI that's turned away is told to wait.

## What's protected where

| Where the AI works | Locked files | What you see |
|---|---|---|
| Claude Code on this PC | Protected by Windows | Exact-change popups |
| Codex, Cursor, Windsurf, Gemini, Antigravity on this PC, with the plug-in | Protected by Windows | Popups when the AI asks properly, otherwise "access denied" |
| Any other ordinary program on this PC | Protected by Windows | "Access denied" |
| Lovable, Bolt, Replit, v0 or any website | **Not protected** | Nothing. They edit copies on their own computers. |
| A copy of the project in another folder or on another PC | **Not protected** | Nothing |

## Honest limits

- **Saying yes to a strange Windows admin box gives that program everything,** including the power to remove Lockout. Only say yes to boxes you started.
- **The name on a popup is what the program said.** Lockout can't prove which AI is asking. Go by what it wants to do, not by the name.
- **Any program can put files on your Don't Lock list.** You get a notice with **Undo** each time. Files already locked stay locked.
- **An unlocked file can be changed by anyone.** Saved copies help you get it back.
- **Secret files are hidden from Claude Code, not from every program.** Another AI may be able to read them, and a broad search through a whole folder can still turn up a value. Keep your most important keys out of the project.
- **The tripwire is a helper, not the wall.** An AI could edit the settings that switch the tripwire on. The wall still holds without it.
- **Asking before you publish works only for commands Lockout can see.** Pressing Publish on a website doesn't go through it.
- **A second AI gives an opinion.** It can be wrong. Mark important files **Human Only**.
- **"Put back" isn't the same as "never changed".** Protected parts of a file are put back a moment after a change.
- **Saved copies live on this PC.** If the drive dies, they go too. Keep a backup elsewhere.
- **Finding private keys is a helper.** It knows your own saved values and the well-known key shapes. An unusual one can slip past. Once a real key has been online, replace it. Deleting it isn't enough.
- **Checking a download** shows what would change. It can't tell you whether the code is good, or safe to run afterwards.
- **In Cursor,** if Lockout's helper is missing or broken, Cursor carries on without it. Windows still refuses to change locked files. This hasn't been tried in the real Cursor app yet.
- **Nothing here stops you** from saying yes to a bad change. The new popup shapes make it harder to do by habit.

## What leaves your PC

Lockout sends nothing unless you turn something on. A second AI sees the change it's asked to review (never secret files). Phone alerts send a short message through the alert service.
