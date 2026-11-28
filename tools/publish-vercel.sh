#!/usr/bin/env bash
# Publish the static site to Vercel (project "fairtally", served at fairtallylabs.com).
#
#   tools/publish-vercel.sh                      # deploy site/ from origin/main to production
#   tools/publish-vercel.sh origin/gh-pages .    # deploy the root of another ref
#   PREVIEW=1 tools/publish-vercel.sh            # preview deployment only, no production alias
#
# What it does: fetches origin, exports <ref>:<path> with git archive into a fresh temp
# folder (committed files only, LF line endings, nothing from your working tree), drops
# the GitHub Pages files (CNAME, .nojekyll), adds the Vercel Web Analytics snippet before
# </head> in every .html page, writes vercel.json (join.txt served as text/plain), links
# the folder to the "fairtally" project and runs `vercel deploy`.
#
# The analytics snippet is added here, not in site/, so the repo stays host-neutral and
# site/checks.html stays in sync with tools/build_checks.py.
#
# Needs: git, python3, the Vercel CLI (npm i -g vercel) logged in to the account that owns
# the project. Rollback: `vercel rollback <previous deployment url>` or promote it in the
# Vercel dashboard (Deployments, then Promote).
set -euo pipefail

REF="${1:-origin/main}"
SRC="${2:-site}"
PROJECT="${VERCEL_PROJECT:-fairtally}"

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
git fetch -q origin
SHA="$(git rev-parse --short "$REF")"

OUT="$(mktemp -d)"
trap 'cd "$ROOT"; rm -rf "$OUT"' EXIT
if [ "$SRC" = "." ]; then
  git -c core.autocrlf=false archive "$REF" | tar -x -C "$OUT"
else
  git -c core.autocrlf=false archive "$REF" "$SRC" | tar -x -C "$OUT" --strip-components=1
fi
rm -f "$OUT/CNAME" "$OUT/.nojekyll"
[ -f "$OUT/index.html" ] || { echo "no index.html in $REF:$SRC" >&2; exit 1; }

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3 python; do
    if "$c" -c "import sys" >/dev/null 2>&1; then PY="$c"; break; fi
  done
fi
[ -n "$PY" ] || { echo "python3 not found (set PYTHON=...)" >&2; exit 1; }

"$PY" -I - "$OUT" <<'PY'
import pathlib, sys
SNIPPET = ('<script>window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };</script>\n'
           '<script defer src="/_vercel/insights/script.js"></script>\n')
for p in sorted(pathlib.Path(sys.argv[1]).glob("*.html")):
    s = p.read_text(encoding="utf-8")
    if "/_vercel/insights/script.js" in s:
        continue
    if s.count("</head>") != 1:
        sys.exit(f"{p.name}: expected exactly one </head>")
    p.write_text(s.replace("</head>", SNIPPET + "</head>"), encoding="utf-8", newline="")
    print("analytics:", p.name)
PY

cat > "$OUT/vercel.json" <<'JSON'
{
  "cleanUrls": false,
  "headers": [
    { "source": "/join.txt", "headers": [{ "key": "Content-Type", "value": "text/plain; charset=utf-8" }] }
  ]
}
JSON

cd "$OUT"
vercel link --yes --project "$PROJECT" >/dev/null
if [ "${PREVIEW:-0}" = "1" ]; then
  vercel deploy --yes --meta "gitRef=$REF" --meta "gitSha=$SHA"
else
  vercel deploy --prod --yes --meta "gitRef=$REF" --meta "gitSha=$SHA"
fi
echo "published $REF:$SRC ($SHA) to Vercel project $PROJECT"
