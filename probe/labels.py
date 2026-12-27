"""Which list filters does the site honour? Prints totals only."""
import re, sys; sys.path.insert(0, "scripts")
import update as u
u.DELAY = 1.0
h = u.Http()
t = h.get(u.HB + "/_nuxt/R2fphqnu.js")
for v in ("gp", "wp", "vp"):
    for m in re.finditer(r"[,; ]" + v + r"=\[\{", t): print("DEF", t[m.start():m.start()+900])
base = u.HB + "/buyhouse/" + u.urllib.parse.quote("台北市") + "/104/"
for f in ("0-3000-price/apartment-type/2_up_room-pattern", "0-3000-price/apartment-type/total-20-up-area/2_up_room-pattern",
          "0-3000-price/apartment-type/main-20-up-area/2_up_room-pattern"):
    p = h.get(base + f); c = u.parse_cards(p)
    print("TRY", f, u.parse_total(p), len(c), sorted({str(x["type"]) for x in c}), "rooms", sorted({x["rooms"] or 0 for x in c}), "min reg", min(x["registered"] or 0 for x in c) if c else None)
