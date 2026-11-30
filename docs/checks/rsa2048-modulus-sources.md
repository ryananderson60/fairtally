# RSA-2048 modulus: sources and checks

Checked 2026-11-30 (UTC) for `site/rsa-2048.html`. The digits in `data/rsa2048.json` were never typed by hand: they were extracted by script from the raw bytes below (fetched with `curl`; Wayback captures fetched with the `id_` flag, so the archived bytes are unmodified) and compared byte for byte.

## Sources (six captures, all give identical digits)

| # | Source | Captured | sha256 of fetched file |
|---|---|---|---|
| 1 | RSA Security, `RSA-2048.txt`: [Wayback](http://web.archive.org/web/20010626003904/http://www.rsasecurity.com:80/rsalabs/challenges/factoring/RSA-2048.txt) | 2001-06-26 | `3fe358a736c9e2040c6e40f2a8604957dfaa2e337f3616340f9f7cbbaf464149` |
| 2 | RSA Security, `challengenumbers.txt` (full list): [Wayback](http://web.archive.org/web/20081122023206/http://www.rsasecurity.com/rsalabs/challenges/factoring/challengenumbers.txt) | 2008-11-22 | `ed83af7bf5067cd82e8018743b3b77d3bb3ba16f0172579d956bc2bd575d24f3` |
| 3 | RSA Laboratories, "The RSA Challenge Numbers" page: [Wayback](http://web.archive.org/web/20130330155557/http://www.rsa.com:80/rsalabs/node.asp?id=2093) | 2013-03-30 | `5f6eae256eea0d1276288f6fadd4db89a371bd4b949e09af224295c50f300102` |
| 3b | RSA Laboratories, `RSA-2048.txt`: [Wayback](http://web.archive.org/web/20130225020345/http://www.rsa.com:80/rsalabs/challenges/factoring/RSA-2048.txt) | 2013-02-25 | `60eb85d908ab0f4d6c8c25554a22858316a4f9cefa5409c98922b0ee6ee2b08c` |
| 4 | RSA Security, same page on rsasecurity.com: [Wayback](http://web.archive.org/web/20061209135708/http://www.rsasecurity.com/rsalabs/node.asp?id=2093) | 2006-12-09 | `99c7bd743dc8dffdce15644e7eb9d2e3627fbe2e076f4c2a318c0d4c96630af9` |
| 5 | Wikipedia, [RSA numbers](https://en.wikipedia.org/wiki/RSA_numbers#RSA-2048), raw wikitext (`action=raw`) | live, 2026-11-30 | `5dfbfa5b8338e4205190e4f94049f28b2c77c23754537718c71f7521a4ad4bcd` |

Sources 1 to 4 (and 3b) are RSA Laboratories' own publication (primary). Source 5 is independent of the archive. The 2001 capture is the earliest we found, which is why the page says RSA-2048 was published in 2001 (it was part of the 2001 expansion of the challenge, not the original 1991 list; see also The Register, 25 Jul 2001, "RSA poses $200,000 crypto challenge").

## Checks (Python, on the extracted digits)

```
rsasecurity_txt_2001   617 digits  file sha256 3fe358a7...
rsasecurity_list_2008  617 digits  file sha256 ed83af7b...
rsasecurity_html_2006  617 digits  file sha256 99c7bd74...
rsalabs_txt_2013       617 digits  file sha256 60eb85d9...
rsalabs_html_2013      617 digits  file sha256 5f6eae25...
wikipedia_raw_2026     617 digits  file sha256 5dfbfa5b...
all six agree byte for byte: True
equals data/rsa2048.json modulus: True
decimal digits: 617 | bit length: 2048 | digit sum: 2738   (RSA Labs prints "Digit Sum: 2738")
primes tested: 78498 largest: 999983 divisors found: []
sha256(decimal ascii): b3c2468add10e2a0c4a251d9d2bac4ba04d4b3527156ceead43a1305e03f1fc0
```
`tools/build_rsa2048.py` (and `tools/check_repo.py`) repeat the arithmetic checks on every run: 617 digits, 2048 bits, digit sum 2738, the sha256 above, and no prime factor below 10^6. Changing any digit fails all of them (tested: flipping the last digit, dropping a digit, multiplying by 3).

## Other facts on the page, and where they were checked

- **RSA-250** (829 bits, 28 Feb 2020, about 2,700 core-years, Boudot, Gaudry, Guillevic, Heninger, Thomé, Zimmermann): the announcement on cado-nfs-discuss, [archived](https://web.archive.org/web/20200228234716/https://lists.gforge.inria.fr/pipermail/cado-nfs-discuss/2020-February/001166.html). The posted factors multiply to the posted number (829 bits, 250 digits).
- **RSA-896 is the current largest RSA challenge number factored in public** (896 bits, 19 Sep 2026): [saweis.net/posts/rsa-896.html](https://saweis.net/posts/rsa-896.html) publishes p and q; both divide the RSA-896 number in RSA Security's own list (source 2), checked in Python. Wikipedia also lists RSA-260 (Sep 2026) and RSA-270 (895 bits, Nov 2026) as factored; both are smaller than RSA-896. RSA-260 also has a primary source, [cognition.com/blog/factoring-rsa-260](https://cognition.com/blog/factoring-rsa-260) (verified by the coordinator, factors multiplied back). So RSA-250 is no longer the record: the page names RSA-896 as the largest and cites RSA-250 only for scale.
- **TLS 1.3**: RFC 8446 section 1.2 (and section 4.4.3: the server signs the handshake with CertificateVerify, for RSA keys `rsa_pss_rsae_*`): "Static RSA and Diffie-Hellman cipher suites have been removed; all public-key based key exchange mechanisms now provide forward secrecy."
- **Chrome**: Chrome Platform Status, [feature 5257822742249472](https://chromestatus.com/feature/5257822742249472) (API JSON fetched 2026-11-30): "X25519Kyber768 key encapsulation for TLS", status "Enabled by default" since milestone 124 (desktop); rollout stage milestone 131, desktop_first 131: "Chrome will switch the key encapsulation mechanism to the final standard version of ML-KEM". Also Google Security Blog, "A new path for Kyber on the web" (13 Sep 2024): in Chrome 131, Chrome offers a key share prediction for hybrid ML-KEM, codepoint 0x11EC. IANA TLS Supported Groups registry: 4588 (0x11EC) = `X25519MLKEM768`.
- **Chrome today**: 2026-11-30, Playwright Chromium 145.0.7632.6, default settings, fetched https://pq.cloudflareresearch.com/cdn-cgi/trace: `tls=TLSv1.3`, `kex=X25519MLKEM768`. The page says "current builds negotiate the standardized X25519MLKEM768" on this basis (Chrome Platform Status only states the 131 switch as a plan).
- **Status**: [cirg.org/statements/1/](https://cirg.org/statements/1/) fetched 2026-11-30 01:58 UTC reads "This statement has not been published yet." Wikipedia's RSA numbers table lists RSA-2048 with no factorization date.
