#!/usr/bin/env python3
"""NBA Hot List data updater. Free, no API key.

Primary source: ESPN public APIs
  - teams:   site.api.espn.com/apis/site/v2/sports/basketball/nba/teams
  - rosters: site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{id}/roster
  - gamelog: site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{id}/gamelog
ESPN does not publish touches/passes-received in these feeds, so "Opp/g"
(shot opportunities = FGA + 0.44*FTA + TO) is used as the usage/touches proxy.

Fallback note: if ESPN is unreachable the script exits non-zero and leaves
data.json untouched (stats.nba.com blocks most datacenter IPs, incl. GitHub
Actions, so it is not a reliable automated fallback).
"""
import json, math, statistics, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data.json"
HDRS = {"User-Agent": "Mozilla/5.0 (nba-hot-list updater)", "Accept": "application/json"}

def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=HDRS)
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1.5 * (i + 1))

def num(x, default=0.0):
    try:
        return float(str(x).replace(",", ""))
    except Exception:
        return default

def made_att(s):
    try:
        m, a = str(s).split("-"); return num(m), num(a)
    except Exception:
        return 0.0, 0.0

def parse_gamelog(g):
    """Return list of games (most recent first) for current regular season."""
    names = g.get("names") or []
    idx = {n: i for i, n in enumerate(names)}
    events_meta = g.get("events") or {}
    games = []
    for st in g.get("seasonTypes") or []:
        if "Regular Season" not in (st.get("displayName") or ""):
            continue
        for cat in st.get("categories") or []:
            for ev in cat.get("events") or []:
                s = ev.get("stats") or []
                if len(s) < len(names):
                    continue
                fgm, fga = made_att(s[idx["fieldGoalsMade-fieldGoalsAttempted"]])
                ftm, fta = made_att(s[idx["freeThrowsMade-freeThrowsAttempted"]])
                tpm, tpa = made_att(s[idx["threePointFieldGoalsMade-threePointFieldGoalsAttempted"]])
                meta = events_meta.get(ev.get("eventId")) or {}
                games.append({
                    "date": (meta.get("gameDate") or "")[:10],
                    "min": num(s[idx["minutes"]]), "pts": num(s[idx["points"]]),
                    "fgm": fgm, "fga": fga, "ftm": ftm, "fta": fta,
                    "tpm": tpm, "tpa": tpa,
                    "reb": num(s[idx["totalRebounds"]]), "ast": num(s[idx["assists"]]),
                    "to": num(s[idx["turnovers"]]),
                })
    # ESPN returns newest month first, newest game first within month; sort by date desc to be safe
    games = [x for x in games if x["min"] > 0]
    games.sort(key=lambda x: x["date"], reverse=True)
    return games

def avg(xs): return sum(xs) / len(xs) if xs else 0.0

def summarize(player, team, games):
    if not games:
        return None
    last10, last5 = games[:10], games[:5]
    pts10 = [x["pts"] for x in last10]
    ppg10, ppg5 = avg(pts10), avg([x["pts"] for x in last5])
    ppg_season = avg([x["pts"] for x in games])
    sd = statistics.pstdev(pts10) if len(pts10) > 1 else 0.0
    cv = sd / ppg10 if ppg10 else 1.0
    band = max(3.0, 0.20 * ppg10)
    range_hit = avg([1 if abs(p - ppg10) <= band else 0 for p in pts10])
    def rate(thr, xs=pts10): return avg([1 if p >= thr else 0 for p in xs])
    opp = lambda x: x["fga"] + 0.44 * x["fta"] + x["to"]  # shot opportunities / usage proxy
    opp10 = avg([opp(x) for x in last10])
    fga10 = avg([x["fga"] for x in last10]); fgm10 = avg([x["fgm"] for x in last10])
    fg_pct = fgm10 / fga10 if fga10 else 0.0
    # true shooting approx over last10 totals
    tsa = sum(x["fga"] + 0.44 * x["fta"] for x in last10)
    ts_pct = sum(pts10) / (2 * tsa) if tsa else 0.0
    min10 = avg([x["min"] for x in last10])

    # ---- Grade score 0-100 ----
    # Consistency 40: low CV + often lands in his normal range
    consistency = 40 * (0.55 * max(0.0, 1 - cv / 0.65) + 0.45 * range_hit)
    # Opportunity 35: shot opportunities + minutes (role security)
    opportunity = 35 * (0.7 * min(1.0, max(0.0, (opp10 - 6) / 16)) +
                        0.3 * min(1.0, max(0.0, (min10 - 15) / 20)))
    # Efficiency 25: FG% and TS%
    efficiency = 25 * (0.5 * min(1.0, max(0.0, (fg_pct - 0.38) / 0.20)) +
                       0.5 * min(1.0, max(0.0, (ts_pct - 0.48) / 0.18)))
    score = round(consistency + opportunity + efficiency, 1)
    if len(games) < 5 or min10 < 18:
        grade = "Pass"
    elif score >= 72:
        grade = "1.0U"
    elif score >= 58:
        grade = "0.75U"
    elif score >= 44:
        grade = "0.5U"
    else:
        grade = "Pass"

    trend = "hot" if ppg5 >= ppg10 + 2 else ("cold" if ppg5 <= ppg10 - 2 else "steady")
    return {
        "player": player["fullName"], "espn_id": player["id"],
        "position": (player.get("position") or {}).get("abbreviation", ""),
        "team": team["abbreviation"], "team_name": team["displayName"],
        "games": len(games), "grade": grade, "score": score, "trend": trend,
        "ppg_last5": round(ppg5, 1), "ppg_last10": round(ppg10, 1),
        "ppg_season": round(ppg_season, 1),
        "pts_last10": [int(p) for p in pts10],
        # compact history for client-side realtime recompute:
        # [date, pts, min, fgm, fga, fta, to] most recent first
        "hist": [[x["date"], int(x["pts"]), int(x["min"]), int(x["fgm"]),
                  int(x["fga"]), int(x["fta"]), int(x["to"])] for x in last10],
        "last_game_date": last10[0]["date"] if last10 else "",
        "min_last10": round(min10, 1), "opp_per_game": round(opp10, 1),
        "fga_per_game": round(fga10, 1), "fgm_per_game": round(fgm10, 1),
        "fg_pct": round(fg_pct, 3), "ts_pct": round(ts_pct, 3),
        "cv": round(cv, 3), "range_hit_rate": round(range_hit, 3),
        "rate_15plus": round(rate(15), 3), "rate_20plus": round(rate(20), 3),
        "rate_25plus": round(rate(25), 3),
        "reb_last10": round(avg([x["reb"] for x in last10]), 1),
        "ast_last10": round(avg([x["ast"] for x in last10]), 1),
    }

def fetch_player(args):
    player, team = args
    try:
        g = get(f"https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{player['id']}/gamelog")
        return summarize(player, team, parse_gamelog(g))
    except Exception as e:
        print(f"warn: {player.get('fullName')} {e}", file=sys.stderr)
        return None

def main():
    teams_raw = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams")
    league = teams_raw["sports"][0]["leagues"][0]
    season = league.get("season", {}).get("displayName", "")
    teams = [t["team"] for t in league["teams"]]
    print(f"{len(teams)} teams, season {season}")

    jobs = []
    for team in teams:
        roster = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team['id']}/roster")
        for p in roster.get("athletes") or []:
            jobs.append((p, team))
    print(f"{len(jobs)} roster players; fetching gamelogs...")

    with ThreadPoolExecutor(max_workers=12) as ex:
        results = [r for r in ex.map(fetch_player, jobs) if r]

    # Top 5 per team by last-10 PPG (min 5 games played; fill by season PPG if needed)
    by_team = {}
    for r in results:
        by_team.setdefault(r["team"], []).append(r)
    selected = []
    for abbr, players in sorted(by_team.items()):
        eligible = [p for p in players if p["games"] >= 5]
        eligible.sort(key=lambda p: (p["ppg_last10"], p["ppg_season"]), reverse=True)
        top = eligible[:5]
        if len(top) < 5:  # rare: injuries/short season
            rest = sorted([p for p in players if p not in top],
                          key=lambda p: p["ppg_season"], reverse=True)
            top += rest[:5 - len(top)]
        for i, p in enumerate(top, 1):
            p["team_rank"] = i
        selected.extend(top)

    selected.sort(key=lambda p: p["score"], reverse=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "season": season,
        "source": "ESPN public API (teams/rosters/player gamelogs), no key",
        "selection": "Top 5 scorers per team by last-10-games PPG (min 5 games played)",
        "opp_note": "Opp/g = FGA + 0.44*FTA + TO (usage/touches proxy; ESPN feed has no touches)",
        "player_count": len(selected),
        "team_count": len({p['team'] for p in selected}),
        "players": selected,
    }
    OUT.write_text(json.dumps(payload, indent=1))
    from collections import Counter
    print(f"wrote {OUT}: {len(selected)} players, {payload['team_count']} teams, "
          f"grades {dict(Counter(p['grade'] for p in selected))}")

if __name__ == "__main__":
    main()
