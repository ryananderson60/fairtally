"""Render data/claims.json into site/claims.html (static HTML, no fetch, works without JS).

    python -I tools/build_claims.py          # validate, then rewrite the generated block
    python -I tools/build_claims.py --check  # validate and fail if site/claims.html is stale

Only the text between <!-- claims:begin --> and <!-- claims:end --> is replaced. check_repo.py
runs the same checks, so CI fails when the data and the page drift apart.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schema_check  # noqa: E402

DATA = os.path.join(ROOT, "data", "claims.json")
SCHEMA = os.path.join(ROOT, "schema", "claims.schema.json")
PAGE = os.path.join(ROOT, "site", "claims.html")
BLOCK = re.compile(r"(<!-- claims:begin -->)(.*?)(<!-- claims:end -->)", re.S)
METHOD_URL = "https://github.com/ryananderson60/fairtally/blob/main/docs/method.md"
DATA_URL = "https://github.com/ryananderson60/fairtally/blob/main/data/claims.json"
ISSUE = "https://github.com/ryananderson60/fairtally/issues/new?title="

ICONS = {
    "known": '<path d="M3 8.5 6.2 11.5 13 4.5"/>',
    "misstated": '<path d="M2.5 6h11M2.5 10h11"/><path d="m10 3-4 10"/>',
    "conditional": '<path d="M8 2v4M8 10v4"/><circle cx="8" cy="8" r="2"/>',
    "verified": '<path d="M8 1.5 2.5 3.6v4.1c0 3.2 2.3 5.9 5.5 6.8 3.2-.9 5.5-3.6 5.5-6.8V3.6Z"/><path d="m5.6 8.1 1.7 1.7 3.2-3.4"/>',
    "unsettled": '<circle cx="8" cy="8" r="6" stroke-dasharray="2.2 2"/><path d="M6.3 6.4a1.8 1.8 0 1 1 2.4 1.7c-.5.2-.7.6-.7 1.1M8 11.4v.1"/>',
    "false-link": '<path d="M6.5 9.5 9.5 6.5"/><path d="M7 4.5 8.3 3.2a2.5 2.5 0 0 1 3.5 3.5L10.5 8M9 11.5l-1.3 1.3a2.5 2.5 0 0 1-3.5-3.5L5.5 8"/><path d="m2.5 2.5 11 11"/>',
}
LINK_ICON = ('<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" '
             'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.8 9.2a2.6 2.6 0 0 0 3.7 0l2.2-2.2a2.6 2.6 0 0 0-3.7-3.7l-.8.8"/>'
             '<path d="M9.2 6.8a2.6 2.6 0 0 0-3.7 0L3.3 9a2.6 2.6 0 0 0 3.7 3.7l.8-.8"/></svg>')


def esc(s):
    return html.escape(s, quote=True)


def inline(s):
    """Escape, then render `code` spans."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s))


def icon(v):
    return ('<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % ICONS[v])


def chip(v, labels, count=None):
    n = ' <b>%d</b>' % count if count is not None else ""
    return '<span class="vchip %s">%s<span>%s</span>%s</span>' % (v, icon(v), esc(labels[v]), n)


def ext(url, text):
    return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(url), text)


def entry_verdicts(e):
    return [b["verdict"] for b in e["breakdown"]] if "breakdown" in e else [e["verdict"]]


def validate(data):
    """Rules the schema subset cannot express. Returns a list of error strings."""
    errs = []
    ids = [v["id"] for v in data["verdicts"]]
    if sorted(ids) != sorted(set(ids)) or len(ids) != 6:
        errs.append("verdicts: need each of the six verdicts exactly once")
    seen = set()
    prev = None
    for e in data["entries"]:
        if e["id"] in seen:
            errs.append("entries: duplicate id %s" % e["id"])
        seen.add(e["id"])
        if ("verdict" in e) == ("breakdown" in e):
            errs.append("%s: give exactly one of verdict or breakdown" % e["id"])
        if prev is not None and e["checked"] > prev:
            errs.append("%s: entries must be newest first (by checked date)" % e["id"])
        prev = e["checked"]
    raw = json.dumps(data, ensure_ascii=False)
    if chr(0x2014) in raw:  # em dash
        errs.append("data/claims.json: contains an em dash; use a comma, colon or period")
    return errs


def render(data):
    labels = {v["id"]: v["label"] for v in data["verdicts"]}
    entries = data["entries"]
    out = []

    # What this is, how we check, limits
    out.append('<div class="ct-about">')
    out.append('<div class="card"><h2 class="h3">What this is</h2><p>%s</p></div>' % inline(data["intro"]))
    out.append('<div class="card"><h2 class="h3">How we check</h2><p>%s</p><p><a href="#verdicts">What each verdict means</a> &middot; %s</p></div>'
               % (inline(data["method"]), ext(METHOD_URL, "Our method")))
    out.append('<div class="card"><h2 class="h3">Limits</h2><p>%s</p></div>' % inline(data["limits"]))
    out.append("</div>")

    # Filters
    counts = {k: 0 for k in labels}
    for e in entries:
        for v in entry_verdicts(e):
            counts[v] += 1
    out.append('<div class="ckey" role="group" aria-label="Filter entries by verdict">')
    out.append('<button type="button" class="cfilter" data-f="all" aria-pressed="true">All <b>%d</b></button>' % len(entries))
    for v in data["verdicts"]:
        out.append('<button type="button" class="cfilter" data-f="%s" aria-pressed="false">%s<span>%s</span> <b>%d</b></button>'
                   % (v["id"], icon(v["id"]), esc(v["label"]), counts[v["id"]]))
    out.append("</div>")

    # Entries
    out.append('<h2 id="entries" class="sr">Checked claims, newest first</h2>')
    out.append('<ol class="claims ct-list">')
    for e in entries:
        vs = entry_verdicts(e)
        out.append('<li class="claim ct" id="%s" data-s="%s">' % (esc(e["id"]), " ".join(vs)))
        if "breakdown" in e:
            chips = "".join(chip(b["verdict"], labels, b["count"]) for b in e["breakdown"])
        else:
            chips = chip(e["verdict"], labels)
        out.append('<div class="chead"><h3><a class="ct-title" href="#%s">%s</a></h3>'
                   '<a class="ct-copy" href="#%s" data-id="%s" aria-label="Copy link to this entry">%s<span>Copy link</span></a></div>'
                   % (esc(e["id"]), inline(e["title"]), esc(e["id"]), esc(e["id"]), LINK_ICON))
        out.append('<div class="chips ct-chips">%s</div>' % chips)
        out.append('<p class="cclaim"><span class="lbl">Claim:</span> %s</p>' % inline(e["claim"]))
        out.append('<p class="cmeta"><span>By %s</span><span>Original: %s</span><span>Checked: <time datetime="%s">%s</time></span></p>'
                   % (esc(e["who"]), ext(e["post"]["url"], esc(e["post"]["label"])), esc(e["checked"]), esc(e["checked"])))
        out.append('<p><span class="lbl">Why:</span> %s</p>' % inline(e["reason"]))
        if e.get("comparison"):
            out.append('<h4>The three axioms against their sources</h4><ul class="ct-cmp">')
            for r in e["comparison"]:
                out.append('<li><b>%s</b><span>Lean: %s</span><span class="ct-cv">%s</span><span>%s</span></li>'
                           % (inline(r["source"]), inline(r["axiom"]), inline(r["verdict"]), inline(r["detail"])))
            out.append("</ul>")
        out.append('<h4>Evidence (primary sources)</h4><ul class="ct-ev">')
        for l in e["evidence"]:
            out.append("<li>%s</li>" % ext(l["url"], inline(l["label"])))
        out.append("</ul>")
        if e.get("our_posts"):
            out.append('<p class="ct-ours">%s</p>' % " &middot; ".join(ext(l["url"], esc(l["label"])) for l in e["our_posts"]))
        out.append('<p class="ct-not"><span class="lbl">Not checked:</span> %s</p>' % inline(e["not_checked"]))
        out.append("</li>")
    out.append("</ol>")
    out.append('<p class="cempty" id="cempty" hidden>No entries match this filter.</p>')

    # Definitions
    out.append('<section id="verdicts" class="ct-defs"><h2>What each verdict means</h2>')
    out.append('<p class="sub">Every entry gets one verdict; an aggregate entry shows how its items split.</p><dl class="cdefs">')
    for v in data["verdicts"]:
        out.append("<div><dt>%s</dt><dd>%s</dd></div>" % (chip(v["id"], labels), esc(v["means"])))
    out.append("</dl></section>")
    out.append('<p class="note">Updated %s. Data: %s. Think we got one wrong? %s.</p>'
               % (esc(data["updated_at"]), ext(DATA_URL, "data/claims.json"),
                  ext(ISSUE + "Correction%3A%20claims%20tracker", "Open an issue")))
    return "\n".join(out)


def main():
    check = "--check" in sys.argv
    errs = schema_check.check_file(SCHEMA, DATA)
    if errs:
        print("\n".join(errs))
        return 1
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    errs = validate(data)
    if errs:
        print("\n".join(errs))
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    m = BLOCK.search(page)
    if not m:
        print("site/claims.html: no claims:begin/end block")
        return 1
    body = "\n" + render(data) + "\n"
    if check:
        if m.group(2) != body:
            print("site/claims.html is stale: run python -I tools/build_claims.py")
            return 1
        return 0
    page = page[:m.start(2)] + body + page[m.end(2):]
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("rendered %d entries into site/claims.html" % len(data["entries"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
