"""Render data/rsa2048.json into site/rsa-2048.html (status box and the modulus).

    python -I tools/build_rsa2048.py          # validate, then rewrite the generated blocks
    python -I tools/build_rsa2048.py --check  # validate and fail if site/rsa-2048.html is stale

Only the text inside the two generated blocks is replaced: <!-- rsa-status:begin/end --> (status
box) and <!-- rsa-n:begin/end --> (the number). The page's checker reads N from the rendered
<pre id="n">, so the data file is the single copy of the digits.
validate() re-checks the modulus every run: 617 digits, exactly 2048 bits, the digit sum RSA
Labs published (2738), the recorded sha256, and no prime factor below 10^6. Sources and the
one-time cross-check: docs/checks/rsa2048-modulus-sources.md. check_repo.py runs the same checks.
"""
import hashlib
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "rsa2048.json")
PAGE = os.path.join(ROOT, "site", "rsa-2048.html")
BLOCKS = {name: re.compile(r"(<!-- rsa-%s:begin -->)(.*?)(<!-- rsa-%s:end -->)" % (name, name), re.S)
          for name in ("status", "n")}
CLAIMS_PREFIX = "https://fairtallylabs.com/"
NL = "\n"


def esc(s):
    return html.escape(s, quote=True)


def small_primes(limit=10**6):
    sieve = bytearray([1]) * (limit + 1)
    sieve[0] = sieve[1] = 0
    for i in range(2, int(limit ** 0.5) + 1):
        if sieve[i]:
            sieve[i * i::i] = bytearray(len(sieve[i * i::i]))
    return [i for i in range(limit + 1) if sieve[i]]


def validate(data):
    errs = []
    s = data.get("modulus", "")
    if not re.fullmatch(r"[1-9][0-9]*", s):
        return ["data/rsa2048.json: modulus must be a decimal string"]
    n = int(s)
    if len(s) != 617:
        errs.append("modulus: %d decimal digits, expected 617" % len(s))
    if n.bit_length() != 2048:
        errs.append("modulus: %d bits, expected 2048" % n.bit_length())
    if sum(map(int, s)) != data.get("digit_sum"):
        errs.append("modulus: digit sum does not match digit_sum")
    if hashlib.sha256(s.encode()).hexdigest() != data.get("modulus_sha256"):
        errs.append("modulus: sha256 does not match modulus_sha256")
    hit = next((p for p in small_primes() if n % p == 0), None)
    if hit:
        errs.append("modulus: divisible by %d" % hit)
    st = data.get("status", {})
    for k in ("as_of", "text", "cirg_url", "claims_url"):
        if not isinstance(st.get(k), str) or not st[k]:
            errs.append("status.%s: missing" % k)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", st.get("as_of", "")):
        errs.append("status.as_of: use 'YYYY-MM-DD HH:MM UTC'")
    if not st.get("claims_url", "").startswith(CLAIMS_PREFIX):
        errs.append("status.claims_url: must start with %s" % CLAIMS_PREFIX)
    if len(data.get("modulus_sources", [])) < 2:
        errs.append("modulus_sources: need at least two")
    if chr(0x2014) in json.dumps(data, ensure_ascii=False):
        errs.append("data/rsa2048.json: contains an em dash; use a comma, colon or period")
    return errs


def render(data):
    """Returns {block name: generated text}."""
    st = data["status"]
    cirg = st["cirg_url"]
    claims = st["claims_url"][len(CLAIMS_PREFIX):]
    status = [
        '<section class="rsa-status card" aria-labelledby="status-h">',
        '<h2 id="status-h" class="h3"><span class="rsa-dot%s" aria-hidden="true"></span>Status: %s</h2>'
        % (" on" if st.get("factored") else "", "factors published" if st.get("factored") else "no published factorization"),
        "<p>As of <time>%s</time>: %s</p>" % (esc(st["as_of"]), esc(st["text"])),
        '<p class="rsa-links"><a href="%s" target="_blank" rel="noopener">CIRG statement page (%s)</a>'
        ' &middot; <a href="%s">Our claims tracker entry</a></p>'
        % (esc(cirg), esc(re.sub(r"^https?://", "", cirg)), esc(claims)),
        "</section>",
    ]
    srcs = " &middot; ".join('<a href="%s" target="_blank" rel="noopener">%s</a>' % (esc(x["url"]), esc(x["label"]))
                             for x in data["modulus_sources"])
    number = [
        '<section class="rsa-n card" aria-labelledby="n-h">',
        '<div class="rsa-nhead"><h2 id="n-h" class="h3">The number: RSA-2048</h2>'
        '<button type="button" class="btn ghost rsa-copy" id="copy-n">Copy N</button></div>',
        '<p class="sub">617 decimal digits, 2048 bits. Published by RSA Laboratories in 2001 with a $200,000 prize.</p>',
        '<pre id="n" class="rsa-pre" tabindex="0" aria-label="RSA-2048 in decimal">%s</pre>' % data["modulus"],
        '<p class="note">Sources (identical digits, checked by script): %s.</p>' % srcs,
        "</section>",
    ]
    return {"status": NL.join(status), "n": NL.join(number)}


def stale(page, data):
    """Returns a list of problems: a missing block or one that differs from render(data)."""
    errs = []
    for name, text in render(data).items():
        m = BLOCKS[name].search(page)
        if not m:
            errs.append("site/rsa-2048.html: no rsa-%s:begin/end block" % name)
        elif m.group(2) != NL + text + NL:
            errs.append("site/rsa-2048.html is stale: run python -I tools/build_rsa2048.py")
    return errs


def main():
    check = "--check" in sys.argv
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    errs = validate(data)
    if errs:
        print(NL.join(errs))
        return 1
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    if check:
        errs = stale(page, data)
        if errs:
            print(NL.join(errs))
            return 1
        return 0
    for name, text in render(data).items():
        m = BLOCKS[name].search(page)
        if not m:
            print("site/rsa-2048.html: no rsa-%s:begin/end block" % name)
            return 1
        page = page[:m.start(2)] + NL + text + NL + page[m.end(2):]
    with open(PAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("rendered status and modulus into site/rsa-2048.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
