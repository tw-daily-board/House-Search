"""One-off check: can a GitHub runner read these public pages at all?
Prints status, size and page structure only, never listing contents."""
import re, time, urllib.request, urllib.error, urllib.parse

URLS = [
    ("robots", "https://www.hbhousing.com.tw/robots.txt"),
    ("list", "https://www.hbhousing.com.tw/buyhouse/" + urllib.parse.quote("台北市") + "/103"),
    ("detail", "https://www.hbhousing.com.tw/detail/?sn=WS81462"),
]
for name, url in URLS:
    req = urllib.request.Request(url, headers={"User-Agent": "house-search-probe/0.1 (personal, 3 requests)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8", "replace"); code = r.status; final = r.url
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace"); code = e.code; final = e.url
    except Exception as e:
        print(name, "FAILED", type(e).__name__, e); continue
    print("==", name, code, len(body), "bytes; redirected:", final != url)
    print("  markers:", {k: body.count(k) for k in ("主建物", "附屬建物", "捷運", "detail/?sn=", "ld+json", "__NEXT_DATA__", "__NUXT__", "captcha", "Access Denied")})
    if name != "robots":
        classes = {}
        for c in re.findall(r'class="([^"]+)"', body): classes[c] = classes.get(c, 0) + 1
        print("  top classes:", sorted(classes.items(), key=lambda x: -x[1])[:40])
    time.sleep(5)
