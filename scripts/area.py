"""區域規則：排除路段，並限都市計畫的住宅區。

住商的頁面通常只寫路名，查不到確切門牌，所以拿同一條路上同樓高的所有門牌來比：
全部在住宅區才算通過，全部不是才排除，有的是有的不是就標「分區待確認」留在網頁上。
規則檔或分區資料讀不到、格式不對，一律丟 RuleError，不能當成沒有規則。
"""
import collections, gzip, json, re, unicodedata

OK, UNSURE, OUT = "ok", "unsure", "excluded"


class RuleError(Exception):
    """規則沒辦法套用。"""


def load(root):
    try:
        rules = json.loads((root / "area_rules.json").read_text("utf-8"))
        data = json.loads(gzip.decompress((root / "zoning" / "points.json.gz").read_bytes()))
        block = rules["exclude_block"]
        lists = [rules[k] for k in ("exclude_roads", "residential", "undecided", "public")] + [block["roads"]]
        if not all(isinstance(v, list) and v and all(isinstance(s, str) and s for s in v) for v in lists):
            raise ValueError("清單是空的或格式不對")
        if not isinstance(block["label"], str) or not set(block["edges"].values()) <= {"odd", "even"}:
            raise ValueError("exclude_block 格式不對")
        doors = sum(len(v) for v in data["roads"].values())
        if doors < 30000 or any(not 0 <= r[3] < len(data["zones"]) for v in data["roads"].values() for r in v):
            raise ValueError(f"分區資料不完整（{doors} 個門牌）")
    except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
        raise RuleError(f"{type(e).__name__}: {e}") from e
    return Area(rules, data)


class Area:
    def __init__(self, rules, data):
        self.rules, self.zones, self.roads = rules, data["zones"], data["roads"]

    def kind(self, zone):
        r = self.rules
        if any(s in zone for s in r["undecided"]): return "?"
        if any(s in zone for s in r["residential"]): return "住"
        # 市場、學校這類公共設施不是住家，比對時先不看
        return "公" if any(s in zone for s in r["public"]) and "商業" not in zone else "非"

    def named(self, x):
        """點名排除的路段和街廓。回傳 (狀態, 原因) 或 None。"""
        road, where = x["road"] or "", f"{x['road'] or ''} {x['name']}"
        for r in self.rules["exclude_roads"]:
            if r in where: return OUT, "排除路段"
        b = self.rules["exclude_block"]
        if x["district"] != "中山區": return None
        if any(r in where for r in b["roads"]): return OUT, "排除街廓"
        for r, side in b["edges"].items():
            if r in road:
                no = self.number(x)
                n = no and re.match(r"\d+", no[0] or no[1])
                if not n: return UNSURE, "在排除街廓的邊界上，沒寫門牌"
                if (int(n[0]) % 2 == 1) == (side == "odd"): return OUT, "排除街廓"
        return None

    def number(self, x):
        """名稱裡有寫門牌或巷號時取出來：（巷, 號），沒寫的部分是空字串。"""
        s = unicodedata.normalize("NFKC", x["name"])
        m = re.search(re.escape(x["road"] or "\0") + r"(?:(\d+)巷)?(?:(\d+(?:之\d+)?)號)?", s)
        return (m[1] or "", m[2] or "") if m and (m[1] or m[2]) else None

    def zoning(self, x):
        rows, no, how = self.roads.get(f"{x['district']}|{x['road']}", []), self.number(x), None
        if not rows: return UNSURE, "路段沒寫或查不到"
        if no and no[1]: rows, how = [r for r in rows if r[0] == no[0] and r[1] == no[1]], "門牌"
        elif no: rows = [r for r in rows if r[0] == no[0]]
        if how != "門牌": rows = [r for r in rows if r[2] == x["floors"]]
        if not rows: return UNSURE, "比對不到同樓高的門牌"
        kinds = collections.Counter(self.kind(self.zones[r[3]]) for r in rows)
        if len(kinds) > 1: kinds.pop("公", None)
        n, home = sum(kinds.values()), kinds["住"]
        same = "依門牌查" if how else f"同路段 {x['floors']} 層樓的門牌 {n} 個"
        if home == n: return OK, same if how else f"{same}都在住宅區"
        if not home and not kinds["?"]: return OUT, f"非住宅區（{same}{'' if how else '都不是'}）"
        return UNSURE, f"{same}，{home * 100 // n}% 在住宅區" if not how else "特定專用區，用途要再查"

    def judge(self, items):
        """回傳 (留下的, 排除的)。留下的會多一個 area 欄位：status 是 ok 或 unsure，why 是依據。"""
        keep, out, banned = [], [], set()
        named = [(x, self.named(x)) for x in items]
        community = lambda x: (x["district"], x["name"].split("，")[0], x["floors"])
        for x, r in named:
            if r and r[0] == OUT and "，" in x["name"]: banned.add(community(x))
        for x, r in named:
            if not r and not x["road"] and community(x) in banned: r = OUT, "排除路段"      # 沒寫路段，但同社區的另一筆有寫
            z = self.zoning(x)
            status, why = r if r and r[0] == OUT else z if z[0] == OUT or not r else r
            if status == OUT: out.append({**{k: x[k] for k in ("id", "url", "name", "district", "price")}, "why": why})
            else: keep.append({**x, "area": {"status": status, "why": why}})
        return keep, out
