"""Inline data/board.json into the Fairtally board page, so the page works from file:// and on
static hosting without a fetch.

    python -I tools/inline_board.py [path/to/board.html]

Default page: ../board.html (the Fairtally page draft next to this repo). The page must contain
<script id="board-data" type="application/json">...</script>; only its contents are replaced.
After validation against schema/board.schema.json.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schema_check  # noqa: E402


def main():
    page = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "..", "board.html")
    errs = schema_check.check_file(os.path.join(ROOT, "schema", "board.schema.json"),
                                   os.path.join(ROOT, "data", "board.json"))
    if errs:
        print("\n".join(errs))
        return 1
    with open(os.path.join(ROOT, "data", "board.json"), encoding="utf-8") as f:
        board = json.load(f)
    blob = json.dumps(board, ensure_ascii=False).replace("</", "<\\/")
    with open(page, encoding="utf-8") as f:
        html = f.read()
    pat = re.compile(r'(<script id="board-data" type="application/json">)(.*?)(</script>)', re.S)
    if not pat.search(html):
        print("no board script tag in " + page)
        return 1
    html = pat.sub(lambda m: m.group(1) + blob + m.group(3), html, count=1)
    with open(page, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("inlined data/board.json into " + page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
