"""One-off structure check. Digits are masked so no listing values reach the log."""
import re, time, urllib.request, urllib.parse
UA = {"User-Agent": "house-search-probe/0.1 (personal, a few requests)"}
B = "https://www.hbhousing.com.tw"
def get(u):
    time.sleep(3)
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r: return r.read().decode("utf-8", "replace")
mask = lambda s: re.sub(r"\d", "9", s)
d = get(B + "/detail/?sn=WS81462")
i = d.find("主建物"); print("DETAIL near 主建物:\n", mask(d[i-1500:i+1500]))
for k in ("附屬建物", "屋齡", "樓層", "法定用途", "管理費", "公尺", "總價"):
    j = d.find(k); print("\n--", k, j, mask(d[max(0, j-200):j+260]) if j >= 0 else "")
for m in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', d, re.S): print("\nLD", mask(m)[:900])
l = get(B + "/buyhouse/" + urllib.parse.quote("台北市") + "/103")
print("\nHREFS", sorted({mask(urllib.parse.unquote(h)) for h in re.findall(r'href="(/buyhouse[^"]*|[^"]*detail[^"]*)"', l)})[:40])
k = l.find("分類"); p = l.find('下一頁'); print("\nPAGER", p, mask(l[p-1500:p+300]) if p > 0 else "")
a = l.find("area-link"); c = l.find("萬"); print("\nCARD", mask(l[c-3500:c+1500]))
js = sorted(set(re.findall(r'(/_nuxt/[\w./-]+\.js)', l))); print("\nJS", len(js))
seen = set()
for u in js[:25]:
    try: t = get(B + u)
    except Exception as e: print("js fail", u, e); continue
    for s in re.findall(r'["`]([^"`]{0,40}-(?:keyword|tab|price|page|room|area|age|floor|zip|pin)[^"`]{0,20})["`]', t): seen.add(s)
    for s in re.findall(r'.{60}-keyword.{200}', t): print("ROUTE", u, s)
print("\nTOKENS", sorted(seen)[:80])
