# NBA Hot List

Top 5 scorers from every NBA team (150 players), graded **1.0U / 0.75U / 0.5U / Pass**
by consistency, opportunity, and efficiency. One minimal page, auto-updated after games.
Grades only — this site places no bets.

## How it works

- `index.html` — static page, no build step. Loads `data.json` (nightly base pool),
  then every 60s fetches ESPN scoreboard + box scores in the browser (no key/token),
  overlays tonight, recomputes L5/L10/score/grade and re-ranks live. Falls back to
  the nightly base if the live feed fails.
- `scripts/update_data.py` — free, no API key. Pulls ESPN public APIs
  (teams → rosters → player gamelogs), picks each team's top 5 scorers by
  **last-10-games PPG** (min 5 games played), computes the stats, writes `data.json`.
- `.github/workflows/update.yml` — runs the script nightly ~09:00 UTC and commits
  `data.json` if it changed. Also runnable manually (Actions → Update NBA data → Run workflow).

## Deploy (GitHub Pages)

This repo is named `alexchsieh.github.io`, so GitHub Pages serves it free at
**https://alexchsieh.github.io** — no domain, no hosting bill. The repo must stay
**public** for free Pages. After pushing, enable once if needed:
repo Settings → Pages → Source: *Deploy from a branch* → `main` / `/ (root)`.
Every push (including the nightly data commit) redeploys automatically.

## Stats & grade formula

- **Opp/g** = FGA + 0.44·FTA + TO per game (last 10). This is the usage / touches
  proxy — ESPN's free feed has no touches or passes-received.
- **Range%** = share of last 10 games scoring within ±20% of his last-10 average
  (minimum ±3 points) — "how often he scores in the same range."
- **20+%** = share of last 10 games with 20+ points. CV (in `data.json`) =
  points standard deviation ÷ average; lower = steadier.
- **Score (0–100)** = consistency 40 (low CV + high Range%) + opportunity 35
  (Opp/g + minutes) + efficiency 25 (FG% + TS%).
- **Grade:** 1.0U ≥ 72 · 0.75U ≥ 58 · 0.5U ≥ 44 · else Pass.
  Under 5 games played or under 18 min/game (last 10) is always Pass.

## Run locally

```sh
python3 scripts/update_data.py     # refresh data.json (~1 min)
python3 -m http.server 8000        # then open http://localhost:8000
```

## Friend editing via his own Muse (token setup)

Alex creates the token himself — nobody else should generate, see, or store it:

1. GitHub → Settings → Developer settings → **Fine-grained personal access tokens** → Generate new token.
2. Repository access: **Only select repositories** → `alexchsieh/alexchsieh.github.io`.
3. Permissions → Repository permissions → **Contents: Read and write**. Nothing else
   (no admin, no delete, no account access).
4. Set an expiration (e.g. 90 days). Generate, copy it once, and send it to the
   friend directly (not in a group chat, never committed to this repo).
5. Friend gives the token to **his own** Muse, which can then push changes;
   Pages redeploys on push. If the token ever leaks, revoke it in the same
   settings page and issue a new one.

**Never commit a token to this repo or paste one into chat.** The token is a
password for this repo only; Muse/API usage itself is separate and paid by
whoever's account runs it.
