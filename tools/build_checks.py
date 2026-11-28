"""Render data/checks.json into site/checks.html (static HTML, no fetch, works without JS).

    python -I tools/build_checks.py          # validate, then rewrite the generated block
    python -I tools/build_checks.py --check  # validate and fail if site/checks.html is stale

Only the text between <!-- checks:begin --> and <!-- checks:end --> is replaced. check_repo.py
runs the --check form, so CI fails when the data and the page drift apart.
"""
import html
import json
import os
import re
import sys
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import schema_check  # noqa: E402

DATA = os.path.join(ROOT, "data", "checks.json")
SCHEMA = os.path.join(ROOT, "schema", "checks.schema.json")
PAGE = os.path.join(ROOT, "site", "checks.html")
BLOCK = re.compile(r"(<!-- checks:begin -->)(.*?)(<!-- checks:end -->)", re.S)

ISSUE = "https://github.com/ryananderson60/fairtally/issues/new"
ISSUE_BODY = (
    "Claim:\n\n"
    "Who made it, with a link to the primary source:\n\n"
    "Date of the claim:\n\n"
    "Lean statement or repository (if any):\n\n"
    "What you want checked:\n\n"
    "Are you a person or an AI agent? (Agents: name the model.)\n\n"
    "---\nRequests are queued and reviewed by a person, best effort."
)

COLUMNS = [
    ("formal-conjectures", "formal-conjectures"),
    ("lean-dojo", "lean-dojo"),
    ("left-to-solve", "Left to Solve"),
    ("pequalnp", "pequalnp"),
    ("cslib-frontier", "cslib-frontier"),
    ("vibemathed", "VibeMathed"),
    ("palomar", "Palomar"),
]
SITE_NAMES = dict(COLUMNS, mathlib="Mathlib")

ICONS = {
    "certified": '<path d="M8 1.5 2.5 3.6v4.1c0 3.2 2.3 5.9 5.5 6.8 3.2-.9 5.5-3.6 5.5-6.8V3.6Z"/><path d="m5.6 8.1 1.7 1.7 3.2-3.4"/>',
    "some-checks": '<circle cx="8" cy="8" r="6"/><path d="M8 2a6 6 0 0 1 0 12Z" fill="currentColor"/>',
    "no-review": '<circle cx="8" cy="8" r="6" stroke-dasharray="2.2 2"/><path d="M5.5 8h5"/>',
    "sites-disagree": '<path d="M2.5 5h8m0 0-2-2m2 2-2 2M13.5 11h-8m0 0 2-2m-2 2 2 2"/>',
}


def esc(s):
    return html.escape(s, quote=True)


def inline(s):
    """Escape, then render `code` spans."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s))


def icon(kind):
    return ('<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % ICONS[kind])


def chip(kind, labels):
    return '<span class="cchip %s">%s<span>%s</span></span>' % (kind, icon(kind), esc(labels[kind]))


def link(url, text, cls=""):
    c = ' class="%s"' % cls if cls else ""
    return '<a%s href="%s" target="_blank" rel="noopener">%s</a>' % (c, esc(url), text)


def issue_url(title):
    return ISSUE + "?title=" + quote("Check request: " + title) + "&body=" + quote(ISSUE_BODY)


def fmt_date(d):
    return esc(d)


def render(data):
    labels = {s["id"]: s["label"] for s in data["summaries"]}
    claims = data["claims"]
    out = []

    # Other trackers, scope and neutrality
    out.append('<div class="trackers card"><h2 class="h3">Other trackers</h2><p>Good catalogues already exist, and this page is not one. %s This page is a short cross-site table for headline claims, and it links their records where they exist.</p></div>'
               % " ".join("%s: %s" % (link(t["url"], "<b>%s</b>" % esc(t["name"])), esc(t["about"])) for t in data["trackers"]))
    out.append('<p class="note">%s %s</p>' % (esc(data["note"]), esc(data["neutrality"])))

    # Summary key and filters
    counts = {k: 0 for k in labels}
    for c in claims:
        counts[c["summary"]] += 1
        if c["sites_disagree"]:
            counts["sites-disagree"] += 1
    out.append('<div class="ckey" role="group" aria-label="Filter claims by summary">')
    out.append('<button type="button" class="cfilter" data-f="all" aria-pressed="true">All <b>%d</b></button>' % len(claims))
    for s in data["summaries"]:
        out.append('<button type="button" class="cfilter" data-f="%s" aria-pressed="false">%s<span>%s</span> <b>%d</b></button>'
                   % (s["id"], icon(s["id"]), esc(s["label"]), counts[s["id"]]))
    out.append("</div>")
    out.append('<dl class="cdefs">')
    for s in data["summaries"]:
        out.append("<div><dt>%s</dt><dd>%s</dd></div>" % (chip(s["id"], labels), esc(s["means"])))
    out.append("</dl>")

    # Cross-site matrix
    out.append('<h2 id="matrix">What each site says</h2>')
    out.append('<p class="sub">The same claims, as each public tracker lists them, in each site\'s own words. Where they differ we flag it and link both; we do not say which is right.</p>')
    out.append('<div class="mwrap" tabindex="0" role="region" aria-labelledby="matrix"><table class="matrix">')
    out.append('<caption class="sr">Status of each claim on each public tracker</caption>')
    out.append('<thead><tr><th scope="col">Claim</th>%s</tr></thead><tbody>'
               % "".join('<th scope="col">%s</th>' % esc(n) for _, n in COLUMNS))
    rows = [(c["id"], c["title"], "#" + c["id"], c["sites"], c["sites_disagree"], c["summary"]) for c in claims]
    rows += [(r["id"], r["title"], r.get("link", ""), r["sites"], False, None) for r in data.get("reference", [])]
    for rid, title, href, sites, disagree, summary in rows:
        by = {}
        for s in sites:
            by.setdefault(s["site"], []).append(s)
        attrs = ' data-s="%s%s"' % (summary or "ref", " sites-disagree" if disagree else "")
        head = '<a href="%s">%s</a>' % (esc(href), esc(title)) if href else esc(title)
        if disagree:
            head += "<br>" + chip("sites-disagree", labels)
        cells = []
        for key, name in COLUMNS:
            items = by.get(key, [])
            if not items:
                cells.append('<td class="blank" data-k="%s"><span aria-hidden="true">&middot;</span><span class="sr">no record in our sources</span></td>' % esc(name))
                continue
            parts = []
            for s in items:
                t = esc(s["status"])
                parts.append(link(s["url"], t) if s.get("url") else t)
            none = all(s["status"] == "No record found" for s in items)
            cells.append('<td data-k="%s"%s>%s</td>' % (esc(name), ' class="none"' if none else "", "<br>".join(parts)))
        out.append('<tr%s><th scope="row">%s</th>%s</tr>' % (attrs, head, "".join(cells)))
    out.append("</tbody></table></div>")
    out.append('<p class="note">%s <a href="%s" target="_blank" rel="noopener">VibeMathed data licence</a>.</p>'
               % (esc(data["matrix_note"]), esc(data["trackers"][0].get("license_url", data["trackers"][0]["url"]))))

    # Claim cards
    out.append('<h2 id="claims">Who checked it</h2>')
    out.append('<p class="sub">For each claim: what was claimed, by whom, and every check we could find, each with a link and a date. Newest checks first where dated.</p>')
    out.append('<ol class="claims">')
    for c in claims:
        ds = c["summary"] + (" sites-disagree" if c["sites_disagree"] else "")
        out.append('<li class="claim" id="%s" data-s="%s">' % (esc(c["id"]), ds))
        chips = chip(c["summary"], labels) + (chip("sites-disagree", labels) if c["sites_disagree"] else "")
        out.append('<div class="chead"><h3>%s</h3><div class="chips">%s</div></div>' % (inline(c["title"]), chips))
        out.append('<p class="cclaim"><span class="lbl">Claimed:</span> %s</p>' % inline(c["claim"]))
        out.append('<p class="cmeta"><span>Who: %s</span><span>Date: %s</span><span>Last looked at: %s</span></p>'
                   % (esc(c["who"]), fmt_date(c["date"]), fmt_date(c["last_checked"])))
        out.append('<h4>Checks on record</h4><ul class="record">')
        for r in c["record"]:
            cls = ' class="none"' if r.get("none") else ""
            date = '<time>%s</time>' % fmt_date(r["date"]) if r.get("date") else '<time class="nd"><span class="sr">undated</span></time>'
            src = " " + link(r["url"], "source", "src") if r.get("url") else ""
            out.append("<li%s>%s<span>%s%s</span></li>" % (cls, date, inline(r["text"]), src))
        out.append("</ul>")
        other = [s for s in c["sites"] if s["site"] not in dict(COLUMNS)]
        if other:
            out.append('<p class="cother">%s</p>' % "; ".join(
                "%s: %s" % (esc(SITE_NAMES[s["site"]]), link(s["url"], esc(s["status"])) if s.get("url") else esc(s["status"])) for s in other))
        out.append('<p class="csrc"><span class="lbl">Primary sources:</span> %s</p>' % " &middot; ".join(
            link(s["url"], esc(s["label"]) + (" (secondary)" if s.get("secondary") else "")) for s in c["sources"]))
        out.append('<p class="cask"><a href="%s" target="_blank" rel="noopener">Ask for a recheck of this entry</a></p>' % esc(issue_url(c["title"])))
        out.append("</li>")
    out.append("</ol>")
    out.append('<p class="cempty" id="cempty" hidden>No claims match this filter.</p>')

    # Unsourced
    if data["unsourced"]:
        out.append('<div class="unsourced card" id="unsourced"><h3>Claims we could not source</h3><ul>')
        for u in data["unsourced"]:
            links = (" " + " ".join(link(l["url"], esc(l["label"])) for l in u["links"])) if u.get("links") else ""
            out.append("<li><b>%s</b> %s%s <span class=\"cmeta\">(%s)</span></li>" % (esc(u["text"]), esc(u["found"]), links, fmt_date(u["last_checked"])))
        out.append("</ul></div>")

    # Ours
    out.append('<section id="ours"><h2>Checked by us</h2>')
    out.append('<p class="sub">Only work Fairtally did itself, each with our own report.</p><div class="ours">')
    for o in data["ours"]:
        out.append('<div class="card" id="%s"><h3>%s</h3><p>%s</p><p><b>Result.</b> %s</p>%s<p class="cmeta">%s</p><p class="olinks">%s</p></div>' % (
            esc(o["id"]), esc(o["title"]), inline(o["what"]), inline(o["result"]),
            '<p class="muted">%s</p>' % inline(o["not_done"]) if o.get("not_done") else "",
            fmt_date(o["date"]), " &middot; ".join(link(l["url"], esc(l["label"])) for l in o["links"])))
    out.append("</div></section>")
    return "\n".join(out)


def main():
    check = "--check" in sys.argv
    errs = schema_check.check_file(SCHEMA, DATA)
    if errs:
        print("\n".join(errs))
        return 1
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    ids = [c["id"] for c in data["claims"]] + [r["id"] for r in data.get("reference", [])] + [o["id"] for o in data["ours"]]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        print("data/checks.json: duplicate ids %s" % sorted(dup))
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    m = BLOCK.search(page)
    if not m:
        print("site/checks.html: no checks:begin/end block")
        return 1
    body = "\n" + render(data) + "\n"
    if check:
        if m.group(2) != body:
            print("site/checks.html is stale: run python -I tools/build_checks.py")
            return 1
        return 0
    page = page[:m.start(2)] + body + page[m.end(2):]
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("rendered %d claims into site/checks.html" % len(data["claims"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
