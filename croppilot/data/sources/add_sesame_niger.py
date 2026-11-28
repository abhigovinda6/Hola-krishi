"""Add sesame and niger from the public DES APY mirror (1997-2014) plus MSP and A2+FL cost for 2025-26.

The mirror is the same file SOURCES.md already cites:
https://raw.githubusercontent.com/dibyendubiswas1998/Crop-Production-Analysis/main/DATA/crop_production.csv

India Data Portal files for 2015-2024 are not in this repo, so these two crops stop at 2014-15.
They are priced from MSP (PIB PRID 2131986), not from a mandi model. Yield method is the district
historical average. Crop codes are appended, so the trained yield model's existing codes do not move.

    python data/sources/add_sesame_niger.py /path/to/crop_production.csv
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from croppilot.config import DATA, MIN_YIELD_SEASONS, MIN_MEAN_AREA_HA, CURRENT_CROP_YEAR
from croppilot.io import ACRE_PER_HA

WEB = ROOT.parent / "croppilot-web"
SOURCE = "DES APY via data.gov.in GitHub mirror dibyendubiswas1998/Crop-Production-Analysis 1997-2014"
MSP_SOURCE = "PIB PRID 2131986 (KMS 2025-26)"
# crop id, DES name, MSP Rs/q, A2+FL cost Rs/q, and the crops.csv tail
CROPS = {
    "sesame": dict(apy="Sesamum", msp=9846, cost=6564, row=[
        "sesame", "Sesame", "ಎಳ್ಳು", "Sesamum", "Kharif", "msp", "", "sesamum", "", "sesame", "1.0",
        "5.5", "8.0", "0", "0", "red;medium_black;shallow_black", "450", "", "", "0-9;0-10;0-11", "",
        "TNAU Crop Production Guide (sesame): rainfall 450-500 mm; do not let water stagnate. pH 5.5-8.0 excludes strongly acid or strongly alkaline fields; the TNAU climate table does not print a pH.",
    ]),
    "niger": dict(apy="Niger seed", msp=9537, cost=6358, row=[
        "niger", "Niger", "ಗುರೆಳ್ಳು", "Niger seed", "Kharif", "msp", "", "nigerseed", "", "niger", "1.0",
        "5.2", "7.3", "0", "0", "red", "650", "", "", "0-9;0-10;0-11", "",
        "ICAR-IIOR niger (Ranganatha, revised 2013): pH 5.2-7.3, not heavy clay or black cotton soils, Karnataka sowing June-July. TNAU Crop Production Guide: rainfall 650-1000 mm.",
    ]),
}

def yields_from(path: Path) -> pd.DataFrame:
    raw = pd.read_csv(path)
    for col in ("State_Name", "District_Name", "Season", "Crop"):
        raw[col] = raw[col].astype(str).str.strip()
    k = raw[raw.State_Name.str.upper().eq("KARNATAKA") & raw.Season.eq("Kharif")].copy()
    districts = set(pd.read_csv(DATA / "districts.csv").district)
    rows = []
    for cid, spec in CROPS.items():
        g = k[k.Crop.eq(spec["apy"]) & k.District_Name.isin(districts) & (k.Area > 0) & (k.Production > 0)]
        for r in g.itertuples(index=False):
            y = r.Production * 10 / r.Area / ACRE_PER_HA
            if not 0.1 <= y <= 40:
                continue
            rows.append(dict(district=r.District_Name, crop=cid, crop_year=int(r.Crop_Year), season="Kharif",
                             area_ha=round(float(r.Area), 2), production_t=round(float(r.Production), 2),
                             yield_q_per_acre=round(float(y), 3), source=SOURCE))
    return pd.DataFrame(rows).drop_duplicates(["district", "season", "crop", "crop_year"])

def append_csv(path: Path, lines: list[str]):
    text = path.read_text()
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text + "".join(line + "\n" for line in lines))

def band(resid):
    q10, q50, q90 = np.quantile(resid, [0.1, 0.5, 0.9])
    return [float(min(q10, 0.0)), float(q50), float(max(q90, 0.0))]

def main():
    if len(sys.argv) != 2:
        sys.exit("usage: add_sesame_niger.py crop_production.csv")
    y = yields_from(Path(sys.argv[1]))
    have = set(pd.read_csv(DATA / "crops.csv").crop)
    if have & set(CROPS):
        sys.exit(f"already present: {have & set(CROPS)}")
    # yields
    y = y.sort_values(["crop", "district", "crop_year"])
    append_csv(DATA / "yields.csv", [
        f"{r.district},{r.crop},{r.crop_year},{r.season},{r.area_ha},{r.production_t},{r.yield_q_per_acre},{r.source}"
        for r in y.itertuples(index=False)])
    # crops, one msp year, one cost row
    import csv, io
    crop_lines = []
    for spec in CROPS.values():
        buf = io.StringIO(); csv.writer(buf).writerow(spec["row"]); crop_lines.append(buf.getvalue().rstrip("\r\n"))
    append_csv(DATA / "crops.csv", crop_lines)
    msp_key = {"sesame": "sesamum", "niger": "nigerseed"}
    append_csv(DATA / "msp.csv", [f"{msp_key[cid]},{CURRENT_CROP_YEAR},{spec['msp']},{MSP_SOURCE}" for cid, spec in CROPS.items()])
    append_csv(DATA / "costs.csv", [
        f"{cid},{spec['cost']},\"A2+FL, all-India projected\",KMS 2025-26,{MSP_SOURCE},All-India; no Karnataka cost is published"
        for cid, spec in CROPS.items()])
    # coverage + history for the bundles
    cov_lines, hist, last, last_year, bands = [], {}, {}, {}, {}
    included = 0
    for cid, g0 in y.groupby("crop"):
        means = g0.groupby("district").yield_q_per_acre.mean()
        resid = np.log(g0.yield_q_per_acre / g0.district.map(means))
        bands[f"{cid}|Kharif"] = band(resid.dropna())
        for district, g in g0.groupby("district"):
            n, area = len(g), float(g.area_ha.mean())
            reasons = []
            if n < MIN_YIELD_SEASONS: reasons.append(f"only {n} yield seasons (<{MIN_YIELD_SEASONS})")
            if area < MIN_MEAN_AREA_HA: reasons.append(f"mean area {area:.0f} ha (<{MIN_MEAN_AREA_HA})")
            ok = not reasons
            if ok:
                included += 1
                key = f"{district}|Kharif|{cid}"
                hist[key] = float(g.yield_q_per_acre.mean())
                last_row = g.sort_values("crop_year").iloc[-1]
                last[key] = float(last_row.yield_q_per_acre)
                last_year[key] = int(last_row.crop_year)
            cov_lines.append(",".join([
                district, "Kharif", cid, str(n), str(int(g.crop_year.min())), str(int(g.crop_year.max())),
                str(round(area)), "0", "msp", "True" if ok else "False", "; ".join(reasons)]))
    append_csv(DATA / "coverage.csv", cov_lines)
    for name in ("yields", "crops", "msp", "costs", "coverage"):
        (WEB / "data" / "csv" / f"{name}.csv").write_bytes((DATA / f"{name}.csv").read_bytes())
    # engine.json and metrics.json: append keys, do not refit the model
    eng_path = WEB / "data" / "engine.json"
    eng = json.loads(eng_path.read_text())
    from croppilot.config import load_crops
    crops = load_crops()
    def none_nan(v):
        if isinstance(v, float) and np.isnan(v): return None
        if isinstance(v, dict): return {k: none_nan(x) for k, x in v.items()}
        if isinstance(v, list): return [none_nan(x) for x in v]
        return v
    def pack(a):
        return none_nan({k: a[k] for k in
                ["label", "label_kn", "seasons", "ph_min", "ph_max", "legume", "repeat_ok",
                 "kharif_rainfed_soils", "kharif_min_rain_mm", "rabi_rainfed_soils", "rabi_min_irrigation",
                 "msp_key", "rule_sources"]})
    for cid in CROPS:
        eng["crops"][cid] = pack(crops[cid])
        eng["crop_code"][cid] = list(crops).index(cid)
        eng["costs"][cid] = CROPS[cid]["cost"]
        eng["msp"]["sesamum" if cid == "sesame" else "nigerseed"] = CROPS[cid]["msp"]
        eng["meta"]["yield_method"][f"{cid}|Kharif"] = "base_hist_mean"
        eng["meta"]["yield_band_log"][f"{cid}|Kharif"] = bands[f"{cid}|Kharif"]
        eng["meta"]["price_method_used"][f"{cid}|Kharif"] = "base_msp"
    eng["meta"]["hist_mean_yield"].update(hist)
    eng["meta"]["last_yield"].update(last)
    eng["meta"]["last_yield_year"].update(last_year)
    cov = pd.read_csv(DATA / "coverage.csv")
    new = cov[cov.crop.isin(CROPS)]
    eng["coverage"] = [r for r in eng["coverage"] if r["crop"] not in CROPS]
    eng["coverage"] += new[["district", "season", "crop", "included", "exclusion_reason", "price_basis", "yield_seasons"]].fillna("").to_dict("records")
    for r in eng["coverage"]:
        if r["crop"] in CROPS:
            r["included"] = bool(r["included"])
            r["yield_seasons"] = int(r["yield_seasons"])
    eng_path.write_text(json.dumps(eng, ensure_ascii=False))
    meta_path = ROOT / "models" / "metrics.json"
    meta = json.loads(meta_path.read_text())
    meta["yield_method"].update({f"{c}|Kharif": "base_hist_mean" for c in CROPS})
    meta["yield_band_log"].update(bands)
    meta["price_method_used"].update({f"{c}|Kharif": "base_msp" for c in CROPS})
    meta["hist_mean_yield"].update(hist)
    meta["last_yield"].update(last)
    meta["last_yield_year"].update(last_year)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    print(f"yield rows {len(y)}; included district-crops {included}")
    print("bands", {k: [round(v, 3) for v in vs] for k, vs in bands.items()})

if __name__ == "__main__":
    main()
