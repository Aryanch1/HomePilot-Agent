"""HomePilot command line. Author: Aryanmouli Cherupalli.

Usage:
  python desktop/cli.py "chores due"
  python desktop/cli.py            (interactive, type help)
State lives in homepilot-state.json beside where you run it, or set
HOMEPILOT_STATE to a path. GEMINI_API_KEY enables live Gemini answers;
without it the agent says plainly that it is in offline demo mode.
Voice note: the desktop route is typed input. The web app offers voice
buttons where the browser speech tools exist, with typed fallback.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import handle, load_state, save_state  # noqa: E402

STATE_PATH = os.environ.get("HOMEPILOT_STATE", "homepilot-state.json")


def run(command):
    state = load_state(STATE_PATH)
    result = handle(state, command)
    save_state(STATE_PATH, result["state"])
    mode = "Gemini live" if result["mode"] == "live" else "offline demo mode"
    print(f"[{mode}] plan: {result['plan']}")
    print(result["reply"])
    if not result["verified"]:
        print("(not verified, nothing was claimed as done)")
    return result


def main():
    if len(sys.argv) > 1:
        run(" ".join(sys.argv[1:]))
        return
    print("HomePilot Agent by Aryanmouli Cherupalli. Type help, or quit.")
    while True:
        try:
            command = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if command.lower() in ("quit", "exit"):
            return
        if command:
            run(command)


if __name__ == "__main__":
    main()
