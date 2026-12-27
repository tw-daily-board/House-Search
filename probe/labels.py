import sys; sys.path.insert(0, "scripts")
import re, update as u
h = u.Http(); cards, total = [], None
p = h.get(u.HB + "/buyhouse/" + u.urllib.parse.quote("台北市") + "/104/0-3000-price/pattern/2-up-room")
print("total with room filter", u.parse_total(p)); cards = u.parse_cards(p)
print("cards", len(cards), "missing fields", {k: sum(c[k] is None for c in cards) for k in cards[0]} if cards else None)
for c in cards[:4]:
    page = h.get(u.HB + "/detail/?sn=" + c["sn"]); f = u.parse_detail(page)
    print({k: re.sub(r"\d", "9", v)[:40] for k, v in f.items()}, "| 電梯 x", page.count("電梯"), "地上權 x", page.count("地上權"))
    print("  used-for:", [u.text(page[m.start()-60:m.end()+60])[:80] for m in re.finditer("電梯", page)][:3])
