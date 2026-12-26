#!/usr/bin/env python3
"""Independent check of a docx built by build_tables.js (separate Python parser; shares only the config).
Usage: python3 scripts/verify_tables.py config.json tables.docx   -> exit 0 = every cell matched."""
import json, os, re, sys
from decimal import Decimal, ROUND_HALF_UP
from docx import Document

cfg_path, docx_path = sys.argv[1], sys.argv[2]
cfg = json.load(open(cfg_path, encoding="utf-8"))
base = os.path.dirname(os.path.abspath(cfg_path))
ALPHA = cfg.get("alpha", 0.05)
N = r"-?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?"


def text(f):
    return re.sub(r"\x1b\[[0-9;]*m|\[\d{1,2}m", "", open(os.path.join(base, f), encoding="utf-8").read())


def pv(s):
    return float(str(s).replace("<", "").strip())


def p_glmm(s):
    out = []
    for ch in re.split(r"(?m)^(?=\s*Family: )", s):
        if "Family:" not in ch:
            continue
        m = {"coef": {}, "fit": {}}
        L = ch.splitlines()
        for i, l in enumerate(L):
            if re.match(r"\s*AIC\s+BIC\s+logLik", l):
                v = next(x for x in L[i + 1:] if x.strip()).split()
                m["fit"].update(AIC=float(v[0]), BIC=float(v[1]), logLik=float(v[2]), dfResid=v[4])
                break
        d = re.search(r"Dispersion (?:parameter|estimate) for \S+ family \([^)]*\):\s*(\S+)", ch)
        if d:
            m["fit"]["dispersion"] = d.group(1)
        sec = ch.split("Conditional model:", 1)[1].split("\n---", 1)[0]
        for l in sec.splitlines():
            r = re.match(rf"^(.+?)\s+({N})\s+({N})\s+({N})\s+(<?\s*{N})", l)
            if r:
                m["coef"][key(r.group(1))] = dict(b=float(r.group(2)), se=float(r.group(3)), z=float(r.group(2)) / float(r.group(3)), p=pv(r.group(5)))
        m["vif"] = {}
        if "Multicollinearity" in ch:
            for l in ch.split("Multicollinearity", 1)[1].splitlines():
                t = l.replace("[", " [ ").replace("]", " ] ").replace(",", " ").split()
                # Term VIF [ lo hi ] adjVIF ...
                if len(t) >= 7 and t[2] == "[" and t[5] == "]":
                    m["vif"][key(t[0])] = (float(t[1]), float(t[6]))
        out.append(m)
    return out


ALIASES = [(re.compile(k), v) for k, v in cfg.get("keyAliases", {}).items()]


def key(k):
    k = k.strip()
    for rx, v in ALIASES:
        if rx.search(k):
            return v
    return k


def p_fixest(s):
    out = []
    for ch in re.split(r"(?m)^(?=\S+ estimation, Dep\. Var\.)", s):
        if not re.match(r"\S+ estimation, Dep\. Var\.", ch):
            continue
        ch = re.split(r"(?m)^\s*Family: ", ch)[0]
        m = {"coef": {}, "fit": {}, "vif": {}}
        m["fit"]["fixest.obs"] = re.search(r"(?m)^Observations:\s*(\S+)", ch).group(1)
        tab = ch.split("Std. Error", 1)[1].split("\n", 1)[1].split("\n---", 1)[0]
        for l in tab.splitlines():
            t = l.split()
            # term may contain spaces? (not here) -> term, est, se, z, p [stars]
            if len(t) >= 5:
                try:
                    vals = [float(x) for x in t[1:4]]
                except ValueError:
                    continue
                m["coef"][key(t[0])] = dict(b=vals[0], se=vals[1], z=vals[0] / vals[1], p=pv(t[5]) if t[4] == "<" else pv(t[4]))
        ll = re.search(r"Log-Likelihood:\s*(\S+)\s+Adj\. Pseudo R2:\s*(\S+)", ch)
        bic = re.search(r"BIC:\s*(\S+)\s+Squared Cor\.:\s*(\S+)", ch)
        m["fit"].update({"fixest.logLik": ll.group(1), "fixest.r2": ll.group(2), "fixest.bic": bic.group(1), "fixest.sqcor": bic.group(2)})
        out.append(m)
    return out


CACHE = {}


def load(f, parser):
    if (f, parser) not in CACHE:
        CACHE[(f, parser)] = {"fixest": p_fixest}.get(parser, p_glmm)(text(f))
    return CACHE[(f, parser)]


def rnd(x, d):
    return str(Decimal(repr(abs(x))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def f(x, d=2):
    s = rnd(x, d)
    return ("-" if x < 0 and float(s) != 0 else "") + s


def fp(p):
    if p < .001:
        return "< .001"
    if rnd(p, 3) != "0.050":
        return rnd(p, 3).lstrip("0")
    d = 4                                   # p that would print as .050: more decimals (same rule as build_tables.js)
    while d < 8 and float(rnd(p, d)) == .05:
        d += 1
    return rnd(p, d).lstrip("0")


def rows_of(spec):
    spec = cfg["rowsets"][spec] if isinstance(spec, str) else spec
    out = []
    for r in spec:
        if isinstance(r, str):
            out += rows_of(r)
        elif r.get("expand") == "interactions":
            for vk, vl in r["vars"]:
                for lk, ll in r["levels"]:
                    out.append({"label": f"{vl} × {ll}", "key": f"{vk}:{r['prefix']}{lk}"})
        else:
            out.append(r)
    return out


def expected(t):
    E = [list(t["columns"])]
    if t["type"] == "regression":
        ms = [load(s["file"], s.get("parser", "glmmtmb"))[s.get("index", 0)] for s in t["sources"]]
        E.append(["Predictor"] + ["Estimate", "SE", "z", "p"] * len(ms))
        for r in rows_of(t["rows"]):
            if "group" in r or "subgroup" in r:
                E.append([r.get("group", r.get("subgroup"))])
                continue
            row = [r["label"]]
            for m in ms:
                c = m["coef"].get(r["key"])
                if c is None:
                    row += ["—"] * 4
                    continue
                d = r.get("digits", 2)
                row += [f(c["b"], d), f(c["se"], d), f(c["z"]), fp(c["p"])]
            E.append(row)
        for fr in t.get("fit", []):
            row = [fr["label"]]
            for m in ms:
                if "text" in fr:
                    row.append(fr["text"])
                    continue
                v = m["fit"].get(fr["stat"], "—")
                if fr.get("apaNoLeadingZero"):
                    v = rnd(float(v), 3).lstrip("0")
                row.append(f"{v:.1f}" if isinstance(v, float) else str(v))
            E.append(row)
    elif t["type"] == "vif":
        E.append(["Term"] + ["VIF", "Adj. VIF"] * len(t["columns"]))
        for b in t["blocks"]:
            ms = [load(b["file"], "glmmtmb")[i] for i in range(len(t["columns"]))]
            E.append([b["group"]])
            for k, lab in b["terms"]:
                E.append([lab] + sum([[rnd(m["vif"][k][0], 2), rnd(m["vif"][k][1], 2)] for m in ms], []))
    return E


def actual(tbl):
    return [[c for c in ("".join(x.text or "" for x in tc.iter() if x.tag.endswith("}t")) for tc in r._tr.tc_lst) if c] for r in tbl.rows]


doc = Document(docx_path)
if len(doc.tables) != len(cfg["tables"]):
    print(f"Table count differs: docx has {len(doc.tables)}, config has {len(cfg['tables'])}")
bad = checked = 0
for i, (t, tbl) in enumerate(zip(cfg["tables"], doc.tables), start=cfg.get("startNumber", 1)):
    E = [[c for c in r if c] for r in expected(t)]
    A = actual(tbl)
    nbad = 0
    if len(E) != len(A):
        print(f"Table {i}: row count expected {len(E)}, found {len(A)}")
        nbad += 1
    for r, (e, a) in enumerate(zip(E, A)):
        checked += len(e)
        if e != a:
            nbad += 1
            print(f"Table {i}, row {r + 1}:\n  expected {e}\n  found    {a}")
    bad += nbad
    print(f"Table {i}: {'OK' if not nbad else str(nbad) + ' problem row(s)'}  ({t['type']}, {len(A)} rows)")
print(f"\nChecked {checked} cells across {len(doc.tables)} tables: {'ALL MATCH' if not bad else str(bad) + ' problem row(s)'}")
sys.exit(1 if bad else 0)
