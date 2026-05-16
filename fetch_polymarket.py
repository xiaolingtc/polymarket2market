import json, os
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.parse import urlencode

GAMMA_BASE = "https://gamma-api.polymarket.com"
KEYWORDS = [
    "fed","rate","tariff","china","trade","etf","sec","bitcoin","btc",
    "ethereum","eth","solana","sol","crypto","regulation","inflation",
    "recession","oil","gold","trump","election","war","iran","russia",
    "ukraine","sanctions","treasury","debt","ipo","merger","ai","openai",
    "google","apple","tesla","nvidia","microsoft","ban","tax","congress",
    "stablecoin"
]

params = urlencode({
    "closed": "false",
    "active": "true",
    "limit": "100",
    "order": "volume24hr",
    "ascending": "false"
})
req = Request(
    f"{GAMMA_BASE}/markets?{params}",
    headers={"User-Agent": "PolySignalBot/1.0"}
)
with urlopen(req, timeout=15) as resp:
    markets = json.loads(resp.read().decode())

financial = []
for m in markets:
    text = (m.get("question", "") + " " + m.get("description", "")).lower()
    if any(kw in text for kw in KEYWORDS):
        yes_price = None
        try:
            prices = json.loads(m.get("outcomePrices", "[]"))
            if len(prices) >= 2:
                yes_price = float(prices[0])
        except:
            pass
        financial.append({
            "question": m.get("question", ""),
            "description": (m.get("description", "") or "")[:300],
            "yes_price": yes_price,
            "volume_24h": m.get("volume24hr", 0) or 0,
            "slug": m.get("slug", ""),
        })

financial.sort(key=lambda x: x["volume_24h"], reverse=True)
print(f"获取到 {len(markets)} 个市场，{len(financial)} 个金融相关")
print("---RAW_JSON_START---")
print(json.dumps(financial[:30], ensure_ascii=False))
print("---RAW_JSON_END---")
print()
for i, m in enumerate(financial[:20], 1):
    yp = m["yes_price"]
    prob = f"{yp*100:.0f}%" if yp else "N/A"
    vol = m["volume_24h"]
    print(f"{i}. {m['question']} | YES: {prob} | Vol: ${vol:,.0f}")
