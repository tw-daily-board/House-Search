import copy, datetime as dt, gzip, json, pathlib, shutil, tempfile, unittest
import area, update as u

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


def home(name="測試公寓", road="龍江路", district="中山區", floors=4, i="hb:A"):
    return {"id": i, "url": "https://x", "name": name, "road": road, "district": district, "floors": floors, "price": 2000}


class AreaRules(unittest.TestCase):
    R = area.load(u.ROOT)
    def judge(self, *xs):
        keep, out = self.R.judge(list(xs))
        return {**{x["id"]: x["area"]["status"] for x in keep}, **{x["id"]: x["why"] for x in out}}
    def one(self, **k): return self.judge(home(**k))["hb:A"]
    def test_named_roads_and_block(self):
        for r in ("林森北路", "錦州街"): self.assertEqual(self.one(road=r, name=r + "公寓"), "排除路段")
        for r in ("長安東路一段", "天津街"): self.assertEqual(self.one(road=r, name=r + "公寓"), "排除街廓")
        self.assertNotIn("排除街廓", self.one(road="長安東路二段", name="長安東路二段公寓"))
    def test_edge_of_block_needs_the_number(self):
        e = lambda n: self.one(road="新生北路一段", name=f"新生北路一段{n}公寓", floors=5)
        self.assertEqual((e("36號"), e("")), ("排除街廓", area.UNSURE))      # 雙號在西側，屬於街廓內
        self.assertNotEqual(e("45號"), "排除街廓")
    def test_road_missing_but_same_community_named_elsewhere(self):
        got = self.judge(home("測試社區，林森北路", "林森北路", i="hb:A"), home("測試社區，路段沒寫", None, i="hb:B"), home("別的社區，路段沒寫", None, i="hb:C"))
        self.assertEqual(got, {"hb:A": "排除路段", "hb:B": "排除路段", "hb:C": area.UNSURE})
    def test_zoning_all_none_mixed(self):
        self.assertEqual(self.one(road="敦煌路", district="大同區", floors=5), area.OK)
        self.assertTrue(self.one(road="雙城街").startswith("非住宅區"))
        self.assertEqual(self.one(), area.UNSURE)                            # 龍江路有住有商
        self.assertEqual(self.one(floors=77), area.UNSURE)                   # 沒有這種樓高
        self.assertEqual(self.one(name="迪化街二段226號華廈", road="迪化街二段", district="大同區", floors=7), area.OK)
    def test_map_position_only_breaks_ties_and_needs_one_kind_around(self):
        R, home_ = self.R, home()
        rows = R.roads["中山區|龍江路"]
        def around(r): return {R.kind(R.zones[q[4]]) for v in R.roads.values() for q in v if (q[5] - r[5]) ** 2 + (q[6] - r[6]) ** 2 <= 49 ** 2} - {"公"}
        real, area.tm2 = area.tm2, lambda lat, lon: (lat, lon)               # 直接給公尺座標，換算另外測
        try:
            for kinds, want, status in (({"住"}, "住", area.OK), ({"住", "非"}, "混", area.UNSURE), ({"非"}, "非", "非住宅區")):
                r = next(r for r in rows if around(r) == kinds and (kinds != {"住"} and kinds != {"非"} or R.spot(home_, r[5:7]) == want))
                self.assertEqual(R.spot(home_, r[5:7]), want)
                self.assertIn(status, self.judge({**home_, "spot": want})["hb:A"])
            self.assertEqual(R.spot(home_, (300000, 2700000)), "偏")
        finally: area.tm2 = real
        self.assertEqual(R.spot(home_, None), None)
        self.assertEqual(self.judge({**home_, "spot": "偏"})["hb:A"], area.UNSURE)
        self.assertEqual(self.judge({**home(road="敦煌路", district="大同區", floors=5), "spot": "非"})["hb:A"], area.OK)      # 路名就能定的不看位置
        self.assertEqual(self.judge({**home(road="新生北路一段", name="新生北路一段公寓", floors=5), "spot": "住"})["hb:A"], area.UNSURE)
    def test_tm2(self):
        x, y = area.tm2(25.0478, 121.5170)                                   # 台北車站附近，和完整公式差不到 0.01 公尺
        self.assertAlmostEqual(x, 302166.23, 1); self.assertAlmostEqual(y, 2771171.64, 1)
    def test_position_is_never_saved(self):
        cache, page = {}, DETAIL + '<script>{"latitude":25.06512345,"longitude":121.53812345}</script>'
        s, failed, _ = go(EMPTY, cache, {"104": [card("WS1").replace("大同區測試路一段", "中山區龍江路").replace("7樓", "5樓")]}, {"WS1": page})
        self.assertEqual(failed, []); self.assertIn(cache["details"]["hb:WS1"]["spot"], ("住", "非", "混", "偏"))
        self.assertNotRegex(json.dumps([s, cache], ensure_ascii=False), r"25\.065|121\.53|_pos|latitude")
    def test_zone_names(self):
        for z, k in {"第三種住宅區": "住", "第三之一種住宅區(特)": "住", "住宅用地": "住", "住商混合區": "非", "第三種商業區(特)": "非",
                     "商業用地": "非", "第參種工業區": "非", "特定專用區(三)(供住宅使用)": "?", "國小用地": "公", "沒看過的分區": "非"}.items():
            self.assertEqual(self.R.kind(z), k, z)
    def test_registered_use_does_not_count_as_zoning(self):
        self.assertTrue(self.judge({**home(road="雙城街"), "use": "住家用"})["hb:A"].startswith("非住宅區"))
    def test_unreadable_rules_stop_everything(self):
        cache = {}
        s, _, _ = go(EMPTY, cache, [card("WS1")])
        def broken(change):
            with tempfile.TemporaryDirectory() as t:
                t = pathlib.Path(t); (t / "zoning").mkdir()
                for f in ("area_rules.json", "zoning/points.json.gz"): shutil.copy(u.ROOT / f, t / f)
                change(t)
                new, failed = u.run(FakeHttp({"103": [card("WS2")]}, {"WS2": DETAIL}), copy.deepcopy(s), copy.deepcopy(cache), DAY, root=t)
                self.assertEqual(len(failed), 1); self.assertTrue(new["area_error"]); self.assertEqual(new["listings"], s["listings"])
        rules = json.loads((u.ROOT / "area_rules.json").read_text("utf-8"))
        broken(lambda t: (t / "area_rules.json").unlink())
        broken(lambda t: (t / "area_rules.json").write_text("{壞掉"))
        broken(lambda t: (t / "area_rules.json").write_text(json.dumps({**rules, "exclude_roads": []})))
        broken(lambda t: (t / "area_rules.json").write_text(json.dumps({**rules, "exclude_roads": "林森北路"})))
        broken(lambda t: (t / "zoning/points.json.gz").unlink())
        broken(lambda t: (t / "zoning/points.json.gz").write_bytes((u.ROOT / "zoning/points.json.gz").read_bytes()[:9000]))
        broken(lambda t: (t / "zoning/points.json.gz").write_bytes(gzip.compress(b'{"zones":[],"roads":{}}')))
    def test_daily_run_drops_excluded_without_calling_them_delisted(self):
        cache, a = {}, card("WS1")
        s, _, _ = go(EMPTY, cache, [a, card("WS2", floor=4)])
        self.assertTrue(all(x["area"]["status"] == area.UNSURE for x in s["listings"]))
        moved = [a.replace("大同區測試路一段", "中山區林森北路"), card("WS2", floor=4)]
        cache["details"].clear()
        s, failed, _ = go(s, cache, moved, day=1)
        self.assertEqual((failed, [x["id"] for x in s["listings"]], [x["id"] for x in s["excluded"]]), ([], ["hb:WS2"], ["hb:WS1"]))
        self.assertIsNone(s["area_error"])


class CommittedData(unittest.TestCase):
    def test_listings_obey_rules_and_hold_no_contacts(self):
        if not u.DATA.exists(): self.skipTest("還沒有資料")
        raw = u.DATA.read_text("utf-8"); d = json.loads(raw)
        self.assertNotRegex(raw + u.CACHE.read_text("utf-8"), r"09\d{2}-?\d{3}-?\d{3}|@|latitude|_pos|\b25\.0\d{4,}|\b121\.5\d{3,}")
        for x in d["listings"]:
            self.assertTrue(u.verdict(x)[0], x["id"])
            self.assertIn(x["area"]["status"], (area.OK, area.UNSURE), x["id"])
            for r in d["rules"]["area"]["roads"]: self.assertNotIn(r, f"{x['road']} {x['name']}")
            self.assertTrue(x["url"].startswith(u.HB + "/detail/?sn="))


if __name__ == "__main__":
    unittest.main()
