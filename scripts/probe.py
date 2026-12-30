import re, sys, io, struct, zipfile, urllib.request, traceback
import update as u
def mask(s): return re.sub(r"(?<=\d\d\d)\d", "#", s)
try:
    h = u.Http()
    for sn in ("WS86763", "WS85957"):
        p = h.get(f"{u.HB}/detail/?sn={sn}")
        print(sn, len(p))
        for m in list(re.finditer(r"(?i)latitude|longitude|\blat\b|\blng\b|\blon\b|121\.[45]\d+|25\.0\d+|maps", p))[:25]:
            print("  ", mask(p[max(0, m.start()-50):m.end()+40].replace("\n", " ")))
except Exception: traceback.print_exc()
def dbf(b, n=4):
    cnt, hl, rl = struct.unpack("<IHH", b[4:12]); f=[]; o=32
    while b[o] != 13:
        f.append((b[o:o+11].split(b"\0")[0].decode("ascii","replace"), chr(b[o+11]), b[o+16])); o += 32
    return cnt, hl, rl, f
for name, rid in (("主計", "10196e7d-2460-4b8a-b1d2-84001d09d7a4"), ("細計", "0cb6e68a-87c1-4846-b766-bcde3ebe179c")):
    try:
        url = f"https://data.taipei/api/dataset/3bab0a01-7936-4218-8cb5-f74dfcb43dda/resource/{rid}/download"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": u.UA}), timeout=120) as r: b = r.read(); print(name, r.headers.get("content-type"), r.headers.get("content-disposition"), len(b))
        z = zipfile.ZipFile(io.BytesIO(b))
        for i in z.infolist(): print("  ", i.filename.encode("cp437","replace").decode("big5","replace") if not i.flag_bits & 0x800 else i.filename, i.file_size)
        for i in z.namelist():
            if i.lower().endswith(".prj"): print(z.read(i)[:400])
            if i.lower().endswith(".cpg"): print(z.read(i))
            if i.lower().endswith(".shp"): d=z.read(i)[:100]; print("shape type", struct.unpack("<i", d[32:36]), struct.unpack("<4d", d[36:68]))
            if i.lower().endswith(".dbf"):
                d = z.read(i); cnt, hl, rl, f = dbf(d); print(cnt, f)
                for enc in ("utf-8", "big5"):
                    try:
                        for k in range(3): print(enc, d[hl+k*rl:hl+(k+1)*rl].decode(enc).split())
                        break
                    except UnicodeDecodeError: pass
    except Exception: traceback.print_exc()
