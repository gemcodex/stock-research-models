#!/usr/bin/env python3
"""Fetch latest multi-market stock prices, market caps, commodities, and FX rates
into data/market-snapshot.json (used as live supplement for KRX/ASX/TWSE and fallback for HK/US/SH)."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_FILE = ROOT / "data" / "market-snapshot.json"

QT_SYMBOLS = [
    # Energy - Oil & Gas
    "hk00883", "sh600938", "hk00857", "sh601857", "hk00386", "sh600028",
    "usXOM", "usCVX", "usCOP", "usOXY", "usPBR",
    # Energy - Coal
    "hk01088", "sh601088", "hk01171", "sh600188", "hk01898", "sh601898",
    # Shipping - Container & Tanker
    "hk01919", "sh601919", "hk00316", "hk01308", "usZIM",
    "hk01138", "sh600026",
    # Gold & Mining
    "hk02899", "sh601899", "hk02259", "hk01787", "sh600547",
    "hk01818", "hk02099", "hk06693", "sh600988", "hk03939",
    "hk03330", "hk00340", "hk03788", "hk02489", "hk01712",
    "usNEM", "usAEM", "usB", "usKGC", "usWPM", "usAU", "usGFI",
    # High Dividend / Value / Event / Net Cash
    "hk00941", "sh600941", "hk00288", "hk03818", "hk00655",
    "hk00909", "hk06626", "hk00710", "hk00420", "hk03983",
    "hk00032", "hk02877", "hk00113", "hk02348", "hk01666",
    "hk01896", "hk00321", "hk00811", "sh601811", "hk01114", "hk01205", "hk06980",
    # Moat Dividend Model (Pool A / B / Pending / Separate Fin & REIT)
    "hk02669", "hk01126", "hk02232", "hk01127",
    "hk00728", "sh601728", "hk00220", "hk01876", "hk00291", "hk03306", "hk01066",
    "hk00598", "sh601598", "hk01836", "hk00168", "sh600600",
    "hk03613", "hk03998", "hk00837",
    "hk02318", "sh601318", "hk02356", "hk02601", "sh601601", "hk01398", "sh601398",
    "hk00639", "hk00934", "hk01513", "sz000513", "hk01571", "hk01585",
    "hk03339", "hk03808", "hk03969", "sh688009", "hk00536",
    # PB < 1 Pool
    "hk00017", "hk00010", "hk00014", "hk00101", "hk00001",
    "hk00012", "hk01113", "hk00019", "hk00016", "hk00083",
    "hk00004", "hk00823", "hk00148", "hk03888", "hk00066", "hk01044",
    # Commodities
    "hf_OIL", "hf_CL", "hf_NG", "hf_GC", "hf_SI", "hf_HG",
]

# Non-Tencent exchanges fetched via Yahoo chart API (with verified fallback baselines)
YAHOO_FALLBACKS = {
    "005930.KS": {"name": "三星電子", "price": 188700.0, "prevClose": 188700.0, "currency": "KRW", "shares": 5846278608, "extraMcapKrwTril": 120.6},
    "005935.KS": {"name": "三星電子優先股", "price": 150300.0, "prevClose": 150300.0, "currency": "KRW", "shares": 802371203},
    "000660.KS": {"name": "SK海力士", "price": 1132000.0, "prevClose": 1132000.0, "currency": "KRW", "shares": 730492365},
    "NST.AX": {"name": "Northern Star", "price": 24.28, "prevClose": 24.28, "currency": "AUD", "shares": 1425440000},
    "EVN.AX": {"name": "Evolution Mining", "price": 12.49, "prevClose": 12.49, "currency": "AUD", "shares": 2031090000},
    "PRU.AX": {"name": "Perseus Mining", "price": 6.52, "prevClose": 6.52, "currency": "AUD", "shares": 1327100000},
    "CMM.AX": {"name": "Capricorn Metals", "price": 15.22, "prevClose": 15.22, "currency": "AUD", "shares": 457100000},
    "RMS.AX": {"name": "Ramelius Resources", "price": 3.80, "prevClose": 3.80, "currency": "AUD", "shares": 1888710000},
    "2603.TW": {"name": "長榮海運", "price": 215.0, "prevClose": 215.0, "currency": "TWD", "shares": 2165000000},
    "2609.TW": {"name": "陽明海運", "price": 72.5, "prevClose": 72.5, "currency": "TWD", "shares": 3492000000},
}


def fetch_fx() -> dict:
    fx = {
        "USD_HKD": 7.78,
        "USD_CNY": 7.14,
        "CNY_HKD": 1.09,
        "USD_KRW": 1395.0,
        "AUD_USD": 0.665,
        "USD_TWD": 32.4,
    }
    try:
        req = urllib.request.Request(
            "https://open.er-api.com/v6/latest/USD",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode("utf-8"))
            rates = d.get("rates", {})
            if rates.get("HKD"):
                fx["USD_HKD"] = round(float(rates["HKD"]), 4)
            if rates.get("CNY"):
                fx["USD_CNY"] = round(float(rates["CNY"]), 4)
            if rates.get("HKD") and rates.get("CNY"):
                fx["CNY_HKD"] = round(float(rates["HKD"]) / float(rates["CNY"]), 4)
            if rates.get("KRW"):
                fx["USD_KRW"] = round(float(rates["KRW"]), 2)
            if rates.get("AUD"):
                fx["AUD_USD"] = round(1.0 / float(rates["AUD"]), 4)
            if rates.get("TWD"):
                fx["USD_TWD"] = round(float(rates["TWD"]), 3)
    except Exception as exc:
        print("[warn] FX fetch fallback:", exc)
    return fx


def fetch_qt_quotes() -> tuple[dict, dict]:
    equities = {}
    commodities = {}
    chunk = 35
    for i in range(0, len(QT_SYMBOLS), chunk):
        batch = ",".join(QT_SYMBOLS[i : i + chunk])
        url = f"https://qt.gtimg.cn/q={batch}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read().decode("gbk", errors="replace")
            for line in raw.strip().splitlines():
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                sym = k.strip().replace("v_", "")
                body = v.strip().strip('";')
                if not body:
                    continue
                if sym.startswith("hf_"):
                    parts = body.split(",")
                    price = float(parts[0]) if parts[0] else 0.0
                    prev = float(parts[7]) if len(parts) > 7 and parts[7] else price
                    chg_pct = ((price - prev) / prev * 100.0) if prev else 0.0
                    commodities[sym] = {
                        "price": price,
                        "prevClose": prev,
                        "changePct": round(chg_pct, 2),
                        "time": f"{parts[12]} {parts[6]}".strip() if len(parts) > 12 else "",
                        "name": parts[13] if len(parts) > 13 else sym,
                    }
                else:
                    parts = body.split("~")
                    if len(parts) < 46:
                        continue
                    price = float(parts[3] or 0)
                    if price <= 0:
                        continue
                    prev = float(parts[4] or price)
                    chg_pct = float(parts[32] or 0)
                    float_yi = float(parts[44]) if parts[44] else None
                    total_yi = float(parts[45]) if parts[45] else float_yi
                    curr = "CNY" if sym.startswith("sh") or sym.startswith("sz") else (
                        "USD" if sym.startswith("us") else (parts[-3] if len(parts) >= 3 and parts[-3] in ("HKD", "CNY", "USD") else "HKD")
                    )
                    equities[sym] = {
                        "name": parts[1],
                        "code": parts[2],
                        "price": price,
                        "prevClose": prev,
                        "changePct": chg_pct,
                        "floatMktCapYi": float_yi,
                        "totalMktCapYi": total_yi,
                        "currency": curr,
                        "time": parts[30],
                    }
        except Exception as exc:
            print(f"[warn] QT batch failed ({batch[:30]}...):", exc)
    return equities, commodities


def fetch_yahoo_quotes() -> dict:
    intl = {}
    for sym, fb in YAHOO_FALLBACKS.items():
        entry = dict(fb)
        entry["source"] = "verified_snapshot"
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=5d"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as r:
                d = json.loads(r.read().decode("utf-8"))
            meta = d["chart"]["result"][0]["meta"]
            price = float(meta.get("regularMarketPrice") or fb["price"])
            prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
            if price > 0:
                entry["price"] = price
                entry["prevClose"] = prev
                entry["changePct"] = round((price - prev) / prev * 100.0, 2) if prev else 0.0
                entry["source"] = "yahoo_live"
        except Exception:
            entry["changePct"] = 0.0
        entry["mktCapLocal"] = entry["price"] * entry["shares"]
        intl[sym] = entry
    # Recompute Samsung combined (ordinary + preferred) KRW trillion market cap
    if "005930.KS" in intl and "005935.KS" in intl:
        ord_tril = intl["005930.KS"]["mktCapLocal"] / 1e12
        pref_tril = intl["005935.KS"]["mktCapLocal"] / 1e12
        intl["005930.KS"]["ordinaryMktCapTrilKrw"] = round(ord_tril, 2)
        intl["005930.KS"]["preferredMktCapTrilKrw"] = round(pref_tril, 2)
        intl["005930.KS"]["combinedMktCapTrilKrw"] = round(ord_tril + pref_tril, 2)
    if "000660.KS" in intl:
        intl["000660.KS"]["combinedMktCapTrilKrw"] = round(intl["000660.KS"]["mktCapLocal"] / 1e12, 2)
    return intl


def main() -> None:
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    fx = fetch_fx()
    equities, commodities = fetch_qt_quotes()
    intl = fetch_yahoo_quotes()
    hkt = timezone(timedelta(hours=8))
    payload = {
        "updatedAtHkt": datetime.now(hkt).strftime("%Y-%m-%d %H:%M:%S HKT"),
        "fx": fx,
        "commodities": commodities,
        "equities": equities,
        "intl": intl,
    }
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ok] Wrote {OUT_FILE} ({len(equities)} QT equities, {len(commodities)} commodities, {len(intl)} intl)")


if __name__ == "__main__":
    main()
