import gzip, io, json, struct, zipfile, urllib.request, collections
import update as u
BOX = (299500, 2769500, 309500, 2776800)
out = {}
for name, rid in (("main", "10196e7d-2460-4b8a-b1d2-84001d09d7a4"), ("detail", "0cb6e68a-87c1-4846-b766-bcde3ebe179c")):
    url = f"https://data.taipei/api/dataset/3bab0a01-7936-4218-8cb5-f74dfcb43dda/resource/{rid}/download"
    b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": u.UA}), timeout=120).read()
    z = zipfile.ZipFile(io.BytesIO(b))
    shp = max((i for i in z.infolist() if i.filename.lower().endswith(".shp")), key=lambda i: i.file_size)
    d = z.read(z.namelist()[[i.filename for i in z.infolist()].index(shp.filename[:-3]+"dbf")])
    cnt, hl, rl = struct.unpack("<IHH", d[4:12]); f=[]; o=32
    while d[o] != 13: f.append((d[o:o+11].split(b"\0")[0].decode("big5","replace"), d[o+16])); o += 32
    print(name, [x[0] for x in f], cnt)
    s, p, rows, k = z.read(shp), 100, [], 0
    while p < len(s):
        n, ln = struct.unpack(">2i", s[p:p+8]); c = s[p+8:p+8+ln*2]; p += 8 + ln*2
        r = d[hl+k*rl+1:hl+(k+1)*rl]; k += 1
        if struct.unpack("<i", c[:4])[0] != 5: continue
        bb = struct.unpack("<4d", c[4:36])
        if bb[2] < BOX[0] or bb[0] > BOX[2] or bb[3] < BOX[1] or bb[1] > BOX[3]: continue
        a, o = [], 0
        for _, w in f: a.append(r[o:o+w].decode("big5","replace").strip()); o += w
        np, npt = struct.unpack("<2i", c[36:44]); st = list(struct.unpack(f"<{np}i", c[44:44+4*np])) + [npt]
        xy = struct.unpack(f"<{npt*2}d", c[44+4*np:44+4*np+16*npt])
        rows.append([a, [[[round(xy[2*i],1), round(xy[2*i+1],1)] for i in range(st[j], st[j+1])] for j in range(np)]])
    out[name] = {"fields": [x[0] for x in f], "rows": rows}; print(name, len(rows))
open("data/zraw.json.gz", "wb").write(gzip.compress(json.dumps(out, ensure_ascii=False).encode()))
