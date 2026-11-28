"""Render the Left to Solve pilot batch 1 verdicts into site/pilot.html (static HTML and SVG).

    python -I tools/build_pilot.py          # validate, then rewrite the generated block
    python -I tools/build_pilot.py --check  # validate and fail if site/pilot.html is stale

Inputs: docs/checks/left-to-solve-pilot-batch1/reviews.json (verdicts, notes, evidence; the
source of truth) and data/pilot-batch1.json (one-line reasons shortened from the notes, and
which claims the site's own review matched, which label we adopted, which it had not reviewed,
as listed in the batch README). The script fails if the counts do not match the README's.
Only the text between <!-- pilot:begin --> and <!-- pilot:end --> is replaced. Standard library only.
"""
import html
import json
import os
import re
import sys
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEWS = os.path.join(ROOT, "docs", "checks", "left-to-solve-pilot-batch1", "reviews.json")
EXTRA = os.path.join(ROOT, "data", "pilot-batch1.json")
PAGE = os.path.join(ROOT, "site", "pilot.html")
BLOCK = re.compile(r"(<!-- pilot:begin -->)(.*?)(<!-- pilot:end -->)", re.S)
ROW, HEAD, GAP = 26, 30, 16  # px; must match .pf-g li, .pf-gh and .pf-g margin in site/viz.css
MAX_REASON = 170


def e(s):
    return html.escape(str(s), quote=True)


def ev_label(url):
    u = urlparse(url)
    host = u.netloc[4:] if u.netloc.startswith("www.") else u.netloc
    m = re.search(r"/pull/(\d+)", u.path)
    if host == "github.com" and m:
        return "PR " + m.group(1)
    if host == "github.com" and "/statements/" in u.path:
        return "statement"
    if host == "github.com" and "/proofs/" in u.path:
        return "proof"
    if host == "arxiv.org":
        return "arXiv:" + u.path.rsplit("/", 1)[-1]
    return host


def load():
    with open(REVIEWS, encoding="utf-8") as f:
        reviews = json.load(f)
    with open(EXTRA, encoding="utf-8") as f:
        x = json.load(f)
    errs = []
    ids = [r["id"] for r in reviews]
    vkeys = [v["key"] for v in x["verdicts"]]
    if len(ids) != len(set(ids)):
        errs.append("reviews.json: duplicate ids")
    if set(ids) != set(x["reasons"]):
        errs.append("reasons do not cover exactly the ids of reviews.json: %s"
                    % sorted(set(ids) ^ set(x["reasons"])))
    for k in ("site_adopted", "site_unreviewed"):
        for i in x[k]:
            if i not in ids:
                errs.append("%s: unknown id %s" % (k, i))
    if set(x["site_adopted"]) & set(x["site_unreviewed"]):
        errs.append("an id is both adopted and unreviewed")
    claims = []
    for r in reviews:
        if r["verdict"] not in vkeys:
            errs.append("%s: unknown verdict %s" % (r["id"], r["verdict"]))
        reason = x["reasons"].get(r["id"], "")
        if chr(0x2014) in reason:
            errs.append("%s: em dash in reason" % r["id"])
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
    for k, n in exp["verdicts"].items():
        got = sum(1 for c in claims if c["verdict"] == k)
        if got != n:
            errs.append("verdict %s: %d, README says %d" % (k, got, n))
    for k, n in exp["site"].items():
        got = sum(1 for c in claims if c["site"] == k)
        if got != n:
            errs.append("site state %s: %d, README says %d" % (k, got, n))
    return claims, x, errs


def ribbon(sy0, sy1, ty0, ty1, verdict):
    return ('<path data-v="%s" d="M0,%d C50,%d 50,%d 100,%d L100,%d C50,%d 50,%d 0,%d Z"/>'
            % (verdict, sy0, sy0, ty0, ty0, ty1, ty1, sy1, sy1))


def flow(claims, x, mode):
    """mode 'verdict': 25 claims to the four verdicts. mode 'site': verdicts to the site-review states."""
    vorder = [v["key"] for v in x["verdicts"]]
    vlabel = {v["key"]: v["label"] for v in x["verdicts"]}
    groups = x["verdicts"] if mode == "verdict" else x["site_states"]
    field = "verdict" if mode == "verdict" else "site"
    total = len(claims)
    height = len(groups) * HEAD + total * ROW + (len(groups) - 1) * GAP
    oy = (height - total * ROW) // 2
    # source: verdict segments; inside each, claims ordered by target group
    gorder = [g["key"] for g in groups]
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
    for gi, g in enumerate(groups):
        members = [c for c in claims if c[field] == g["key"]]
        members.sort(key=lambda c: vorder.index(c["verdict"]))
        sw = '<i class="sw" data-v="%s"></i>' % g["key"] if mode == "verdict" else ""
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
        ghtml.append('<div class="pf-g"><div class="pf-gh">%s<span>%s</span><b>%d</b><span class="d">%s</span></div><ul>%s</ul></div>'
                     % (sw, e(g["label"]), len(members), e(g["def"]), "".join(rows)))
        ty += HEAD + len(members) * ROW + GAP
    right = "verdict" if mode == "verdict" else "the site's review"
    return (
        '<div class="pf-card"><div class="pf-heads"><span>%d claims</span><span>%s</span></div>'
        '<div class="pf"><div class="pf-src" style="height:%dpx" aria-hidden="true">%s</div>'
        '<svg class="pf-rib" viewBox="0 0 100 %d" height="%d" preserveAspectRatio="none" aria-hidden="true">%s</svg>'
        '<div class="pf-groups">%s</div></div></div>'
        % (total, e(right), height, "".join(seg_html), height, height, "".join(paths), "".join(ghtml))
    )


def render(claims, x):
    vlabel = {v["key"]: v["label"] for v in x["verdicts"]}
    slabel = {s["key"]: s["label"] for s in x["site_states"]}
    total = len(claims)
    vc = {v["key"]: sum(1 for c in claims if c["verdict"] == v["key"]) for v in x["verdicts"]}
    sc = {s["key"]: sum(1 for c in claims if c["site"] == s["key"]) for s in x["site_states"]}
    ruled = sc["matched"] + sc["adopted"]
    o = []
    o.append('<p class="stamp">Published %s. %d claims reviewed. The site\'s own second review had ruled on %d of them: our verdicts matched on %d and we adopted its label on %d. It had not yet reviewed the other %d.</p>'
             % (e(x["updated"]), total, ruled, sc["matched"], sc["adopted"], sc["unreviewed"]))
    o.append('<div class="vz-counts" role="group" aria-label="Claims by verdict">')
    for v in x["verdicts"]:
        o.append('<div class="tile"><b>%d</b><small><i class="sw" data-v="%s"></i>%s</small></div>' % (vc[v["key"]], v["key"], e(v["label"])))
    o.append("</div>")

    o.append('<section class="vz-sec" id="flow"><h2>Where the %d claims went</h2>' % total)
    o.append('<p class="sub">Each row is one claim. Hover or focus a row for the verdict and a one-line reason; select it for the evidence links. The same information is in the table below.</p>')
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
    o.append('<ul class="vz-key" aria-label="Verdict key" style="margin-top:16px">')
    for v in x["verdicts"]:
        o.append('<li><i class="sw" data-v="%s"></i>%s</li>' % (v["key"], e(v["label"])))
    o.append("</ul></section>")

    o.append('<section class="vz-sec" id="table"><h2>Table view</h2>')
    o.append('<p class="sub">All %d claims. Reasons are shortened from the full notes in <a href="%s" target="_blank" rel="noopener">reviews.json</a>; the note is the record.</p>' % (total, e(x["reviews_url"])))
    o.append('<div class="vz-tablewrap"><table class="vz-table"><thead><tr><th>Claim</th><th>Verdict</th><th>Site\'s review</th><th>Reason, in one line</th><th>Evidence</th></tr></thead><tbody>')
    for c in claims:
        ev = " ".join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(l["url"]), e(l["label"])) for l in c["evidence"])
        o.append('<tr id="row-%s"><td class="mono" data-k="Claim">%s</td><td class="st" data-k="Verdict"><i class="sw" data-v="%s"></i> %s</td>'
                 '<td data-k="Site\'s review">%s</td><td data-k="Reason">%s</td><td class="pv-ev" data-k="Evidence">%s</td></tr>'
                 % (e(c["id"]), e(c["id"]), e(c["verdict"]), e(vlabel[c["verdict"]]), e(slabel[c["site"]]), e(c["reason"]), ev))
    o.append("</tbody></table></div></section>")

    o.append('<section class="vz-sec prose" id="read"><h2>What the labels mean</h2>')
    o.append('<p class="sub">How the four verdicts are used in this batch. The wording is ours; the batch README does not define them.</p><dl class="vz-defs">')
    for v in x["verdicts"]:
        o.append('<dt><i class="sw" data-v="%s"></i>%s</dt><dd>%s</dd>' % (v["key"], e(v["label"]), e(v["def"])))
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
    if chr(0x2014) in new:
        print("site/pilot.html: contains an em dash")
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
