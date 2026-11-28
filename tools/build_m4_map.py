"""Render data/m4-map.json into site/m4.html (static HTML; the map and table work without JS).

    python -I tools/build_m4_map.py          # validate, then rewrite the generated block
    python -I tools/build_m4_map.py --check  # validate and fail if site/m4.html is stale

Only the text between <!-- m4:begin --> and <!-- m4:end --> is replaced. To refresh the page
after a milestone: edit data/m4-map.json (status, bounds, links, "updated"), run this script,
and commit both files. Standard library only.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "m4-map.json")
PAGE = os.path.join(ROOT, "site", "m4.html")
BLOCK = re.compile(r"(<!-- m4:begin -->)(.*?)(<!-- m4:end -->)", re.S)
PR_PREFIX = "https://github.com/cslib-community/cslib-frontier/pull/"
ISSUE_PREFIX = "https://github.com/cslib-community/cslib-frontier/issues/4322"
UPSTREAM = ("merged", "review")
LOCAL_REF = "local, PR pending"

GLYPHS = {
    "merged": '<circle cx="7" cy="7" r="6.5" fill="currentColor"/><path d="M4 7.2l2.1 2.1L10 5.2" fill="none" stroke="var(--surface)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    "review": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M7 1.4a5.6 5.6 0 0 1 0 11.2Z" fill="currentColor"/>',
    "local": '<rect x="1.2" y="1.2" width="11.6" height="11.6" rx="2.6" fill="currentColor"/>',
    "progress": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="7" cy="7" r="2.4" fill="currentColor"/>',
    "todo": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.6 2.2"/>',
}
ARROW = '<svg width="14" height="18" viewBox="0 0 14 18" aria-hidden="true"><path d="M7 1v14M2 11l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'


def e(s):
    return html.escape(str(s), quote=True)


def glyph(status):
    return '<svg class="g" data-s="%s" viewBox="0 0 14 14" aria-hidden="true">%s</svg>' % (status, GLYPHS[status])


def walk_strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from walk_strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from walk_strings(v)


def validate(d):
    errs = []
    skeys = [s["key"] for s in d["statuses"]]
    if set(skeys) != set(GLYPHS):
        errs.append("statuses must be exactly %s" % sorted(GLYPHS))
    tiers = [t["key"] for t in d["tiers"]]
    groups = [g["key"] for g in d["groups"]]
    ids = [n["id"] for n in d["nodes"]]
    if sum(1 for n in d["nodes"] if n.get("expand")) != 1:
        errs.append("exactly one checklist item must carry expand: true")
    if len(ids) != len(set(ids)):
        errs.append("duplicate node ids")
    idset = set(ids)
    for s in walk_strings(d):
        if chr(0x2014) in s:
            errs.append("em dash in: %r" % s[:60])
    for n in d["nodes"]:
        nid = n["id"]
        if n["status"] not in skeys:
            errs.append("%s: unknown status %r" % (nid, n["status"]))
        if n["level"] == "item":
            if n.get("tier") not in tiers:
                errs.append("%s: unknown tier" % nid)
        elif n["level"] == "block":
            if n.get("group") not in groups:
                errs.append("%s: unknown group" % nid)
        else:
            errs.append("%s: level must be item or block" % nid)
        for u in n.get("uses", []):
            if u not in idset:
                errs.append("%s: uses unknown id %r" % (nid, u))
            if u == nid:
                errs.append("%s: uses itself" % nid)
        links = n.get("links", [])
        for l in links:
            if not (l["url"].startswith(PR_PREFIX) or l["url"].startswith(ISSUE_PREFIX)):
                errs.append("%s: link must be a cslib-frontier PR or the #4322 issue: %s" % (nid, l["url"]))
        if n["status"] in UPSTREAM and not any(l["url"].startswith(PR_PREFIX) for l in links):
            errs.append("%s: status %s needs a pull request link" % (nid, n["status"]))
        if n["status"] in ("local", "progress") and links:
            errs.append("%s: local work must not carry a link (it says %r)" % (nid, LOCAL_REF))
        for b in n.get("bounds", []):
            if not b.get("formula"):
                errs.append("%s: bound without a formula" % nid)
        if n["status"] in ("progress", "todo") and n.get("bounds"):
            errs.append("%s: no bound can be listed before the proof exists" % nid)
    nums = sorted(n["num"] for n in d["nodes"] if n["level"] == "item")
    if nums != list(range(1, len(nums) + 1)):
        errs.append("checklist items must be numbered 1..n")
    return errs


def ref_text(n):
    links = n.get("links", [])
    if links:
        return ", ".join(l["label"] for l in links)
    return LOCAL_REF


def block_html(n, short):
    num = '<span class="vb-num">%d</span>' % n["num"] if n["level"] == "item" else ""
    return (
        '<button type="button" class="vb" data-id="%s" data-status="%s" aria-pressed="false">'
        '<span class="vb-top">%s%s<span>%s</span></span>'
        '<span class="vb-t">%s</span><span class="vb-ref">%s</span></button>'
        % (e(n["id"]), e(n["status"]), num, glyph(n["status"]), e(short[n["status"]]), e(n["title"]), e(ref_text(n)))
    )


def arrow_html(text):
    return '<div class="vz-arrow">%s<span>%s</span></div>' % (ARROW, e(text))


def bounds_html(n):
    out = []
    for b in n.get("bounds", []):
        t = (e(b["theorem"]) + ": ") if b.get("theorem") else ""
        note = ' <span class="vz-muted">(%s)</span>' % e(b["note"]) if b.get("note") else ""
        out.append('<span class="f">%s%s%s</span>' % (t, e(b["formula"]), note))
    return "".join(out) or '<span class="vz-muted">none</span>'


def record_html(n):
    links = n.get("links", [])
    if links:
        return ", ".join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(l["url"]), e(l["label"])) for l in links)
    return e(LOCAL_REF)


def row_html(n, label):
    title = ("%d. " % n["num"] if n["level"] == "item" else "") + n["title"]
    return (
        '<tr id="row-%s"><td data-k="Block"><b>%s</b></td><td class="st" data-k="Status">%s %s</td>'
        '<td data-k="What it does">%s</td><td data-k="Proved bound">%s</td><td data-k="Record">%s</td></tr>'
        % (e(n["id"]), e(title), glyph(n["status"]), e(label[n["status"]]), e(n["what"]), bounds_html(n), record_html(n))
    )


def render(d):
    nodes = d["nodes"]
    label = {s["key"]: s["label"] for s in d["statuses"]}
    short = {s["key"]: s["short"] for s in d["statuses"]}
    items = sorted((n for n in nodes if n["level"] == "item"), key=lambda n: n["num"])
    blocks = [n for n in nodes if n["level"] == "block"]
    total = len(items)
    count = {k: sum(1 for n in items if n["status"] == k) for k in label}
    bcount = {k: sum(1 for n in blocks if n["status"] == k) for k in label}
    xnum = next(n["num"] for n in items if n.get("expand"))
    o = []
    o.append('<p class="stamp">Last updated %s. %d of %d checklist items are merged upstream. Counts below are checklist items, not lines of proof.</p>'
             % (e(d["updated"]), count["merged"], total))
    o.append('<div class="vz-counts" role="group" aria-label="Checklist items by status">')
    for s in d["statuses"]:
        if s["key"] == "local":
            continue
        o.append('<div class="tile"><b>%d</b><small>%s%s</small></div>' % (count[s["key"]], glyph(s["key"]), e(s["label"])))
    o.append("</div>")

    o.append('<section class="vz-sec" id="map"><h2>The map</h2>')
    o.append('<p class="sub">Top level: the %d items of the <a href="%s" target="_blank" rel="noopener">%s</a> on <a href="%s" target="_blank" rel="noopener">%s</a>. '
             'Items are numbered here in the checklist\'s order. Item %d opens into its parts. Hover or focus a block for a summary; select it for its bound, its record and what it is built from.</p>'
             % (total, e(d["checklist"]["url"]), e(d["checklist"]["label"]), e(d["issue"]["url"]), e(d["issue"]["label"]), xnum))
    o.append('<ul class="vz-key" aria-label="Status key">')
    for s in d["statuses"]:
        o.append("<li>%s%s</li>" % (glyph(s["key"]), e(s["label"])))
    o.append("</ul>")
    o.append('<div class="vz-layout"><div class="vz-map" id="vz-map">')
    for ti, t in enumerate(d["tiers"]):
        tn = [n for n in items if n["tier"] == t["key"]]
        o.append('<div class="vz-tier"><div class="vz-th"><h3>%s</h3><span>%d of %d items</span></div><div class="vz-grid">'
                 % (e(t["title"]), len(tn), total))
        for n in tn:
            o.append(block_html(n, short))
        o.append("</div>")
        if any(n.get("expand") for n in tn):
            o.append('<details class="vz-inside" open><summary>Inside item %d: block 2 <span>(%d parts proved locally, %d in progress; none reviewed upstream yet)</span></summary>'
                     % (xnum, bcount["local"], bcount["progress"]))
            gmap = {g["key"]: g for g in d["groups"]}

            def group_html(key):
                g = gmap[key]
                gn = [n for n in blocks if n["group"] == key]
                sub = "<span>%s</span>" % e(g["sub"]) if g["sub"] else ""
                return ('<div class="vz-group"><div class="vz-th"><h3>%s</h3>%s</div><div class="vz-grid">%s</div></div>'
                        % (e(g["title"]), sub, "".join(block_html(n, short) for n in gn)))

            o.append(group_html("pure"))
            o.append(arrow_html(gmap["pure"]["arrow"]))
            o.append('<div class="vz-two">%s%s</div>' % (group_html("ops"), group_html("search")))
            o.append(arrow_html(gmap["search"]["arrow"]))
            o.append(group_html("steps"))
            o.append(arrow_html(gmap["steps"]["arrow"]))
            o.append(group_html("dispatch"))
            o.append("</details>")
        o.append("</div>")
        if t["arrow"] and ti + 1 < len(d["tiers"]):
            o.append(arrow_html(t["arrow"]))
    o.append("</div>")
    o.append('<aside class="vz-panel" id="vz-panel" aria-live="polite" aria-label="Selected block">'
             '<p class="vz-muted">Select a block to see what it does, its proved bound and its record. Everything shown here is also in the table below.</p></aside>')
    o.append("</div></section>")

    o.append('<section class="vz-sec" id="table"><h2>Table view</h2>')
    o.append('<p class="sub">Every block of the map as text. Instruction bounds are in the library\'s Word-RAM cost model, per step or per routine. No running time is claimed for the refuter as a whole.</p>')
    o.append('<div class="vz-tablewrap"><table class="vz-table"><thead><tr><th>Block</th><th>Status</th><th>What it does</th><th>Proved bound</th><th>Record</th></tr></thead><tbody>')
    o.append('<tr class="grp"><td colspan="5">Checklist items</td></tr>')
    for n in items:
        o.append(row_html(n, label))
    for g in d["groups"]:
        o.append('<tr class="grp"><td colspan="5">Inside item %d: %s</td></tr>' % (xnum, e(g["title"])))
        for n in blocks:
            if n["group"] == g["key"]:
                o.append(row_html(n, label))
    o.append("</tbody></table></div></section>")

    o.append('<section class="vz-sec prose" id="read"><h2>How to read it</h2>')
    o.append('<dl class="vz-defs">')
    for s in d["statuses"]:
        o.append("<dt>%s%s</dt><dd>%s</dd>" % (glyph(s["key"]), e(s["label"]), e(s["def"])))
    o.append("</dl>")
    o.append('<h3 class="sec">Symbols in the bounds</h3><dl class="vz-defs">')
    for k, v in d["symbols"]:
        o.append("<dt><code>%s</code></dt><dd>%s</dd>" % (e(k), e(v)))
    o.append("</dl>")
    o.append('<p class="note">%s</p>' % e(d["symbols_note"]))
    o.append('<p class="note">Local work is on the branch <code>%s</code> at <code>%s</code>. %s</p>'
             % (e(d["local"]["branch"]), e(d["local"]["head"]), e(d["local"]["note"])))
    o.append("</section>")

    payload = {
        "statuses": label,
        "localRef": LOCAL_REF,
        "nodes": [
            {k: n.get(k) for k in ("id", "num", "title", "status", "what", "lean", "bounds", "links", "uses")}
            for n in nodes
        ],
    }
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    o.append('<script type="application/json" id="m4-data">%s</script>' % js)
    return "\n" + "\n".join(o) + "\n"


def main():
    check = "--check" in sys.argv[1:]
    with open(DATA, encoding="utf-8") as f:
        d = json.load(f)
    errs = validate(d)
    if errs:
        for x in errs:
            print("data/m4-map.json: " + x)
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    if not BLOCK.search(page):
        print("site/m4.html: no m4:begin/end block")
        return 1
    new = BLOCK.sub(lambda m: m.group(1) + render(d) + m.group(3), page)
    if chr(0x2014) in new:
        print("site/m4.html: contains an em dash")
        return 1
    if check:
        if new != page:
            print("site/m4.html is stale: run python -I tools/build_m4_map.py")
            return 1
        print("site/m4.html is up to date")
        return 0
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    print("rendered %d blocks into site/m4.html" % len(d["nodes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
