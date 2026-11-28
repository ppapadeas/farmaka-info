"""IndexNow: after a deploy, tell the search engines that take part (Bing, Yandex, Seznam,
Naver and others share what they receive) which pages changed, instead of waiting for them
to read the sitemap again (Δ-26).

Changed means new in the sitemap, or with another lastmod than in the sitemap that was live
before the deploy. Only public addresses of the site are sent, nothing else. The key is not
a secret: the protocol has it served at /<key>.txt to show that the site sends the list.

    python -m sitegen.indexnow --old old_sitemap.xml --new dist/sitemap.xml [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

SITE = "https://farmaka.info"
# replaced 28/11/2026: Bing kept refusing the first key (403) after it had been sent 10.000
# addresses before it was verified; now the first request of a run is a single address
KEY = "2836196d0c06383e149782a47d55f161"
ENDPOINT = "https://api.indexnow.org/indexnow"
BATCH = 10_000  # most addresses the protocol takes in one request
USER_AGENT = "farmaka.info IndexNow (+https://farmaka.info/sxetika/)"
_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def read_sitemap(text: str) -> dict[str, str | None]:
    """loc -> lastmod (None where there is none)."""
    root = ET.fromstring(text)
    return {
        u.findtext("s:loc", namespaces=_NS).strip(): (u.findtext("s:lastmod", namespaces=_NS) or None)
        for u in root.findall("s:url", _NS)
    }


def changed(old: dict[str, str | None], new: dict[str, str | None]) -> list[str]:
    """Addresses of `new` that `old` lacks or that have another lastmod, in sitemap order."""
    return [u for u, d in new.items() if u not in old or old[u] != d]


def _post(post: Callable, urls: list[str]):
    return post(
        ENDPOINT,
        json={
            "host": SITE.removeprefix("https://"),
            "key": KEY,
            "keyLocation": f"{SITE}/{KEY}.txt",
            "urlList": urls,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=60,
    )


def submit(urls: list[str], post: Callable | None = None, log=print) -> bool:
    """First a single address. 200: the key is verified, the rest follows in batches. 202: the
    engines are still checking the key, and Bing refuses long lists from a key it has not
    verified (and then the key itself, 25/11/2026), so the rest waits: the sitemap has it.
    False on any other answer."""
    if post is None:
        import requests

        post = requests.post
    r = _post(post, urls[:1])
    log(f"IndexNow: 1 address, answer {r.status_code}")
    if r.status_code == 202:
        if len(urls) > 1:
            log(f"IndexNow: key not verified yet, {len(urls) - 1} addresses left to the sitemap")
        return True
    if r.status_code != 200:
        return False
    rest = urls[1:]
    for i in range(0, len(rest), BATCH):
        batch = rest[i : i + BATCH]
        r = _post(post, batch)
        log(f"IndexNow: {len(batch)} addresses, answer {r.status_code}")
        if r.status_code not in (200, 202):
            return False
    return True


def served(get: Callable | None = None) -> bool:
    """Is the key file live? A key sent before its file is served fails the engines' check."""
    if get is None:
        import requests

        get = requests.get
    try:
        r = get(f"{SITE}/{KEY}.txt", headers={"User-Agent": USER_AGENT}, timeout=30)
    except Exception:  # noqa: BLE001 - any failure means: not now
        return False
    return r.status_code == 200 and r.text.strip() == KEY


def main(
    argv: list[str] | None = None, post: Callable | None = None, get: Callable | None = None, log=print
) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", type=Path, required=True, help="the sitemap that was live before the deploy")
    ap.add_argument("--new", type=Path, required=True, help="the sitemap just deployed")
    ap.add_argument("--dry-run", action="store_true", help="list what would be sent, send nothing")
    a = ap.parse_args(argv)
    try:
        old = read_sitemap(a.old.read_text(encoding="utf-8"))
    except (OSError, ET.ParseError) as err:
        # without the previous list everything would look new: better send nothing today
        log(f"IndexNow: no previous sitemap ({err}), nothing sent")
        return 0
    urls = changed(old, read_sitemap(a.new.read_text(encoding="utf-8")))
    if not urls:
        log("IndexNow: nothing changed")
        return 0
    if a.dry_run:
        log(f"IndexNow: {len(urls)} addresses would be sent, e.g. {urls[:3]}")
        return 0
    if not served(get):
        log(f"IndexNow: {SITE}/{KEY}.txt is not served, nothing sent")
        return 0
    # a refusal is reported but does not fail the deploy: the sitemap still has everything
    submit(urls, post, log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
