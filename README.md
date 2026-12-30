# Repo Mechanic

Scans a JavaScript or TypeScript project, asks AI to rank the problems, and writes a step-by-step `ROADMAP.md`. It can also write a test that shows a bug, fix that bug on a new git branch, and write a README draft.

**The idea:** normal code finds the facts, AI ranks and explains them, and Python checks the AI's answer before saving it.

```
your project
      |
   scan.py    ->  findings.json    finds problems, no AI
      |
   ask_ai.py  ->  ROADMAP.md       AI ranks them, a second AI call looks for mistakes, Python checks both
      |
   make_page.py  ->  roadmap.html  draws the roadmap as a page with pictures, no AI
```

`main.py` runs all three. Three more commands are separate: `write_tests.py` writes a test for one step, `fix_bug.py` fixes it, and `write_docs.py` writes a README draft.

## Example step

Shortened, from a bus booking app:

> **Prevent double-booking of the same seat**
>
> - **What to do:** Add a unique compound index on (schedId, seatNumber) in the Ticket model.
> - **Why:** Two users can book the same seat at the same time.
> - **File:** `prisma/schema.prisma`
> - **Done when:** Sending two identical POST requests at the same time results in one success and one error.
> - **Impact:** high | **Effort:** medium
> - **Found by:** AI only, **please check**

## How to run it

You need:

- Python 3 (tested with 3.13). There are no Python packages to install.
- Git and npm
- [Claude Code](https://claude.com/claude-code), installed and logged in. No API key is needed, but each run counts toward your Claude usage.

The project you scan must use git. The package check also needs a `package-lock.json`.

```
python main.py C:/path/to/your/project
```

It takes about two to four minutes and asks Claude twice. The results are saved in this folder, not in your project. Each run replaces the old `findings.json`, `ROADMAP.md` and `roadmap.html`.

Open `roadmap.html` in a browser. It lists the 10 most important steps first, and then the ones that can wait. Open a step to see a small diagram of today and after the fix. Problems that weren't in an earlier scan get a **New** sign.

You can also run the steps one at a time:

```
python scan.py C:/path/to/your/project
python ask_ai.py C:/path/to/your/project
python make_page.py
```

## Ignore a step

Some steps are not a problem for you. Give the number of the step and a reason:

```
python ignore.py C:/path/to/your/project 3 "This key is meant to be public"
```

From the next scan on, the step is no longer in the roadmap itself, but in the list "Ignored by you", with your reason. Use `python ignore.py C:/path/to/your/project` to see your list, and add `undo 1` to take number 1 off it.

If in doubt, a step comes back. A scanner finding only stays hidden while its level, title and place are exactly the same. The second AI can recognize an ignored AI step when it has a new title, but only in the same file.

## Prove a bug with a test

```
python write_tests.py C:/path/to/your/project 5        AI writes a test for step 5. Nothing runs yet
python write_tests.py C:/path/to/your/project 5 run    runs it, after you have read it
```

The test runs in a copy of your project without `.env` files, and with a temporary database on your computer. There are three possible results:

| Result | Meaning |
|---|---|
| Bug probably proven | The normal case works, and the test for the bug fails |
| Bug did not show up | All tests pass. The bug is fixed, was never real, or the test is too weak |
| Test is broken | It says nothing about the bug. Run the first command again and the AI tries to repair it |

After you fix the bug, use `run` again before you scan again, because a new scan can change the step numbers. The test should pass now.

The tests are saved in `new_tests`. The first run downloads MongoDB (almost 1 GB) and installs your project's packages in the copy, so it can take several minutes. Later runs take less than a minute. You can delete `test_copies` at any time to free up space.

This works for API routes in Next.js projects that use npm and Prisma with MongoDB.

## Fix a bug

First write and run a test for the step, as above. Then:

```
python fix_bug.py C:/path/to/your/project 5          AI writes a fix, Python tests it in a copy
python fix_bug.py C:/path/to/your/project 5 apply    puts it on a new branch, after you have read it
```

A fix is only saved if all of this is true:

- The test fails before the fix and passes after it. The AI can't change the test.
- There are no new TypeScript errors.
- `npm test` still passes, if your project has tests that passed before.

If something fails, the AI sees why and tries again, three times at most. The tool tells you what it could not check.

`apply` makes a new branch called `fix/...` with one commit. It doesn't change your open files or your current branch, and it doesn't push or merge anything. Commit your own work before you start, so the fix is tested on the same code that the branch starts from.

## Write a README draft

```
python write_docs.py C:/path/to/your/project
```

This saves `README_DRAFT.md` in this folder. Python takes the commands, tech, setting names and API routes from the project. AI only writes the descriptions. A feature or route description is removed if it does not point to a real file. The short intro is not checked, so read the draft before you use it.

## What it looks for

| Found by | Problems |
|---|---|
| Scanner | `.env` files saved in git, unsafe npm packages, API routes and Server Actions with no login check, passwords in code, copied files, missing tests or README, leftover `console.log` |
| AI | Logic problems in the API routes, login files, forms and Prisma schema, such as double booking |

## Why you don't have to trust the AI blindly

- A step is removed if its file isn't in the project or if parts are missing.
- A step with no scanner finding behind it is marked **please check**.
- A second AI call tries to prove each step wrong. It can correct a step or remove a false alarm. Every correction and removal is shown in the roadmap with the reason.
- The AI doesn't find the same problems every time. So its steps are remembered in `memory.json`, and the second AI checks them again on the next run. A step never disappears without a word: it is kept, joined with a new step about the same problem, or listed as gone with the reason.
- The second AI can't remove a problem the scanner found. It can only add its doubt.
- Only you can ignore a problem, and you must give a reason. The AI can't add to that list.
- The step for a leaked `.env` file is written by Python, because the right advice is always the same.
- Python sorts the steps, not the AI: security first, then big impact, then small effort. If a step needs another one, that one comes first. Fixing the login always comes before adding login checks.
- The AI runs with its built-in tools turned off, so it can't open or change your files.

## Privacy

- The tool never changes your project, with one exception that you start yourself: `fix_bug.py ... apply` makes a new git branch.
- It checks whether `.env` is in git by name only. It doesn't open it.
- `ask_ai.py` sends the findings, the list of file names, the API routes, Server Actions, login files, files with forms or API calls, and `prisma/schema.prisma` to Claude.
- `write_tests.py` sends the step, the API routes, the login files, the step's file and `prisma/schema.prisma` to Claude.
- `fix_bug.py` sends the same as `write_tests.py`, and also the test, the names of your packages, files with forms or API calls, and the error messages when a fix fails.
- `write_docs.py` sends the pages, components, API routes, Server Actions and `prisma/schema.prisma` to Claude.
- The titles, files and explanations of the steps you ignored are sent too. Your reasons are not.
- Common types of passwords and keys are replaced with `[HIDDEN]` first. This can't catch every kind.
- `findings.json`, `ROADMAP.md`, `roadmap.html`, `memory.json`, `ignored.json`, `new_tests` and `new_fixes` describe weak spots in your project. Don't publish them before the problems are fixed.

## Limits

- It is made for Next.js. It understands the App Router, `pages/api` and Server Actions. In other projects it can miss routes, and it says so under "Not checked".
- Login checks are found by common names, like `getServerSession`, `auth()` or `requireAdmin()`. A check with an unusual name is missed, so a route can be reported by mistake.
- It can't tell which routes your `middleware.ts` or `proxy.ts` protects, so it asks you to check them.
- The unsafe package check only works with npm, and the only database schema it reads is Prisma.
- The AI can be wrong, even after the second check, and its wording and order change a little between runs.
- The pictures in `roadmap.html` show the general type of problem, not your exact code. A step that fits no type gets no picture.
- A problem can get a **New** sign by mistake if the AI links it to another file than before.
- If you ignore a step that joins several scanner findings, all of them are ignored. `ignore.py` shows which ones.
- `write_tests.py` runs your project's own code. If a route calls another service with a key that is typed in the code, that call is real.
- Python refuses a test that uses anything other than the test tools. That is a safety net, not a guarantee, so read a test before you run it.
- `fix_bug.py` tests the AI's code in the copy before you have read it. Python first refuses new code that uses other programs, files, the internet or packages that aren't installed. That is also a safety net, not a guarantee.
- `fix_bug.py` can only change files that exist, and only for steps with a test, so only bugs that show in an API route. A fix that passes can still miss a case, so read it.
- A test can fail for the wrong reason. Read the message before you believe the result.
- An empty result means "no known problems found". It doesn't mean the project is secure.

## Tests

```
python -m unittest
```

Run this in the main folder. It takes a few seconds and needs git, but no internet and no AI. The tests use small made-up projects and a fake AI, so they check the Python code, not how good the AI's advice is.

## Score

How good is a scan? `score_data/shop` is a small made-up shop with 15 bugs that were put in on purpose, and 4 traps: code that looks wrong but is fine. The right answers are in `score_data/answers.json`, which the AI never gets.

```
python score.py 3
```

This scans the shop 3 times at once and counts the bugs it found and the traps it fell into. It takes a few minutes and uses your Claude plan. Each score is added to `score_data/history.csv`, so you can see if a change to the tool helps. Your own roadmap and memory are not touched.

- The script finds the bugs by file name and words. The AI can use words it doesn't know, so it lists the AI steps that match nothing. Read those before you trust the number.
- The shop is small and made up. A good score here doesn't prove the same score on a big real project.
- The unsafe package check is not part of the score, because that list changes every week.

**Don't run the shop as a real website.** Its bugs are real.

## Files

| File | Job |
|---|---|
| `main.py` | Runs everything with one command |
| `scan.py` | Finds the problems and saves `findings.json` |
| `nextjs.py` | Knows where routes, Server Actions and login checks are in a Next.js project. The other files use it |
| `ask_ai.py` | Hides secrets, asks the AI, checks the answer and writes `ROADMAP.md` |
| `make_page.py` | Turns `ROADMAP.md` into `roadmap.html` and marks new steps |
| `ignore.py` | Saves the steps you don't see as a problem, with your reason |
| `score.py` | Scans the made-up shop in `score_data` and counts the bugs it found |
| `write_tests.py` | Lets the AI write a test for one step, runs it in a copy and explains the result |
| `fix_bug.py` | Lets the AI fix one step, tests the fix in the copy and puts it on a new branch when you say so |
| `write_docs.py` | Collects facts, asks the AI for descriptions and writes `README_DRAFT.md` |
