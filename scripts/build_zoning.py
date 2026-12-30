#!/usr/bin/env python3
"""把市府開放資料整理成 zoning/points.json.gz：三區每個門牌的都市計畫使用分區、樓層數和位置。

不是每天跑。市府更新圖資時，自己下載三個檔案再跑一次（不需要套件）：

    python3 scripts/build_zoning.py 細部計畫圖.zip 主要計畫圖.zip 門牌.csv

來源都是政府資料開放授權條款第 1 版：
- 臺北市都市計畫使用分區圖（都市發展局）https://data.gov.tw/dataset/156197
- 臺北市門牌位置數值資料（民政局）https://data.gov.tw/dataset/155472
"""
import collections, csv, gzip, json, pathlib, re, struct, sys, unicodedata, zipfile

OUT = pathlib.Path(__file__).resolve().parent.parent / "zoning" / "points.json.gz"
DISTRICTS = {"63000010": "松山區", "63000040": "中山區", "63000060": "大同區"}
CELL = 100


def polygons(path):
    """讀 zip 裡最大的 shapefile，回傳 (分區名稱, 外框, 環)。"""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    shp = max((n for n in names if n.lower().endswith(".shp")), key=lambda n: z.getinfo(n).file_size)
    d, s = z.read(shp[:-3] + "dbf"), z.read(shp)
    _, head, width = struct.unpack("<IHH", d[4:12])
    fields, o, at = {}, 32, 0
    while d[o] != 13:
        fields[d[o:o + 11].split(b"\0")[0].decode("big5", "replace")] = (at, at + d[o + 16])
        at += d[o + 16]; o += 32
    a, b = fields["使用分區"]
    out, p, k = [], 100, 0
    while p < len(s):
        size = struct.unpack(">i", s[p + 4:p + 8])[0] * 2
        c, row = s[p + 8:p + 8 + size], d[head + k * width + 1:head + (k + 1) * width]
        p += 8 + size; k += 1
        name = row[a:b].decode("big5", "replace").strip()
        if struct.unpack("<i", c[:4])[0] != 5 or not name: continue
        parts, points = struct.unpack("<2i", c[36:44])
        start = [*struct.unpack(f"<{parts}i", c[44:44 + 4 * parts]), points]
        xy = struct.unpack(f"<{points * 2}d", c[44 + 4 * parts:44 + 4 * parts + 16 * points])
        out.append((name, struct.unpack("<4d", c[4:36]), [[(xy[2 * i], xy[2 * i + 1]) for i in range(start[j], start[j + 1])] for j in range(parts)]))
    return out


def inside(x, y, rings):
    hit = False
    for r in rings:
        for (xi, yi), (xj, yj) in zip(r, r[-1:] + r[:-1]):
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi: hit = not hit
    return hit


def lookup(polys):
    grid = collections.defaultdict(list)
    for p in polys:
        x0, y0, x1, y1 = p[1]
        for i in range(int(x0 // CELL), int(x1 // CELL) + 1):
            for j in range(int(y0 // CELL), int(y1 // CELL) + 1): grid[i, j].append(p)
    return lambda x, y: next((n for n, _, r in grid.get((int(x // CELL), int(y // CELL)), []) if inside(x, y, r)), None)


DIGIT = {c: i for i, c in enumerate("零一二三四五六七八九")}
def chinese(s):
    if "十" not in s: return DIGIT.get(s, 0)
    a, b = s.split("十", 1)
    return DIGIT.get(a, 1) * 10 + DIGIT.get(b, 0)


def build(detail, main_plan, rows, files):
    """detail、main_plan 是 (x, y) → 分區名稱；rows 是門牌 csv 的每一列。"""
    half = lambda s: unicodedata.normalize("NFKC", s)
    doors, top_at = {}, collections.defaultdict(int)
    for r in rows:
        d = DISTRICTS.get(r["鄉鎮市區代碼"])
        if not d or not r["橫座標"] or not r["街路段"]: continue
        no, up = re.match(r"([^號]*)號?(?:([一二三四五六七八九十]+)樓)?", half(r["號"])).groups()
        p = float(r["橫座標"]), float(r["縱座標"])
        doors.setdefault((d, r["街路段"], half(r["巷"]).removesuffix("巷"), half(r["弄"]).removesuffix("弄"), no), p)
        top_at[p] = max(top_at[p], chinese(up) if up else 1)      # 門牌有「七樓」就知道這棟至少七層
    zones, roads, missing = {}, collections.defaultdict(list), 0
    for (d, road, lane, alley, no), p in sorted(doors.items()):
        z = detail(*p) or main_plan(*p)                           # 細部計畫優先，沒有才看主要計畫
        if z is None: missing += 1; continue
        roads[f"{d}|{road}"].append([lane, alley, no, top_at[p], zones.setdefault(z, len(zones)), round(p[0]), round(p[1])])
    total = sum(map(len, roads.values()))
    if total < 30000 or missing > total * 0.02: raise SystemExit(f"門牌 {total} 個、對不到分區 {missing} 個，資料不對勁，不寫檔")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(gzip.compress(json.dumps({"files": files, "zones": list(zones), "roads": roads}, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"{total} 個門牌，{len(roads)} 條路，{missing} 個對不到分區，{OUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    d, m, a = sys.argv[1:]
    with open(a, encoding="utf-8-sig", newline="") as f:
        build(lookup(polygons(d)), lookup(polygons(m)), csv.DictReader(f), [pathlib.Path(x).name for x in (d, m, a)])
