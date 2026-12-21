"""Read-only probe: the heat pump's WEB-RC status page and the elevated vinfo
reads of the 6.6.x paths v21.rsp does not carry.

Only GETs of menue.rsp / vinfo.rsp plus the login and level-3 elevation the
add-on itself performs. No execset, no execgrset. Always logs out.

Usage: python research/probe_hp1_status.py OUT.html   (run from the repo root)
"""
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

for line in Path("research/.env.local").read_text().splitlines():
    k, sep, v = line.partition("=")
    if sep and not k.strip().startswith("#"):
        os.environ.setdefault(k.strip(), v.strip())

URL = os.environ["HEATPUMP_URL"].rstrip("/")
LABELS = ["MCR-BMS", "heat source", "heat pump 1", "status"]
GAPS = ["6.6.8", "6.6.9", "6.6.12", "6.6.15", "6.6.18"]
out = Path(sys.argv[1])

c = httpx.Client(follow_redirects=False, timeout=20)
r = c.get(URL + "/")
loc = r.headers.get("location", "")
if "sessionid=" not in loc:
    sys.exit(f"no session available: {loc}")
sid = parse_qs(urlparse(loc).query)["sessionid"][0]


def text(html: str) -> str:
    m = re.search(r"<!-- start_mainpane -->(.*?)<!-- end_mainpane -->", html, re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(1) if m else html)).strip()


try:
    r = c.post(URL + "/getlogin.rsp", data={
        "user": os.environ["HEATPUMP_USERNAME"],
        "code": os.environ["HEATPUMP_PASSWORD"][:8], "sessionid": sid})
    print("login", r.status_code, "sorry" in r.headers.get("location", ""))
    c.get(f"{URL}/webfb.rsp?sessionid={sid}")
    r = c.post(URL + "/getcode.rsp", data={"code": "4444", "Set": "OK", "sessionid": sid,
                                           "branchnr": "1", "level": "0"})
    html = c.get(f"{URL}/{r.headers.get('location', 'menue.rsp?branchnr=1&level=0').lstrip('/')}").content.decode("latin-1")
    html = c.get(f"{URL}/menue.rsp", params={"branchnr": "1", "level": "0", "sessionid": sid}).content.decode("latin-1")
    for label in LABELS:
        links = re.findall(r'href=["\']menue\.rsp\?([^"\']+)["\'][^>]*>\s*([^<]+)', html, re.I)
        hit = next((q for q, t in links if t.strip() == label), None)
        if hit is None:
            sys.exit(f"label {label!r} not found; have {[t.strip() for _, t in links]}")
        qs = parse_qs(hit)
        html = c.get(f"{URL}/menue.rsp", params={"branchnr": qs["branchnr"][0], "level": qs["level"][0],
                                                 "sessionid": sid}).content.decode("latin-1")
        print(f"  -> {label} (bn={qs['branchnr'][0]}, lv={qs['level'][0]})")
    out.write_text(html.replace(sid, "SESSIONID"), encoding="latin-1")
    print("saved", out)
    print("TEXT:", text(html)[:900])
    for m in re.finditer(r'href=["\']((?:vinfo|info)\.rsp\?[^"\']+)', html, re.I):
        print("  link", m.group(1).replace(sid, "SID"))
    for p in GAPS:
        print(f"== vinfo {p}: {text(c.get(f'{URL}/vinfo.rsp', params={'id': '999:' + p, 'sessionid': sid}).content.decode('latin-1'))[:200]}")
finally:
    c.get(URL + "/leave.rsp", params={"sessionid": sid})
    print("logged out")
