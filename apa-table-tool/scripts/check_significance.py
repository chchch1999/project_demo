#!/usr/bin/env python3
"""Bold/shading check: for each coefficient cell, bold + grey fill must be present iff the exact (unrounded)
p-value is below .05 (intercept rows are never marked). Also lists p-values in [.0495, .0505); these are
printed with 4 or more decimals so that none shows as ".050".
Usage: python3 scripts/check_significance.py config.json doc.docx"""
import os, sys
from docx import Document
from docx.oxml.ns import qn

TT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg_path, docx_path = sys.argv[1], sys.argv[2]
src = open(os.path.join(TT, "scripts/verify_tables.py"), encoding="utf-8").read()
src = src.split("doc = Document(docx_path)")[0]
g = {"__name__": "v"}
sys.argv = ["x", cfg_path, docx_path]
exec(compile(src, "verify_tables.py", "exec"), g)
cfg, load, rows_of, rnd = g["cfg"], g["load"], g["rows_of"], g["rnd"]


def fmt_of(tc):
    shd = tc.find(qn("w:tcPr") + "/" + qn("w:shd")) if tc.find(qn("w:tcPr")) is not None else None
    fill = shd.get(qn("w:fill")) if shd is not None else None
    grey = fill not in (None, "auto", "FFFFFF", "ffffff")
    runs = [r for r in tc.iter(qn("w:r")) if "".join(t.text or "" for t in r.iter(qn("w:t"))).strip()]
    bold = bool(runs) and all(r.find(qn("w:rPr") + "/" + qn("w:b")) is not None and
                              r.find(qn("w:rPr") + "/" + qn("w:b")).get(qn("w:val")) not in ("0", "false") for r in runs)
    anybold = any(r.find(qn("w:rPr") + "/" + qn("w:b")) is not None and
                  r.find(qn("w:rPr") + "/" + qn("w:b")).get(qn("w:val")) not in ("0", "false") for r in runs)
    return grey, bold, anybold


doc = Document(docx_path)
bad, checked, edge = [], 0, []
for ti, (t, tbl) in enumerate(zip(cfg["tables"], doc.tables), start=cfg.get("startNumber", 1)):
    if t["type"] != "regression":
        continue
    ms = [load(s["file"], s.get("parser", "glmmtmb"))[s.get("index", 0)] for s in t["sources"]]
    rows = [r for r in rows_of(t["rows"])]
    trs = tbl.rows[2:]                       # skip the two header rows
    for r, tr in zip(rows, trs):
        if "group" in r or "subgroup" in r:
            continue
        tcs = [tc for tc in tr._tr.tc_lst][1:]
        for mi, m in enumerate(ms):
            c = m["coef"].get(r["key"])
            cells = tcs[mi * 4:(mi + 1) * 4]
            if c is None or len(cells) < 4:
                continue
            want = c["p"] < cfg.get("alpha", 0.05) and r["key"] != "(Intercept)"
            if 0.0495 <= c["p"] < 0.0505:
                edge.append(f"T{ti} {r['label']} col {mi + 1}: p = {c['p']}")
            for cell in cells:
                checked += 1
                grey, bold, anybold = fmt_of(cell)
                if (grey, bold) != (want, want) and not (not want and not grey and not anybold):
                    bad.append(f"T{ti} {r['label']} col {mi + 1}: p = {c['p']:.4f}, want {'marked' if want else 'plain'}, "
                               f"found grey={grey} bold={bold}")
                    break
print(f"{os.path.basename(docx_path)}: {checked} cells, {len(bad)} formatting problems")
for b in bad[:40]:
    print("   ", b)
for e in edge:
    print("    p near .05:", e)
