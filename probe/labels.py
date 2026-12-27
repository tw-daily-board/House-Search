"""Which list filters does the site honour? Prints totals only."""
import re, sys; sys.path.insert(0, "scripts")
import update as u
u.DELAY = 1.0
h = u.Http()
t = h.get(u.HB + "/_nuxt/R2fphqnu.js"); last = -999
for m in re.finditer(r'-type\b|-sort\b|-area\b|-room\b|-pattern\b|-floor\b|-price\b', t):
    if m.start() - last > 500:
        print("SNIP", m.group(), t[max(0, m.start()-350):m.start()+450].replace("\n", " ")); last = m.start()
base = u.HB + "/buyhouse/" + u.urllib.parse.quote("台北市") + "/104/"
for f in ("0-3000-price", "0-3000-price/apartment-type", "0-3000-price/2-up-room", "0-3000-price/20-up-area", "20-up-area", "0-3000-price/2-page"):
    p = h.get(base + f); c = u.parse_cards(p)
    print("TRY", f, u.parse_total(p), len(c), sorted({x["type"] for x in c}, key=str))
