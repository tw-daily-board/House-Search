"""One-off: read the site's own URL scheme for list filters, and check a filtered list."""
import re, time, urllib.request, urllib.parse, urllib.error
UA = {"User-Agent": "house-search-probe/0.1 (personal, a few requests)"}
B = "https://www.hbhousing.com.tw"
def get(u):
    time.sleep(2)
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r: return r.read().decode("utf-8", "replace")
l = get(B + "/buyhouse/" + urllib.parse.quote("台北市") + "/103")
for u in sorted(set(re.findall(r'(/_nuxt/[\w./-]+\.js)', l))):
    t = get(B + u)
    if "-keyword" in t and "-price" in t:
        i = t.find("-keyword"); print("JS", u, len(t)); print(t[max(0, i-3500):i+2500]); break
for f in ("-3000-price", "0-3000-price", "3000-down-price", "-3000-price/2-room"):
    try:
        x = get(B + "/buyhouse/" + urllib.parse.quote("台北市") + "/103/" + f)
        m = re.search(r"共找到.{0,200}", x, re.S); print("\nTRY", f, re.sub(r"<[^>]+>", "", m.group(0)) if m else None)
    except urllib.error.HTTPError as e: print("TRY", f, e.code)
