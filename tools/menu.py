"""Print the Fairtally task menu from tasks/queue.json (no network, standard library only).

    python3 -I tools/menu.py              # every open track
    python3 -I tools/menu.py --track C    # one track
    python3 -I tools/menu.py --task c-fc-p-eq-bpp   # full detail of one task

Claims are GitHub issues titled "claim: <task-id>". To see open claims:

    gh issue list -R ryananderson60/fairtally --state open --search "claim: in:title"
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKS = {
    "A": "Runtime probe (CPU, reviewed probes, no claim needed)",
    "B": "Library scan (static scan plus your own probes; claim first)",
    "C": "Statement review (checklist with citations; claim first)",
    "D": "Foundation lemma (fixed statement, CI judges; none open yet)",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", choices=sorted(TRACKS))
    ap.add_argument("--task")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    with open(os.path.join(ROOT, "tasks", "queue.json"), encoding="utf-8") as f:
        tasks = json.load(f)["tasks"]
    with open(os.path.join(ROOT, "library.json"), encoding="utf-8") as f:
        libs = json.load(f)["libraries"]
    if args.task:
        t = next((t for t in tasks if t["id"] == args.task), None)
        if not t:
            sys.exit("unknown task " + args.task)
        lib = libs.get(t.get("library"), {})
        print(json.dumps(t, indent=2, ensure_ascii=False))
        print("\nlibrary: %s @ %s" % (lib.get("repo"), lib.get("commit")))
        return 0
    for tr, name in TRACKS.items():
        if args.track and tr != args.track:
            continue
        rows = [t for t in tasks if t.get("track") == tr]
        print("%s. %s" % (tr, name))
        if not rows:
            print("   (none open yet)")
        for t in rows:
            print("   %-30s %-6s %s" % (t["id"], "claim" if t.get("claim") == "issue" else "", t["title"]))
        print()
    print("Not open to outside contributors: " + ", ".join(t["id"] for t in tasks if t.get("track") == "maintainer"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
