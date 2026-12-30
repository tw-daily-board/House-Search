#!/usr/bin/env python3
"""每天更新 data/listings.json。只用標準函式庫。

原則：讀取失敗要大聲。任何一個來源讀不完整，就保留舊資料、在 JSON 裡標成失敗，
並以非 0 結束，讓 GitHub Actions 顯示紅燈。未知的值一律是 null，不當成符合。
"""
import argparse, datetime as dt, html, json, math, pathlib, re, sys, time
import urllib.error, urllib.parse, urllib.request, urllib.robotparser

import area

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config.json").read_text("utf-8"))
DATA = ROOT / "data" / "listings.json"
CACHE = ROOT / "data" / "cache.json"      # details：開過的內頁；seen：每筆刊登第一次出現的日期
TPE = dt.timezone(dt.timedelta(hours=8))
UA = "house-search/1.0 (personal daily reader; low volume)"
HB = "https://www.hbhousing.com.tw"
DELAY = 4.0              # 2026-12-28 實測：間隔 2 秒連讀 224 次會被 HTTP 420 限流
PAGE_SIZE = 10
MAX_PAGES = 60           # 每區上限，超過就當成網站改版，直接失敗
NON_HOME = re.compile(r"車位|店面|土地|廠房|辦公|套房")


class SourceError(Exception):
    """這個來源今天的結果不能信。"""


# ---------- 讀取 ----------
class Http:
    def __init__(self):
        self.robots, self.count = {}, 0

    def allowed(self, url):
        host = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(url))
        if host not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            rp.parse(self._raw(host + "/robots.txt").splitlines())
            self.robots[host] = rp
        return self.robots[host].can_fetch(UA, url)

    def _raw(self, url):
        time.sleep(DELAY)
        self.count += 1
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read().decode("utf-8", "replace")

    def get(self, url, missing_ok=False):
        if not self.allowed(url):
            raise SourceError("robots.txt 不允許讀取")
        for attempt in (1, 2):
            try:
                return self._raw(url)
            except urllib.error.HTTPError as e:
                if missing_ok and e.code in (404, 410):
                    return None
                # 403/420/429 是網站拒絕，不重試也不繞路
                if e.code in (403, 420, 429) or attempt == 2:
                    raise SourceError(f"網站回應 HTTP {e.code}")
            except OSError as e:
                if attempt == 2:
                    raise SourceError(f"連線失敗：{type(e).__name__}")
            time.sleep(10)


# ---------- 解析 ----------
def text(fragment):
    s = re.sub(r"<!--.*?-->|<svg.*?</svg>|<script.*?</script>|<style.*?</style>", " ", fragment, flags=re.S)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\u200b", "")
    return re.sub(r"\s+", " ", s).strip()


def num(s):
    m = re.search(r"\d[\d,]*(?:\.\d+)?", s or "")
    return float(m.group().replace(",", "")) if m else None


def whole(x):
    return int(x) if x is not None and float(x).is_integer() else x


def parse_total(page):
    m = re.search(r"共找到\s*([\d,]+)\s*筆", text(page))
    return int(m.group(1).replace(",", "")) if m else None


def parse_floor(s):
    m = re.search(r"(-?B?\d+)\s*(?:樓|F)?\s*/\s*(\d+)\s*(?:樓|F)", s or "")
    if not m:
        return None, None
    f = m.group(1)
    return (-int(f.strip("-B")) if f[0] in "-B" else int(f)), int(m.group(2))


def parse_cards(page):
    """列表頁的每張卡片。缺欄位留 None，由呼叫端決定要不要開內頁確認。"""
    marks = list(re.finditer(r'<h\d[^>]*>\s*<a href="/detail/?\?sn=([A-Z]+\d+)"[^>]*>(.*?)</a>', page, re.S))
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(page)
        frag = page[m.start():end]
        t = text(frag)
        spec = re.search(r"([^\s|]+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|\s*建坪\s*\|\s*([\d.,]+)坪", t)
        struck = re.search(r"line-through[^>]*>\s*([\d,]+)\s*萬", frag)
        now = re.search(r'text-error[^>]*>(.*?)萬', frag, re.S)
        addr = re.search(r"台北市(\S+?區)(\S+)", t)
        mrt = re.search(r"距離\s*捷運-(\S+)\s*約\s*([\d,]+)\s*公尺", t)
        rooms = re.search(r"(\d+)房", spec.group(2)) if spec else None
        floor, floors = parse_floor(spec.group(4)) if spec else (None, None)
        out.append({
            "sn": m.group(1), "title": text(m.group(2)),
            "type": spec.group(1) if spec else None,
            "rooms": int(rooms.group(1)) if rooms else None,
            "layout": spec.group(2).replace("(室)", "") if spec else None,
            "age": num(spec.group(3)) if spec else None,
            "floor": floor, "floors": floors,
            "registered": num(spec.group(5)) if spec else None,
            "district": addr.group(1) if addr else None, "road": addr.group(2) if addr else None,
            "price": whole(num(text(now.group(1)))) if now else None,
            "listed_price": whole(num(struck.group(1))) if struck else None,
            "station": mrt.group(1) if mrt else None,
            "meters": int(mrt.group(2).replace(",", "")) if mrt else None,
        })
    return out


def parse_detail(page):
    labels = list(re.finditer(r'<span class="text-neutral-dark w-\d+"[^>]*>(.*?)</span>', page, re.S))
    f = {}
    for i, m in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else m.end() + 1500
        frag = page[m.end():end]
        close = frag.find("</div></div>")
        f.setdefault(text(m.group(1)), text(frag[:close if close > 0 else None]))
    return f


# ---------- 規則 ----------
def walk_minutes(station, meters, cfg=CFG):
    """只認已通車的站；站名不認得就當未知。"""
    if station not in cfg["open_stations"] or not meters:
        return None
    return math.ceil(meters / cfg["meters_per_min"])


def verdict(x, cfg=CFG):
    """回傳 (符合?, 不符合原因)。距離未知可以留下，但會標示；其他必要條件未知就不收。"""
    main_aux = None if x["main"] is None else round(x["main"] + (x["aux"] or 0), 2)
    if x["price"] is None or x["price"] > cfg["max_price"]: return False, "總價"
    if x["rooms"] is None or x["rooms"] < cfg["min_rooms"]: return False, "房數"
    if x["floor"] is None or not x["floors"]: return False, "樓層不明"
    if cfg["exclude_top_floor"] and x["floor"] >= x["floors"]: return False, "頂樓"
    if x["floor"] < 1: return False, "地下室"
    if main_aux is None: return False, "坪數不明"
    if main_aux < cfg["min_main_aux"]: return False, "坪數"
    if x["walk_min"] is not None and x["walk_min"] > cfg["max_walk_min"]: return False, "捷運太遠"
    return True, None


def merge_duplicates(items):
    """同一間房常有多家加盟店刊登：同路段、樓層、室內坪數（到 0.1 坪）相同就合併，留最低價。"""
    groups = {}
    for x in items:
        groups.setdefault((x["district"], x["road"], x["floor"], x["floors"], round(x["main"] + (x["aux"] or 0), 1)), []).append(x)
    out = []
    for g in groups.values():
        g.sort(key=lambda x: (x["price"], x["id"]))
        # 任何一家刊登過就不算新：沿用最早看到的那筆
        g[0]["first_seen"], g[0]["baseline"] = min((y["first_seen"], not y["baseline"]) for y in g)
        g[0]["baseline"] = not g[0]["baseline"]
        g[0]["also"] = [{"id": y["id"], "url": y["url"], "price": y["price"]} for y in g[1:]]
        out.append(g[0])
    return out


# ---------- 住商 ----------
def hb_list(http, zipc):
    # 住宅＋住商，建坪門檻先用主+附的下限粗篩（建坪一定不小於主+附），細節看內頁
    base = (f"{HB}/buyhouse/{urllib.parse.quote('台北市')}/{zipc}/0-{CFG['max_price']}-price/apartment-houseoffice-type"
            f"/area-{CFG['min_main_aux']}-up-area/{CFG['min_rooms']}_up_room-pattern")
    first = http.get(base)
    total = parse_total(first)
    if not total:
        raise SourceError(f"{zipc} 列表讀不到總筆數，網站可能改版")
    pages = math.ceil(total / PAGE_SIZE)
    if pages > MAX_PAGES:
        raise SourceError(f"{zipc} 有 {total} 筆，超過 {MAX_PAGES} 頁上限，篩選可能失效")
    cards = {}
    for n in range(1, pages + 1):
        got = parse_cards(first if n == 1 else http.get(f"{base}/{n}-page"))
        if not got and n < pages:
            raise SourceError(f"{zipc} 第 {n}/{pages} 頁是空的，列表不完整")
        for c in got:
            c["district"] = c["district"] or CFG["districts"][zipc]      # 有的卡片沒寫地址，區別以查詢條件為準
            cards[c["sn"]] = c
    # 網站寫的總筆數會比實際列出的多幾筆（2026-12-28 實測 74 對 69，換三種排序都一樣），差太多才算失敗
    if len(cards) < total * 0.85:
        raise SourceError(f"{zipc} 列表只讀到 {len(cards)}/{total} 筆")
    return list(cards.values()), total


def hb_detail(http, sn):
    url = f"{HB}/detail/?sn={sn}"
    page = http.get(url, missing_ok=True)
    if page is None:
        return None
    f = parse_detail(page)
    a, b = page.find('id="feature"'), page.find('id="life"')
    m = re.search(r'"latitude":([\d.]+),"longitude":([\d.]+)', page)
    f["_pos"] = (float(m[1]), float(m[2])) if m else None      # 只拿來查分區，不存檔也不印出來
    f["_feature"] = text(page[a:b if b > a else a + 20000]) if a >= 0 else ""
    return f if "主建物" in f else None


def dash(s):
    return None if not s or re.fullmatch(r"[-\s坪]*|[(（]?空白[)）]?", s) else s


def mentions_lift(s):
    """文案提到電梯，而且不是「無電梯」「可增設電梯」這類。"""
    return "電梯" in s and not re.search(r"(無|沒|免|增設|加裝|增建|規劃|預留).{0,4}電梯", s)


def hb_record(card, f):
    fee, feature = num(f.get("管理費")), f.get("_feature", "")
    community = re.sub(r"\s*\(含周邊區域\)", "", dash(f.get("社區")) or "")
    parking, extra = dash(f.get("車位")), dash(f.get("加蓋格局"))
    road = card["road"] or "路段沒寫"
    notes = [f"含加蓋 {extra.strip('/ ')}" if extra else None,
             "沒寫廳數，衛浴和房間一樣多，可能隔成套房" if re.search(r"--廳", card["layout"] or "") and f"{card['rooms']}衛" in card["layout"] else None,
             f"車位：{parking}，問清楚是否含在總價" if parking and parking != "無" else None]
    return {
        "id": "hb:" + card["sn"], "source": "hb", "url": f"{HB}/detail/?sn={card['sn']}",
        "name": f"{road}{card['type']}" if not community else community if road in community else f"{community}，{road}",
        "district": card["district"], "road": card["road"], "type": card["type"],
        "layout": re.sub(r"--[廳衛]", "", card["layout"] or "") or None, "rooms": card["rooms"],
        "main": num(f.get("主建物")), "aux": num(f.get("附屬建物")), "common": num(f.get("公共設施")),
        "registered": num(f.get("建坪")) or card["registered"],
        "price": card["price"], "listed_price": card["listed_price"],
        "floor": card["floor"], "floors": card["floors"], "age": card["age"],
        "elevator": True if mentions_lift(card["title"] + feature) else None, "use": dash(f.get("法定用途")),
        "station": card["station"], "meters": card["meters"],
        "walk_min": walk_minutes(card["station"], card["meters"]),
        "fee": whole(fee) if fee else None,
        "leasehold": True if "地上權" in card["title"] + feature else None,
        "note": "；".join(filter(None, notes)) or None,
    }


DETAIL_KEYS = ("name", "main", "aux", "common", "elevator", "use", "fee", "leasehold", "note", "spot", "detail_at")


def same_home(c):
    """同路段、樓層、建坪、屋齡都相同的刊登當成同一間房。"""
    return c["district"], c["road"], c["floor"], c["floors"], c["registered"], c["age"]


def precheck(c):
    """只看列表卡片就能排除的先排除，少開內頁。"""
    if c["type"] is None or NON_HOME.search(c["type"]): return "非住宅類型"
    if c["price"] is None or c["price"] > CFG["max_price"]: return "總價"
    if c["rooms"] is None or c["rooms"] < CFG["min_rooms"]: return "房數"
    if c["floor"] is None: return "樓層不明"
    if c["floor"] >= c["floors"]: return "頂樓"
    if (c["registered"] or 0) < CFG["min_main_aux"]: return "坪數"
    if (walk_minutes(c["station"], c["meters"]) or 0) > CFG["max_walk_min"]: return "捷運太遠"


def read_hb(http, cache, today, rules):
    """回傳 (今天在架且符合條件的物件, 統計)。區域規則在 run() 才套用。

    價格和樓層來自列表，每天都讀；內頁 14 天內開過就用 cache，同一間房的另一家刊登直接沿用內頁資料。
    每天最多開 details_per_day 個內頁，沒輪到的記在 pending，網頁會寫出來。
    """
    details, seen, cards = cache.setdefault("details", {}), cache.setdefault("seen", {}), []
    stats = {"site_total": 0, "listed": 0, "opened": 0, "pending": 0, "rejected": {}}
    for z in CFG["districts"]:
        c, total = hb_list(http, z)
        stats["site_total"] += total
        stats["listed"] += len(c)
        cards += c
    if not any(c["price"] and c["registered"] for c in cards):
        raise SourceError("卡片解析不出價格和坪數，網站可能改版")
    first_ever, live = not any(k.startswith("hb:") for k in seen), {"hb:" + c["sn"] for c in cards}
    for i in live: seen.setdefault(i, [str(today), first_ever])
    for store in (seen, details):
        for k in [k for k in store if k.startswith("hb:") and k not in live]: del store[k]

    def reject(why): stats["rejected"][why] = stats["rejected"].get(why, 0) + 1
    fresh_after, out, unreadable, by_home = str(today - dt.timedelta(days=14)), [], 0, {}
    todo = []
    for c in cards:
        why = precheck(c)
        if why: reject(why); continue
        prev = details.get("hb:" + c["sn"])
        if prev and prev["detail_at"] >= fresh_after: by_home.setdefault(same_home(c), prev)
        todo.append(c)
    todo.sort(key=lambda c: (seen["hb:" + c["sn"]][0], c["price"]), reverse=True)      # 新刊登優先開
    for c in todo:
        i = "hb:" + c["sn"]
        prev = details.get(i)
        if prev and prev["detail_at"] < fresh_after: prev = None
        twin = by_home.get(same_home(c))
        if prev or twin:
            rec = {**hb_record(c, {}), **{k: (prev or twin).get(k) for k in DETAIL_KEYS}}
        elif stats["opened"] >= CFG["details_per_day"]:
            stats["pending"] += 1
            continue
        else:
            f = hb_detail(http, c["sn"])
            stats["opened"] += 1
            if f is None:
                unreadable += 1; reject("內頁讀不到"); continue
            rec = {**hb_record(c, f), "detail_at": str(today)}
            # 路名就分得出來的不用看位置
            rec["spot"] = rules.spot(rec, f["_pos"]) if rules.by_road(rec)[0] == area.UNSURE else None
            by_home[same_home(c)] = rec
        details[i] = dict(rec)
        rec["first_seen"], rec["baseline"] = seen[i]
        ok, why = verdict(rec)
        if ok: out.append(rec)
        else: reject(why)
    if stats["opened"] >= 5 and unreadable > stats["opened"] * 0.2:
        raise SourceError(f"{unreadable}/{stats['opened']} 個內頁讀不到主建物，網站可能改版")
    stats["seen"] = live
    return merge_duplicates(out), stats


READERS = {"hb": read_hb}


# ---------- 合併每日結果 ----------
def reconcile(old_items, fresh, seen, today, excluded=()):
    """比對昨天和今天：標出新上架、變價、下架。被區域規則排除的直接拿掉，不算下架。"""
    day, old, out = str(today), {x["id"]: x for x in old_items}, []
    for x in fresh:
        # 同一間房換成另一家刊登最便宜時，沿用原本的紀錄，不算新上架
        ids = [x["id"]] + [a["id"] for a in x.get("also", [])]
        p = next((old.pop(i) for i in ids if i in old), None)
        x = {**x, "status": "active", "last_seen": day}
        if p:
            x["first_seen"], x["baseline"] = p["first_seen"], p.get("baseline", False)
            hist = list(p.get("prices", []))
            if hist and hist[-1][1] != x["price"]: hist.append([day, x["price"]])
            x["prices"] = hist or [[day, x["price"]]]
        else:
            x["prices"] = [[day, x["price"]]]
        out.append(x)
    merged = {a["id"] for x in fresh for a in x.get("also", [])}
    for i, p in old.items():
        if i in merged or i in excluded: continue     # 併到同一間的另一筆了，或被區域規則排除
        if p["status"] != "gone":
            # 還在網站上但不再符合條件，和真的從網站消失，要分開講
            p = {**p, "status": "gone", "gone_on": day, "gone_why": "不再符合條件" if i in seen else "網站上找不到"}
        if p["gone_on"] >= str(today - dt.timedelta(days=CFG["keep_delisted_days"])): out.append(p)
    return out


def run(http, state, cache, now, readers=READERS, root=ROOT):
    today, items, failed, out = now.date(), [], [], []
    try:
        rules_area, state["area_error"] = area.load(root), None
    except area.RuleError as e:
        # 沒有規則就不能更新清單；網頁看到 area_error 會整頁停用，不會照舊顯示
        state["area_error"] = str(e)
        return state, [f"區域規則讀不到，今天沒有更新：{e}"]
    for key, sc in CFG["sources"].items():
        if not sc["enabled"]: continue
        s = state["sources"].get(key, {})
        old = [x for x in state["listings"] if x["source"] == key]
        old_out = [x for x in state.get("excluded", []) if x["id"].startswith(key + ":")]
        s.update(name=sc["name"], last_try=now.isoformat(timespec="minutes"))
        try:
            fresh, stats = readers[key](http, cache, today, rules_area)
            active = sum(x["status"] == "active" for x in old) + len(old_out)      # 區域規則之前的筆數互相比
            if active >= 10 and len(fresh) < active * 0.5:
                raise SourceError(f"符合的物件從 {active} 筆掉到 {len(fresh)} 筆，不合理，先不採用")
            keep, now_out = rules_area.judge(fresh)
            gone = {i for x in fresh for i in [x["id"]] + [a["id"] for a in x.get("also", [])]} - {i for x in keep for i in [x["id"]] + [a["id"] for a in x.get("also", [])]}
            items += reconcile(old, keep, stats.pop("seen"), today, gone)
            out += now_out
            s.update(ok=True, error=None, last_ok=s["last_try"], stats=stats)
        except Exception as e:                        # 任何錯都不能默默蓋掉舊資料
            s.update(ok=False, error=str(e) if isinstance(e, SourceError) else f"程式錯誤 {type(e).__name__}: {e}")
            items += old
            out += old_out
            failed.append(f"{sc['name']}：{s['error']}")
        state["sources"][key] = s
    rules = {k: v for k, v in CFG.items() if k not in ("sources", "open_stations")}
    rules["area"] = {"roads": rules_area.rules["exclude_roads"], "block": rules_area.rules["exclude_block"]["label"], "updated": rules_area.rules["updated"]}
    state.update(listings=sorted(items, key=lambda x: x["id"]), excluded=sorted(out, key=lambda x: (x["why"], x["id"])), rules=rules, updated=now.isoformat(timespec="minutes"))
    return state, failed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只讀不寫，印出統計")
    a = ap.parse_args()
    state = json.loads(DATA.read_text("utf-8")) if DATA.exists() else {"sources": {}, "listings": []}
    cache = json.loads(CACHE.read_text("utf-8")) if CACHE.exists() else {}
    http = Http()
    state, failed = run(http, state, cache, dt.datetime.now(TPE))
    for s in state["sources"].values():
        print(s["name"], "成功" if s["ok"] else "失敗：" + s["error"], json.dumps(s.get("stats"), ensure_ascii=False))
    print("請求數", http.count, "｜在架", sum(x["status"] == "active" for x in state["listings"]),
          "｜分區待確認", sum(x["status"] == "active" and x["area"]["status"] == area.UNSURE for x in state["listings"] if "area" in x), "｜區域排除", len(state.get("excluded", [])))
    if not a.check:
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", "utf-8")
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, sort_keys=True, indent=0) + "\n", "utf-8")
    for f in failed: print(f"::error::{f}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
