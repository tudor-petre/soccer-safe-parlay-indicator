"""Pre-check for SPEC 6.4: do Kalshi soccer total/spread/BTTS/winner markets settle on regulation only,
or include extra time? Reads settled markets, cup series first. Prints matched phrases only."""
import re

from _http import get, save

K = "https://api.elections.kalshi.com/trade-api/v2"
# cup series first (extra time possible), league series as comparison
GROUPS = {
    "winner": ["KXEFLCUPGAME", "KXCOPPAITALIAGAME", "KXUCLGAME", "KXEPLGAME"],
    "total": ["KXEFLCUPTOTAL", "KXCOPPAITALIATOTAL", "KXUCLTOTAL", "KXEPLTOTAL"],
    "spread": ["KXEFLCUPSPREAD", "KXCOPPAITALIASPREAD", "KXUCLSPREAD", "KXEPLSPREAD"],
    "btts": ["KXEFLCUPBTTS", "KXCOPPAITALIABTTS", "KXUCLBTTS", "KXEPLBTTS"],
    "halves": ["KXEPL1HTOTAL", "KXEPL2HTOTAL", "KXEPL2HSPREAD", "KXEPL2H", "KXEPL2HBTTS"],
    "team total / corners / first to score": ["KXEPLTEAMTOTAL", "KXEPLCORNERS", "KXEPLFTTS"],
}
PAT = re.compile(r"[^.]*\b(regulation|stoppage|extra time|overtime|penalt|90 minutes|full time)\b[^.]*\.", re.I)
for kind, tickers in GROUPS.items():
    for s in tickers:
        r = get(f"{K}/markets?series_ticker={s}&status=settled&limit=1")
        ms = r.json().get("markets", []) if r.status_code == 200 else []
        if not ms:
            print(f"{kind} {s}: {r.status_code} no settled market"); continue
        m = ms[0]; save("kalshi", f"settled_{s}", r)
        text = m["rules_primary"] + " " + m["rules_secondary"]
        print(f"{kind} {s} {m['ticker']}:")
        for sent in sorted({x.group(0).strip() for x in PAT.finditer(text)}):
            print("   ", sent[:300])
