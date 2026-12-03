"""Render data/m4-map.json into site/m4.html (static HTML; the map and table work without JS).

    python -I tools/build_m4_map.py          # validate, then rewrite the generated block
    python -I tools/build_m4_map.py --check  # validate and fail if site/m4.html is stale

Only the text between <!-- m4:begin --> and <!-- m4:end --> is replaced (hero, counts, map,
tree, grid, table, reading notes). To refresh the page after a milestone: edit data/m4-map.json (status,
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
UPSTREAM_FILE_PREFIX = "https://github.com/cslib-community/cslib-frontier/blob/main/"
PLANNED_REF = "planned"
GOAL_GLYPH = '<svg class="g" data-s="goal" viewBox="0 0 14 14" aria-hidden="true"><path d="M7 .9l1.8 3.8 4.1.5-3 2.9.8 4.1L7 10.2l-3.7 2 .8-4.1-3-2.9 4.1-.5Z" fill="currentColor"/></svg>'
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
EDGE_DONE = '<svg class="eg" data-e="done" width="34" height="10" viewBox="0 0 34 10" aria-hidden="true"><path d="M2 5h26"/><circle cx="30" cy="5" r="3"/></svg>'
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
        elif n["level"] == "part":
            par = next((m for m in d["nodes"] if m["id"] == n.get("parent")), None)
            if not par or par["level"] != "item":
                errs.append("%s: a part needs a checklist item as parent" % nid)
            if not n.get("label"):
                errs.append("%s: a part needs a label" % nid)
            if n["status"] == "todo" and not n.get("planned"):
                errs.append("%s: a part that is not started must be marked planned" % nid)
        else:
            errs.append("%s: level must be item, block or part" % nid)
        if n.get("planned") and n["status"] != "todo":
            errs.append("%s: planned is only for work that is not started" % nid)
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
    for l in d["goal"]["links"]:
        if not l["url"].startswith(ISSUE_PREFIX):
            errs.append("goal: links must point at the #4322 issue")
    if not errs:
        errs += validate_tree(d)
        for x in d["outlook"]["left"]:
            n = next((m for m in d["nodes"] if m["id"] == x["id"]), None)
            if not n or n["level"] != "item" or n["status"] == "merged":
                errs.append("outlook.left: %s must be a checklist item that is not merged" % x["id"])
        open_items = {n["id"] for n in d["nodes"] if n["level"] == "item" and n["status"] != "merged"}
        if open_items != {x["id"] for x in d["outlook"]["left"]}:
            errs.append("outlook.left must list exactly the checklist items that are not merged")
        for c in d["outlook"]["cards"]:
            for li in c["li"]:
                if isinstance(li, dict) and li.get("link") and not li["link"]["url"].startswith(
                        (UPSTREAM_FILE_PREFIX, PR_PREFIX, ISSUE_PREFIX)):
                    errs.append("outlook: a card link must point at cslib-frontier")
        for li in d.get("next_work", {}).get("li", []):
            if li.get("link") and not li["link"]["url"].startswith(("https://github.com/cslib-community/cslib-frontier/issues/", PR_PREFIX)):
                errs.append("next_work: a link must point at a cslib-frontier issue or pull request")
    return errs


def tree_model(d):
    """The tree view: goal, checklist items, parts, and the blocks folded into their groups.

    Edges come only from the recorded built-from data ("uses"); the goal needs every item.
    A link implied by two others is dropped (transitive reduction), so shared prerequisites
    are drawn once. Returns (nodes by id, edges as (needed, needs) pairs, order of statuses).
    """
    order = [s["key"] for s in d["statuses"]]
    gmap = {g["key"]: g for g in d["groups"]}
    q = {}
    tn = {}
    goal = d["goal"]
    tn["goal"] = {"id": "goal", "kind": "goal", "tag": goal["tag"], "title": goal["title"], "status": "goal"}
    for n in d["nodes"]:
        if n["level"] == "block":
            q[n["id"]] = "g-" + n["group"]
        else:
            q[n["id"]] = n["id"]
            tag = "Item %d" % n["num"] if n["level"] == "item" else n["label"]
            tn[n["id"]] = {"id": n["id"], "kind": n["level"], "tag": tag, "title": n["title"], "status": n["status"]}
    for g in d["groups"]:
        mem = [n for n in d["nodes"] if n["level"] == "block" and n["group"] == g["key"]]
        worst = max((n["status"] for n in mem), key=order.index)
        tn["g-" + g["key"]] = {"id": "g-" + g["key"], "kind": "group", "tag": "In item %d" % next(
            m["num"] for m in d["nodes"] if m.get("expand")), "title": g["title"], "status": worst,
            "members": [n["id"] for n in mem], "what": g["sub"] or g["title"]}
    edges = set()
    for n in d["nodes"]:
        for u in n.get("uses", []):
            if q[u] != q[n["id"]]:
                edges.add((q[u], q[n["id"]]))
        if n["level"] == "item":
            edges.add((n["id"], "goal"))
    succ = {}
    for u, v in edges:
        succ.setdefault(u, set()).add(v)

    def reach(a, b, skip):
        seen, todo = set(), [x for x in succ.get(a, ()) if (a, x) != skip]
        while todo:
            x = todo.pop()
            if x == b:
                return True
            if x not in seen:
                seen.add(x)
                todo.extend(succ.get(x, ()))
        return False

    reduced = sorted(e for e in edges if not reach(e[0], e[1], e))
    return tn, reduced, edges


def validate_tree(d):
    errs = []
    tn, reduced, edges = tree_model(d)
    t = d["tree"]
    row = {}
    for ri, r in enumerate(t["rows"]):
        used = set()
        for nid, col, span in r:
            if nid in row:
                errs.append("tree: %s is placed twice" % nid)
            row[nid] = ri
            cells = set(range(col, col + span))
            if col < 1 or col + span - 1 > t["cols"] or cells & used:
                errs.append("tree: %s does not fit its row" % nid)
            used |= cells
    if set(row) != set(tn):
        errs.append("tree: rows must place exactly the tree nodes, differs on %s" % sorted(set(row) ^ set(tn)))
        return errs
    for u, v in edges:
        if row[u] <= row[v]:
            errs.append("tree: %s is needed by %s, so it must sit on a lower row (this also rules out cycles)" % (u, v))
        if tn[v]["status"] == "merged" and tn[u]["status"] != "merged":
            errs.append("tree: %s is merged but needs %s, which is not" % (v, u))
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
    if n.get("planned"):
        return e(PLANNED_REF + "; no code yet")
    return e(LOCAL_REF)


def short_name(t):
    if t["kind"] == "item":
        return t["tag"][0].lower() + t["tag"][1:]
    if t["kind"] == "part":
        return t["tag"]
    return t["title"][0].lower() + t["title"][1:]


def tree_ref(d, t, byid):
    """One line under a tree box: the checkable record, or "local only" / "planned"."""
    if t["kind"] == "goal":
        items = [n for n in d["nodes"] if n["level"] == "item"]
        return "%d of %d checklist items merged" % (sum(1 for n in items if n["status"] == "merged"), len(items))
    if t["kind"] == "group":
        k = len(t["members"])
        return "%d part%s, local" % (k, "" if k == 1 else "s")
    n = byid[t["id"]]
    labels = ", ".join(l["label"] for l in n.get("links", []))
    if n.get("planned"):
        return PLANNED_REF + (", " + labels if labels else "")
    return labels or LOCAL_REF


def tree_html(d, short):
    tn, reduced, _ = tree_model(d)
    byid = {n["id"]: n for n in d["nodes"]}
    needs = {}
    for u, v in reduced:
        needs.setdefault(v, []).append(u)
    t = d["tree"]
    rowof = {nid: ri for ri, r in enumerate(t["rows"]) for nid, _, _ in r}
    openn = sum(1 for x in tn.values() if x["status"] != "merged" and x["kind"] != "goal")
    o = []
    o.append('<div class="vt-tools"><div class="pv-toggle vt-toggle" role="group" aria-label="Highlight">'
             '<button type="button" data-hl="left" aria-pressed="true">Highlight what is left</button>'
             '<button type="button" data-hl="all" aria-pressed="false">Show all alike</button></div>'
             '<span class="vt-count">%d of %d boxes under the goal are not merged yet.</span></div>' % (openn, len(tn) - 1))
    o.append('<div class="vt-scroll"><div class="vt hl-left" id="vt" style="--cols:%d"><ol class="vt-rows">' % t["cols"])
    for ri, r in enumerate(t["rows"]):
        o.append('<li class="vt-row" style="--r:%d">' % min(ri, 7))
        for nid, col, span in r:
            x = tn[nid]
            if x["kind"] == "goal":
                top = '<span class="vt-tag">%s</span>%s<span>%s</span>' % (e(x["tag"]), GOAL_GLYPH, e(d["goal"]["status_label"]))
                sub = '<span class="vt-sub">%s</span>' % e(d["goal"]["sub"])
            else:
                top = '<span class="vt-tag">%s</span>%s<span>%s</span>' % (e(x["tag"]), glyph(x["status"]), e(short[x["status"]]))
                sub = ""
            nd = needs.get(nid, [])
            nd.sort(key=lambda u: (rowof[u], u))
            need = ('<span class="vt-need">Needs first: %s</span>' % e(", ".join(short_name(tn[u]) for u in nd))) if nd else ""
            o.append('<button type="button" class="vb vt-n" data-id="%s" data-status="%s" data-kind="%s" data-open="%d" '
                     'style="grid-column:%d / span %d" aria-pressed="false">'
                     '<span class="vb-top">%s</span><span class="vb-t">%s</span>%s<span class="vb-ref">%s</span>%s</button>'
                     % (e(nid), e(x["status"]), e(x["kind"]), 0 if x["status"] == "merged" else 1, col, span,
                        top, e(x["title"]), sub, e(tree_ref(d, x, byid)), need))
        o.append("</li>")
    o.append("</ol></div></div>")
    return "\n".join(o)


def outlook_html(d, items, label, count):
    x = d["outlook"]
    total = len(items)
    byid = {n["id"]: n for n in d["nodes"]}
    o = ['<section class="vo" id="left" aria-labelledby="left-h"><h2 id="left-h">What is left</h2>']
    parts = ["%d %s" % (count[s["key"]], s["label"]) for s in d["statuses"] if count[s["key"]]]
    o.append('<div class="vo-bar" role="group" aria-label="The %d checklist items in order: %s">' % (total, e(", ".join(parts))))
    for n in items:
        o.append('<a class="vo-seg" href="#map" data-id="%s" data-status="%s" title="%s"><i></i><span>%s%d</span></a>'
                 % (e(n["id"]), e(n["status"]), e("Item %d: %s (%s)" % (n["num"], n["title"], label[n["status"]])), glyph(n["status"]), n["num"]))
    o.append("</div>")
    o.append('<p class="vo-cap">The %d checklist items in order: %s. Select a number to find the item in the tree.</p>'
             % (total, e(", ".join(parts))))
    o.append('<ul class="vo-left">')
    for l in x["left"]:
        n = byid[l["id"]]
        o.append('<li>%s<span><a href="#map" class="vo-go" data-id="%s">Item %d</a>: %s</span></li>'
                 % (glyph(n["status"]), e(n["id"]), n["num"], e(l["text"])))
    o.append("</ul>")
    o.append('<p class="vo-next"><b>Next up:</b> %s</p>' % e(x["next_up"]))
    o.append('<p class="vo-est">%s</p>' % e(x["estimate"]))
    o.append(cards_html(x))
    o.append("</section>")
    return "\n".join(o)


def next_html(d):
    """The "What we are taking on next" section (data: next_work). Plain list, no status glyphs."""
    x = d["next_work"]
    o = ['<section class="vz-sec prose" id="next" aria-labelledby="next-h"><h2 id="next-h">%s</h2>' % e(x["h"])]
    o.append('<p class="sub">%s</p><ul>' % e(x["lede"]))
    for li in x["li"]:
        a = (' <a href="%s" target="_blank" rel="noopener">%s</a>' % (e(li["link"]["url"]), e(li["link"]["label"]))) if li.get("link") else ""
        o.append("<li><b>%s:</b> %s%s</li>" % (e(li["k"]), e(li["t"]), a))
    o.append("</ul></section>")
    return "\n".join(o)


def cards_html(x):
    o = ['<div class="vo-cards">']
    for c in x["cards"]:
        note = ' <span class="vo-note">%s</span>' % e(c["note"]) if c.get("note") else ""
        o.append('<div class="vo-card"><h3>%s%s</h3><ul>' % (e(c["h"]), note))
        for li in c["li"]:
            if isinstance(li, str):
                o.append("<li>%s</li>" % e(li))
            else:
                k = "<b>%s:</b> " % e(li["k"]) if li.get("k") else ""
                a = (' <a href="%s" target="_blank" rel="noopener">%s</a>' % (e(li["link"]["url"]), e(li["link"]["label"]))) if li.get("link") else ""
                o.append("<li>%s%s%s</li>" % (k, e(li["t"]), a))
        o.append("</ul></div>")
    o.append("</div>")
    cr = x["cross"]
    o.append('<p class="vo-cross">%s <a href="%s">%s</a>.</p>' % (e(cr["text"]), e(cr["url"]), e(cr["label"])))
    return "\n".join(o)


def row_html(n, label, wip):
    title = ("%d. " % n["num"] if n["level"] == "item" else n["label"] + ". " if n["level"] == "part" else "") + n["title"]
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
    pnodes = [n for n in nodes if n["level"] == "part"]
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
    o.append('<p class="vz-why">%s</p>' % e(hero["why"]))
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
    o.append(outlook_html(d, items, label, count))
    o.append(next_html(d))

    o.append('<section class="vz-sec" id="map"><h2>The map</h2>')
    o.append('<p class="sub">One tree, read from the top: the goal, then what has to be finished before it, down to the merged foundations. '
             'The numbered boxes are the %d items of the <a href="%s" target="_blank" rel="noopener">%s</a> on <a href="%s" target="_blank" rel="noopener">%s</a>, numbered in the checklist\'s order. '
             'A box that several others need is drawn once, with a line to each. Select a box for its bound and its record.</p>'
             % (total, e(d["checklist"]["url"]), e(d["checklist"]["label"]), e(d["issue"]["url"]), e(d["issue"]["label"])))
    o.append('<ul class="vz-key" aria-label="Status key">')
    for s in used:
        o.append("<li>%s%s</li>" % (glyph(s["key"]), e(s["label"])))
    o.append("</ul>")
    o.append('<div class="vz-layout"><div class="vz-main">')
    o.append(tree_html(d, short))
    o.append('<p class="vt-note">Lines are computed from the recorded built-from data. A line that two others already imply is left out. '
             'Item %d is drawn as its %d groups; the %d parts of item %d (%s to %s) are %s. '
             'Every box says where its record is: a pull request, "local only" or "planned".</p>'
             % (xnum, len(d["groups"]), len(pnodes), next(n["num"] for n in items if n["id"] == pnodes[0]["parent"]), e(pnodes[0]["label"]), e(pnodes[-1]["label"]),
                "all merged upstream" if all(n["status"] == "merged" for n in pnodes) else "a plan with no code yet" if all(n.get("planned") for n in pnodes) else "proved locally, not pull requests yet" if all(n["status"] == "local" for n in pnodes) else "partly planned and partly local"))
    o.append('<details class="vz-more" id="grid"><summary>%s<span class="vz-sum-t">Detailed grid</span>'
             '<span class="vz-sum-d">All %d checklist items and the %d parts inside item %d, one block each, with every recorded built-from line.</span>'
             '<span class="vz-sum-b" data-show="Show the grid" data-hide="Hide the grid"></span></summary>'
             % (CHEV, total, len(blocks), xnum))
    o.append('<div class="vz-map" id="vz-map">')
    gmap = {g["key"]: g for g in d["groups"]}

    def group_html(key):
        g = gmap[key]
        gn = [n for n in blocks if n["group"] == key]
        sub = "<span>%s</span>" % e(g["sub"]) if g["sub"] else ""
        return ('<div class="vz-group" data-group="%s"><div class="vz-th"><h3>%s</h3>%s</div><div class="vz-grid">%s</div></div>'
                % (e(key), e(g["title"]), sub, "".join(block_html(n, short) for n in gn)))

    for ti, t in enumerate(d["tiers"]):
        tn = [n for n in items if n["tier"] == t["key"]]
        if not tn:
            continue
        o.append('<div class="vz-tier" data-tier="%s"><div class="vz-th"><h3>%s</h3><span>%d of %d items</span></div><div class="vz-grid">'
                 % (e(t["key"]), e(t["title"]), len(tn), total))
        for n in tn:
            o.append(block_html(n, short))
        o.append("</div>")
        if any(n.get("expand") for n in tn):
            parts = ["%d proved locally" % bcount["local"]]
            if bcount["merged"]:
                parts.insert(0, "%d merged upstream" % bcount["merged"])
            if bcount["progress"]:
                parts.append("%d in progress" % bcount["progress"])
            o.append('<details class="vz-inside" id="inside"><summary>%s<span class="vz-sum-t">Inside item %d: block 2</span>'
                     '<span class="vz-sum-d">%d parts: %s. The local parts are not merged: each one becomes a pull request in turn.</span>'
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
    o.append("</div></details></div>")

    # Default side panel: legend plus a summary of the expanded item.
    xitem = next(n for n in items if n.get("expand"))
    o.append('<aside class="vz-panel" id="vz-panel" aria-live="polite" aria-label="Legend and selected block">')
    o.append('<h3>How to read the map</h3><ul class="vz-leg">')
    for s in used:
        o.append("<li>%s<span><b>%s</b></span></li>" % (glyph(s["key"]), e(s["label"])))
    o.append("</ul>")
    o.append('<p class="lbl">Lines in the tree</p>')
    o.append('<ul class="vz-leg"><li>%s<span>still open: the lower box is not merged yet. The dot is at the box that needs it.</span></li>'
             '<li>%s<span>done: the lower box is merged</span></li></ul>' % (EDGE_UP, EDGE_DONE))
    o.append('<p class="vz-muted">Select a box to trace what it needs and what waits for it. In the detailed grid, a selected block shows its built-from lines; dashed lines there mean "used by".</p>')
    o.append('<p class="lbl">Item %d at a glance</p>' % xnum)
    o.append("<p>%s</p>" % e(xitem["title"]))
    o.append('<ul class="vz-glance">')
    for g in d["groups"]:
        gn = [n for n in blocks if n["group"] == g["key"]]
        o.append("<li><span>%s</span><b>%d</b></li>" % (e(g["title"]), len(gn)))
    o.append("</ul>")
    o.append('<p class="vz-muted">%d parts, all proved locally. No pull request yet. <a href="#inside" id="vz-open-inside">Show the parts in the grid</a></p>' % len(blocks))
    o.append("</aside>")
    o.append("</div></section>")

    o.append('<section class="vz-sec" id="table"><h2>Table view</h2>')
    o.append('<p class="sub">Every block of the map as text. Bounds are copied from the Lean statements, character for character, with the definitions they name underneath. They count instructions in the library\'s Word-RAM cost model, per step or per routine; the one exception is item 1, which counts refuter steps. No running time is claimed for the refuter as a whole.</p>')
    o.append('<div class="vz-tablewrap"><table class="vz-table vz-m4"><thead><tr><th>Block</th><th>Status</th><th>What it does</th><th>Proved bound</th><th>Record</th></tr></thead><tbody>')
    o.append('<tr class="grp"><td colspan="5">Checklist items</td></tr>')
    for n in items:
        o.append(row_html(n, label, wip))
    for it in items:
        pn = [n for n in pnodes if n["parent"] == it["id"]]
        if pn:
            o.append('<tr class="grp"><td colspan="5">Inside item %d: planned parts (a plan, no code yet)</td></tr>' % it["num"])
            for n in pn:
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
    o.append('<p class="note" id="local-note">Local work is on the branch <code>%s</code> at <code>%s</code>. %s %s%s</p>'
             % (e(local["branch"]), e(local["head"]), e(local["note"]), e(local["rebase"]), wiptext))
    o.append('<p class="note" id="parts-note">%s</p>' % e(d["parts_note"]))
    o.append("</section>")

    tn, reduced, _ = tree_model(d)
    goal = d["goal"]
    payload = {
        "statuses": dict(label, goal=goal["status_label"]),
        "localRef": LOCAL_REF,
        "wip": wip,
        "nodes": [
            {k: n.get(k) for k in ("id", "level", "num", "label", "title", "status", "what", "lean", "bounds", "links", "uses",
                                   "flag", "wip", "planned", "size", "needs", "bound_note") if n.get(k) is not None}
            for n in nodes
        ] + [{"id": "goal", "level": "goal", "title": goal["title"], "status": "goal", "what": goal["what"],
              "links": goal["links"], "sub": goal["sub"]}]
          + [{"id": x["id"], "level": "group", "title": x["title"], "status": x["status"], "what": x["what"],
              "members": x["members"], "tag": x["tag"]} for x in tn.values() if x["kind"] == "group"],
        "tree": [list(x) for x in reduced],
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
