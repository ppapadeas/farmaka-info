"""IndexNow (sitegen/indexnow.py): only the addresses whose data changed are sent, no network."""

from sitegen import indexnow


def _sitemap(rows):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{u}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>\n" for u, d in rows)
        + "</urlset>\n"
    )


OLD = [("https://farmaka.info/", "2026-11-20"), ("https://farmaka.info/farmako/1/", "2026-10-05")]
NEW = [
    ("https://farmaka.info/", "2026-11-25"),  # new data
    ("https://farmaka.info/farmako/1/", "2026-10-05"),  # unchanged
    ("https://farmaka.info/onoma/x/", "2026-10-05"),  # new page
]


class _Answer:
    def __init__(self, code, text=""):
        self.status_code = code
        self.text = text


def _served(url, headers, timeout):
    assert url == f"https://farmaka.info/{indexnow.KEY}.txt"
    return _Answer(200, indexnow.KEY)


def _files(tmp_path, old=OLD):
    o, n = tmp_path / "old.xml", tmp_path / "new.xml"
    o.write_text(_sitemap(old), encoding="utf-8")
    n.write_text(_sitemap(NEW), encoding="utf-8")
    return ["--old", str(o), "--new", str(n)]


def test_only_changed_addresses(tmp_path):
    sent = []

    def post(url, json, headers, timeout):
        sent.append(json)
        return _Answer(200)

    assert indexnow.main(_files(tmp_path), post=post, get=_served, log=lambda _: None) == 0
    # one address first; with the key verified (200) the rest follows
    assert [b["urlList"] for b in sent] == [["https://farmaka.info/"], ["https://farmaka.info/onoma/x/"]]
    assert sent[0]["host"] == "farmaka.info" and sent[0]["keyLocation"].endswith(f"/{indexnow.KEY}.txt")


def test_a_key_not_yet_verified_sends_one_address(tmp_path):
    # Bing refused a long list from a key it had not verified, and then the key (25/11/2026)
    sent, logs = [], []

    def post(url, json, headers, timeout):
        sent.append(json["urlList"])
        return _Answer(202)

    assert indexnow.main(_files(tmp_path), post=post, get=_served, log=logs.append) == 0
    assert sent == [["https://farmaka.info/"]]
    assert "key not verified yet, 1 addresses left to the sitemap" in logs[-1]


def test_nothing_is_sent_before_the_key_file_is_served(tmp_path):
    logs = []

    def post(*a, **k):
        raise AssertionError("nothing should be sent")

    for answer in (_Answer(404), _Answer(200, "something else")):
        assert indexnow.main(_files(tmp_path), post=post, get=lambda *a, **k: answer, log=logs.append) == 0
        assert logs[-1].endswith("is not served, nothing sent")


def test_without_the_previous_sitemap_nothing_is_sent(tmp_path):
    new = tmp_path / "new.xml"
    new.write_text(_sitemap(NEW), encoding="utf-8")
    logs = []

    def post(*a, **k):
        raise AssertionError("nothing should be sent")

    args = ["--old", str(tmp_path / "missing.xml"), "--new", str(new)]
    assert indexnow.main(args, post=post, get=_served, log=logs.append) == 0
    assert "nothing sent" in logs[0]
    (tmp_path / "broken.xml").write_text("<html>", encoding="utf-8")
    args = ["--old", str(tmp_path / "broken.xml"), "--new", str(new)]
    assert indexnow.main(args, post=post, get=_served, log=logs.append) == 0


def test_batches_and_refusal():
    urls = [f"https://farmaka.info/farmako/{i}/" for i in range(indexnow.BATCH + 6)]
    sizes = []

    def post(url, json, headers, timeout):
        sizes.append(len(json["urlList"]))
        return _Answer(200)

    assert indexnow.submit(urls, post=post, log=lambda _: None)
    assert sizes == [1, indexnow.BATCH, 5]
    assert not indexnow.submit(urls, post=lambda *a, **k: _Answer(403), log=lambda _: None)
