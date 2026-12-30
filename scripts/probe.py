import csv, gzip, io, urllib.request, collections
import update as u
url = "https://data.taipei/api/dataset/b7c8e724-1e98-45ee-a0bd-f3840623ed97/resource/ce76ca0c-7f94-4935-ab47-1d2a41ca2abb/download"
r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": u.UA}), timeout=180); b = r.read()
print(r.headers.get("content-disposition"), len(b), b[:60])
for enc in ("utf-8-sig", "big5", "cp950"):
    try: t = b.decode(enc); print(enc); break
    except UnicodeDecodeError as e: print(e)
rows = list(csv.reader(io.StringIO(t))); print(rows[:4], len(rows))
print(collections.Counter(x[1] for x in rows).most_common(15))
open("data/addr.csv.gz", "wb").write(gzip.compress(t.encode()))
