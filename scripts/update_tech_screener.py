#!/usr/bin/env python3
"""Multi-Market Technical Analysis Stock Screener Engine (Pure Python stdlib).

Fetches 2 years of daily OHLCV bars from Yahoo Finance Chart API (with Tencent qfq
fallback), computes technical indicators, weekly multi-timeframe trends, Minervini
Stage 2 Trend Template (7 criteria), cross-sectional IBD-style RS Rating (1-99),
composite technical score (0-100), and market breadth statistics into
data/tech-screener.json.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_FILE = ROOT / "data" / "tech-screener.json"

# Canonical universe: (id, name, market, sector, qt, yahoo, modelLink)
# modelLink is relative to screener/index.html (e.g. ../oil/index.html) or None.
UNIVERSE_RAW: list[tuple[str, str, str, str, str | None, str, str | None]] = [
    # ===== Oil & Gas =====
    ("00883.HK", "中國海洋石油", "HK", "石油與天然氣", "hk00883", "0883.HK", "../oil/index.html"),
    ("600938.SS", "中國海油A", "CN", "石油與天然氣", "sh600938", "600938.SS", "../oil/index.html"),
    ("00857.HK", "中國石油股份", "HK", "石油與天然氣", "hk00857", "0857.HK", "../oil/petrochina/index.html"),
    ("601857.SS", "中國石油A", "CN", "石油與天然氣", "sh601857", "601857.SS", "../oil/petrochina/index.html"),
    ("00386.HK", "中國石油化工", "HK", "石油與天然氣", "hk00386", "0386.HK", "../oil/earnings-lab.html"),
    ("600028.SS", "中國石化A", "CN", "石油與天然氣", "sh600028", "600028.SS", "../oil/earnings-lab.html"),
    ("XOM", "ExxonMobil", "US", "石油與天然氣", "usXOM", "XOM", "../oil/earnings-lab.html"),
    ("CVX", "Chevron", "US", "石油與天然氣", "usCVX", "CVX", "../oil/earnings-lab.html"),
    ("COP", "ConocoPhillips", "US", "石油與天然氣", "usCOP", "COP", "../oil/earnings-lab.html"),
    ("OXY", "Occidental", "US", "石油與天然氣", "usOXY", "OXY", "../oil/oxy-2025.html"),
    ("PBR", "Petrobras", "US", "石油與天然氣", "usPBR", "PBR", "../oil/earnings-lab.html"),
    # ===== Coal =====
    ("01088.HK", "中國神華", "HK", "煤炭", "hk01088", "1088.HK", "../coal/index.html"),
    ("601088.SS", "中國神華A", "CN", "煤炭", "sh601088", "601088.SS", "../coal/index.html"),
    ("01171.HK", "兗礦能源", "HK", "煤炭", "hk01171", "1171.HK", "../coal/index.html"),
    ("600188.SS", "兗礦能源A", "CN", "煤炭", "sh600188", "600188.SS", "../coal/index.html"),
    ("01898.HK", "中煤能源", "HK", "煤炭", "hk01898", "1898.HK", "../coal/index.html"),
    ("601898.SS", "中煤能源A", "CN", "煤炭", "sh601898", "601898.SS", "../coal/index.html"),
    # ===== Shipping =====
    ("01919.HK", "中遠海控", "HK", "集運與油運", "hk01919", "1919.HK", "../shipping/index.html"),
    ("601919.SS", "中遠海控A", "CN", "集運與油運", "sh601919", "601919.SS", "../shipping/index.html"),
    ("00316.HK", "東方海外國際", "HK", "集運與油運", "hk00316", "0316.HK", "../shipping/index.html"),
    ("01308.HK", "海豐國際", "HK", "集運與油運", "hk01308", "1308.HK", "../shipping/index.html"),
    ("ZIM", "ZIM Integrated Shipping", "US", "集運與油運", "usZIM", "ZIM", "../shipping/index.html"),
    ("01138.HK", "中遠海能", "HK", "集運與油運", "hk01138", "1138.HK", "../shipping/cosco-energy-1138.html"),
    ("600026.SS", "中遠海能A", "CN", "集運與油運", "sh600026", "600026.SS", "../shipping/cosco-energy-1138.html"),
    ("2603.TW", "長榮海運", "TW", "集運與油運", None, "2603.TW", "../shipping/index.html"),
    ("2609.TW", "陽明海運", "TW", "集運與油運", None, "2609.TW", "../shipping/index.html"),
    # ===== Gold & Mining =====
    ("02899.HK", "紫金礦業", "HK", "黃金與礦業", "hk02899", "2899.HK", "../mining/zijin-2899.html"),
    ("601899.SS", "紫金礦業A", "CN", "黃金與礦業", "sh601899", "601899.SS", "../mining/zijin-2899.html"),
    ("02259.HK", "紫金黃金國際", "HK", "黃金與礦業", "hk02259", "2259.HK", "../gold/global-gold-simple-dcf.html"),
    ("01787.HK", "山東黃金", "HK", "黃金與礦業", "hk01787", "1787.HK", "../gold/global-gold-simple-dcf.html"),
    ("600547.SS", "山東黃金A", "CN", "黃金與礦業", "sh600547", "600547.SS", "../gold/global-gold-simple-dcf.html"),
    ("01818.HK", "招金礦業", "HK", "黃金與礦業", "hk01818", "1818.HK", "../gold/global-gold-simple-dcf.html"),
    ("02099.HK", "中國黃金國際", "HK", "黃金與礦業", "hk02099", "2099.HK", "../gold/hk-12-gold-miners-v3.html"),
    ("06693.HK", "赤峰黃金", "HK", "黃金與礦業", "hk06693", "6693.HK", "../gold/global-gold-simple-dcf.html"),
    ("600988.SS", "赤峰黃金A", "CN", "黃金與礦業", "sh600988", "600988.SS", "../gold/global-gold-simple-dcf.html"),
    ("03939.HK", "萬國黃金集團", "HK", "黃金與礦業", "hk03939", "3939.HK", "../gold/global-gold-simple-dcf.html"),
    ("03330.HK", "靈寶黃金", "HK", "黃金與礦業", "hk03330", "3330.HK", "../gold/hk-12-gold-miners-v3.html"),
    ("00340.HK", "潼關黃金", "HK", "黃金與礦業", "hk00340", "0340.HK", "../gold/hk-12-gold-miners-v3.html"),
    ("03788.HK", "中國罕王", "HK", "黃金與礦業", "hk03788", "3788.HK", "../gold/hk-12-gold-miners-v3.html"),
    ("02489.HK", "集海資源", "HK", "黃金與礦業", "hk02489", "2489.HK", "../gold/hk-12-gold-miners-v3.html"),
    ("01712.HK", "龍金資源", "HK", "黃金與礦業", "hk01712", "1712.HK", "../gold/dragon-gold-01712.html"),
    ("NEM", "Newmont", "US", "黃金與礦業", "usNEM", "NEM", "../gold/global-gold-simple-dcf.html"),
    ("AEM", "Agnico Eagle", "US", "黃金與礦業", "usAEM", "AEM", "../gold/global-gold-simple-dcf.html"),
    ("B", "Barrick Mining", "US", "黃金與礦業", "usB", "B", "../gold/global-gold-simple-dcf.html"),
    ("KGC", "Kinross Gold", "US", "黃金與礦業", "usKGC", "KGC", "../gold/global-gold-simple-dcf.html"),
    ("WPM", "Wheaton Precious", "US", "黃金與礦業", "usWPM", "WPM", "../gold/index.html"),
    ("AU", "AngloGold Ashanti", "US", "黃金與礦業", "usAU", "AU", "../gold/index.html"),
    ("GFI", "Gold Fields", "US", "黃金與礦業", "usGFI", "GFI", "../gold/global-gold-simple-dcf.html"),
    ("NST.AX", "Northern Star", "AU", "黃金與礦業", None, "NST.AX", "../gold/global-gold-simple-dcf.html"),
    ("EVN.AX", "Evolution Mining", "AU", "黃金與礦業", None, "EVN.AX", "../gold/global-gold-simple-dcf.html"),
    ("PRU.AX", "Perseus Mining", "AU", "黃金與礦業", None, "PRU.AX", "../gold/global-gold-simple-dcf.html"),
    ("CMM.AX", "Capricorn Metals", "AU", "黃金與礦業", None, "CMM.AX", "../gold/global-gold-simple-dcf.html"),
    ("RMS.AX", "Ramelius Resources", "AU", "黃金與礦業", None, "RMS.AX", "../gold/global-gold-simple-dcf.html"),
    # ===== Semiconductors =====
    ("005930.KS", "三星電子", "KR", "半導體", None, "005930.KS", "../value/semiconductor.html"),
    ("005935.KS", "三星電子優先股", "KR", "半導體", None, "005935.KS", "../value/semiconductor.html"),
    ("000660.KS", "SK海力士", "KR", "半導體", None, "000660.KS", "../value/semiconductor.html"),
    ("2330.TW", "台積電", "TW", "半導體", None, "2330.TW", None),
    # ===== High Dividend / Net Cash / Value =====
    ("00941.HK", "中國移動", "HK", "高息與淨現金", "hk00941", "0941.HK", "../value/hsi-core-three.html"),
    ("600941.SS", "中國移動A", "CN", "高息與淨現金", "sh600941", "600941.SS", "../value/hsi-core-three.html"),
    ("00288.HK", "萬洲國際", "HK", "高息與淨現金", "hk00288", "0288.HK", "../value/wh-group-0288.html"),
    ("03818.HK", "中國動向", "HK", "高息與淨現金", "hk03818", "3818.HK", "../value/net-cash-pb.html"),
    ("00655.HK", "香港華人", "HK", "高息與淨現金", "hk00655", "0655.HK", "../value/net-cash-pb.html"),
    ("00909.HK", "明源雲", "HK", "破淨現金收息", "hk00909", "0909.HK", "../value/net-cash-dividend.html"),
    ("06626.HK", "越秀服務", "HK", "破淨現金收息", "hk06626", "6626.HK", "../value/net-cash-dividend.html"),
    ("00710.HK", "京東方精電", "HK", "破淨現金收息", "hk00710", "0710.HK", "../value/net-cash-dividend.html"),
    ("00420.HK", "福田實業", "HK", "破淨現金收息", "hk00420", "0420.HK", "../value/net-cash-dividend.html"),
    ("03983.HK", "中海石油化學", "HK", "破淨現金收息", "hk03983", "3983.HK", "../value/net-cash-dividend.html"),
    ("00032.HK", "港通控股", "HK", "破淨現金收息", "hk00032", "0032.HK", "../value/net-cash-dividend.html"),
    ("02877.HK", "神威藥業", "HK", "破淨現金收息", "hk02877", "2877.HK", "../value/net-cash-dividend.html"),
    ("00113.HK", "迪生創建", "HK", "破淨現金收息", "hk00113", "0113.HK", "../value/net-cash-dividend.html"),
    ("02348.HK", "東瑞製藥", "HK", "破淨現金收息", "hk02348", "2348.HK", "../value/net-cash-dividend.html"),
    ("01666.HK", "同仁堂科技", "HK", "高息與淨現金", "hk01666", "1666.HK", "../value/net-cash-pb.html"),
    ("01896.HK", "貓眼娛樂", "HK", "破淨現金收息", "hk01896", "1896.HK", "../value/net-cash-dividend.html"),
    ("00321.HK", "德永佳集團", "HK", "高息與淨現金", "hk00321", "0321.HK", "../value/net-cash-pb.html"),
    ("00811.HK", "新華文軒", "HK", "護城河收息", "hk00811", "0811.HK", "../value/moat-dividend.html"),
    ("601811.SS", "新華文軒A", "CN", "護城河收息", "sh601811", "601811.SS", "../value/moat-dividend.html"),
    ("01114.HK", "華晨中國", "HK", "高息與淨現金", "hk01114", "1114.HK", "../value/net-cash-pb.html"),
    ("01205.HK", "中信資源", "HK", "高息與淨現金", "hk01205", "1205.HK", "../value/net-cash-pb.html"),
    ("06980.HK", "心動公司", "HK", "高息與淨現金", "hk06980", "6980.HK", "../value/net-cash-pb.html"),
    # ===== Moat Dividend Model =====
    ("02669.HK", "中海物業", "HK", "護城河收息", "hk02669", "2669.HK", "../value/moat-dividend.html"),
    ("01126.HK", "德林國際", "HK", "護城河收息", "hk01126", "1126.HK", "../value/moat-dividend.html"),
    ("02232.HK", "晶苑國際", "HK", "護城河收息", "hk02232", "2232.HK", "../value/moat-dividend.html"),
    ("01127.HK", "獅子山集團", "HK", "護城河收息", "hk01127", "1127.HK", "../value/moat-dividend.html"),
    ("00728.HK", "中國電信", "HK", "護城河收息", "hk00728", "0728.HK", "../value/moat-dividend.html"),
    ("601728.SS", "中國電信A", "CN", "護城河收息", "sh601728", "601728.SS", "../value/moat-dividend.html"),
    ("00220.HK", "統一企業中國", "HK", "護城河收息", "hk00220", "0220.HK", "../value/moat-dividend.html"),
    ("01876.HK", "百威亞太", "HK", "護城河收息", "hk01876", "1876.HK", "../value/moat-dividend.html"),
    ("00291.HK", "華潤啤酒", "HK", "護城河收息", "hk00291", "0291.HK", "../value/moat-dividend.html"),
    ("03306.HK", "江南布衣", "HK", "護城河收息", "hk03306", "3306.HK", "../value/moat-dividend.html"),
    ("01066.HK", "威高股份", "HK", "護城河收息", "hk01066", "1066.HK", "../value/moat-dividend.html"),
    ("00598.HK", "中國外運", "HK", "護城河收息", "hk00598", "0598.HK", "../value/moat-dividend.html"),
    ("601598.SS", "中國外運A", "CN", "護城河收息", "sh601598", "601598.SS", "../value/moat-dividend.html"),
    ("01836.HK", "九興控股", "HK", "護城河收息", "hk01836", "1836.HK", "../value/moat-dividend.html"),
    ("00168.HK", "青島啤酒股份", "HK", "護城河收息", "hk00168", "0168.HK", "../value/moat-dividend.html"),
    ("600600.SS", "青島啤酒A", "CN", "護城河收息", "sh600600", "600600.SS", "../value/moat-dividend.html"),
    ("03613.HK", "同仁堂國藥", "HK", "護城河收息", "hk03613", "3613.HK", "../value/moat-dividend.html"),
    ("03998.HK", "波司登", "HK", "護城河收息", "hk03998", "3998.HK", "../value/moat-dividend.html"),
    ("00837.HK", "譚木匠", "HK", "護城河收息", "hk00837", "0837.HK", "../value/moat-dividend.html"),
    ("02318.HK", "中國平安", "HK", "金融保險", "hk02318", "2318.HK", "../value/moat-dividend.html"),
    ("601318.SS", "中國平安A", "CN", "金融保險", "sh601318", "601318.SS", "../value/moat-dividend.html"),
    ("02356.HK", "大新銀行集團", "HK", "金融保險", "hk02356", "2356.HK", "../value/moat-dividend.html"),
    ("02601.HK", "中國太保", "HK", "金融保險", "hk02601", "2601.HK", "../value/moat-dividend.html"),
    ("601601.SS", "中國太保A", "CN", "金融保險", "sh601601", "601601.SS", "../value/moat-dividend.html"),
    ("01398.HK", "工商銀行", "HK", "金融保險", "hk01398", "1398.HK", "../value/moat-dividend.html"),
    ("601398.SS", "工商銀行A", "CN", "金融保險", "sh601398", "601398.SS", "../value/moat-dividend.html"),
    ("00639.HK", "首鋼資源", "HK", "護城河收息", "hk00639", "0639.HK", "../value/moat-dividend.html"),
    ("00934.HK", "中石化冠德", "HK", "護城河收息", "hk00934", "0934.HK", "../value/moat-dividend.html"),
    ("01513.HK", "麗珠醫藥", "HK", "護城河收息", "hk01513", "1513.HK", "../value/moat-dividend.html"),
    ("000513.SZ", "麗珠集團A", "CN", "護城河收息", "sz000513", "000513.SZ", "../value/moat-dividend.html"),
    ("01571.HK", "信邦控股", "HK", "護城河收息", "hk01571", "1571.HK", "../value/moat-dividend.html"),
    ("01585.HK", "雅迪控股", "HK", "護城河收息", "hk01585", "1585.HK", "../value/moat-dividend.html"),
    ("03339.HK", "中國龍工", "HK", "護城河收息", "hk03339", "3339.HK", "../value/moat-dividend.html"),
    ("03808.HK", "中國重汽", "HK", "護城河收息", "hk03808", "3808.HK", "../value/moat-dividend.html"),
    ("03969.HK", "中國通號", "HK", "護城河收息", "hk03969", "3969.HK", "../value/moat-dividend.html"),
    ("688009.SS", "中國通號A", "CN", "護城河收息", "sh688009", "688009.SS", "../value/moat-dividend.html"),
    ("00536.HK", "貿易通", "HK", "護城河收息", "hk00536", "0536.HK", "../value/moat-dividend.html"),
    # ===== PB < 1 Pool =====
    ("00017.HK", "新世界發展", "HK", "地產綜合", "hk00017", "0017.HK", "../value/net-cash-pb.html"),
    ("00010.HK", "恆隆集團", "HK", "地產綜合", "hk00010", "0010.HK", "../value/net-cash-pb.html"),
    ("00014.HK", "希慎興業", "HK", "地產綜合", "hk00014", "0014.HK", "../value/net-cash-pb.html"),
    ("00101.HK", "恆隆地產", "HK", "地產綜合", "hk00101", "0101.HK", "../value/net-cash-pb.html"),
    ("00001.HK", "長和", "HK", "地產綜合", "hk00001", "0001.HK", "../value/net-cash-pb.html"),
    ("00012.HK", "恆基地產", "HK", "地產綜合", "hk00012", "0012.HK", "../value/net-cash-pb.html"),
    ("01113.HK", "長實集團", "HK", "地產綜合", "hk01113", "1113.HK", "../value/net-cash-pb.html"),
    ("00019.HK", "太古股份公司A", "HK", "地產綜合", "hk00019", "0019.HK", "../value/net-cash-pb.html"),
    ("00016.HK", "新鴻基地產", "HK", "地產綜合", "hk00016", "0016.HK", "../value/net-cash-pb.html"),
    ("00083.HK", "信和置業", "HK", "地產綜合", "hk00083", "0083.HK", "../value/net-cash-pb.html"),
    ("00004.HK", "九龍倉集團", "HK", "地產綜合", "hk00004", "0004.HK", "../value/net-cash-pb.html"),
    ("00823.HK", "領展房產基金", "HK", "地產綜合", "hk00823", "0823.HK", "../value/net-cash-pb.html"),
    ("00148.HK", "建滔集團", "HK", "高息與淨現金", "hk00148", "0148.HK", "../value/net-cash-pb.html"),
    ("03888.HK", "金山軟件", "HK", "科技互聯網", "hk03888", "3888.HK", "../value/net-cash-pb.html"),
    ("00066.HK", "港鐵公司", "HK", "公用與基建", "hk00066", "0066.HK", "../value/net-cash-pb.html"),
    ("01044.HK", "恆安國際", "HK", "消費與醫藥", "hk01044", "1044.HK", "../value/net-cash-pb.html"),
    # ===== Major HK Hang Seng & Tech Leaders =====
    ("00700.HK", "騰訊控股", "HK", "科技互聯網", "hk00700", "0700.HK", None),
    ("09988.HK", "阿里巴巴", "HK", "科技互聯網", "hk09988", "9988.HK", None),
    ("03690.HK", "美團", "HK", "科技互聯網", "hk03690", "3690.HK", None),
    ("01810.HK", "小米集團", "HK", "科技互聯網", "hk01810", "1810.HK", None),
    ("01211.HK", "比亞迪股份", "HK", "科技互聯網", "hk01211", "1211.HK", None),
    ("00388.HK", "香港交易所", "HK", "金融保險", "hk00388", "0388.HK", None),
    ("00005.HK", "滙豐控股", "HK", "金融保險", "hk00005", "0005.HK", None),
    ("01299.HK", "友邦保險", "HK", "金融保險", "hk01299", "1299.HK", None),
    ("09888.HK", "百度集團", "HK", "科技互聯網", "hk09888", "9888.HK", None),
    ("09618.HK", "京東集團", "HK", "科技互聯網", "hk09618", "9618.HK", None),
    ("09999.HK", "網易", "HK", "科技互聯網", "hk09999", "9999.HK", None),
    ("02015.HK", "理想汽車", "HK", "科技互聯網", "hk02015", "2015.HK", None),
    ("00981.HK", "中芯國際", "HK", "半導體", "hk00981", "0981.HK", None),
    ("02382.HK", "舜宇光學科技", "HK", "科技互聯網", "hk02382", "2382.HK", None),
    ("00669.HK", "創科實業", "HK", "消費與醫藥", "hk00669", "0669.HK", None),
    ("01024.HK", "快手", "HK", "科技互聯網", "hk01024", "1024.HK", None),
    ("02269.HK", "藥明生物", "HK", "消費與醫藥", "hk02269", "2269.HK", None),
    ("02020.HK", "安踏體育", "HK", "消費與醫藥", "hk02020", "2020.HK", None),
    ("00939.HK", "建設銀行", "HK", "金融保險", "hk00939", "0939.HK", None),
    ("03968.HK", "招商銀行", "HK", "金融保險", "hk03968", "3968.HK", None),
    ("02628.HK", "中國人壽", "HK", "金融保險", "hk02628", "2628.HK", None),
    ("00002.HK", "中電控股", "HK", "公用與基建", "hk00002", "0002.HK", None),
    ("00003.HK", "香港中華煤氣", "HK", "公用與基建", "hk00003", "0003.HK", None),
    ("00006.HK", "電能實業", "HK", "公用與基建", "hk00006", "0006.HK", None),
    ("00011.HK", "恒生銀行", "HK", "金融保險", "hk00011", "0011.HK", None),
    ("02388.HK", "中銀香港", "HK", "金融保險", "hk02388", "2388.HK", None),
    ("00992.HK", "聯想集團", "HK", "科技互聯網", "hk00992", "0992.HK", None),
    ("01928.HK", "金沙中國", "HK", "消費與醫藥", "hk01928", "1928.HK", None),
    ("00027.HK", "銀河娛樂", "HK", "消費與醫藥", "hk00027", "0027.HK", None),
    # ===== Major US Leaders & Benchmark ETFs =====
    ("AAPL", "Apple", "US", "科技互聯網", "usAAPL", "AAPL", None),
    ("MSFT", "Microsoft", "US", "科技互聯網", "usMSFT", "MSFT", None),
    ("NVDA", "NVIDIA", "US", "半導體", "usNVDA", "NVDA", None),
    ("GOOGL", "Alphabet", "US", "科技互聯網", "usGOOGL", "GOOGL", None),
    ("AMZN", "Amazon", "US", "科技互聯網", "usAMZN", "AMZN", None),
    ("META", "Meta Platforms", "US", "科技互聯網", "usMETA", "META", None),
    ("TSLA", "Tesla", "US", "科技互聯網", "usTSLA", "TSLA", None),
    ("TSM", "TSMC ADR", "US", "半導體", "usTSM", "TSM", None),
    ("AVGO", "Broadcom", "US", "半導體", "usAVGO", "AVGO", None),
    ("AMD", "AMD", "US", "半導體", "usAMD", "AMD", None),
    ("MU", "Micron", "US", "半導體", "usMU", "MU", None),
    ("ASML", "ASML", "US", "半導體", "usASML", "ASML", None),
    ("JPM", "JPMorgan Chase", "US", "金融保險", "usJPM", "JPM", None),
    ("BRK-B", "Berkshire Hathaway", "US", "金融保險", "usBRK.B", "BRK-B", None),
    ("LLY", "Eli Lilly", "US", "消費與醫藥", "usLLY", "LLY", None),
    ("SPY", "SPDR S&P 500 ETF", "US", "指數與商品 ETF", "usSPY", "SPY", None),
    ("QQQ", "Invesco QQQ ETF", "US", "指數與商品 ETF", "usQQQ", "QQQ", None),
    ("GLD", "SPDR Gold Shares", "US", "指數與商品 ETF", "usGLD", "GLD", None),
    ("SLV", "iShares Silver Trust", "US", "指數與商品 ETF", "usSLV", "SLV", None),
    ("USO", "US Oil Fund", "US", "指數與商品 ETF", "usUSO", "USO", None),
    # ===== Major A-Share Leaders =====
    ("600519.SS", "貴州茅台", "CN", "消費與醫藥", "sh600519", "600519.SS", None),
    ("300750.SZ", "寧德時代", "CN", "科技互聯網", "sz300750", "300750.SZ", None),
    ("002594.SZ", "比亞迪A", "CN", "科技互聯網", "sz002594", "002594.SZ", None),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0"
}


def build_universe() -> list[dict[str, Any]]:
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for cid, name, market, sector, qt, yahoo, model_link in UNIVERSE_RAW:
        if cid in seen:
            continue
        seen.add(cid)
        items.append({
            "id": cid,
            "name": name,
            "market": market,
            "sector": sector,
            "qt": qt,
            "yahoo": yahoo,
            "modelLink": model_link,
        })
    return items


def round_price(val: float | None, market: str) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    if market == "KR":
        return round(val, 0)
    return round(val, 3)


def r2(val: float | None) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(val, 2)


def fetch_json(url: str, timeout: int = 10) -> Any:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def fetch_yahoo_ohlcv(yahoo_sym: str) -> tuple[list[list[Any]], str]:
    encoded = urllib.parse.quote(yahoo_sym, safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?interval=1d&range=2y"
    last_err: Exception | None = None
    backoffs = [1.5, 3.0, 5.0]
    for attempt in range(len(backoffs) + 1):
        try:
            d = fetch_json(url, timeout=10)
            res = (d.get("chart") or {}).get("result") or []
            if not res:
                return [], ""
            node = res[0]
            meta = node.get("meta") or {}
            currency = str(meta.get("currency") or "")
            ts_list = node.get("timestamp") or []
            quote = ((node.get("indicators") or {}).get("quote") or [{}])[0]
            opens = quote.get("open") or []
            highs = quote.get("high") or []
            lows = quote.get("low") or []
            closes = quote.get("close") or []
            vols = quote.get("volume") or []
            tz_offset = int(meta.get("gmtoffset") or 0)
            tz = timezone(timedelta(seconds=tz_offset))
            by_date: dict[str, list[Any]] = {}
            for i, ts in enumerate(ts_list):
                if i >= len(opens) or i >= len(highs) or i >= len(lows) or i >= len(closes):
                    continue
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                v = vols[i] if i < len(vols) else 0
                if o is None or h is None or l is None or c is None:
                    continue
                o, h, l, c = float(o), float(h), float(l), float(c)
                if not (o > 0 and h > 0 and l > 0 and c > 0 and math.isfinite(c)):
                    continue
                if h < l:
                    h, l = max(o, h, l, c), min(o, h, l, c)
                dt = datetime.fromtimestamp(int(ts), tz=tz).strftime("%Y-%m-%d")
                vol_val = int(v) if v is not None and math.isfinite(float(v)) and float(v) >= 0 else 0
                by_date[dt] = [dt, o, h, l, c, vol_val]
            bars = [by_date[k] for k in sorted(by_date.keys())]
            return bars, currency
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code == 429 and attempt < len(backoffs):
                time.sleep(backoffs[attempt])
                continue
            break
        except Exception as exc:
            last_err = exc
            if attempt < 1:
                time.sleep(0.5)
                continue
            break
    if last_err:
        raise last_err
    return [], ""


def fetch_tencent_ohlcv(qt_sym: str) -> tuple[list[list[Any]], str]:
    target = qt_sym
    if qt_sym.startswith("us") and not qt_sym.upper().endswith((".N", ".OQ", ".AM", ".PK")):
        # Probe bare US ticker (incl. dotted tickers like usBRK.B) to extract exchange suffix (e.g. BRK.B.N, NVDA.OQ)
        probe_url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={qt_sym},day,,,5,qfq"
        probe = fetch_json(probe_url, timeout=10)
        node = (probe.get("data") or {}).get(qt_sym) or {}
        qt_info = (node.get("qt") or {}).get(qt_sym) or []
        if len(qt_info) > 2 and isinstance(qt_info[2], str) and "." in qt_info[2]:
            target = f"us{qt_info[2]}"
    url = f"https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get?param={target},day,,,320,qfq"
    d = fetch_json(url, timeout=10)
    node = (d.get("data") or {}).get(target) or {}
    raw_bars = node.get("qfqday") or node.get("day") or []
    bars: list[list[Any]] = []
    for row in raw_bars:
        if len(row) < 6:
            continue
        try:
            dt = str(row[0])
            o, c, h, l = float(row[1]), float(row[2]), float(row[3]), float(row[4])
            v = int(float(row[5] or 0))
            if o > 0 and h > 0 and l > 0 and c > 0:
                bars.append([dt, o, max(h, l), min(h, l), c, max(v, 0)])
        except Exception:
            continue
    currency = "CNY" if qt_sym.startswith(("sh", "sz")) else ("USD" if qt_sym.startswith("us") else "HKD")
    return bars, currency


def calc_sma_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    rolling = sum(values[:period])
    out[period - 1] = rolling / period
    for i in range(period, len(values)):
        rolling += values[i] - values[i - period]
        out[i] = rolling / period
    return out


def calc_ema_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    out[period - 1] = ema
    for i in range(period, len(values)):
        ema = values[i] * k + ema * (1.0 - k)
        out[i] = ema
    return out


def calc_rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        if diff >= 0:
            gains += diff
        else:
            losses -= diff
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        diff = closes[i] - closes[i - 1]
        gain = diff if diff > 0 else 0.0
        loss = -diff if diff < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def calc_macd_series(closes: list[float]) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(closes)
    ema12 = calc_ema_series(closes, 12)
    ema26 = calc_ema_series(closes, 26)
    dif: list[float | None] = [None] * n
    dea: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    valid_dif_vals: list[float] = []
    valid_dif_idx: list[int] = []
    for i in range(n):
        if ema12[i] is not None and ema26[i] is not None:
            v = ema12[i] - ema26[i]  # type: ignore[operator]
            dif[i] = v
            valid_dif_vals.append(v)
            valid_dif_idx.append(i)
    dea_sub = calc_ema_series(valid_dif_vals, 9)
    for idx, d_val in zip(valid_dif_idx, dea_sub):
        if d_val is not None:
            dea[idx] = d_val
            hist[idx] = (dif[idx] - d_val) * 2.0  # type: ignore[operator]
    return dif, dea, hist


def calc_kdj_series(bars: list[list[Any]]) -> tuple[list[float], list[float], list[float]]:
    n = len(bars)
    ks: list[float] = []
    ds: list[float] = []
    js: list[float] = []
    k = 50.0
    d = 50.0
    for i in range(n):
        start = max(0, i - 8)
        window = bars[start : i + 1]
        low_n = min(b[3] for b in window)
        high_n = max(b[2] for b in window)
        rsv = 50.0 if high_n == low_n else (bars[i][4] - low_n) / (high_n - low_n) * 100.0
        k = (2.0 / 3.0) * k + (1.0 / 3.0) * rsv
        d = (2.0 / 3.0) * d + (1.0 / 3.0) * k
        j = 3.0 * k - 2.0 * d
        ks.append(k)
        ds.append(d)
        js.append(j)
    return ks, ds, js


def calc_bollinger_series(closes: list[float], period: int = 20, mult: float = 2.0) -> tuple[
    list[float | None], list[float | None], list[float | None], list[float | None]
]:
    n = len(closes)
    mid: list[float | None] = [None] * n
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    width_pct: list[float | None] = [None] * n
    for i in range(period - 1, n):
        seg = closes[i - period + 1 : i + 1]
        m = sum(seg) / period
        var = sum((x - m) ** 2 for x in seg) / period
        sd = math.sqrt(var)
        u = m + mult * sd
        lo = m - mult * sd
        mid[i] = m
        upper[i] = u
        lower[i] = lo
        width_pct[i] = ((u - lo) / m * 100.0) if m > 0 else None
    return upper, mid, lower, width_pct


def calc_atr_series(bars: list[list[Any]], period: int = 14) -> list[float | None]:
    n = len(bars)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    trs: list[float] = [bars[0][2] - bars[0][3]]
    for i in range(1, n):
        h, l, prev_c = bars[i][2], bars[i][3], bars[i - 1][4]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    atr = sum(trs[1 : period + 1]) / period
    out[period] = atr
    for i in range(period + 1, n):
        atr = (atr * (period - 1) + trs[i]) / period
        out[i] = atr
    return out


def resample_weekly(bars: list[list[Any]]) -> list[list[Any]]:
    weeks: dict[tuple[int, int], list[Any]] = {}
    order: list[tuple[int, int]] = []
    for b in bars:
        dt = datetime.strptime(b[0], "%Y-%m-%d")
        iso = dt.isocalendar()
        key = (iso.year, iso.week)
        if key not in weeks:
            weeks[key] = [b[0], b[1], b[2], b[3], b[4], b[5]]
            order.append(key)
        else:
            w = weeks[key]
            w[0] = b[0]
            w[2] = max(w[2], b[2])
            w[3] = min(w[3], b[3])
            w[4] = b[4]
            w[5] += b[5]
    return [weeks[k] for k in order]


def pct_return(closes: list[float], lookback: int) -> float | None:
    if len(closes) <= lookback:
        return None
    prev = closes[-1 - lookback]
    if prev <= 0:
        return None
    return (closes[-1] - prev) / prev * 100.0


def analyze_stock(meta: dict[str, Any], bars: list[list[Any]], currency: str, source: str) -> dict[str, Any] | None:
    if len(bars) < 35:
        return None
    mkt = meta["market"]
    closes = [b[4] for b in bars]
    highs = [b[2] for b in bars]
    lows = [b[3] for b in bars]
    vols = [float(b[5]) for b in bars]
    n = len(bars)
    close = closes[-1]
    prev_close = closes[-2]
    chg1d = ((close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0

    # Moving averages
    sma5_s = calc_sma_series(closes, 5)
    sma10_s = calc_sma_series(closes, 10)
    sma20_s = calc_sma_series(closes, 20)
    sma50_s = calc_sma_series(closes, 50)
    sma150_s = calc_sma_series(closes, 150)
    sma200_s = calc_sma_series(closes, 200)
    ema12_s = calc_ema_series(closes, 12)
    ema20_s = calc_ema_series(closes, 20)
    ema26_s = calc_ema_series(closes, 26)
    vol_sma20_s = calc_sma_series(vols, 20)

    sma5 = sma5_s[-1]
    sma10 = sma10_s[-1]
    sma20 = sma20_s[-1]
    sma50 = sma50_s[-1]
    sma150 = sma150_s[-1]
    sma200 = sma200_s[-1]
    ema12 = ema12_s[-1]
    ema20 = ema20_s[-1]
    ema26 = ema26_s[-1]
    vol_sma20 = vol_sma20_s[-1]

    dist_sma20 = ((close - sma20) / sma20 * 100.0) if sma20 else None
    dist_sma50 = ((close - sma50) / sma50 * 100.0) if sma50 else None
    dist_sma200 = ((close - sma200) / sma200 * 100.0) if sma200 else None
    sma200_rising = bool(
        sma200 is not None and n >= 220 and sma200_s[-21] is not None and sma200 > sma200_s[-21]
    )

    # 52-week range (up to 252 trading days)
    w252_h = highs[-252:]
    w252_l = lows[-252:]
    high52w = max(w252_h)
    low52w = min(w252_l)
    pct_from_52h = ((close - high52w) / high52w * 100.0) if high52w > 0 else 0.0
    pct_above_52l = ((close - low52w) / low52w * 100.0) if low52w > 0 else 0.0

    # MA structure
    if sma20 is not None and sma50 is not None and sma200 is not None:
        if close > sma20 > sma50 > sma200:
            ma_trend = "bull_stack"
        elif close < sma20 < sma50 < sma200:
            ma_trend = "bear_stack"
        elif close > sma200:
            ma_trend = "above_200"
        else:
            ma_trend = "mixed"
    elif sma20 is not None and sma50 is not None and close > sma20 > sma50:
        ma_trend = "mixed"
    else:
        ma_trend = "mixed"

    # MA crosses in last 5 trading days
    ma_cross = "none"
    for offset in range(1, 6):
        idx = n - offset
        prev_idx = idx - 1
        if prev_idx < 0:
            break
        if (
            sma50_s[idx] is not None and sma200_s[idx] is not None
            and sma50_s[prev_idx] is not None and sma200_s[prev_idx] is not None
        ):
            if sma50_s[idx] > sma200_s[idx] and sma50_s[prev_idx] <= sma200_s[prev_idx]:  # type: ignore[operator]
                ma_cross = "ma50_200_golden"
                break
            if sma50_s[idx] < sma200_s[idx] and sma50_s[prev_idx] >= sma200_s[prev_idx]:  # type: ignore[operator]
                ma_cross = "ma50_200_death"
                break
    if ma_cross == "none":
        for offset in range(1, 6):
            idx = n - offset
            prev_idx = idx - 1
            if prev_idx < 0:
                break
            if (
                sma20_s[idx] is not None and sma50_s[idx] is not None
                and sma20_s[prev_idx] is not None and sma50_s[prev_idx] is not None
            ):
                if sma20_s[idx] > sma50_s[idx] and sma20_s[prev_idx] <= sma50_s[prev_idx]:  # type: ignore[operator]
                    ma_cross = "ma20_50_golden"
                    break
                if sma20_s[idx] < sma50_s[idx] and sma20_s[prev_idx] >= sma50_s[prev_idx]:  # type: ignore[operator]
                    ma_cross = "ma20_50_death"
                    break

    # RSI(14)
    rsi_s = calc_rsi_series(closes, 14)
    rsi14 = rsi_s[-1]

    # MACD(12, 26, 9)
    dif_s, dea_s, hist_s = calc_macd_series(closes)
    dif = dif_s[-1]
    dea = dea_s[-1]
    hist = hist_s[-1]
    prev_hist = hist_s[-2] if n >= 2 else None
    macd_state = "bearish"
    if dif is not None and dea is not None:
        crossed_up = False
        crossed_down = False
        for offset in range(1, 4):
            idx = n - offset
            prev_idx = idx - 1
            if prev_idx < 0:
                break
            if (
                dif_s[idx] is not None and dea_s[idx] is not None
                and dif_s[prev_idx] is not None and dea_s[prev_idx] is not None
            ):
                if dif_s[idx] > dea_s[idx] and dif_s[prev_idx] <= dea_s[prev_idx]:  # type: ignore[operator]
                    crossed_up = True
                    break
                if dif_s[idx] < dea_s[idx] and dif_s[prev_idx] >= dea_s[prev_idx]:  # type: ignore[operator]
                    crossed_down = True
                    break
        if crossed_up and dif >= dea:
            macd_state = "golden_cross"
        elif crossed_down and dif <= dea:
            macd_state = "death_cross"
        elif dif > dea:
            macd_state = "bullish"
        else:
            macd_state = "bearish"

    # KDJ(9, 3, 3)
    ks, ds, js = calc_kdj_series(bars)
    k_val, d_val, j_val = ks[-1], ds[-1], js[-1]
    kdj_cross_up = any(
        n - off - 1 >= 0 and ks[n - off] > ds[n - off] and ks[n - off - 1] <= ds[n - off - 1]
        for off in range(1, 4)
    )
    if kdj_cross_up and k_val >= d_val and k_val < 75:
        kdj_signal = "golden_cross"
    elif j_val <= 15 or rsi14 is not None and rsi14 <= 32 and k_val < 30:
        kdj_signal = "oversold"
    elif j_val >= 95 or k_val >= 82:
        kdj_signal = "overbought"
    else:
        kdj_signal = "neutral"

    # Bollinger Bands(20, 2)
    bb_u_s, bb_m_s, bb_l_s, bb_w_s = calc_bollinger_series(closes, 20, 2.0)
    bb_upper, bb_mid, bb_lower, bb_width = bb_u_s[-1], bb_m_s[-1], bb_l_s[-1], bb_w_s[-1]
    bb_pct_b = None
    if bb_upper is not None and bb_lower is not None and bb_upper > bb_lower:
        bb_pct_b = (close - bb_lower) / (bb_upper - bb_lower)
    recent_widths = [w for w in bb_w_s[-60:] if w is not None]
    bb_squeeze = False
    if bb_width is not None and len(recent_widths) >= 20:
        sorted_w = sorted(recent_widths)
        p20 = sorted_w[int(0.2 * (len(sorted_w) - 1))]
        bb_squeeze = bb_width <= p20

    # ATR(14)
    atr_s = calc_atr_series(bars, 14)
    atr14 = atr_s[-1]
    atr_pct = (atr14 / close * 100.0) if atr14 is not None and close > 0 else None
    stop_loss_2atr = (close - 2.0 * atr14) if atr14 is not None else None

    # Volume & Breakout
    vol = int(vols[-1])
    vol_ratio = (vol / vol_sma20) if vol_sma20 and vol_sma20 > 0 else None
    vol_breakout = bool(vol_ratio is not None and vol_ratio >= 1.5 and chg1d >= 2.0)
    high20_prev = max(highs[-21:-1]) if n >= 21 else max(highs[:-1])
    high20_breakout = bool(close >= high20_prev)

    # Weekly Multi-Timeframe
    weekly = resample_weekly(bars)
    w_closes = [w[4] for w in weekly]
    w_ema10_s = calc_ema_series(w_closes, 10)
    w_rsi_s = calc_rsi_series(w_closes, 14)
    w_ema10 = w_ema10_s[-1] if w_ema10_s else None
    w_rsi14 = w_rsi_s[-1] if w_rsi_s else None
    weekly_trend = "down"
    if len(w_closes) >= 2 and w_ema10 is not None and w_ema10_s[-2] is not None:
        if w_closes[-1] > w_ema10 and w_closes[-2] <= w_ema10_s[-2]:  # type: ignore[operator]
            weekly_trend = "cross_up"
        elif w_closes[-1] > w_ema10:
            weekly_trend = "up"
        else:
            weekly_trend = "down"

    # Minervini Stage 2 Trend Template (7 criteria)
    c1 = bool(sma150 is not None and sma200 is not None and close > sma150 and close > sma200)
    c2 = bool(sma150 is not None and sma200 is not None and sma150 > sma200)
    c3 = sma200_rising
    c4 = bool(sma50 is not None and sma150 is not None and sma200 is not None and sma50 > sma150 and sma50 > sma200)
    c5 = bool(sma50 is not None and close > sma50)
    c6 = pct_above_52l >= 30.0
    c7 = pct_from_52h >= -25.0
    minervini_checks = [c1, c2, c3, c4, c5, c6, c7]
    minervini_score = sum(1 for flag in minervini_checks if flag)

    # IBD-style weighted raw RS return (63 / 126 / 189 / 252 bars)
    r63 = pct_return(closes, 63) or pct_return(closes, min(63, n - 1)) or 0.0
    r126 = pct_return(closes, 126) or r63
    r189 = pct_return(closes, 189) or r126
    r252 = pct_return(closes, 250) or r189
    rs_raw = 0.4 * r63 + 0.2 * r126 + 0.2 * r189 + 0.2 * r252

    # Trim OHLCV to last 120 daily bars (compact JSON)
    compact_bars = [
        [
            b[0],
            round_price(b[1], mkt),
            round_price(b[2], mkt),
            round_price(b[3], mkt),
            round_price(b[4], mkt),
            int(b[5]),
        ]
        for b in bars[-120:]
    ]

    default_curr = "HKD" if mkt == "HK" else ("CNY" if mkt == "CN" else ("KRW" if mkt == "KR" else ("AUD" if mkt == "AU" else ("TWD" if mkt == "TW" else "USD"))))

    return {
        "id": meta["id"],
        "name": meta["name"],
        "market": mkt,
        "sector": meta["sector"],
        "qt": meta["qt"],
        "yahoo": meta["yahoo"],
        "modelLink": meta["modelLink"],
        "currency": currency or default_curr,
        "source": source,
        "asOfDate": bars[-1][0],
        "barsCount": n,
        "price": round_price(close, mkt),
        "prevClose": round_price(prev_close, mkt),
        "chg1d": r2(chg1d),
        "chg5d": r2(pct_return(closes, 5)),
        "chg20d": r2(pct_return(closes, 20)),
        "chg60d": r2(pct_return(closes, 60)),
        "chg250d": r2(pct_return(closes, min(250, n - 1))),
        "high52w": round_price(high52w, mkt),
        "low52w": round_price(low52w, mkt),
        "pctFrom52wHigh": r2(pct_from_52h),
        "pctAbove52wLow": r2(pct_above_52l),
        "sma5": round_price(sma5, mkt),
        "sma10": round_price(sma10, mkt),
        "sma20": round_price(sma20, mkt),
        "sma50": round_price(sma50, mkt),
        "sma150": round_price(sma150, mkt),
        "sma200": round_price(sma200, mkt),
        "ema12": round_price(ema12, mkt),
        "ema20": round_price(ema20, mkt),
        "ema26": round_price(ema26, mkt),
        "distSma20Pct": r2(dist_sma20),
        "distSma50Pct": r2(dist_sma50),
        "distSma200Pct": r2(dist_sma200),
        "sma200Rising": sma200_rising,
        "maTrend": ma_trend,
        "maCross": ma_cross,
        "rsi14": r2(rsi14),
        "macd": {
            "dif": r2(dif) if mkt != "KR" else (round(dif, 1) if dif is not None else None),
            "dea": r2(dea) if mkt != "KR" else (round(dea, 1) if dea is not None else None),
            "hist": r2(hist) if mkt != "KR" else (round(hist, 1) if hist is not None else None),
            "prevHist": r2(prev_hist) if mkt != "KR" else (round(prev_hist, 1) if prev_hist is not None else None),
            "state": macd_state,
        },
        "kdj": {
            "k": r2(k_val),
            "d": r2(d_val),
            "j": r2(j_val),
            "signal": kdj_signal,
        },
        "bbUpper": round_price(bb_upper, mkt),
        "bbMid": round_price(bb_mid, mkt),
        "bbLower": round_price(bb_lower, mkt),
        "bbPctB": r2(bb_pct_b),
        "bbWidthPct": r2(bb_width),
        "bbSqueeze": bb_squeeze,
        "atr14": round_price(atr14, mkt),
        "atrPct": r2(atr_pct),
        "stopLoss2Atr": round_price(stop_loss_2atr, mkt),
        "volume": vol,
        "volSma20": int(vol_sma20) if vol_sma20 is not None else None,
        "volRatio": r2(vol_ratio),
        "volBreakout": vol_breakout,
        "high20Breakout": high20_breakout,
        "weeklyEma10": round_price(w_ema10, mkt),
        "weeklyRsi14": r2(w_rsi14),
        "weeklyTrend": weekly_trend,
        "minerviniChecks": minervini_checks,
        "minerviniScore": minervini_score,
        "_rsRaw": rs_raw,
        "ohlcv": compact_bars,
    }


def apply_rs_and_composite_score(stocks: list[dict[str, Any]]) -> None:
    if not stocks:
        return
    # Cross-sectional RS percentile (1..99)
    n = len(stocks)
    ordered = sorted(range(n), key=lambda idx: stocks[idx]["_rsRaw"])
    for rank, idx in enumerate(ordered):
        pct = 50 if n == 1 else int(round(1 + (rank / (n - 1)) * 98))
        stocks[idx]["rsRating"] = max(1, min(99, pct))
        stocks[idx].pop("_rsRaw", None)

    for s in stocks:
        # 1. Trend (0..30)
        trend = 0
        if s["maTrend"] == "bull_stack":
            trend += 16
        elif s["maTrend"] == "above_200":
            trend += 10
        elif s["maTrend"] == "mixed":
            trend += 5
        if s["distSma50Pct"] is not None and s["distSma50Pct"] > 0:
            trend += 4
        if s["sma200Rising"]:
            trend += 4
        if s["weeklyTrend"] == "cross_up":
            trend += 6
        elif s["weeklyTrend"] == "up":
            trend += 4
        if s["maCross"] in ("ma50_200_golden", "ma20_50_golden"):
            trend += 2
        elif s["maCross"] in ("ma50_200_death", "ma20_50_death"):
            trend -= 3
        trend = max(0, min(30, trend))

        # 2. Momentum (0..25)
        mom = 0
        m_state = s["macd"]["state"]
        if m_state == "golden_cross":
            mom += 11
        elif m_state == "bullish":
            mom += 8
        elif m_state == "death_cross":
            mom += 1
        else:
            mom += 3
        if s["macd"]["hist"] is not None and s["macd"]["prevHist"] is not None and s["macd"]["hist"] > s["macd"]["prevHist"]:
            mom += 3
        rsi = s["rsi14"]
        if rsi is not None:
            if 50 <= rsi <= 68:
                mom += 7
            elif 42 <= rsi < 50 or 68 < rsi <= 75:
                mom += 5
            elif rsi < 32:
                mom += 3
            elif rsi > 80:
                mom += 2
            else:
                mom += 3
        ksig = s["kdj"]["signal"]
        if ksig == "golden_cross":
            mom += 4
        elif ksig == "neutral":
            mom += 2
        elif ksig == "oversold":
            mom += 2
        mom = max(0, min(25, mom))

        # 3. Relative Strength (0..25)
        strength = int(round((s["rsRating"] / 99.0) * 20))
        from_h = s["pctFrom52wHigh"]
        if from_h is not None:
            if from_h >= -5:
                strength += 5
            elif from_h >= -15:
                strength += 4
            elif from_h >= -25:
                strength += 2
            elif from_h >= -35:
                strength += 1
        strength = max(0, min(25, strength))

        # 4. Structure & Volume (0..20)
        struct = int(round((s["minerviniScore"] / 7.0) * 10))
        if s["volBreakout"]:
            struct += 5
        elif s["high20Breakout"]:
            struct += 3
        elif s["volRatio"] is not None and s["volRatio"] >= 1.2 and (s["chg1d"] or 0) > 0:
            struct += 2
        if s["bbSqueeze"] and (s["distSma20Pct"] or -99) >= 0:
            struct += 3
        if s["bbPctB"] is not None and 0.4 <= s["bbPctB"] <= 0.95:
            struct += 2
        struct = max(0, min(20, struct))

        total = max(0, min(100, trend + mom + strength + struct))
        s["techScore"] = total
        s["scoreBreakdown"] = {
            "trend": trend,
            "momentum": mom,
            "strength": strength,
            "structure": struct,
        }

        if total >= 76 and s["minerviniScore"] >= 6 and s["maTrend"] in ("bull_stack", "above_200"):
            signal = "strong_buy"
        elif total >= 60 and (s["macd"]["state"] in ("golden_cross", "bullish") or s["maTrend"] == "bull_stack"):
            signal = "buy"
        elif (rsi is not None and rsi <= 33) or (s["kdj"]["j"] is not None and s["kdj"]["j"] <= 12):
            signal = "oversold_watch"
        elif total < 38 or s["maTrend"] == "bear_stack":
            signal = "bearish"
        else:
            signal = "neutral"
        s["signal"] = signal


def compute_breadth(stocks: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(stocks)
    if total == 0:
        return {}
    by_market: dict[str, int] = {}
    for s in stocks:
        by_market[s["market"]] = by_market.get(s["market"], 0) + 1
    bull_stack = sum(1 for s in stocks if s["maTrend"] == "bull_stack")
    above_200 = sum(1 for s in stocks if s["distSma200Pct"] is not None and s["distSma200Pct"] > 0)
    stage2 = sum(1 for s in stocks if s["minerviniScore"] >= 6 and s["rsRating"] >= 70)
    rsi_oversold = sum(1 for s in stocks if s["rsi14"] is not None and s["rsi14"] <= 35)
    rsi_overbought = sum(1 for s in stocks if s["rsi14"] is not None and s["rsi14"] >= 70)
    macd_golden = sum(1 for s in stocks if s["macd"]["state"] == "golden_cross")
    vol_breakout = sum(1 for s in stocks if s["volBreakout"])
    return {
        "total": total,
        "byMarket": by_market,
        "bullStack": bull_stack,
        "bullStackPct": round(bull_stack / total * 100.0, 1),
        "aboveMa200": above_200,
        "aboveMa200Pct": round(above_200 / total * 100.0, 1),
        "stage2Count": stage2,
        "rsiOversold": rsi_oversold,
        "rsiOverbought": rsi_overbought,
        "macdGolden": macd_golden,
        "volBreakout": vol_breakout,
    }


def fetch_and_analyze_tencent(meta: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    if not meta.get("qt"):
        return None, f"{meta['id']}: no qt symbol"
    try:
        bars, curr = fetch_tencent_ohlcv(meta["qt"])
        if len(bars) >= 35:
            analyzed = analyze_stock(meta, bars, curr, "tencent")
            if analyzed:
                return analyzed, None
        return None, f"{meta['id']}: qt short({len(bars)})"
    except Exception as exc:
        return None, f"{meta['id']}: qt:{exc}"


def fetch_and_analyze_yahoo(meta: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    try:
        bars, curr = fetch_yahoo_ohlcv(meta["yahoo"])
        if len(bars) >= 35:
            analyzed = analyze_stock(meta, bars, curr, "yahoo")
            if analyzed:
                return analyzed, None
        return None, f"{meta['id']}: yahoo short({len(bars)})"
    except Exception as exc:
        return None, f"{meta['id']}: yahoo:{exc}"


def load_previous_snapshot() -> dict[str, dict[str, Any]]:
    if not OUT_FILE.exists():
        return {}
    try:
        data = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        return {s["id"]: s for s in data.get("stocks", []) if isinstance(s, dict) and "id" in s}
    except Exception:
        return {}


def main() -> None:
    universe = build_universe()
    prev_map = load_previous_snapshot()
    results: list[dict[str, Any]] = []
    failures: list[str] = []

    qt_items = [m for m in universe if m.get("qt")]
    yahoo_queue = [m for m in universe if not m.get("qt")]

    print(f"[info] Scanning {len(universe)} stocks ({len(qt_items)} Tencent qfq + {len(yahoo_queue)} Yahoo sequential) ...")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(fetch_and_analyze_tencent, m): m for m in qt_items}
        for fut in as_completed(futs):
            meta = futs[fut]
            try:
                item, err = fut.result()
                if item:
                    results.append(item)
                else:
                    print(f"[warn] {err}; queueing Yahoo fallback")
                    yahoo_queue.append(meta)
            except Exception as exc:
                print(f"[warn] {meta['id']}: qt:{exc}; queueing Yahoo fallback")
                yahoo_queue.append(meta)

    for idx, meta in enumerate(yahoo_queue):
        if idx > 0:
            time.sleep(0.35)
        item, err = fetch_and_analyze_yahoo(meta)
        if item:
            results.append(item)
        else:
            if meta["id"] in prev_map:
                stale = dict(prev_map[meta["id"]])
                stale["source"] = "cache_fallback"
                results.append(stale)
            failures.append(err or meta["id"])

    # Recompute cross-sectional RS & composite score cleanly across the universe
    # (for cached fallback entries lacking _rsRaw, derive approximate RS raw from chg60d/chg250d)
    for s in results:
        if "_rsRaw" not in s:
            r60 = s.get("chg60d") or 0.0
            r250 = s.get("chg250d") or r60
            s["_rsRaw"] = 0.4 * r60 + 0.6 * r250

    apply_rs_and_composite_score(results)
    results.sort(key=lambda s: (-s["techScore"], -s["rsRating"], s["id"]))

    hkt = timezone(timedelta(hours=8))
    payload = {
        "updatedAtHkt": datetime.now(hkt).strftime("%Y-%m-%d %H:%M:%S HKT"),
        "universeCount": len(universe),
        "successCount": len(results),
        "breadth": compute_breadth(results),
        "stocks": results,
    }

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = OUT_FILE.stat().st_size / 1024.0
    elapsed = time.time() - t0
    print(f"[ok] Wrote {OUT_FILE} ({len(results)}/{len(universe)} stocks, {size_kb:.1f} KB, {elapsed:.1f}s)")
    if failures:
        print(f"[warn] {len(failures)} failures:")
        for f in failures[:15]:
            print("  -", f)


if __name__ == "__main__":
    main()
