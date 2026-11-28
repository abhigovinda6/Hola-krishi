"""Sowing-month mandi prices for the live crop year, and the trained price model's harvest estimate.

Reads a yearly AGMARKNET dump (the Hugging Face file named in SOURCES.md) and keeps Karnataka
rows for the 14 crops. The sowing price is the median modal price in the sowing months of
CURRENT_CROP_YEAR. The lag harvest price is the previous crop year's harvest months, which are
already known at sowing (from prices_monthly.csv, plus January–April of the dump when the
harvest falls in the next calendar year). The price model then maps

    log(sow / MSP), log(lag harvest / previous MSP), log(MSP growth)

to a harvest price. Rows whose model price is outside 0.7–1.6 times MSP are dropped: the quote
is kept out of the live path and that market falls back to MSP.

    python data/sources/build_sowing_quotes.py /path/to/2025.csv

Writes data/sowing_quotes.csv and croppilot-web/data/sowing_quotes.json.
"""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, joblib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from croppilot.config import DATA, MODELS, CROPS, CURRENT_CROP_YEAR
from croppilot.features import CROP_CODE, SEASON_CODE, SOW_MONTHS, PRICE_FEATURES

WEB = ROOT.parent / "croppilot-web"
KEEP = {
    "Wheat": "wheat", "Maize": "maize", "Arhar (Tur/Red Gram)(Whole)": "tur",
    "Green Gram (Moong)(Whole)": "moong", "Black Gram (Urd Beans)(Whole)": "urad", "Soyabean": "soybean",
    "Paddy(Dhan)(Common)": "paddy", "Jowar(Sorghum)": "jowar", "Bengal Gram(Gram)(Whole)": "gram",
    "Groundnut": "groundnut", "Sunflower": "sunflower", "Ragi (Finger Millet)": "ragi",
    "Bajra(Pearl Millet/Cumbu)": "bajra", "Safflower": "safflower",
}
SOURCE = "AGMARKNET via Hugging Face Shiva1567867 2025.csv (Karnataka median modal); harvest estimate from price_model.joblib"
LO, HI = 0.7, 1.6

def monthly_from_dump(path: Path) -> pd.DataFrame:
    parts = []
    for chunk in pd.read_csv(path, chunksize=400000):
        d = chunk[(chunk.State.str.strip() == "Karnataka") & chunk.Commodity.isin(KEEP)].copy()
        if d.empty:
            continue
        dt = pd.to_datetime(d.Arrival_Date, dayfirst=True, errors="coerce")
        d["crop"] = d.Commodity.map(KEEP)
        d["year"] = dt.dt.year
        d["month"] = dt.dt.month
        d["price"] = pd.to_numeric(d.Modal_Price, errors="coerce")
        d = d[d.price.between(300, 20000) & d.month.notna() & d.year.eq(CURRENT_CROP_YEAR)]
        parts.append(d[["crop", "Market", "year", "month", "price"]])
    raw = pd.concat(parts, ignore_index=True)
    g = raw.groupby(["crop", "Market", "year", "month"]).price
    out = g.median().rename("modal").to_frame()
    out["days"] = g.size()
    return out.reset_index().rename(columns={"Market": "market"})

def main():
    if len(sys.argv) != 2:
        sys.exit("usage: build_sowing_quotes.py 2025.csv")
    mon = monthly_from_dump(Path(sys.argv[1]))
    hist = pd.read_csv(DATA / "prices_monthly.csv")
    hist_ix = hist.set_index(["crop", "market", "year", "month"]).modal_price_rs_q
    msp = pd.read_csv(DATA / "msp.csv").set_index(["crop", "crop_year"]).msp_rs_q
    markets = set(pd.read_csv(DATA / "taluks.csv").market.dropna().unique())
    model = joblib.load(MODELS / "price_model.joblib")
    rows, dropped = [], 0
    for crop, meta in CROPS.items():
        for season in meta["seasons"]:
            key = meta["msp_key"][season]
            if not isinstance(key, str) or (key, CURRENT_CROP_YEAR) not in msp.index or (key, CURRENT_CROP_YEAR - 1) not in msp.index:
                continue
            msp_now, msp_prev = float(msp[(key, CURRENT_CROP_YEAR)]), float(msp[(key, CURRENT_CROP_YEAR - 1)])
            sow_months = [int(m) for _, m in SOW_MONTHS[season]]
            sub = mon[(mon.crop == crop) & mon.market.isin(markets) & mon.month.isin(sow_months)]
            for market, g in sub.groupby("market"):
                sow = float(g.modal.mean())
                lag_vals = []
                for off, mo in meta["harvest"][season]:
                    year, month = (CURRENT_CROP_YEAR - 1) + int(off), int(mo)
                    if year == CURRENT_CROP_YEAR:
                        hit = mon[(mon.crop == crop) & (mon.market == market) & (mon.month == month)]
                        if len(hit):
                            lag_vals.append(float(hit.modal.iloc[0]))
                    else:
                        try:
                            lag_vals.append(float(hist_ix.loc[(crop, market, year, month)]))
                        except KeyError:
                            pass
                if not lag_vals:
                    continue
                lag = float(np.mean(lag_vals))
                X = pd.DataFrame([dict(crop_code=CROP_CODE[crop], season_code=SEASON_CODE[season],
                                       sow_ratio=np.log(sow / msp_now), lag_harvest_ratio=np.log(lag / msp_prev),
                                       msp_growth=np.log(msp_now / msp_prev))])[PRICE_FEATURES]
                point = msp_now * float(np.exp(model.predict(X)[0]))
                if not (LO * msp_now <= point <= HI * msp_now):
                    dropped += 1
                    continue
                rows.append(dict(crop=crop, season=season, market=market, sow_price_rs_q=round(sow, 1),
                                 lag_harvest_rs_q=round(lag, 1), msp_rs_q=round(msp_now, 1),
                                 model_price_rs_q=round(point, 1), reporting_days=int(g.days.sum()),
                                 source=SOURCE))
    df = pd.DataFrame(rows).sort_values(["crop", "season", "market"])
    df.to_csv(DATA / "sowing_quotes.csv", index=False)
    blob = {f"{r.crop}|{r.season}|{r.market}": {"sow": r.sow_price_rs_q, "point": r.model_price_rs_q, "msp": r.msp_rs_q}
            for r in df.itertuples()}
    (WEB / "data" / "sowing_quotes.json").write_text(json.dumps(blob))
    print(f"wrote {len(df)} quotes, dropped {dropped} outside {LO}-{HI} x MSP")
    if len(df):
        print((df.model_price_rs_q / df.msp_rs_q).describe().round(3).to_string())

if __name__ == "__main__":
    main()
