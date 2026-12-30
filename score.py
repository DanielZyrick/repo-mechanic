"""score.py - measures how good a scan is.

How to run it:
    python score.py        scans the made-up shop 3 times
    python score.py 1      scans it once

score_data/shop is a small project with bugs we put in on purpose, and a few traps:
code that looks wrong but is fine. score_data/answers.json has the right answers.
This script scans the shop, then counts which bugs are in ROADMAP.md and which traps it fell into.

Every run works in its own temporary copy of the tool. So your own roadmap, memory and
ignore list are not used and not changed. Each run asks Claude twice.
"""

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from make_page import read_roadmap

HERE = Path(__file__).resolve().parent
DATA = HERE / "score_data"
HISTORY = DATA / "history.csv"
LAST_RUNS = DATA / "last_runs"
MAX_RUNS = 5  # they all run at the same time
COLUMNS = ["date", "version", "runs", "bugs found", "bugs total", "traps"]


# ---------- Running the tool ----------

def prepare(folder):
    """Copy the tool and the shop to a temporary folder. Returns the folder of the shop."""
    for path in HERE.glob("*.py"):
        shutil.copy(path, folder)
    shop = folder / "shop"
    shutil.copytree(DATA / "shop", shop)
    # Our own git ignores .env files, so the leaked one is made here
    (shop / ".env").write_text("DATABASE_URL=made-up-value\n", encoding="utf-8")
    for command in (["git", "init", "-q"], ["git", "add", "."], ["git", "add", "-f", ".env"]):
        subprocess.run(command, cwd=shop, check=True, capture_output=True)
    return shop


def scan_once(number):
    """One full scan. Returns the text of ROADMAP.md, or None if it failed."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        shop = prepare(folder)
        result = subprocess.run([sys.executable, "main.py", str(shop)], cwd=folder, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        roadmap = folder / "ROADMAP.md"
        if result.returncode != 0 or not roadmap.exists():
            print(f"Run {number} failed:\n{(result.stderr or result.stdout)[-500:]}")
            return None
        return roadmap.read_text(encoding="utf-8")


# ---------- Counting ----------

def read_problems(text):
    """Every problem in a roadmap: the steps, and the two "for later" lists."""
    _, steps, lists = read_roadmap(text)
    problems = [{"title": step["title"], "text": f"{step['title']} {step['why']} {step['what']}",
                 "files": [step["file"]], "ai_only": "please check" in step["source"]} for step in steps]
    for heading, items, _ in lists:
        if not heading.startswith(("Also found", "More from the AI")):
            continue  # the other lists hold problems that were removed or ignored
        for title, files in re.findall(r"^\[\w+\] (.+) \(`(.+)`\)$", "\n".join(items), re.M):
            problems.append({"title": title, "text": title, "files": [name.split(":")[0] for name in files.split(", ")],
                             "ai_only": heading.startswith("More")})
    return problems


def fits(answer, files, text):
    """Same file, and the words we expect."""
    return bool(set(answer["files"]) & set(files)) and bool(re.search(answer["words"], text, re.I | re.S))


def count(text, answers):
    """Compare one roadmap with the answers."""
    problems = read_problems(text)
    found = [bug["name"] for bug in answers["bugs"]
             if any(fits(bug, item["files"], item["text"]) for item in problems)]
    # A good step can mention a trap in its text, so for traps only look at the title
    traps, others = [], []
    for item in problems:
        fell_for = [trap["name"] for trap in answers["traps"] if fits(trap, item["files"], item["title"])]
        traps += [name for name in fell_for if name not in traps]
        if item["ai_only"] and not fell_for and not any(fits(bug, item["files"], item["text"])
                                                        for bug in answers["bugs"]):
            others.append(f"{item['title']} ({', '.join(item['files'])})")
    return {"found": found, "traps": traps, "others": others}


def average(numbers):
    return round(sum(numbers) / len(numbers), 1)


def make_report(results, answers):
    """The table that you see at the end."""
    names = [bug["name"] for bug in answers["bugs"]]
    width = max(len(name) for name in names) + 2
    lines = ["BUGS".ljust(width) + "  ".join(f"run {n}" for n in range(1, len(results) + 1))]
    for name in names:
        lines.append(name.ljust(width) + "  ".join(("yes" if name in result["found"] else "-").ljust(5)
                                                   for result in results).rstrip())
    lines.append("Found".ljust(width) + "  ".join(f"{len(result['found'])}/{len(names)}".ljust(5)
                                                  for result in results).rstrip())
    lines.append("")
    trap_lines = [f"  run {n}: {name}" for n, result in enumerate(results, start=1) for name in result["traps"]]
    lines += ["TRAPS IT FELL INTO", *(trap_lines or ["  none"]), ""]
    other_lines = [f"  run {n}: {title}" for n, result in enumerate(results, start=1) for title in result["others"]]
    if other_lines:
        lines += ["OTHER AI STEPS (not in the score, please read them)", *other_lines, ""]
    return "\n".join(lines)


# ---------- Remembering the scores ----------

def get_version():
    """The commit of the tool, with a + if there are changes that are not committed."""
    def git(*words):
        return subprocess.run(["git", *words], cwd=HERE, capture_output=True, text=True).stdout.strip()

    changed = git("status", "--porcelain", "--untracked-files=no", "--", "*.py", "score_data/shop",
                  "score_data/answers.json")
    return git("rev-parse", "--short", "HEAD") + ("+" if changed else "")


def save_score(row):
    """Add one line to history.csv. Returns the line before it, or None."""
    rows = []
    if HISTORY.exists():
        with HISTORY.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
    with HISTORY.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows([*rows, row])
    return rows[-1] if rows else None


def main():
    words = sys.argv[1:] or ["3"]
    if len(words) != 1 or not words[0].isdecimal() or int(words[0]) not in range(1, MAX_RUNS + 1):
        sys.exit(f"Use it like this: python score.py 3   (1 to {MAX_RUNS} runs)")
    # Some Windows terminals can't show every character. Print "?" instead of crashing.
    sys.stdout.reconfigure(errors="replace")
    runs = int(words[0])
    answers = json.loads((DATA / "answers.json").read_text(encoding="utf-8"))
    version = get_version()  # now, because you may change the code while it runs

    print(f"Scanning the shop {runs} times at once. This takes a few minutes and uses your Claude plan...")
    with ThreadPoolExecutor(runs) as pool:
        texts = [text for text in pool.map(scan_once, range(1, runs + 1)) if text]
    if not texts:
        sys.exit("No run worked, so there is no score.")

    shutil.rmtree(LAST_RUNS, ignore_errors=True)
    LAST_RUNS.mkdir()
    for number, text in enumerate(texts, start=1):
        (LAST_RUNS / f"run{number}.md").write_text(text, encoding="utf-8")

    results = [count(text, answers) for text in texts]
    print("\n" + make_report(results, answers))
    row = {"date": date.today().isoformat(), "version": version, "runs": len(texts),
           "bugs found": average([len(result["found"]) for result in results]),
           "bugs total": len(answers["bugs"]), "traps": average([len(result["traps"]) for result in results])}
    before = save_score(row)
    print(f"SCORE: {row['bugs found']} of {row['bugs total']} bugs, {row['traps']} traps (average of {len(texts)} runs)")
    if before:
        print(f"Before: {before['bugs found']} of {before['bugs total']} bugs, {before['traps']} traps "
              f"({before['date']}, version {before['version']}, {before['runs']} runs)")
    print("The roadmaps are in score_data/last_runs, so you can check the count yourself.")


if __name__ == "__main__":
    main()
