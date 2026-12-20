import os
import json
import datetime
import urllib.request
import urllib.parse

try:
    import yfinance as yf
except ImportError:
    yf = None

EVDS_API_KEY = os.environ.get("EVDS_API_KEY", "").strip()

# 17 Makro & Parasal Gösterge (Her biri için birincil + alternatif EVDS seri kodları)
MACRO_SERIES_MAP = {
    "cpi_mom":        {"codes": ["TP.FG.J0"],                                                                 "freq": 5, "pct_change": True},
    "hh_infl_exp":    {"codes": ["TP.ENFBEK.I1", "TP.ENFBEK.H1", "TP.ENFBEK.I2", "TP.ENFBEK.B2", "TP.DK.ENF"], "freq": 5},
    "cb_reserves":    {"codes": ["TP.AB.TOPLAM"],                                                             "freq": 3},
    "net_reserves":   {"codes": ["TP.AB.B1"],                                                                 "freq": 3},
    "kkm_usd":        {"codes": ["TP.KKM.K1"],                                                                "freq": 5},
    "deposits":       {"codes": ["TP.TRY.MT06"],                                                              "freq": 3},
    "bank_loans":     {"codes": ["TP.HPBITABLO2.22"],                                                         "freq": 3},
    "monetary_base":  {"codes": ["TP.PR.ARZ01", "TP.PR.ARZ.01", "TP.AB.A01"],                                 "freq": 3},
    "m1_supply":      {"codes": ["TP.HPBITABLO1.2"],                                                          "freq": 3},
    "m2_supply":      {"codes": ["TP.HPBITABLO1.11"],                                                         "freq": 3},
    "m3_supply":      {"codes": ["TP.HPBITABLO1.18"],                                                         "freq": 3},
    "policy_rate":    {"codes": ["TP.PF.FF.GUN", "TP.APIFON4", "TP.PF.PPF"],                                  "freq": 1},
    "overnight_rate": {"codes": ["TP.APIFON4"],                                                               "freq": 1},
    "tlref":          {"codes": ["TP.BISTTLREF.ORAN"],                                                        "freq": 1},
    "bond_2y":        {"codes": ["TP.DIBSF.2Y", "TP.MT2Y", "TP.KTF17"],                                       "freq": 1},
    "bond_10y":       {"codes": ["TP.DIBSF.10Y", "TP.MT10Y", "TP.KTF18"],                                     "freq": 1},
    "bond_30y":       {"codes": ["TP.DIBSF.30Y", "TP.MT30Y", "TP.KTF19"],                                     "freq": 1},
}

# Döviz Kurları (TCMB EVDS Döviz Alış Kurları)
FX_SERIES_MAP = {
    "USD/TRY": "TP.DK.USD.A.YTL",
    "EUR/TRY": "TP.DK.EUR.A.YTL",
    "JPY/TRY": "TP.DK.JPY.A.YTL",  # EVDS 100 JPY cinsindendir
    "CHF/TRY": "TP.DK.CHF.A.YTL",
    "AUD/TRY": "TP.DK.AUD.A.YTL",
    "BRL/TRY": "TP.DK.BRL.A.YTL",
}

def parse_float(val):
    if val is None or val == "" or val == "ND":
        return None
    try:
        return float(str(val).replace(",", "."))
    except Exception:
        return None

def fetch_evds_series(series_code, start_date, end_date, freq=None):
    params = {
        "series": series_code,
        "startDate": start_date,
        "endDate": end_date,
        "type": "json",
    }
    if freq:
        params["frequency"] = str(freq)

    query = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
    endpoints = [
        f"https://evds3.tcmb.gov.tr/igmevdsms-dis/{query}",
        f"https://evds2.tcmb.gov.tr/service/evds/{query}",
    ]
    last_err = None
    for url in endpoints:
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "key": EVDS_API_KEY,
                    "Accept": "application/json",
                    "User-Agent": "Mozilla/5.0 (compatible; CensoredQuant-Bot/1.0)",
                },
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
                if not raw:
                    last_err = f"Boş yanıt ({url})"
                    continue
                if not raw.startswith("{"):
                    last_err = f"JSON değil ({url}): {raw[:120]!r}"
                    continue
                data = json.loads(raw)
                return data.get("items", [])
        except Exception as e:
            last_err = f"{url} -> {e}"
            continue
    raise ValueError(last_err or "EVDS yanıt vermedi")

def fetch_first_valid_series(codes, start_date, end_date, freq=None):
    for code in codes:
        try:
            items = fetch_evds_series(code, start_date, end_date, freq)
            evds_field = code.replace(".", "_")
            vals = [parse_float(it.get(evds_field)) for it in items]
            vals = [v for v in vals if v is not None]
            if vals:
                return code, vals
        except Exception:
            continue
    return None, []

def fetch_fallback_fx():
    url = "https://open.er-api.com/v6/latest/USD"
    req = urllib.request.Request(url, headers={"User-Agent": "CensoredQuant-Bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        rates = data.get("rates", {})
        if not rates or "TRY" not in rates:
            return {}
        usd_try = float(rates["TRY"])
        res = {"USD/TRY": round(usd_try, 4)}
        if "EUR" in rates:
            res["EUR/TRY"] = round(usd_try / float(rates["EUR"]), 4)
        if "JPY" in rates:
            jpy = float(rates["JPY"])
            res["100JPY/TRY"] = round((usd_try / jpy) * 100, 4)
            res["USD/JPY"] = round(jpy, 2)
            if "AUD" in rates:
                res["AUD/JPY"] = round(jpy / float(rates["AUD"]), 2)
            if "BRL" in rates:
                res["BRL/JPY"] = round(jpy / float(rates["BRL"]), 2)
        if "CHF" in rates:
            chf = float(rates["CHF"])
            res["CHF/TRY"] = round(usd_try / chf, 4)
            res["USD/CHF"] = round(chf, 4)
        return res

def fetch_yahoo_market_data():
    if yf is None:
        print("[YF UYARI] yfinance kurulu değil, atlanıyor.")
        return {}, {}

    tickers_map = {
        "sp500":   {"symbol": "^GSPC",    "type": "index"},
        "ndx":     {"symbol": "^NDX",     "type": "index"},
        "dax":     {"symbol": "^GDAXI",   "type": "index"},
        "n225":    {"symbol": "^N225",    "type": "index"},
        "vix":     {"symbol": "^VIX",     "type": "vol"},
        "move":    {"symbol": "^MOVE",    "type": "vol"},
        "us2y":    {"symbol": "^IRX",     "type": "yield"},
        "us10y":   {"symbol": "^TNX",     "type": "yield"},
        "us30y":   {"symbol": "^TYX",     "type": "yield"},
        "dxy":     {"symbol": "DX-Y.NYB", "type": "index"},
        "gold":    {"symbol": "GC=F",     "type": "cmdty"},
        "brent":   {"symbol": "BZ=F",     "type": "cmdty"},
        "bist100": {"symbol": "XU100.IS", "type": "tr"},
    }

    global_data = {}
    tr_market = {}

    for key, meta in tickers_map.items():
        sym = meta["symbol"]
        try:
            hist = yf.Ticker(sym).history(period="7d")
            closes = hist["Close"].dropna().tolist() if hist is not None and not hist.empty else []
            if len(closes) == 0:
                print(f"[YF EKSİK] {key} ({sym})")
                continue
            last_val = float(closes[-1])
            prev_val = float(closes[-2]) if len(closes) >= 2 else last_val
            diff = last_val - prev_val
            pct = (diff / prev_val * 100.0) if prev_val != 0 else 0.0

            entry = {
                "price": round(last_val, 2),
                "diff": round(diff, 2),
                "pct": round(pct, 2),
            }
            if meta["type"] == "tr":
                tr_market[key] = entry
            else:
                global_data[key] = entry
            print(f"[YF OK] {key} ({sym}): {entry['price']} ({entry['pct']:+.2f}%)")
        except Exception as e:
            print(f"[YF UYARI] {key} ({sym}): {e}")

    return global_data, tr_market

def main():
    today = datetime.date.today()
    end_date = today.strftime("%d-%m-%Y")
    start_fx = (today - datetime.timedelta(days=14)).strftime("%d-%m-%Y")
    start_macro = (today - datetime.timedelta(days=420)).strftime("%d-%m-%Y")

    output = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "source": "TCMB EVDS & Yahoo Finance API",
        "fx": {},
        "macro": {},
        "global": {},
        "tr_market": {},
    }

    # 1. Döviz Kurlarını Çek
    fx_raw = {}
    for pair_key, code in FX_SERIES_MAP.items():
        try:
            items = fetch_evds_series(code, start_fx, end_date)
            evds_field = code.replace(".", "_")
            vals = [parse_float(it.get(evds_field)) for it in items]
            vals = [v for v in vals if v is not None]
            if vals:
                fx_raw[pair_key] = vals[-1]
        except Exception as e:
            print(f"[FX UYARI] {pair_key} ({code}): {e}")

    if "USD/TRY" in fx_raw:
        output["fx"]["USD/TRY"] = round(fx_raw["USD/TRY"], 4)
    if "EUR/TRY" in fx_raw:
        output["fx"]["EUR/TRY"] = round(fx_raw["EUR/TRY"], 4)
    if "JPY/TRY" in fx_raw:
        output["fx"]["100JPY/TRY"] = round(fx_raw["JPY/TRY"], 4)
    if "CHF/TRY" in fx_raw:
        output["fx"]["CHF/TRY"] = round(fx_raw["CHF/TRY"], 4)

    if "USD/TRY" in fx_raw and "JPY/TRY" in fx_raw and fx_raw["JPY/TRY"] > 0:
        output["fx"]["USD/JPY"] = round((fx_raw["USD/TRY"] / fx_raw["JPY/TRY"]) * 100, 2)
    if "AUD/TRY" in fx_raw and "JPY/TRY" in fx_raw and fx_raw["JPY/TRY"] > 0:
        output["fx"]["AUD/JPY"] = round((fx_raw["AUD/TRY"] / fx_raw["JPY/TRY"]) * 100, 2)
    if "BRL/TRY" in fx_raw and "JPY/TRY" in fx_raw and fx_raw["JPY/TRY"] > 0:
        output["fx"]["BRL/JPY"] = round((fx_raw["BRL/TRY"] / fx_raw["JPY/TRY"]) * 100, 2)
    if "USD/TRY" in fx_raw and "CHF/TRY" in fx_raw and fx_raw["CHF/TRY"] > 0:
        output["fx"]["USD/CHF"] = round(fx_raw["USD/TRY"] / fx_raw["CHF/TRY"], 4)

    if len(output["fx"]) < 8:
        try:
            fallback_fx = fetch_fallback_fx()
            for k, v in fallback_fx.items():
                if k not in output["fx"]:
                    output["fx"][k] = v
                    print(f"[FX TAMAMLAMA] {k}: {v} (open.er-api.com)")
        except Exception as e:
            print(f"[FX YEDEK HATA]: {e}")

    # 2. 17 Makro Seriyi Çek (Son 12 Gözlem)
    for series_id, meta in MACRO_SERIES_MAP.items():
        try:
            used_code, vals = fetch_first_valid_series(meta["codes"], start_macro, end_date, meta.get("freq"))
            if not vals:
                print(f"[MAKRO EKSİK] {series_id} - denenen kodlar: {meta['codes']}")
                continue

            if meta.get("pct_change") and len(vals) >= 2:
                pct_vals = []
                for i in range(1, len(vals)):
                    prev = vals[i - 1]
                    if prev and prev != 0:
                        pct_vals.append(round(((vals[i] - prev) / prev) * 100, 2))
                vals = pct_vals
            else:
                vals = [round(v, 2) for v in vals]

            output["macro"][series_id] = vals[-12:] if len(vals) >= 12 else vals
            print(f"[MAKRO OK] {series_id} ({used_code}): {len(output['macro'][series_id])} gözlem")
        except Exception as e:
            print(f"[MAKRO UYARI] {series_id}: {e}")

    # 3. Yahoo Finance Küresel Endeksler, Tahvil, Volatilite & BIST 100
    g_data, tr_data = fetch_yahoo_market_data()
    output["global"] = g_data
    output["tr_market"] = tr_data

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Başarılı: {len(output['fx'])} FX, {len(output['macro'])} makro, {len(output['global'])} global ve {len(output['tr_market'])} TR piyasa verisi data.json dosyasına yazıldı.")

if __name__ == "__main__":
    main()
