"""main.py - the one command that runs everything.

How to run it:
    python main.py C:/laragon/www/Locomote

Step 1: scan.py finds the problems and saves findings.json.
Step 2: ask_ai.py asks Claude to rank them and saves ROADMAP.md.
Step 3: make_page.py turns ROADMAP.md into a page with pictures, roadmap.html.
If step 1 fails, the program stops, so the AI never works from old findings.
"""

import sys
from pathlib import Path

import ask_ai
import make_page
import scan


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Use it like this: python main.py C:/path/to/your/project")
    # Some Windows terminals can't show every character. Print "?" instead of crashing.
    sys.stdout.reconfigure(errors="replace")

    # Both files read the project folder from the same command, so there is nothing to pass on.
    print("STEP 1 of 3: scanning the project")
    scan.main()
    print("\nSTEP 2 of 3: asking the AI")
    ask_ai.main()
    print("\nSTEP 3 of 3: drawing the page")
    make_page.main()


if __name__ == "__main__":
    main()
