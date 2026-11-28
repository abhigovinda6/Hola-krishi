"""Add one district from a NASA POWER monthly point CSV, without retraining.

    python data/sources/import_power_district.py VIJAYANAGARA power.csv \
        --hq Hosapete --lat 15.2665 --lon 76.3872 \
        --taluks "Hosapete,Hagaribommanahalli,Harapanahalli,Hoovina Hadagali,Kudligi,Kotturu"

The CSV is the NASA POWER monthly point download (PRECTOTCORR, T2M_MAX, T2M_MIN),
the same file build_data.py reads from data/incoming/weather/. Rain is converted
from mm/day to mm/month the same way as build_data._power.

This does not copy yield rows. If DES still publishes the district on a parent
(YIELD_PARENT in croppilot/config.py), yields and costs stay on that series and
only the weather normals are the new district's. The web bundle (engine.json
normals, rain history, taluks, district_yield_from) is refreshed from the CSVs.
The parity fixture for any moved taluk is recomputed from the Python engine.
"""
import argparse, json, shutil, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from croppilot.config import DATA, YIELD_PARENT, yield_district
from croppilot.features import season_weather
from croppilot.engine import CropPilot

WEB = ROOT.parent / "croppilot-web"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

def power_monthly(path: Path, district: str) -> pd.DataFrame:
    txt = path.read_text().split("-END HEADER-\n")[1]
    df = pd.read_csv(pd.io.common.StringIO(txt)).replace(-999, np.nan)
    rows = []
    for _, r in df.iterrows():
        if str(r.PARAMETER) == "ANN" or int(r.YEAR) < 1990:
            continue
        for i, (m, dd) in enumerate(zip(MONTHS, DAYS), 1):
            if m not in df.columns:
                break
            rows.append(dict(district=district, year=int(r.YEAR), month=i, param=r.PARAMETER,
                             value=r[m] * dd if r.PARAMETER == "PRECTOTCORR" else r[m]))
    w = (pd.DataFrame(rows).pivot_table(index=["district", "year", "month"], columns="param", values="value")
           .reset_index().rename(columns={"PRECTOTCORR": "rain_mm_power", "T2M_MAX": "tmax_c", "T2M_MIN": "tmin_c"}))
    w.columns.name = None
    w["rain_mm_imd"] = np.nan
    return w[["district", "year", "month", "rain_mm_power", "tmax_c", "tmin_c", "rain_mm_imd"]].round(2)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("district")
    ap.add_argument("power_csv", type=Path)
    ap.add_argument("--hq", required=True)
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--taluks", required=True, help="comma-separated taluk names to move onto this district")
    args = ap.parse_args()
    district = args.district.strip().upper()
    new_w = power_monthly(args.power_csv, district)
    if new_w[["rain_mm_power", "tmax_c", "tmin_c"]].isna().any().any():
        sys.exit("POWER file has missing months")
    w = pd.read_csv(DATA / "weather_monthly.csv")
    w = pd.concat([w[w.district != district], new_w], ignore_index=True)
    w.to_csv(DATA / "weather_monthly.csv", index=False)
    d = pd.read_csv(DATA / "districts.csv")
    row = dict(district=district, hq_town=args.hq, lat=args.lat, lon=args.lon, geocoder="OSM Nominatim")
    d = pd.concat([d[d.district != district], pd.DataFrame([row])], ignore_index=True)
    d.to_csv(DATA / "districts.csv", index=False)
    taluks = [t.strip() for t in args.taluks.split(",") if t.strip()]
    t = pd.read_csv(DATA / "taluks.csv")
    missing = [n for n in taluks if n not in set(t.taluk)]
    if missing:
        sys.exit(f"unknown taluks: {missing}")
    t.loc[t.taluk.isin(taluks), "district"] = district
    t.to_csv(DATA / "taluks.csv", index=False)
    for name in ("weather_monthly", "districts", "taluks"):
        shutil.copy(DATA / f"{name}.csv", WEB / "data" / "csv" / f"{name}.csv")
    # web bundle: weather normals and the district list, not the trained model
    eng_path = WEB / "data" / "engine.json"
    eng = json.loads(eng_path.read_text())
    sw = season_weather(pd.read_csv(DATA / "weather_monthly.csv"), "rain_mm_power")
    for (dist, sea), g in sw.groupby(["district", "season"]):
        if dist != district:
            continue
        eng["normals"][f"{dist}|{sea}"] = {k: float(v) for k, v in g[["rain_main", "rain_prior", "tmax_late"]].median().items()}
        eng["rain_hist"][f"{dist}|{sea}"] = [round(float(v), 1) for v in g.sort_values("crop_year").rain_main.dropna()]
    eng["district_yield_from"] = dict(YIELD_PARENT)
    eng["taluks"] = pd.read_csv(DATA / "taluks.csv").fillna("").to_dict("records")
    eng_path.write_text(json.dumps(eng, ensure_ascii=False))
    # one parity profile may name a taluk that just moved
    fx_path = WEB / "tests" / "parity_fixtures.json"
    fx = json.loads(fx_path.read_text())
    cp = CropPilot()
    moved = set(taluks)
    changed = 0
    for item in fx:
        if item["input"]["taluk"] not in moved:
            continue
        res, ctx = cp.evaluate(item["input"])
        item["district"] = ctx["district"]
        item["results"] = [dict(crop=r["crop"], feasible=r["feasible"], rank=r.get("rank"),
                                net_typical=r.get("net_typical"), net_worst=r.get("net_worst"), yields=r.get("yields"),
                                yield_method=r.get("yield_method"), price_base=(r.get("prices") or {}).get("base")) for r in res]
        changed += 1
    if changed:
        fx_path.write_text(json.dumps(fx, indent=0))
    print(f"{district}: {len(new_w)} weather rows, {len(taluks)} taluks, yield series {yield_district(district)}, fixtures updated {changed}")

if __name__ == "__main__":
    main()
