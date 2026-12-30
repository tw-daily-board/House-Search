#!/usr/bin/env python3
"""把市府開放資料整理成 zoning/points.json.gz：三區每個門牌位置的都市計畫使用分區。

不是每天跑。市府更新圖資時手動跑一次即可（約下載 130 MB，不需要套件）。
來源都是政府資料開放授權條款第 1 版：
- 臺北市都市計畫使用分區圖（都市發展局）https://data.gov.tw/dataset/156197
- 臺北市門牌位置數值資料（民政局）https://data.gov.tw/dataset/155472
"""
import collections, csv, gzip, io, json, pathlib, re, struct, urllib.request, zipfile

OUT = pathlib.Path(__file__).resolve().parent.parent / "zoning" / "points.json.gz"
BASE = "https://data.taipei/api/dataset/"
PLAN = BASE + "3bab0a01-7936-4218-8cb5-f74dfcb43dda/resource/{}/download"
LAYERS = {"detail": PLAN.format("0cb6e68a-87c1-4846-b766-bcde3ebe179c"), "main": PLAN.format("10196e7d-2460-4b8a-b1d2-84001d09d7a4")}
ADDR = BASE + "b7c8e724-1e98-45ee-a0bd-f3840623ed97/resource/ce76ca0c-7f94-4935-ab47-1d2a41ca2abb/download"
DISTRICTS = {"63000010": "松山區", "63000040": "中山區", "63000060": "大同區"}
CELL = 100


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "house-search/1.0"}), timeout=300) as r:
        name = urllib.request.unquote(re.search(r"filename\*?=\"?([^\";]+)", r.headers.get("content-disposition", 'filename="?"'))[1])
        return r.read(), name


def polygons(blob):
    """讀 zip 裡最大的 shapefile，回傳 (分區名稱, 外框, 環)。"""
    z = zipfile.ZipFile(io.BytesIO(blob))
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


def main():
    got = {k: fetch(u) for k, u in LAYERS.items()}
    find = {k: lookup(polygons(b)) for k, (b, _) in got.items()}
    blob, addr_name = fetch(ADDR)
    seen = {}
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(blob), "utf-8-sig")):
        d = DISTRICTS.get(r["鄉鎮市區代碼"])
        if d and r["橫座標"] and r["街路段"]: seen.setdefault((d, r["街路段"], round(float(r["橫座標"])), round(float(r["縱座標"]))), None)
    zones, roads, missing = {}, collections.defaultdict(list), 0
    for d, road, x, y in sorted(seen):
        z = find["detail"](x, y) or find["main"](x, y)      # 細部計畫優先，沒有才看主要計畫
        if z is None: missing += 1; continue
        roads[f"{d}|{road}"].append([x, y, zones.setdefault(z, len(zones))])
    total = sum(map(len, roads.values()))
    if total < 30000 or missing > total * 0.02: raise SystemExit(f"門牌 {total} 個、對不到分區 {missing} 個，資料不對勁，不寫檔")
    data = {"files": {**{k: n for k, (_, n) in got.items()}, "addr": addr_name}, "zones": list(zones), "roads": roads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    print(f"{total} 個門牌位置，{len(roads)} 條路，{missing} 個對不到分區，{OUT.stat().st_size / 1024:.0f} KB", data["files"])


if __name__ == "__main__": main()
