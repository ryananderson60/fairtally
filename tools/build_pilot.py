"""Render the Left to Solve pilot batch 1 verdicts into site/pilot.html (static HTML and SVG).

    python -I tools/build_pilot.py          # validate, then rewrite the generated block
    python -I tools/build_pilot.py --check  # validate and fail if site/pilot.html is stale

Inputs: docs/checks/left-to-solve-pilot-batch1/reviews.json (verdicts, notes, evidence; the
source of truth) and data/pilot-batch1.json (labels, one-line reasons shortened from the notes,
the featured example quoted from the pinned files, and which claims the site's own review
matched, which label we adopted, which it had not reviewed, as listed in the batch README).
The script fails if the counts do not match the README's. Every number on the page, the
headline included, is counted from reviews.json here. Only the text between <!-- pilot:begin -->
and <!-- pilot:end --> is replaced. Standard library only.
"""
import html
import itertools
import json
import os
import re
import sys
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEWS = os.path.join(ROOT, "docs", "checks", "left-to-solve-pilot-batch1", "reviews.json")
REVIEWS2 = os.path.join(ROOT, "docs", "checks", "left-to-solve-pilot-batch2", "reviews.json")
EXTRA = os.path.join(ROOT, "data", "pilot-batch1.json")
PAGE = os.path.join(ROOT, "site", "pilot.html")
BLOCK = re.compile(r"(<!-- pilot:begin -->)(.*?)(<!-- pilot:end -->)", re.S)
ROW, HEAD, GAP = 26, 64, 16  # px; must match .pf-g li, .pf-gh + .pf-gd and .pf-g margin in site/viz.css
MAX_REASON = 170
MAX_SHORT = 80  # the group description must fit two lines at phone width
DASHES = (chr(0x2014), chr(0x2013))
SIEVE_COLS = 5

# One mark per verdict, so a cell or a swatch is never identified by color alone.
MARKS = {
    "known": '<circle cx="8" cy="8" r="3.2" fill="currentColor"/>',
    "flagged": '<path d="M4 12L12 4" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>',
    "confirmed": '<path d="M3.6 8.4l3 3 5.8-6.4" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>',
    "uncertain": '<path d="M5.6 6.1a2.5 2.5 0 1 1 3.6 2.2c-.8.4-1.2.9-1.2 1.7" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/><circle cx="8" cy="12.6" r="1.25" fill="currentColor"/>',
}


def e(s):
    return html.escape(str(s), quote=True)


def mark(v):
    return '<svg class="mk" viewBox="0 0 16 16" aria-hidden="true">%s</svg>' % MARKS[v]


def sw(v):
    return '<i class="sw" data-v="%s">%s</i>' % (v, mark(v))


def words(slug):
    return unquote(slug).replace("_", " ").replace("-", " ").strip()


def ev_label(url):
    """A label that names the page or document, built from the URL alone (nothing is fetched)."""
    u = urlparse(url)
    host = u.netloc[4:] if u.netloc.startswith("www.") else u.netloc
    parts = [p for p in u.path.split("/") if p]
    last = unquote(parts[-1]) if parts else host
    if host == "github.com" and len(parts) >= 2:
        repo = parts[1]
        if len(parts) >= 4 and parts[2] == "pull":
            return "%s pull request %s" % (repo, parts[3])
        if len(parts) >= 5 and parts[2] == "blob":
            sub = parts[4:]
            if sub and sub[0] == "statements":
                return "Lean statement: " + last
            if sub and sub[0] == "proofs":
                return "Lean proof: " + last
            return "%s: %s" % (repo, "/".join(unquote(p) for p in sub[-2:]))
        if len(parts) >= 3 and parts[2] == "actions":
            return "%s check run" % repo
        return "GitHub repository %s/%s" % (parts[0], repo)
    if host == "arxiv.org":
        return "arXiv:" + last
    if host.endswith("wikipedia.org"):
        frag = (", section " + words(u.fragment)) if u.fragment else ""
        return "Wikipedia: " + words(last) + frag
    if host == "openproblemgarden.org":
        return "Open Problem Garden: " + words(last)
    if host == "erdosproblems.com":
        return "Erdos Problems, problem " + last
    if host == "mathoverflow.net":
        return "MathOverflow question " + last
    if host == "scilag.net":
        return "SciLag problem " + last
    if last.lower().endswith(".pdf"):
        return "%s: %s" % (host, last)
    return "%s: %s" % (host, last) if parts else host


def load():
    with open(REVIEWS, encoding="utf-8") as f:
        reviews = json.load(f)
    with open(EXTRA, encoding="utf-8") as f:
        x = json.load(f)
    errs = []
    ids = [r["id"] for r in reviews]
    vkeys = [v["key"] for v in x["verdicts"]]
    if set(vkeys) != set(MARKS):
        errs.append("verdicts must be exactly %s" % sorted(MARKS))
    if len(ids) != len(set(ids)):
        errs.append("reviews.json: duplicate ids")
    if set(ids) != set(x["reasons"]):
        errs.append("reasons do not cover exactly the ids of reviews.json: %s"
                    % sorted(set(ids) ^ set(x["reasons"])))
    for k in ("site_adopted", "site_unreviewed"):
        for i in x[k]:
            if i not in ids:
                errs.append("%s: unknown id %s" % (k, i))
    for i in x["compiled"]:
        if i not in ids:
            errs.append("compiled: unknown id %s" % i)
    if len(set(x["compiled"])) != len(x["compiled"]):
        errs.append("compiled: duplicate ids")
    # "compiled" = confirmed on two machines; "compiled_one_machine" = one machine so far;
    # "compiled_placeholder" = compiled, but the plain axiom report lists the upstream answer placeholder.
    for k in ("compiled_one_machine", "compiled_placeholder"):
        for i in x[k]:
            if i not in ids:
                errs.append("%s: unknown id %s" % (k, i))
        if len(set(x[k])) != len(x[k]):
            errs.append("%s: duplicate ids" % k)
    if set(x["compiled"]) & set(x["compiled_one_machine"]):
        errs.append("an id is both in compiled and compiled_one_machine")
    if not set(x["compiled_placeholder"]) <= set(x["compiled"]) | set(x["compiled_one_machine"]):
        errs.append("compiled_placeholder: an id is not in a compiled list")
    if set(x["site_adopted"]) & set(x["site_unreviewed"]):
        errs.append("an id is both adopted and unreviewed")
    for g in x["verdicts"] + x["site_states"]:
        if len(g.get("short", "")) > MAX_SHORT or not g.get("short"):
            errs.append("%s: needs a short description of at most %d characters" % (g["key"], MAX_SHORT))

    def strings(v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, dict):
            for w in v.values():
                yield from strings(w)
        elif isinstance(v, list):
            for w in v:
                yield from strings(w)

    for s in strings(x):
        if any(c in s for c in DASHES):
            errs.append("em or en dash in: %r" % s[:60])
    claims = []
    for r in reviews:
        if r["verdict"] not in vkeys:
            errs.append("%s: unknown verdict %s" % (r["id"], r["verdict"]))
        reason = x["reasons"].get(r["id"], "")
        if len(reason) > MAX_REASON:
            errs.append("%s: reason longer than %d characters" % (r["id"], MAX_REASON))
        if not r["evidence"]:
            errs.append("%s: no evidence link" % r["id"])
        site = ("adopted" if r["id"] in x["site_adopted"]
                else "unreviewed" if r["id"] in x["site_unreviewed"] else "matched")
        claims.append({"id": r["id"], "verdict": r["verdict"], "site": site, "reason": reason,
                       "evidence": [{"label": ev_label(u), "url": u} for u in r["evidence"]]})
    exp = x["expected"]
    if len(claims) != exp["total"]:
        errs.append("total %d, README says %d" % (len(claims), exp["total"]))
    if len(claims) != SIEVE_COLS * SIEVE_COLS:
        errs.append("the sieve grid is %d by %d; the batch has %d claims" % (SIEVE_COLS, SIEVE_COLS, len(claims)))
    for k, n in exp["verdicts"].items():
        got = sum(1 for c in claims if c["verdict"] == k)
        if got != n:
            errs.append("verdict %s: %d, README says %d" % (k, got, n))
    for k, n in exp["site"].items():
        got = sum(1 for c in claims if c["site"] == k)
        if got != n:
            errs.append("site state %s: %d, README says %d" % (k, got, n))
    counts = [sum(1 for c in claims if c["verdict"] == k) for k in vkeys]
    if counts != sorted(counts, reverse=True):
        errs.append("verdicts must be listed from the largest count to the smallest: %s" % counts)
    ft = x["featured"]
    fr = [r for r in reviews if r["id"] == ft["id"]]
    if not fr:
        errs.append("featured: unknown id %s" % ft["id"])
    else:
        pin = x["repo"]["pin"]
        for k in ("ask_source", "got_source"):
            if pin not in ft[k]["url"]:
                errs.append("featured.%s must link to the pinned commit" % k)
        if ft["got_source"]["url"] not in fr[0]["evidence"]:
            errs.append("featured.got_source must be one of the claim's evidence links")
    return claims, x, errs


def ribbon(sy0, sy1, ty0, ty1, verdict):
    return ('<path data-v="%s" d="M0,%d C50,%d 50,%d 100,%d L100,%d C50,%d 50,%d 0,%d Z"/>'
            % (verdict, sy0, sy0, ty0, ty0, ty1, ty1, sy1, sy1))


def best_orders(claims, vorder, gorder, field):
    """Source and target orders with the least ribbon crossing (weighted by ribbon widths).

    Ties keep the earliest permutation, so the given orders win when they are already best.
    """
    w = {}
    for c in claims:
        w[(c["verdict"], c[field])] = w.get((c["verdict"], c[field]), 0) + 1

    def cost(vo, go):
        vi = {v: i for i, v in enumerate(vo)}
        gi = {g: i for i, g in enumerate(go)}
        total = 0
        for (a, b), (c, d) in itertools.combinations(w, 2):
            if (vi[a] - vi[c]) * (gi[b] - gi[d]) < 0:
                total += w[(a, b)] * w[(c, d)]
        return total

    best = None
    for vo in itertools.permutations(vorder):
        for go in itertools.permutations(gorder):
            k = cost(vo, go)
            if best is None or k < best[0]:
                best = (k, list(vo), list(go))
    return best


def flow(claims, x, mode):
    """mode 'verdict': 25 claims to the four verdicts. mode 'site': verdicts to the site-review states."""
    vlabel = {v["key"]: v["label"] for v in x["verdicts"]}
    groups = x["verdicts"] if mode == "verdict" else x["site_states"]
    field = "verdict" if mode == "verdict" else "site"
    vorder = [v["key"] for v in x["verdicts"]]
    gorder = [g["key"] for g in groups]
    if mode == "site":
        _, vorder, gorder = best_orders(claims, vorder, gorder, field)
        groups = sorted(groups, key=lambda g: gorder.index(g["key"]))
    total = len(claims)
    height = len(groups) * HEAD + total * ROW + (len(groups) - 1) * GAP
    oy = (height - total * ROW) // 2
    # source: verdict segments; inside each, claims ordered by target group
    src_pos, y = {}, oy
    seg_html = []
    for v in vorder:
        n = sum(1 for c in claims if c["verdict"] == v)
        if not n:
            continue
        seg_html.append('<i class="pf-seg" data-v="%s" style="top:%dpx;height:%dpx"></i>' % (v, y, n * ROW - 2))
        seg_html.append('<span class="pf-sl" style="top:%dpx"><b>%d</b> %s</span>' % (y + (n * ROW - 2) // 2, n, e(vlabel[v])))
        for g in gorder:
            k = sum(1 for c in claims if c["verdict"] == v and c[field] == g)
            if k:
                src_pos[(v, g)] = (y, y + k * ROW)
                y += k * ROW
    paths, ghtml, ty = [], [], 0
    for g in groups:
        members = [c for c in claims if c[field] == g["key"]]
        members.sort(key=lambda c: vorder.index(c["verdict"]))
        swatch = sw(g["key"]) if mode == "verdict" else ""
        rows = []
        ry = ty + HEAD
        for v in vorder:
            k = sum(1 for c in members if c["verdict"] == v)
            if k:
                s0, s1 = src_pos[(v, g["key"])]
                paths.append(ribbon(s0, s1 - 2, ry, ry + k * ROW - 2, v))
                ry += k * ROW
        for c in members:
            rows.append('<li><button type="button" class="pf-row" data-id="%s" data-v="%s" aria-pressed="false">'
                        '<span class="id">%s</span><span class="vl">%s</span></button></li>'
                        % (e(c["id"]), e(c["verdict"]), e(c["id"]), e(vlabel[c["verdict"]])))
        ghtml.append('<div class="pf-g"><div class="pf-gh">%s<span>%s</span><b>%d</b></div><p class="pf-gd">%s</p><ul>%s</ul></div>'
                     % (swatch, e(g["label"]), len(members), e(g["short"]), "".join(rows)))
        ty += HEAD + len(members) * ROW + GAP
    right = "verdict" if mode == "verdict" else "the site's review"
    return (
        '<div class="pf-card" data-mode="%s"><div class="pf-heads"><span>%d claims</span><span>%s</span></div>'
        '<div class="pf"><div class="pf-src" style="height:%dpx" aria-hidden="true">%s</div>'
        '<svg class="pf-rib" viewBox="0 0 100 %d" height="%d" preserveAspectRatio="none" aria-hidden="true">%s</svg>'
        '<div class="pf-groups">%s</div></div></div>'
        % (mode, total, e(right), height, "".join(seg_html), height, height, "".join(paths), "".join(ghtml))
    )


def sieve(claims, x, vc):
    """One cell per claim, grouped by verdict from the largest group to the smallest."""
    vlabel = {v["key"]: v["label"] for v in x["verdicts"]}
    vorder = [v["key"] for v in x["verdicts"]]
    cells = sorted(claims, key=lambda c: vorder.index(c["verdict"]))
    o = ['<div class="sv-card"><p class="sv-h">%d claims, one cell each. Select a cell to jump to its row.</p>' % len(cells)]
    o.append('<div class="sv-grid" id="sieve" style="--cols:%d">' % SIEVE_COLS)
    for c in cells:
        o.append('<a class="sv-c" data-v="%s" data-id="%s" href="#row-%s" aria-label="%s: %s">%s</a>'
                 % (e(c["verdict"]), e(c["id"]), e(c["id"]), e(c["id"]), e(vlabel[c["verdict"]]), mark(c["verdict"])))
    o.append("</div>")
    o.append('<ul class="sv-key" aria-label="Verdict key">')
    for v in x["verdicts"]:
        o.append('<li>%s<b>%d</b><span>%s</span></li>' % (sw(v["key"]), vc[v["key"]], e(v["label"])))
    o.append("</ul></div>")
    return "".join(o)


def link(l):
    return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(l["url"]), e(l["label"]))


def outlook_html(x, nums):
    """The four cards under the tiles. Numbers in the text are filled in from the counted data."""
    out = x["outlook"]
    o = ['<section class="vo" id="next" aria-labelledby="next-h"><h2 id="next-h">%s</h2><div class="vo-cards">' % e(out["title"])]
    for c in out["cards"]:
        note = ' <span class="vo-note">%s</span>' % e(c["note"]) if c.get("note") else ""
        o.append('<div class="vo-card"><h3>%s%s</h3><ul>' % (e(c["h"]), note))
        for li in c["li"]:
            if isinstance(li, str):
                o.append("<li>%s</li>" % e(li.format(**nums)))
            else:
                o.append("<li><b>%s:</b> %s</li>" % (e(li["k"]), e(li["t"].format(**nums))))
        o.append("</ul></div>")
    o.append("</div>")
    cr = out["cross"]
    o.append('<p class="vo-cross">%s <a href="%s">%s</a>.</p></section>' % (e(cr["text"]), e(cr["url"]), e(cr["label"])))
    return "\n".join(o)


def render(claims, x):
    vlabel = {v["key"]: v["label"] for v in x["verdicts"]}
    slabel = {s["key"]: s["label"] for s in x["site_states"]}
    total = len(claims)
    vc = {v["key"]: sum(1 for c in claims if c["verdict"] == v["key"]) for v in x["verdicts"]}
    sc = {s["key"]: sum(1 for c in claims if c["site"] == s["key"]) for s in x["site_states"]}
    ruled = sc["matched"] + sc["adopted"]
    hero = x["hero"]
    o = []
    headline = "%d claimed solves, checked: %s" % (total, ", ".join("%d %s" % (vc[v["key"]], v["head"]) for v in x["verdicts"]))
    o.append('<div class="hero vz-hero pv-hero rise"><div class="pv-hero-grid"><div>')
    o.append('<p class="kicker">%s</p><h1>%s</h1>' % (e(hero["kicker"]), e(headline)))
    o.append('<p class="lede">%s</p>' % e(hero["lede"]))
    o.append('<ul class="vz-facts"><li>%s</li><li><b>%s</b> <a href="#limits">Method and limits</a>.</li></ul>'
             % (e(hero["context"]), e(hero["limits"])))
    o.append('<p class="pv-src">Full notes and evidence: <a href="%s" target="_blank" rel="noopener">batch 1 README</a>; batch 2 (25 more claims): <a href="%s" target="_blank" rel="noopener">batch 2 README</a>. How we check, and where it has failed: <a href="%s" target="_blank" rel="noopener">method.md</a>.</p>'
             % (e(x["readme_url"]), e(x["batch2_url"]), e(x["method_url"])))
    o.append("</div>%s</div></div>" % sieve(claims, x, vc))
    o.append('<p class="stamp">Published %s. %d claims reviewed. The site\'s own second review had ruled on %d of them: our verdicts matched on %d and we adopted its label on %d. It had not yet reviewed the other %d.</p>'
             % (e(x["updated"]), total, ruled, sc["matched"], sc["adopted"], sc["unreviewed"]))
    o.append('<div class="vz-counts" data-n="%d" role="group" aria-label="Claims by verdict">' % len(x["verdicts"]))
    for v in x["verdicts"]:
        o.append('<div class="tile"><b>%d</b><small>%s%s</small></div>' % (vc[v["key"]], sw(v["key"]), e(v["tile"])))
    o.append("</div>")
    nums = {"total": total, "compiled": len(x["compiled"]), "rest": total - len(x["compiled"]), "one_machine": len(x["compiled_one_machine"]),
            "placeholder": len(x["compiled_placeholder"]),
            "clean": len(x["compiled"]) + len(x["compiled_one_machine"]) - len(x["compiled_placeholder"]),
            "uncertain": vc["uncertain"],
            "ruled": ruled, "matched": sc["matched"], "adopted": sc["adopted"]}
    with open(REVIEWS2, encoding="utf-8") as f:
        b2 = json.load(f)
    nums["b2_total"] = len(b2)
    for v in x["verdicts"]:
        nums["b2_" + v["key"]] = sum(1 for r in b2 if r["verdict"] == v["key"])
    o.append(outlook_html(x, nums))

    ft = x["featured"]
    fc = next(c for c in claims if c["id"] == ft["id"])
    extra = [l for l in fc["evidence"] if l["url"] != ft["got_source"]["url"]]
    o.append('<section class="vz-sec pv-feat" id="example"><h2>%s</h2>' % e(ft["title"]))
    o.append('<div class="pv-ex">')
    o.append('<div class="pv-ex-col"><p class="lbl">%s</p><blockquote>%s</blockquote><p class="pv-cite">Quoted from %s, pinned commit.</p></div>'
             % (e(ft["ask_label"]), e(ft["ask_quote"]), link(ft["ask_source"])))
    o.append('<div class="pv-ex-col"><p class="lbl">%s</p><pre><code>%s</code></pre><blockquote class="doc">%s</blockquote><p class="pv-cite">Theorem and its own docstring, quoted from %s, pinned commit.</p></div>'
             % (e(ft["got_label"]), e(ft["got_code"]), e(ft["got_doc"]), link(ft["got_source"])))
    o.append("</div>")
    o.append('<p class="pv-ex-v"><span class="st">%s %s</span> %s %s <span class="pv-ev">%s <a href="#row-%s">row in the table</a></span></p>'
             % (sw(fc["verdict"]), e(vlabel[fc["verdict"]]), e(ft["so"]),
                e(next(st["sentence"] for st in x["site_states"] if st["key"] == fc["site"]))," ".join(link(l) for l in extra), e(fc["id"])))
    o.append("</section>")

    o.append('<section class="vz-sec" id="flow"><h2>Where the %d claims went</h2>' % total)
    o.append('<p class="sub">Each row is one claim. Hover or focus a row for the verdict and a one-line reason; select it for the evidence links. The same information is in the table below.</p>')
    o.append('<ul class="vz-key" aria-label="Verdict key">')
    for v in x["verdicts"]:
        o.append('<li>%s%s</li>' % (sw(v["key"]), e(v["label"])))
    o.append("</ul>")
    o.append('<div class="pv-toggle" role="group" aria-label="Choose a view">'
             '<button type="button" data-view="verdict" aria-pressed="true">By verdict</button>'
             '<button type="button" data-view="site" aria-pressed="false">Against the site\'s review</button></div>')
    o.append('<div class="vz-layout"><div>')
    o.append('<div class="pv-view" id="view-verdict"><h3>By verdict</h3>'
             '<p class="sub">%d claims to four verdicts: %s.</p>%s</div>'
             % (total, ", ".join("%d %s" % (vc[v["key"]], v["label"]) for v in x["verdicts"]), flow(claims, x, "verdict")))
    o.append('<div class="pv-view" id="view-site" style="margin-top:28px"><h3>Against the site\'s own review</h3>'
             '<p class="sub">The same %d claims, grouped by what the site\'s second review had done by the commit we compared against. Bands keep their verdict color. Matched: %d. Adopted the site\'s label: %d. Not yet reviewed by the site: %d.</p>%s</div>'
             % (total, sc["matched"], sc["adopted"], sc["unreviewed"], flow(claims, x, "site")))
    o.append('</div><aside class="vz-panel" id="vz-panel" aria-live="polite" aria-label="Selected claim">'
             '<p class="vz-muted">Select a claim to see its verdict, the reason and every evidence link.</p></aside></div>')
    o.append("</section>")

    o.append('<section class="vz-sec" id="table"><h2>Table view</h2>')
    o.append('<p class="sub">All %d claims. Reasons are shortened from the full notes in <a href="%s" target="_blank" rel="noopener">reviews.json</a>; the note is the record. Evidence links are named after the page or file they open.</p>' % (total, e(x["reviews_url"])))
    o.append('<div class="vz-tablewrap"><table class="vz-table vz-pv"><thead><tr><th>Claim</th><th>Verdict</th><th>Site\'s review</th><th>Reason, in one line</th><th>Evidence</th></tr></thead><tbody>')
    for c in claims:
        ev = "".join("<li>%s</li>" % link(l) for l in c["evidence"])
        o.append('<tr id="row-%s"><td class="mono" data-k="Claim">%s</td><td class="st" data-k="Verdict">%s %s</td>'
                 '<td data-k="Site\'s review">%s</td><td data-k="Reason">%s</td><td class="pv-evl" data-k="Evidence"><ul>%s</ul></td></tr>'
                 % (e(c["id"]), e(c["id"]), sw(c["verdict"]), e(vlabel[c["verdict"]]), e(slabel[c["site"]]), e(c["reason"]), ev))
    o.append("</tbody></table></div></section>")

    o.append('<section class="vz-sec prose" id="read"><h2>What the labels mean</h2>')
    o.append('<p class="sub">How the four verdicts are used in this batch. The wording is ours; the batch README does not define them.</p><dl class="vz-defs">')
    for v in x["verdicts"]:
        o.append('<dt>%s%s</dt><dd>%s</dd>' % (sw(v["key"]), e(v["label"]), e(v["def"])))
    o.append('</dl><h3 class="sec">Against the site\'s review</h3><dl class="vz-defs">')
    for s in x["site_states"]:
        o.append("<dt>%s</dt><dd>%s</dd>" % (e(s["label"]), e(s["def"])))
    o.append("</dl></section>")

    payload = {"verdicts": vlabel, "site": slabel, "reviewsUrl": x["reviews_url"], "claims": claims}
    js = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    o.append('<script type="application/json" id="pilot-data">%s</script>' % js)
    return "\n" + "\n".join(o) + "\n"


def main():
    check = "--check" in sys.argv[1:]
    claims, x, errs = load()
    if errs:
        for m in errs:
            print("pilot: " + m)
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    if not BLOCK.search(page):
        print("site/pilot.html: no pilot:begin/end block")
        return 1
    new = BLOCK.sub(lambda m: m.group(1) + render(claims, x) + m.group(3), page)
    if any(c in new for c in DASHES):
        print("site/pilot.html: contains an em or en dash")
        return 1
    if check:
        if new != page:
            print("site/pilot.html is stale: run python -I tools/build_pilot.py")
            return 1
        print("site/pilot.html is up to date")
        return 0
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(new)
    print("rendered %d claims into site/pilot.html" % len(claims))
    return 0


if __name__ == "__main__":
    sys.exit(main())
