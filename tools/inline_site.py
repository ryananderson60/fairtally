"""Inline data/contributions.json and data/board.json into site/index.html, so the page works
from file:// and on static hosting without a fetch.

    python -I tools/inline_site.py

data/contributions.json is generated from GitHub (read-only gh calls); data/board.json is
validated against schema/board.schema.json first. Only the contents of the two
<script type="application/json"> tags are replaced.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schema_check  # noqa: E402

PAGE = os.path.join(ROOT, "site", "index.html")


def blob(path):
    with open(path, encoding="utf-8") as f:
        return json.dumps(json.load(f), ensure_ascii=False).replace("</", "<\\/")


def main():
    errs = schema_check.check_file(os.path.join(ROOT, "schema", "board.schema.json"),
                                   os.path.join(ROOT, "data", "board.json"))
    if errs:
        print("\n".join(errs))
        return 1
    with open(PAGE, encoding="utf-8") as f:
        html = f.read()
    for tag, name in (("contributions", "contributions.json"), ("board-data", "board.json")):
        pat = re.compile(r'(<script id="%s" type="application/json">)(.*?)(</script>)' % tag, re.S)
        if not pat.search(html):
            print("no %s script tag in %s" % (tag, PAGE))
            return 1
        data = blob(os.path.join(ROOT, "data", name))
        html = pat.sub(lambda m: m.group(1) + data + m.group(3), html, count=1)
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print("inlined data/contributions.json and data/board.json into site/index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
