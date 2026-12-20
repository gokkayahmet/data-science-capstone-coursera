import os
import json
import datetime
import urllib.request
import urllib.parse

EVDS_API_KEY = os.environ.get("EVDS_API_KEY", "").strip()

# 17 Makro & Parasal Gösterge (EVDS Seri Kodları)
MACRO_SERIES_MAP = {
    "cpi_mom":        {"code": "TP.FG.J0",          "freq": 5}, # TÜFE Aylık Değişim
    "hh_infl_exp":    {"code": "TP.ENFBEK.I1",      "freq": 5}, # 12 Ay Sonrası Enflasyon Beklentisi
    "cb_reserves":    {"code": "TP.AB.TOPLAM",      "freq": 3}, # TCMB Brüt Rezervleri
    "net_reserves":   {"code": "TP.AB.B1",          "freq": 3}, # Net Rezervler
    "kkm_usd":        {"code": "TP.KKM.K1",         "freq": 5}, # KKM Bakiyesi
    "deposits":       {"code": "TP.TRY.MT06",       "freq": 3}, # Bankacılık Mevduatları
    "bank_loans":     {"code": "TP.KREDI.L001",     "freq": 3}, # Bankacılık Kredileri
    "monetary_base":  {"code": "TP.PR.ARZ01",       "freq": 3}, # Parasal Taban
    "m1_supply":      {"code": "TP.PR.ARZ11",       "freq": 3}, # M1 Para Arzı
    "m2_supply":      {"code": "TP.PR.ARZ12",       "freq": 3}, # M2 Para Arzı
    "m3_supply":      {"code": "TP.PR.ARZ13",       "freq": 3}, # M3 Para Arzı
    "policy_rate":    {"code": "TP.PF.FF.GUN",      "freq": 1}, # TCMB Politika Faizi
    "overnight_rate": {"code": "TP.APIFON4",        "freq": 1}, # TCMB Gecelik Faiz Oranı
    "tlref":          {"code": "TP.BISTTLREF.ORAN", "freq": 1}, # TLREF Gecelik Referans Oranı
    "bond_2y":        {"code": "TP.DIBSF.2Y",       "freq": 1}, # 2Y Devlet Tahvili Faizi
    "bond_10y":       {"code": "TP.DIBSF.10Y",      "freq": 1}, # 10Y Devlet Tahvili Faizi
    "bond_30y":       {"code": "TP.DIBSF.30Y",      "freq": 1}, # 30Y Devlet Tahvili Faizi
}

# Döviz Kurları (TCMB EVDS Döviz Alış Kurları)
FX_SERIES_MAP = {
    "USD/TRY": "TP.DK.USD.A.YTL",
    "EUR/TRY": "TP.DK.EUR.A.YTL",
    "JPY/TRY": "TP.DK.JPY.A.YTL", # EVDS 100 JPY cinsindendir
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
    # Güncel EVDS3 (igmevdsms-dis) birincil API uç noktası + yedekler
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

def fetch_fallback_fx():
    """EVDS erişilemediğinde 8 FX kurunu açık piyasa API'sinden doldurur."""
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

def main():
    today = datetime.date.today()
    end_date = today.strftime("%d-%m-%Y")
    start_fx = (today - datetime.timedelta(days=14)).strftime("%d-%m-%Y")
    start_macro = (today - datetime.timedelta(days=420)).strftime("%d-%m-%Y")

    output = {
        "updated_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "source": "TCMB EVDS API",
        "fx": {},
        "macro": {},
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

    # Doğrudan ve Çapraz Pariteleri Hesapla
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

    # Eğer EVDS'den FX gelmediyse yedek açık piyasa API'sini kullan
    if len(output["fx"]) == 0:
        try:
            fallback_fx = fetch_fallback_fx()
            if fallback_fx:
                output["fx"].update(fallback_fx)
                print(f"[FX YEDEK] {len(fallback_fx)} döviz kuru open.er-api.com üzerinden çekildi.")
        except Exception as e:
            print(f"[FX YEDEK HATA]: {e}")

    # 2. 17 Makro Seriyi Çek (Son 12 Gözlem)
    for series_id, meta in MACRO_SERIES_MAP.items():
        try:
            items = fetch_evds_series(meta["code"], start_macro, end_date, meta["freq"])
            evds_field = meta["code"].replace(".", "_")
            vals = [parse_float(it.get(evds_field)) for it in items]
            vals = [round(v, 2) for v in vals if v is not None]
            if len(vals) >= 12:
                output["macro"][series_id] = vals[-12:]
            elif vals:
                output["macro"][series_id] = vals
        except Exception as e:
            print(f"[MAKRO UYARI] {series_id} ({meta['code']}): {e}")

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"Başarılı: {len(output['fx'])} FX kuru ve {len(output['macro'])} makro seri data.json dosyasına yazıldı.")

if __name__ == "__main__":
    main()
