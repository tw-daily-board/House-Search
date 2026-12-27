import copy, datetime as dt, json, pathlib, unittest
import update as u

CARD = """<h2 class="x"><a href="/detail?sn={sn}" target="_blank">{title}</a></h2><p>物件編號 {sn}</p>
<p><span>台北市大同區測試路一段\u200b</span><a href="/detail?sn={sn}#life"> 看地圖 </a></p>
<p><span>華廈 | 3房(室)2廳2衛 | 40.5年 | {floor}樓/7樓 | 建坪 | 33.10坪</span><button>看格局圖</button></p>
<p><span>距離 捷運-{st}</span><span> 約<b>{m}</b>公尺 </span></p>
<p><span class="line-through">2,600萬 </span><span class="text-error"><span>{price}</span>萬</span></p>"""
def card(sn, title="測試", floor=3, st="大橋頭", m=480, price="2,400"):
    return CARD.format(sn=sn, title=title, floor=floor, st=st, m=m, price=price)
def row(k, v): return f'<div><div class="flex"><span class="text-neutral-dark w-18">{k}</span><!--[--><!--]--></div><div><span>{v}</span></div></div>'
DETAIL = row("建坪", "33.10坪") + row("主建物", "22.00坪") + row("附屬建物", "3.50坪") + row("公共設施", "7.60坪") + row("法定用途", "集合住宅")
DAY = dt.datetime(2026, 1, 10, 7, tzinfo=u.TPE)


class FakeHttp:
    def __init__(self, lists, details): self.lists, self.details, self.opened, self.total = lists, details, [], None
    def get(self, url, missing_ok=False):
        if "/detail/" in url:
            sn = url.split("=")[-1]; self.opened.append(sn); return self.details.get(sn)
        z = next(z for z in u.CFG["districts"] if f"/{z}/" in url)
        got = self.lists.get(z, [card("WS900", price="9,999")])
        if isinstance(got, Exception): raise got
        n = u.re.search(r"/(\d+)-page$", url); n = int(n.group(1)) if n else 1
        return f"<p>共找到 {self.total or len(got)} 筆</p>" + "".join(got[(n - 1) * 10:n * 10])


def go(state, cache, lists, details=None, day=0):
    h = FakeHttp({"103": lists} if not isinstance(lists, dict) else lists, details if details is not None else {f"WS{i}": DETAIL for i in range(100)})
    s, failed = u.run(h, copy.deepcopy(state), cache, DAY + dt.timedelta(days=day))
    return s, failed, h
EMPTY = {"sources": {}, "listings": []}
def by(s): return {x["id"]: x for x in s["listings"]}


class Parsing(unittest.TestCase):
    def test_card(self):
        c = u.parse_cards(card("WS1"))[0]
        self.assertEqual((c["sn"], c["price"], c["listed_price"], c["rooms"], c["floor"], c["floors"], c["age"], c["registered"]),
                         ("WS1", 2400, 2600, 3, 3, 7, 40.5, 33.1))
        self.assertEqual((c["district"], c["road"], c["station"], c["meters"]), ("大同區", "測試路一段", "大橋頭", 480))
    def test_card_without_address_takes_district_from_query(self):
        bad = card("WS1").replace("台北市大同區測試路一段", "")
        self.assertIsNone(u.parse_cards(bad)[0]["district"])
        self.assertEqual(u.hb_list(FakeHttp({"103": [bad]}, {}), "103")[0][0]["district"], "大同區")
    def test_detail(self):
        f = u.parse_detail(DETAIL)
        self.assertEqual((f["主建物"], f["附屬建物"], f["法定用途"]), ("22.00坪", "3.50坪", "集合住宅"))


class Rules(unittest.TestCase):
    def test_planned_station_is_unknown_not_pass(self):
        self.assertIsNone(u.walk_minutes("大稻埕", 100))
        self.assertEqual(u.walk_minutes("大橋頭", 481), 7)
    def test_lift_wording(self):
        self.assertTrue(u.mentions_lift("電梯雙併"))
        for s in ("無電梯", "沒有電梯", "可增設電梯", "採光好"): self.assertFalse(u.mentions_lift(s), s)
    def test_limits(self):
        x = dict(price=3000, rooms=2, floor=3, floors=4, main=18, aux=2, walk_min=15)
        self.assertTrue(u.verdict(x)[0])
        for k, v in dict(price=3001, rooms=1, floor=4, main=17.9, walk_min=16).items():
            self.assertFalse(u.verdict({**x, k: v})[0], k)
        self.assertTrue(u.verdict({**x, "walk_min": None})[0])
        self.assertFalse(u.verdict({**x, "main": None})[0])


class Daily(unittest.TestCase):
    def test_first_run_is_baseline_then_new_cut_gone(self):
        cache = {}
        s, failed, _ = go(EMPTY, cache, [card("WS1", floor=2), card("WS2", floor=3), card("WS3", floor=7)])
        self.assertEqual((failed, set(by(s))), ([], {"hb:WS1", "hb:WS2"}))          # WS3 是頂樓
        self.assertTrue(all(x["baseline"] for x in s["listings"]))
        s, failed, h = go(s, cache, [card("WS1", floor=2, price="2,200"), card("WS4", floor=4)], day=1)
        x = by(s)
        self.assertEqual(x["hb:WS1"]["prices"], [["2026-01-10", 2400], ["2026-01-11", 2200]])
        self.assertEqual((x["hb:WS2"]["status"], x["hb:WS2"]["gone_why"]), ("gone", "網站上找不到"))
        self.assertFalse(x["hb:WS4"]["baseline"])
        self.assertEqual(sorted(h.opened), ["WS4"])                                # 變價看列表就知道，只開新的
        s, _, h = go(s, cache, [card("WS1", floor=2, price="2,200"), card("WS4", floor=4)], day=2)
        self.assertEqual(h.opened, [])
    def test_same_home_merged_and_not_new_when_cheapest_flips(self):
        cache = {}
        s, _, h = go(EMPTY, cache, [card("WS1"), card("WS2", price="2,500")])
        self.assertEqual(len(h.opened), 1)                                          # 同一間房只開一次內頁
        self.assertEqual([a["id"] for a in by(s)["hb:WS1"]["also"]], ["hb:WS2"])
        s, _, _ = go(s, cache, [card("WS1"), card("WS2", price="2,300")], day=1)
        self.assertEqual(list(by(s)), ["hb:WS2"])
        self.assertTrue(by(s)["hb:WS2"]["baseline"])
    def test_failure_keeps_old_and_is_loud(self):
        cache = {}
        s, _, _ = go(EMPTY, cache, [card("WS1")])
        for bad in ({"103": u.SourceError("網站回應 HTTP 403")}, {"103": ["<p>改版</p>"]}):
            t, failed, _ = go(s, cache, bad, day=1)
            self.assertEqual(len(failed), 1)
            self.assertEqual((t["sources"]["hb"]["ok"], t["listings"][0]["status"]), (False, "active"))
            self.assertEqual(t["sources"]["hb"]["last_ok"], s["sources"]["hb"]["last_ok"])
    def test_budget_leaves_pending_and_backlog_is_not_new(self):
        many = [card(f"WS{i}", title=f"t{i}", floor=1 + i % 6).replace("測試路一段", f"測試{i}路") for i in range(12)]
        cache, keep = {}, u.CFG["details_per_day"]
        u.CFG["details_per_day"] = 8
        try:
            s, failed, h = go(EMPTY, cache, many)
            self.assertEqual((failed, len(h.opened), s["sources"]["hb"]["stats"]["pending"]), ([], 8, 4))
            s, _, h = go(s, cache, many, day=1)
            self.assertEqual((len(h.opened), len(s["listings"])), (4, 12))
            self.assertTrue(all(x["baseline"] and x["first_seen"] == "2026-01-10" for x in s["listings"]))
        finally: u.CFG["details_per_day"] = keep
    def test_sudden_drop_is_rejected(self):
        cache = {}
        many = [card(f"WS{i}", title=f"t{i}", floor=1 + i % 6).replace("測試路一段", f"測試{i}路") for i in range(12)]
        s, _, _ = go(EMPTY, cache, many)
        self.assertEqual(len(s["listings"]), 12)
        t, failed, _ = go(s, cache, many[:3], day=1)
        self.assertEqual((len(failed), sum(x["status"] == "active" for x in t["listings"])), (1, 12))


class Paging(unittest.TestCase):
    def read(self, n, total):
        h = FakeHttp({"103": [card(f"WS{i}") for i in range(n)]}, {}); h.total = total
        return u.hb_list(h, "103")
    def test_small_gap_ok_large_gap_and_hole_fail(self):
        self.assertEqual(len(self.read(69, 74)[0]), 69)
        with self.assertRaises(u.SourceError): self.read(20, 25 * 10)     # 中間頁是空的
        with self.assertRaises(u.SourceError): self.read(11, 20)          # 只讀到 55%
        with self.assertRaises(u.SourceError): self.read(10, 5000)        # 篩選失效


class CommittedData(unittest.TestCase):
    def test_listings_obey_rules_and_hold_no_contacts(self):
        if not u.DATA.exists(): self.skipTest("還沒有資料")
        raw = u.DATA.read_text("utf-8"); d = json.loads(raw)
        self.assertNotRegex(raw, r"09\d{2}-?\d{3}-?\d{3}|@")
        for x in d["listings"]:
            self.assertTrue(u.verdict(x)[0], x["id"])
            self.assertTrue(x["url"].startswith(u.HB + "/detail/?sn="))


if __name__ == "__main__":
    unittest.main()
