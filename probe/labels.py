"""Read the list page's own URL builder from its public script files."""
import re, sys; sys.path.insert(0, "scripts")
import update as u
u.DELAY = 0.5
h = u.Http()
l = h.get(u.HB + "/buyhouse/" + u.urllib.parse.quote("台北市") + "/103")
for f in sorted(set(re.findall(r'(/_nuxt/[\w./-]+\.js)', l))):
    t = h.get(u.HB + f)
    hits = [m.start() for m in re.finditer(r'-type|-sort|-pattern|-area\b', t)]
    if "buyhouse" in t and hits:
        a, b = max(0, hits[0] - 2500), hits[-1] + 1500
        print("\nFILE", f, len(t), len(hits)); print(t[a:min(b, a + 9000)])
