"""Render data/m4-map.json into site/m4.html (static HTML; the map and table work without JS).

    python -I tools/build_m4_map.py          # validate, then rewrite the generated block
    python -I tools/build_m4_map.py --check  # validate and fail if site/m4.html is stale

Only the text between <!-- m4:begin --> and <!-- m4:end --> is replaced (hero, counts, map,
table, reading notes). To refresh the page after a milestone: edit data/m4-map.json (status,
bounds, links, "updated"), run this script, and commit both files. Standard library only.

Bounds are copied character for character from the Lean statements: "formula" is the bound
term of the theorem, "defs" are the definitions it names, written as `name args := body`.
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
FORK_PREFIX = "https://github.com/ryananderson60/cslib-frontier/tree/"
UPSTREAM = ("merged", "review")
LOCAL_REF = "local only"
DASHES = (chr(0x2014), chr(0x2013))
GLYPHS = {
    "merged": '<circle cx="7" cy="7" r="6.5" fill="currentColor"/><path d="M4 7.2l2.1 2.1L10 5.2" fill="none" stroke="var(--surface)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
    "review": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M7 1.4a5.6 5.6 0 0 1 0 11.2Z" fill="currentColor"/>',
    "local": '<rect x="1.2" y="1.2" width="11.6" height="11.6" rx="2.6" fill="currentColor"/>',
    "progress": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="7" cy="7" r="2.4" fill="currentColor"/>',
    "todo": '<circle cx="7" cy="7" r="5.6" fill="none" stroke="currentColor" stroke-width="1.6" stroke-dasharray="2.6 2.2"/>',
}
ARROW = '<svg width="14" height="18" viewBox="0 0 14 18" aria-hidden="true"><path d="M7 1v14M2 11l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
CHEV = '<svg class="chev" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M4 2l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
# Edge legend swatches for the dependency cone (must match .vz-edges styles in site/viz.css).
EDGE_UP = '<svg class="eg" data-e="up" width="34" height="10" viewBox="0 0 34 10" aria-hidden="true"><path d="M2 5h26"/><circle cx="30" cy="5" r="3"/></svg>'
EDGE_DN = '<svg class="eg" data-e="dn" width="34" height="10" viewBox="0 0 34 10" aria-hidden="true"><path d="M2 5h26"/><circle cx="30" cy="5" r="3"/></svg>'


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
        if any(c in s for c in DASHES):
            errs.append("em or en dash in: %r" % s[:60])
    wip = d["local"].get("wip")
    if wip and not wip["url"].startswith(FORK_PREFIX):
        errs.append("local.wip.url must be a branch of our public fork")
    for g in groups:
        if not any(n.get("group") == g for n in d["nodes"]):
            errs.append("group %s has no blocks" % g)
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
            errs.append("%s: local work must not carry a pull request link" % nid)
        if n.get("wip") and not (wip and n["status"] == "local"):
            errs.append("%s: wip needs status local and a local.wip record" % nid)
        for b in n.get("bounds", []):
            if not b.get("formula"):
                errs.append("%s: bound without a formula" % nid)
            for f in [b.get("formula", "")] + b.get("defs", []):
                # Lean prints multiplication with a star: a number next to a name is not Lean text.
                if re.search(r"\d [A-Za-z(]", f.split(":=", 1)[-1]):
                    errs.append("%s: formula is not Lean text (number next to a name): %s" % (nid, f))
            for df in b.get("defs", []):
                if " := " not in df:
                    errs.append("%s: a def must read `name args := body`: %s" % (nid, df))
        if n["status"] in ("progress", "todo") and n.get("bounds"):
            errs.append("%s: no bound can be listed before the proof exists" % nid)
    nums = sorted(n["num"] for n in d["nodes"] if n["level"] == "item")
    if nums != list(range(1, len(nums) + 1)):
        errs.append("checklist items must be numbered 1..n")
    return errs


def block_html(n, short):
    num = '<span class="vb-num">%d</span>' % n["num"] if n["level"] == "item" else ""
    links = n.get("links", [])
    ref = '<span class="vb-ref">%s</span>' % e(", ".join(l["label"] for l in links)) if links else ""
    flag = '<span class="vb-flag">%s</span>' % e(n["flag"]) if n.get("flag") else ""
    return (
        '<button type="button" class="vb" data-id="%s" data-status="%s" aria-pressed="false">'
        '<span class="vb-top">%s%s<span>%s</span></span>'
        '<span class="vb-t">%s</span>%s%s</button>'
        % (e(n["id"]), e(n["status"]), num, glyph(n["status"]), e(short[n["status"]]), e(n["title"]), ref, flag)
    )


def arrow_html(text):
    return '<div class="vz-arrow">%s<span>%s</span></div>' % (ARROW, e(text))


def bounds_html(n):
    out = []
    for b in n.get("bounds", []):
        t = (e(b["theorem"]) + ": ") if b.get("theorem") else ""
        defs = "".join('<span class="fd">%s</span>' % e(x) for x in b.get("defs", []))
        note = '<span class="fn">%s</span>' % e(b["note"]) if b.get("note") else ""
        out.append('<span class="f">%s%s%s%s</span>' % (t, e(b["formula"]), defs, note))
    return "".join(out) or '<span class="vz-muted">none</span>'


def record_html(n, wip):
    links = n.get("links", [])
    if links:
        return ", ".join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(l["url"]), e(l["label"])) for l in links)
    if n.get("wip"):
        return ('local; <a href="%s" target="_blank" rel="noopener">%s</a> (%s, no pull request)'
                % (e(wip["url"]), e(wip["label"]), e(wip["head"])))
    return e(LOCAL_REF)


def row_html(n, label, wip):
    title = ("%d. " % n["num"] if n["level"] == "item" else "") + n["title"]
    flag = ' <span class="vz-muted">(%s)</span>' % e(n["flag"]) if n.get("flag") else ""
    return (
        '<tr id="row-%s"><td data-k="Block"><b>%s</b></td><td class="st" data-k="Status">%s %s%s</td>'
        '<td data-k="What it does">%s</td><td data-k="Proved bound">%s</td><td class="rec" data-k="Record">%s</td></tr>'
        % (e(n["id"]), e(title), glyph(n["status"]), e(label[n["status"]]), flag, e(n["what"]), bounds_html(n), record_html(n, wip))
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
    used = [s for s in d["statuses"] if count[s["key"]] or bcount[s["key"]]]
    xnum = next(n["num"] for n in items if n.get("expand"))
    wip = d["local"].get("wip")
    hero = d["hero"]
    o = []
    o.append('<div class="hero vz-hero rise">')
    o.append('<p class="kicker">%s</p><h1>%s</h1>' % (e(hero["kicker"]), e(hero["h1"])))
    o.append('<p class="lede">%s</p>' % e(hero["lede"]))
    o.append('<ul class="vz-facts"><li>%s <a href="#disclosure">AI disclosure</a>.</li><li><b>%s</b></li></ul>'
             % (e(hero["ours"]), e(hero["limit"])))
    o.append("</div>")
    o.append('<p class="stamp">Last updated %s. The pull requests for %d of %d checklist items are merged upstream. Counts below are checklist items, not lines of proof.</p>'
             % (e(d["updated"]), count["merged"], total))
    tiles = [s for s in d["statuses"] if count[s["key"]]]
    o.append('<div class="vz-counts" data-n="%d" role="group" aria-label="Checklist items by status">' % len(tiles))
    for s in tiles:
        o.append('<div class="tile"><b>%d</b><small>%s%s</small></div>' % (count[s["key"]], glyph(s["key"]), e(s.get("tile", s["label"]))))
    o.append("</div>")

    o.append('<section class="vz-sec" id="map"><h2>The map</h2>')
    o.append('<p class="sub">Top level: the %d items of the <a href="%s" target="_blank" rel="noopener">%s</a> on <a href="%s" target="_blank" rel="noopener">%s</a>, numbered here in the checklist\'s order. '
             'Item %d opens into its parts. Select a block to see its bound and its record, and to light up its dependency cone: what it is built from and what uses it.</p>'
             % (total, e(d["checklist"]["url"]), e(d["checklist"]["label"]), e(d["issue"]["url"]), e(d["issue"]["label"]), xnum))
    o.append('<ul class="vz-key" aria-label="Status key">')
    for s in used:
        o.append("<li>%s%s</li>" % (glyph(s["key"]), e(s["label"])))
    o.append("</ul>")
    o.append('<div class="vz-layout"><div class="vz-map" id="vz-map">')
    gmap = {g["key"]: g for g in d["groups"]}

    def group_html(key):
        g = gmap[key]
        gn = [n for n in blocks if n["group"] == key]
        sub = "<span>%s</span>" % e(g["sub"]) if g["sub"] else ""
        return ('<div class="vz-group" data-group="%s"><div class="vz-th"><h3>%s</h3>%s</div><div class="vz-grid">%s</div></div>'
                % (e(key), e(g["title"]), sub, "".join(block_html(n, short) for n in gn)))

    for ti, t in enumerate(d["tiers"]):
        tn = [n for n in items if n["tier"] == t["key"]]
        o.append('<div class="vz-tier" data-tier="%s"><div class="vz-th"><h3>%s</h3><span>%d of %d items</span></div><div class="vz-grid">'
                 % (e(t["key"]), e(t["title"]), len(tn), total))
        for n in tn:
            o.append(block_html(n, short))
        o.append("</div>")
        if any(n.get("expand") for n in tn):
            parts = ["%d proved locally" % bcount["local"]]
            if bcount["progress"]:
                parts.append("%d in progress" % bcount["progress"])
            o.append('<details class="vz-inside" id="inside"><summary>%s<span class="vz-sum-t">Inside item %d: block 2</span>'
                     '<span class="vz-sum-d">%d parts: %s. All local: none is a pull request and none has had an upstream review.</span>'
                     '<span class="vz-sum-b" data-show="Show the %d parts" data-hide="Hide the parts"></span></summary>'
                     % (CHEV, xnum, len(blocks), ", ".join(parts), len(blocks)))
            o.append('<div class="vz-two">%s%s</div>' % (group_html("pure"), group_html("elim")))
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

    # Default side panel: legend plus a summary of the expanded item.
    xitem = next(n for n in items if n.get("expand"))
    o.append('<aside class="vz-panel" id="vz-panel" aria-live="polite" aria-label="Legend and selected block">')
    o.append('<h3>How to read the map</h3><ul class="vz-leg">')
    for s in used:
        o.append("<li>%s<span><b>%s</b></span></li>" % (glyph(s["key"]), e(s["label"])))
    o.append("</ul>")
    o.append('<p class="lbl">Dependency cone</p>')
    o.append('<ul class="vz-leg"><li>%s<span>built from: the line ends in a dot at the block that uses the other</span></li>'
             '<li>%s<span>used by, same convention</span></li></ul>' % (EDGE_UP, EDGE_DN))
    o.append('<p class="vz-muted">Select a block to draw its cone. Lines come only from the recorded built-from data; faint lines are indirect.</p>')
    o.append('<p class="lbl">Item %d at a glance</p>' % xnum)
    o.append("<p>%s</p>" % e(xitem["title"]))
    o.append('<ul class="vz-glance">')
    for g in d["groups"]:
        gn = [n for n in blocks if n["group"] == g["key"]]
        o.append("<li><span>%s</span><b>%d</b></li>" % (e(g["title"]), len(gn)))
    o.append("</ul>")
    o.append('<p class="vz-muted">%d parts, all proved locally. No pull request yet. <a href="#inside" id="vz-open-inside">Show the parts</a></p>' % len(blocks))
    o.append("</aside>")
    o.append("</div></section>")

    o.append('<section class="vz-sec" id="table"><h2>Table view</h2>')
    o.append('<p class="sub">Every block of the map as text. Bounds are copied from the Lean statements, character for character, with the definitions they name underneath. They count instructions in the library\'s Word-RAM cost model, per step or per routine; the one exception is item 1, which counts refuter steps. No running time is claimed for the refuter as a whole.</p>')
    o.append('<div class="vz-tablewrap"><table class="vz-table vz-m4"><thead><tr><th>Block</th><th>Status</th><th>What it does</th><th>Proved bound</th><th>Record</th></tr></thead><tbody>')
    o.append('<tr class="grp"><td colspan="5">Checklist items</td></tr>')
    for n in items:
        o.append(row_html(n, label, wip))
    for g in d["groups"]:
        o.append('<tr class="grp"><td colspan="5">Inside item %d: %s</td></tr>' % (xnum, e(g["title"])))
        for n in blocks:
            if n["group"] == g["key"]:
                o.append(row_html(n, label, wip))
    o.append("</tbody></table></div></section>")

    o.append('<section class="vz-sec prose" id="read"><h2>How to read it</h2>')
    o.append('<dl class="vz-defs">')
    for s in used:
        o.append("<dt>%s%s</dt><dd>%s</dd>" % (glyph(s["key"]), e(s["label"]), e(s["def"])))
    o.append("</dl>")
    o.append('<h3 class="sec">Symbols in the bounds</h3><dl class="vz-defs">')
    for k, v in d["symbols"]:
        o.append("<dt><code>%s</code></dt><dd>%s</dd>" % (e(k), e(v)))
    o.append("</dl>")
    o.append('<p class="note">%s</p>' % e(d["symbols_note"]))
    local = d["local"]
    wiptext = ""
    if wip:
        wn = [n["title"] for n in blocks if n.get("wip")]
        wiptext = (' A work-in-progress copy of the pure layer (%s) is public on our fork <code>%s</code>, branch '
                   '<a href="%s" target="_blank" rel="noopener"><code>%s</code></a> at <code>%s</code>. It is not a pull request and has had no upstream review, '
                   'and the local branch has moved on since. The Word-RAM code (every other block inside item %d) is on our machines only.'
                   % (e(", ".join(wn)), e(wip["repo"]), e(wip["url"]), e(wip["branch"]), e(wip["head"]), xnum))
    o.append('<p class="note" id="local-note">Local work is on the branch <code>%s</code> at <code>%s</code>. %s%s</p>'
             % (e(local["branch"]), e(local["head"]), e(local["note"]), wiptext))
    o.append("</section>")

    payload = {
        "statuses": label,
        "localRef": LOCAL_REF,
        "wip": wip,
        "nodes": [
            {k: n.get(k) for k in ("id", "num", "title", "status", "what", "lean", "bounds", "links", "uses", "flag", "wip")}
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
    if any(c in new for c in DASHES):
        print("site/m4.html: contains an em or en dash")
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
