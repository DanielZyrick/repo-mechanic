"""main.py - the one command that runs everything.

How to run it:
    python main.py C:/laragon/www/Locomote

Step 1: scan.py finds the problems and saves findings.json.
Step 2: ask_ai.py asks Claude to rank them and saves ROADMAP.md.
If step 1 fails, the program stops, so the AI never works from old findings.
"""

import sys
from pathlib import Path

import ask_ai
import scan


def main():
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("Use it like this: python main.py C:/path/to/your/project")
    # Some Windows terminals can't show every character. Print "?" instead of crashing.
    sys.stdout.reconfigure(errors="replace")

    # Both files read the project folder from the same command, so there is nothing to pass on.
    print("STEP 1 of 2: scanning the project")
    scan.main()
    print("\nSTEP 2 of 2: asking the AI")
    ask_ai.main()


if __name__ == "__main__":
    main()
