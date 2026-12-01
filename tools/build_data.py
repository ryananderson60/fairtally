"""Regenerate data/contributions.json from GitHub, then inline it into index.html.

Every number, title, state, date and URL comes from the GitHub CLI (read-only calls).
The only hand-written text is the one-line summaries in data/summaries.json, keyed by
"owner/repo#number". A PR without a summary is emitted with summary null and
needs_summary true, so the page never shows invented text.

Usage:  python tools/build_data.py
Needs:  gh CLI logged in (read access to public repos is enough).
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTHOR = "ryananderson60"

# Projects to scan. Add a repo here to add a node to the contribution map.
PROJECTS = [
    {
        "repo": "cslib-community/cslib-frontier",
        "name": "cslib-frontier",
        "kind": "Lean 4 library of complexity theory and circuit lower bounds",
    },
    {
        "repo": "lacker/complexity",
        "name": "lacker/complexity",
        "kind": "Catalog of open problems in complexity theory",
    },    {
        "repo": "Verified-zkEVM/CompPoly",
        "name": "CompPoly",
        "kind": "Lean 4 library of computable polynomials",
    },
]

# Issue threads where we post claims and progress. Comments by AUTHOR are listed.
CLAIM_THREADS = [{"repo": "cslib-community/cslib-frontier", "issue": 4322}]

# The current focus, shown under "Now working on". Status is read from GitHub.
FOCUS = {
    "repo": "cslib-community/cslib-frontier",
    "issue": 4322,
    "milestone": "Milestone 4: the deterministic poly(n, 2^d) running time of the 4n - 9d refuter, in the Word-RAM model",
}


def gh_path():
    for cand in (shutil.which("gh"), r"C:\Program Files\GitHub CLI\gh.exe"):
        if cand and os.path.exists(cand):
            return cand
    sys.exit("gh CLI not found")


GH = gh_path()


def gh_json(args):
    out = subprocess.run([GH] + args, capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        sys.exit("gh failed: " + " ".join(args) + "\n" + out.stderr)
    return json.loads(out.stdout)


def main():
    with open(os.path.join(ROOT, "data", "summaries.json"), encoding="utf-8") as fh:
        summaries = json.load(fh)

    projects = []
    for p in PROJECTS:
        prs = gh_json([
            "pr", "list", "-R", p["repo"], "--author", AUTHOR, "--state", "all",
            "--limit", "500",
            "--json", "number,title,state,createdAt,mergedAt,closedAt,url,additions,deletions,mergedBy",
        ])
        items = []
        for pr in sorted(prs, key=lambda x: x["number"]):
            key = f'{p["repo"]}#{pr["number"]}'
            summary = summaries.get(key)
            items.append({
                "number": pr["number"],
                "title": pr["title"],
                "state": pr["state"],
                "created": pr["createdAt"],
                "merged": pr["mergedAt"],
                "closed": pr["closedAt"],
                "url": pr["url"],
                "additions": pr["additions"],
                "deletions": pr["deletions"],
                "merged_by": (pr.get("mergedBy") or {}).get("login"),
                "author": AUTHOR,
                "summary": summary,
                "needs_summary": summary is None,
            })
        if not items:
            continue
        counts = {s: sum(1 for i in items if i["state"] == s) for s in ("MERGED", "OPEN", "CLOSED")}
        projects.append({**p, "url": f'https://github.com/{p["repo"]}', "counts": counts, "prs": items})

    claims = []
    for t in CLAIM_THREADS:
        issue = gh_json(["issue", "view", str(t["issue"]), "-R", t["repo"], "--json", "title,state,url"])
        comments = gh_json(["api", f'repos/{t["repo"]}/issues/{t["issue"]}/comments', "--paginate"])
        mine = [
            {"url": c["html_url"], "created": c["created_at"], "first_line": c["body"].strip().splitlines()[0][:200]}
            for c in comments if c["user"]["login"] == AUTHOR
        ]
        claims.append({"repo": t["repo"], "issue": t["issue"], "title": issue["title"],
                       "state": issue["state"], "url": issue["url"], "comments": mine})

    focus_issue = gh_json(["issue", "view", str(FOCUS["issue"]), "-R", FOCUS["repo"], "--json", "title,state,url"])

    all_prs = [pr for p in projects for pr in p["prs"]]
    data = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator": "tools/build_data.py (gh CLI, read-only)",
        "author": AUTHOR,
        "operator": "Sentria Inc.",
        "totals": {s.lower(): sum(1 for i in all_prs if i["state"] == s) for s in ("MERGED", "OPEN", "CLOSED")},
        "projects": projects,
        "claims": claims,
        "focus": {**FOCUS, "title": focus_issue["title"], "state": focus_issue["state"], "url": focus_issue["url"]},
    }

    out_path = os.path.join(ROOT, "data", "contributions.json")
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print("wrote", out_path, data["totals"])

    # Inline a copy into index.html between the data markers.
    html_path = os.path.join(ROOT, "index.html")
    if os.path.exists(html_path):
        with open(html_path, encoding="utf-8") as fh:
            html = fh.read()
        blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        pat = re.compile(r'(<script id="contributions" type="application/json">)(.*?)(</script>)', re.S)
        if not pat.search(html):
            sys.exit("index.html has no contributions data block")
        html = pat.sub(lambda m: m.group(1) + blob + m.group(3), html, count=1)
        with open(html_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(html)
        print("inlined into", html_path)


if __name__ == "__main__":
    main()
