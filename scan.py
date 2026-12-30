"""scan.py - finds problems in a JavaScript/TypeScript project.

How to run it:
    python scan.py C:\\laragon\\www\\Locomote

It only READS the project. It never opens .env files.
The results are saved in findings.json, next to this file.
There is no AI here. The AI step comes later, in ask_ai.py.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import nextjs

SKIP_FOLDERS = {"node_modules", ".git", ".next", "out", "build", "dist", "coverage"}
CODE_TYPES = {".ts", ".tsx", ".js", ".jsx", ".mjs"}


def finding(level, title, where, why):
    """Every problem has the same shape, so the AI can read it easily later."""
    return {"level": level, "title": title, "where": where, "why": why}


def run(command, folder):
    """Run another program (like git or npm). Returns its output, or None if it's missing."""
    program = shutil.which(command[0])
    if program is None:
        return None
    try:
        result = subprocess.run(
            [program] + command[1:], cwd=folder, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=120,
        )
    except subprocess.TimeoutExpired:
        return None
    return result.stdout


def load_saved(path):
    """Read one of the tool's own files, like memory.json. It holds the data of all projects."""
    if not path.exists():
        return {}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        saved = None
    if not isinstance(saved, dict):
        sys.exit(f"{path.name} is damaged. Repair it, or delete it to start with an empty one.")
    return saved


def get_code_files(project):
    """Collect every code file as {short path: its text}."""
    files = {}
    for path in sorted(project.rglob("*")):
        short = path.relative_to(project)
        if SKIP_FOLDERS.intersection(short.parts):
            continue
        if path.is_file() and path.suffix in CODE_TYPES:
            files[short.as_posix()] = path.read_text(encoding="utf-8", errors="replace")
    return files


# ---------- The checks. Each one returns a list of findings. ----------

def check_env_in_git(project, files):
    """Is a .env file saved in git? .gitignore does not help if it was added before."""
    output = run(["git", "ls-files"], project)
    if not output:
        raise RuntimeError("git gave no file list (is git installed, and is this a git project?)")
    found = []
    for name in output.splitlines():
        last = name.split("/")[-1]
        if last.startswith(".env") and not last.endswith((".example", ".sample")):
            found.append(finding("critical", "Secret file is saved in git", name,
                                 "Anyone who can see the repo can read your passwords and keys."))
    return found


def describe_hidden_packages(project, hidden):
    """One finding for the unsafe packages that your packages use. "hidden" is {name: npm info}."""
    levels = [info["severity"] for info in hidden.values()]
    worst = min(levels, key=ORDER.index)
    counts = ", ".join(f"{levels.count(level)} {level}" for level in ORDER if level in levels)

    # package-lock.json marks packages that are only used while developing with "dev": true
    lock = json.loads((project / "package-lock.json").read_text(encoding="utf-8")).get("packages")
    why = "Your packages use them, not you directly."
    if lock:
        live = [f"{name} ({info['severity']})" for name, info in hidden.items()
                if any(not lock.get(place, {}).get("dev") for place in info["nodes"])]
        why += f" Used by the live app: {', '.join(live) or 'none'}."
        if len(live) < len(hidden):
            why += " The others are only used while developing."
    if any(info["fixAvailable"] is True for info in hidden.values()):
        why += " Run: npm audit fix"
    return finding(worst, f"Unsafe packages used by your packages: {counts}", "package-lock.json", why)


def check_packages(project, files):
    """Ask npm which packages have known security holes."""
    if not (project / "package-lock.json").exists():
        raise RuntimeError("no package-lock.json")
    output = run(["npm", "audit", "--package-lock-only", "--json"], project)
    report = json.loads(output) if output else {}
    if "vulnerabilities" not in report:
        raise RuntimeError("npm audit did not work (is npm installed? are you online?)")

    found, hidden = [], {}
    for name, info in report["vulnerabilities"].items():
        if not info["isDirect"]:
            hidden[name] = info  # not in your own package.json, so they share one finding
            continue
        fix = info["fixAvailable"]
        if isinstance(fix, dict):
            advice = f"Update {fix['name']} to {fix['version']}."
            if fix["name"] != name:
                advice += f" That also fixes {name}. Don't use this version number for {name} itself."
            if fix["isSemVerMajor"]:
                advice += " Big version jump, so test carefully."
        else:
            advice = "Run: npm audit fix" if fix else "No fix available yet."
        if name == "eslint-config-next":
            # npm suggests the newest version, but this package must match next
            next_fix = report["vulnerabilities"].get("next", {}).get("fixAvailable")
            version = next_fix["version"] if isinstance(next_fix, dict) else "the same version as next"
            advice = f"Update eslint-config-next to {version}. It must always match next."
        found.append(finding(info["severity"], f"Unsafe package: {name}", "package.json", advice))

    if hidden:
        found.append(describe_hidden_packages(project, hidden))
    return found


def check_open_api(project, files):
    """Find API routes and Server Actions that change data but never check who is calling."""
    middleware = nextjs.find_login_middleware(files)
    doors = nextjs.find_doors(files)
    if not doors and nextjs.is_nextjs(project):
        return [finding("info", "No API routes or Server Actions found", "whole project",
                        "There was nothing to check for a login. Is that what you expect?")]
    found = []
    for door in doors:
        unsafe = [h for h in door["handlers"] if h["changes"] is not False and not h["login"]]
        if not unsafe or nextjs.is_login_library(door):
            continue
        names = "/".join(h["name"] for h in unsafe)
        title = f"{names} has no login check"
        if door["kind"] == "action":
            title = f"Server Action has no login check: {names}"

        level, why = "high", "Anyone on the internet can call this and change your data."
        if nextjs.is_open_on_purpose(door["address"] or names):
            level, why = "info", "This may be on purpose, like a login or webhook. Please check."
        elif middleware:
            level, why = "medium", f"{middleware} may protect this, but we can't tell. Please check."
        elif not any(h["changes"] for h in unsafe):
            level, why = "medium", "We can't tell if this changes data. Please check."
        found.append(finding(level, title, door["file"], why))
    return found


def check_secrets_in_code(project, files):
    """Find passwords or keys typed in the code. We never print the secret itself."""
    pattern = re.compile(
        r"""(password|secret|api_?key|token)["']?\s*[:=]\s*["'][^"'\s]{6,}["']""", re.IGNORECASE)
    found = []
    for name, text in files.items():
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                found.append(finding("high", "Password or key typed in the code", f"{name}:{number}",
                                     "Move it to .env. If it is real, change it."))
    return found


def check_copies(project, files):
    """Find files that are exactly the same."""
    groups = {}
    for name, text in files.items():
        if len(text) > 200:
            groups.setdefault(hashlib.sha256(text.encode()).hexdigest(), []).append(name)
    return [finding("low", "Same file copied", ", ".join(names),
                    "Keep one shared file, so you only fix things once.")
            for names in groups.values() if len(names) > 1]


def check_tests_and_docs(project, files):
    """Are there tests? Is there a README?"""
    found = []
    if not any(re.search(r"\.(test|spec)\.|__tests__/", name) for name in files):
        found.append(finding("medium", "No tests", "whole project",
                             "You can't tell if an update breaks something."))
    readme = project / "README.md"
    if not readme.exists() or readme.stat().st_size < 50:
        found.append(finding("low", "README is missing or empty", "README.md",
                             "Other people won't know how to run the project."))
    return found


def check_console_logs(project, files):
    """Count leftover console.log lines (ignores lines that are commented out)."""
    counts = {}
    for name, text in files.items():
        if name.startswith("prisma/"):
            continue  # these are scripts you run by hand, so printing is normal
        amount = len(re.findall(r"^(?!\s*//).*console\.log\(", text, re.MULTILINE))
        if amount:
            counts[name] = amount
    if not counts:
        return []
    return [finding("low", f"{sum(counts.values())} leftover console.log", ", ".join(counts),
                    "They can show private data in the browser or server logs.")]


CHECKS = [check_env_in_git, check_packages, check_open_api, check_secrets_in_code,
          check_copies, check_tests_and_docs, check_console_logs]
ORDER = ["critical", "high", "medium", "moderate", "low", "info"]


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Use it like this: python scan.py C:\\path\\to\\your\\project")
    project = Path(sys.argv[1]).resolve()
    files = get_code_files(project)
    if not files:
        sys.exit("No JavaScript or TypeScript files found. This tool can't check other languages.")

    findings, skipped = [], nextjs.not_checked(project, files)
    for check in CHECKS:
        try:
            findings += check(project, files)
        except Exception as error:  # one broken check should not stop the others
            skipped.append(f"{check.__name__}: {error}")
    findings.sort(key=lambda item: ORDER.index(item["level"]))

    print(f"\nScanned {len(files)} code files in {project.name}\n")
    for item in findings:
        print(f"[{item['level'].upper()}] {item['title']}\n    {item['where']}\n    {item['why']}")
    for message in skipped:
        print(f"[NOT CHECKED] {message}")

    output = Path(__file__).with_name("findings.json")
    output.write_text(json.dumps({"project": project.name, "findings": findings,
                                  "not_checked": skipped}, indent=2), encoding="utf-8")
    print(f"\n{len(findings)} findings saved in {output.name}")


if __name__ == "__main__":
    main()