import sys; sys.path.insert(0, "scripts")
import update as u
u.DELAY = 1.0; h = u.Http()
base = f"{u.HB}/buyhouse/{u.urllib.parse.quote('台北市')}/103/0-3000-price/apartment-houseoffice-type/area-20-up-area/2_up_room-pattern"
for sort in ("", "/price_low-sort", "/shelf_new-sort"):
    seen, log = set(), []
    for p in range(1, 10):
        t = h.get(base + sort + (f"/{p}-page" if p > 1 else "")); c = [x["sn"] for x in u.parse_cards(t)]
        raw = len(set(u.re.findall(r"物件編號\s*([A-Z]+\d+)", u.text(t))))
        log.append((len(c), raw, len(set(c) - seen))); seen |= set(c)
        if not c: break
    print("SORT", sort or "default", "total", u.parse_total(t), "unique", len(seen), "(parsed, raw, new) per page", log)
