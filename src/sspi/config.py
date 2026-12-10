"""Every threshold and list named in docs/SPEC.md, with its spec value and section."""

from datetime import timedelta
from pathlib import Path

# Model version (§8.5): bump on any change to a threshold, OPP_WEIGHT, shrinkage, a flag rule or a hit definition,
# and add an entry to docs/CHANGELOG-model.md
MODEL_VERSION = "1.2.0"

# Leagues
MAJOR_LEAGUES = {  # §6.1, editable: name -> FotMob league id (same ids as config/leagues.yaml)
    "Premier League": "47",
    "La Liga": "87",
    "Serie A": "55",
    "Bundesliga": "54",
    "Ligue 1": "53",
    "Champions League": "42",
    "Europa League": "73",
    "Conference League": "10216",
    "MLS": "130",
}
OBSCURE_MIN_HIT_RATE = 0.90  # §6.1 non-major leagues: raw hit rate >= 90%
OBSCURE_MIN_GAMES = 10  # §6.1 non-major leagues: over at least 10 games
EUROPEAN_LEAGUE_IDS = {"42", "73", "10216"}  # §7.3 not a domestic league: UCL, UEL, UECL (FotMob ids)

# Everywhere
WIDE_SPREAD = 0.05  # §6.2 flagged, not hidden
MAX_PRICE = 0.95  # §6.2 max ask on the cheapest contract
NO_PRICE_ASK = 0.95  # §6.2 empty book: ask >= this with no bid on the side = no usable price
NO_PRICE_SPREAD = 0.50  # §6.2 empty book: spread above this = no usable price

# Safe vs risky
SAFE_P_MIN = 0.75  # §6.3 p_adj >= 0.75
MIN_HIT_RATE = 0.80  # §6.3 raw hit rate >= 0.80
MIN_GAMES = 8  # §6.3 over >= 8 games

# Windows
TEAM_WINDOW = 20  # §7.1 team's last 20 competitive matches
PLAYER_WINDOW = 20  # §7.1 last 20 starts (Polymarket legs) / appearances (Kalshi legs)

# Probability, cost and edge
PRIOR_MEAN = 0.80  # §7.3 shrinkage prior mean m
PRIOR_WEIGHT = 10  # §7.3 shrinkage prior weight k
OPP_WEIGHT = 0.5  # §7.3 w: team vs opponent-mirror blend
CHEAPER_TOL = 0.001  # §7.3 cheaper() tolerance
KALSHI_FEE_RATE = 0.07  # §4.2/§7.3 Kalshi fee 0.07·M·p·(1−p)
LAST_N_SQUARES = 10  # §7.3 last 10 as hit/miss squares

# Flags
OPP_DISAGREE = 0.30  # §7.5 orange: team vs opponent raw rates differ by >= 30 points
BIG_EDGE = 0.10  # §7.5 orange: edge_adj above this is more likely a model gap than a mispriced market
CONGESTION_DAYS = 3  # §7.5 yellow: team played <= 3 days ago
SMALL_SAMPLE = 10  # §7.5 yellow: n < 10
HOME_AWAY_SPLIT = 0.20  # §7.5 grey: home/away split differs by > 20 points

# Fetching and refresh
GATEWAY_MIN_INTERVAL = 2.0  # §4.1/§8.2 seconds between Polymarket gateway calls
KALSHI_MIN_INTERVAL = 1.0  # §4.2 seconds between Kalshi calls (discovery ~87 pages)
STATS_MIN_INTERVAL = 1.0  # §5 at most 1 request/s to FotMob
DISCOVERY_DAYS = 7  # §8.2 discover games for the next 7 days (New York dates)
EARLY_SKIP_HOURS = 36  # §8.2 skip the FotMob fill (step 3) when no mapped kickoff in the next 36 h and histories complete
REFRESH_MINUTES = 20  # §8.2 refresh schedule (one run is ~20 min)

# FotMob history (§5, §7.1)
FOTMOB_CACHE = Path("data/cache/fotmob")  # compact Match records + team fixture lists, gitignored
FOTMOB_RUN_BUDGET = 240  # pages per run: ~10 min (measured ~2.5 s/page: 1 MB pages + STATS_MIN_INTERVAL)
FINAL_AFTER_HOURS = 48  # a match record fetched this long after kickoff is final; earlier ones are refetched
TEAM_LIST_MAX_AGE_HOURS = 24  # a team with an upcoming game refetches its fixture list after this
MATCH_DONE_HOURS = 3  # a listed match is assumed over this long after kickoff
FRIENDLY_LEAGUE_IDS = {"489", "114"}  # FotMob "Club Friendlies", "Friendlies": not competitive
LEAGUE_LIST_MAX_AGE_HOURS = 12  # a league page (upcoming fixtures, round data) is refetched after this

# Matching (§3 exact matching, §6.4, §8.2)
ALIASES = Path("config/aliases.yaml")  # hand-edited name overrides: teams, players
LEAGUES = Path("config/leagues.yaml")  # venue league -> FotMob league id (null = FotMob doesn't have it)
KICKOFF_TOL = timedelta(minutes=15)  # measured: venue and FotMob kickoffs equal on 45/45 games (step 5)
# legal-form tokens dropped when normalizing names. Never team qualifiers (II, B, U21, Women, Reserves, ...)
NAME_DROP_TOKENS = {"fc", "cf", "sc", "afc", "ac", "as", "ss", "ssc", "fk", "sk", "if", "bk", "cd", "ud", "sd",
                    "sv", "club"}

# Forward-test ledger (§8.5)
GRADE_WINDOW_HOURS = 72  # regrade each run until kickoff + 72 h, then the row is final and never touched again
BOOTSTRAP_N = 2000  # cluster-bootstrap resamples (matches) for the yield CI
CALIB_BIN = 0.05  # calibration table bin width on p_adj
LOW_P = 0.2  # separate stats group: p_adj below this; the site tags these legs "longshot" and ranks them last (§9)

# Site display (§9): team badge abbreviations, one site-wide map (board.abbreviations)
ABBR_DROP_TOKENS = {"fc", "cf", "ac", "as", "ss", "ssc", "sc", "afc", "bv", "vfb", "rb", "tsg", "sk", "fk", "jk", "ca",
                    "cr", "se"}  # plus numeric tokens (04, 1909, 1901)
TEAM_ABBR = {  # overrides, keyed by the stripped name (folded, tokens above dropped), for names that read badly
    "inter": "INT", "internazionale milano": "INT", "paris saint germain": "PSG", "bayer leverkusen": "LEV",
    "bayern munchen": "BAY", "bayern munich": "BAY", "borussia dortmund": "BVB", "borussia monchengladbach": "BMG",
    "stade rennais": "REN", "manchester city": "MCI", "manchester united": "MUN", "tottenham hotspur": "TOT",
    "atletico madrid": "ATM", "real madrid": "RMA", "parma": "PRM", "olympique lyonnais": "LYO",
    "olympique de marseille": "MAR", "aston villa": "AVL", "newcastle united": "NEW", "lille": "LIL", "west ham united": "WHU", "nottingham forest": "NFO",
}
