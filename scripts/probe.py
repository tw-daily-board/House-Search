"""一次性檢查：住商頁面的地圖位置準不準。只印距離統計和分區結果，不印、不存位置本身。"""
import collections, json, math, re, statistics
import area, update as u

KNOWN = {      # 已知門牌（社區頁或成交紀錄），用來量誤差：路段, 巷, 弄, 可能的號
    "WS68779": ("國泰如意", [("建國北路三段", "", "", n) for n in ("87", "89", "91")] + [("建國北路三段", "93", "", "6")]),
    "WS74029": ("台華", [("德惠街", "105", "", "6")]),
    "WS85957": ("華國", [("農安街", "", "", "57")]),
    "YS206057": ("松江快得利", [("建國北路三段", "81", "", n) for n in ("9", "13", "15", "21", "23")]),
    "WS71397": ("東昇", [("中山北路二段", "59", "", "9")]),
    "QS50959": ("輝記", [("民權東路二段", "135", "30", n) for n in ("2", "4")]),
}
R = area.load(u.ROOT)
todo = [x for x in json.loads(u.DATA.read_text("utf-8"))["listings"] if x["status"] == "active" and x["area"]["status"] == area.UNSURE]
near = collections.defaultdict(list)
for k, rows in R.roads.items():
    for r in rows: near[r[5] // 100, r[6] // 100].append((r[5], r[6], R.kind(R.zones[r[4]]), k))
http, spots, gaps, table = u.Http(), collections.Counter(), [], []
for x in todo:
    page = http.get(x["url"], missing_ok=True)
    m = re.search(r'"latitude":([\d.]+),"longitude":([\d.]+)', page or "")
    if not m: table.append((x["id"], "沒有位置")); continue
    p = area.tm2(float(m[1]), float(m[2]))
    spots[round(p[0]), round(p[1])] += 1
    road = R.roads.get(f"{x['district']}|{x['road']}", [])
    gap = min((math.dist(p, r[5:7]) for r in road), default=9999)
    same = min((math.dist(p, r[5:7]) for r in road if r[3] == x["floors"]), default=9999)
    gaps.append((gap, same))
    around = [(math.dist(p, q[:2]), q[2], q[3]) for i in (-1, 0, 1) for j in (-1, 0, 1) for q in near[p[0] // 100 + i, p[1] // 100 + j]]
    def verdict(limit, only_road):
        k = {c for d, c, r in around if d <= limit and (not only_road or r == f"{x['district']}|{x['road']}")} - {"公"}
        return "無" if not k else "混" if len(k) > 1 else k.pop()
    line = [x["id"], "離同路門牌" + ("≤15" if gap <= 15 else "≤30" if gap <= 30 else "≤60" if gap <= 60 else ">60"), "同樓高" + ("≤15" if same <= 15 else "≤30" if same <= 30 else "≤60" if same <= 60 else ">60")]
    line += [f"全{l}:{verdict(l, False)} 同路{l}:{verdict(l, True)}" for l in (20, 30, 50, 80)]
    if x["id"][3:] in KNOWN:
        name, doors = KNOWN[x["id"][3:]]
        hit = [r for road_, a, b, n in doors for r in R.roads[f"{x['district']}|{road_}"] if r[:3] == [a, b, n]]
        line.append(f"{name} 誤差約 {min(math.dist(p, r[5:7]) for r in hit):.0f} 公尺，實際分區 {''.join(sorted({R.kind(R.zones[r[4]]) for r in hit}))}" if hit else f"{name} 門牌對不到")
    table.append(line)
for t in table: print(*t, sep=" | ")
g = [a for a, _ in gaps]; q = lambda v: [round(i) for i in statistics.quantiles(v, n=10)]
print("讀到", len(gaps), "/", len(todo), "｜離同路段最近門牌（公尺）十分位", q(g), "｜離同樓高門牌", q([b for _, b in gaps]), "｜位置完全相同的組", sorted((n for n in spots.values() if n > 1), reverse=True), "｜請求", http.count)
