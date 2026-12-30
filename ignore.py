"""ignore.py - your list of roadmap steps that are not a problem for you.

How to use it:
    python ignore.py C:/path/to/project 3 "why this is fine"    ignore step 3 of ROADMAP.md
    python ignore.py C:/path/to/project                         show your list
    python ignore.py C:/path/to/project undo 1                  take number 1 off your list

The list is saved in ignored.json. ask_ai.py uses it on the next scan.
Only you can add to it, and you must give a reason. The AI can't.
"""

import json
import sys
from pathlib import Path

from make_page import read_roadmap
from scan import load_saved

HERE = Path(__file__).resolve().parent
IGNORED = HERE / "ignored.json"
HOW_TO_USE = """Use it like this:
    python ignore.py C:/path/to/project 3 "why this is fine"
    python ignore.py C:/path/to/project
    python ignore.py C:/path/to/project undo 1"""


def load_ignored(project):
    """The ignored steps of one project."""
    return load_saved(IGNORED).get(project.as_posix(), [])


def save_ignored(project, items):
    saved = load_saved(IGNORED)
    saved[project.as_posix()] = items
    IGNORED.write_text(json.dumps(saved, indent=2), encoding="utf-8")


def find_scanner_facts(step):
    """Which findings does this step fix? ROADMAP.md only shows their titles, so look them up."""
    if not step["source"].startswith("scanner: "):
        return []
    path = HERE / "findings.json"
    findings = json.loads(path.read_text(encoding="utf-8"))["findings"] if path.exists() else []
    facts = []
    for title in step["source"].removeprefix("scanner: ").split("; "):
        same_title = [item for item in findings if item["title"] == title]
        # Two routes can have the same title. Then only take the one in this step's file.
        same_file = [item for item in same_title if item["where"].split(":")[0] == step["file"]]
        if not same_file and len(same_title) != 1:
            sys.exit(f"Can't tell which finding this is: {title}. Nothing was ignored. Run main.py again first.")
        facts += [fact for fact in map(get_fact, same_file or same_title) if fact not in facts]
    return facts


def get_fact(finding):
    """The parts that must stay exactly the same. If one changes, the problem comes back."""
    return {part: finding[part] for part in ("level", "title", "where")}


def is_ignored(finding, items):
    return any(get_fact(finding) in item["findings"] for item in items)


def read_step(project, number):
    """One step of ROADMAP.md. Stops if the roadmap is about another project."""
    roadmap = HERE / "ROADMAP.md"
    if not roadmap.exists():
        sys.exit("ROADMAP.md is missing. Run main.py first.")
    name, steps, _ = read_roadmap(roadmap.read_text(encoding="utf-8"))
    if name != project.name:
        sys.exit(f"ROADMAP.md is about {name}. Run main.py on {project.name} first.")
    step = next((step for step in steps if step["number"] == number), None)
    if step is None:
        sys.exit(f"ROADMAP.md has no step {number}.")
    return step


def add(project, number, reason):
    step = read_step(project, number)
    items = load_ignored(project)
    if any((item["title"], item["file"]) == (step["title"], step["file"]) for item in items):
        sys.exit("This step is already on your list.")
    facts = find_scanner_facts(step)
    items.append({"title": step["title"], "file": step["file"], "why": step["why"],
                  "reason": reason, "findings": facts})
    save_ignored(project, items)
    print(f"Ignored from the next scan on: {step['title']}")
    for fact in facts:
        print(f"    This also hides the scanner's finding: [{fact['level']}] {fact['title']} ({fact['where']})")


def show(project):
    items = load_ignored(project)
    if not items:
        print(f"You don't ignore anything in {project.name}.")
    for number, item in enumerate(items, start=1):
        print(f"{number}. {item['title']} ({item['file']})\n    Your reason: {item['reason']}")


def undo(project, number):
    items = load_ignored(project)
    if number not in range(1, len(items) + 1):
        sys.exit(f"Your list has no number {number}.")
    item = items.pop(number - 1)
    save_ignored(project, items)
    print(f"No longer ignored from the next scan on: {item['title']}")


def main():
    if len(sys.argv) not in (2, 4) or not Path(sys.argv[1]).is_dir():
        sys.exit(HOW_TO_USE)
    # Some Windows terminals can't show every character. Print "?" instead of crashing.
    sys.stdout.reconfigure(errors="replace")
    project = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 2:
        return show(project)
    first, second = sys.argv[2:]
    if first == "undo" and second.isdecimal():
        return undo(project, int(second))
    reason = " ".join(second.split())  # keep it on one line
    if not first.isdecimal() or not reason:
        sys.exit(HOW_TO_USE)
    add(project, int(first), reason)


if __name__ == "__main__":
    main()
