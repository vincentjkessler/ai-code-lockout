# 2. The popups

There are five kinds. Each has its own color and its own running number in each project, such as *amber 11*, so you can say "I said no to amber 11" and the AI can look it up.

| Color | It asks | If you're wrong | How carefully to read |
|---|---|---|---|
| **Green** | Lock this finished file? | Unlock it later | A glance |
| **Blue** | Save a copy of what works? | Nothing in your project changes | A glance |
| **Amber** | Change these exact lines? | Undo that change | Read the lines |
| **Violet** | Go back to an older copy? | Newer work in those files is replaced | Read what you'd lose |
| **Red** | Publish, or open a whole file? | Customers may see it, or an AI can change anything in the file | **Stop and read** |

## Where to look first

1. **Green:** the file name. Is it really finished?
2. **Blue:** the name of the copy. Did you try it, and does it work?
3. **Amber:** what you asked for, then the line after the change, then **anything you didn't ask for**.
4. **Violet:** the day you'd go back to, then the list of what you'd lose.
5. **Red:** what it does, where it goes, and whether you asked for it in the last few minutes.

If you don't know what a popup is about, say no. The AI can always ask again.

## The five shapes


| Popup | Shape | Why |
|---|---|---|
| **Red** | Big **stop sign** | The only one you must read. **No** is the big button. **Yes** has to be held down for a second and a half, so a habit tap can't do it. |
| **Violet** | Curved back arrow | Reads like a road: here, back to Tuesday, what you leave behind |
| **Amber** | Rounded yield triangle | Before and after sit side by side. Surprises get a solid bar. |
| **Blue** | Stacked cards | Looks like a photo, because it's a snapshot |
| **Green** | Padlock | Small and quiet, because it's the safe one |

Each one starts short. **See details** (on red, **See the exact command**) opens the full version with every file and the exact command. Several files with their own choices, and anything that doesn't fit the short version, open in the full one.

**Pictures of all of them, filled with the most they can hold:** [what you see first](pictures/ALL-POPUPS-1-first-look.png) and [after See details](pictures/ALL-POPUPS-2-details.png).

**Changed on December 4, after the council looked at them:**

- **No stays in the same place** when you open the details, so a second press can't land on Yes. On red, No comes first.
- **Only Yes says how long.** The button next to it says **Change time**.
- **Red, opening a file:** says that any AI on this PC can change it while it's open, not only the one that asked.
- **Red, publishing:** names every private key that would go online, and Yes says so: "Publish with my key showing".
- **Amber:** the solid bar for the part you didn't ask for sits above the before and after.
- **Amber and green:** when a second AI says no, that's in white on red, not small print.
- **Violet:** names the files that lose newer work, and says where to find that work again. Lockout now keeps a copy of it first, always.
- The details say that the AI's name is only what the program said.

The pictures below are from December 3, before these changes.

**The reason is always in sight.** In the full version it sits in its own bar under the title, outside the part that scrolls. On the short versions the letters get a little smaller so the whole reason fits. If the AI gave none, the bar says so.

**Check this too.** The amber popup shows one place in the file. If a price, tax or sign-in value changes somewhere else in that file, the solid bar says so, even when the AI's reason mentions the subject.

### What was wrong with the old red popup (a real one, December 3)

An AI was saving test notes that contained the words "vercel deploy". The popup:

- showed 60 lines of code first and hid the reason below them, so you had to scroll to find out why it was there
- never said what the AI was trying to do, in plain words
- said **All Projects, Red #1** when the project already had more than 20 red requests
- made **Allow** the bright button on the most dangerous popup
- was a false alarm in the first place

All of it is fixed in the **next update**.

Rules they follow (keep to these when changing one):

- **The reason comes first.** What would happen, where, and which AI wants it, in that order. Never below the code, and never needing a scroll.
- **Code is hidden** behind **See the exact command**. Show only the one line that set it off.
- Always name the real project and carry on its own numbers.
- If the AI gave no reason, say so in plain sight: "Claude didn't say why."
- Numbers 1, 2, 3 show the reading order. Never more than three.
- Anything the person didn't ask for gets the solid bar, never grey text.
- Shape carries the meaning too, so it works for people who don't see color well.
- Same keys on all five. Only red needs holding.
- Each must still fit a small laptop screen and 150% Windows scaling.
- If the details don't fit, show the most important one and a **See all** button. Never shrink the text.
- **Still to do:** try them on five people who don't code. Show each for two seconds, then ask "what was it asking?"
