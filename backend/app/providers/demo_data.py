"""Static, fictional reference data for demo mode.

Every competition, team, player, venue and headline here is invented for
StatsMatchFocus. Names deliberately avoid real clubs and leagues, and every
record is flagged ``is_demo`` so it can be kept out of production storage.
"""

from __future__ import annotations

from ..domain.models import Competition, Sport, Team

DEMO_SUFFIX = " (Demo)"

COMPETITIONS: list[Competition] = [
    Competition("demo-fb-league", Sport.FOOTBALL, "Coastal Premier Division" + DEMO_SUFFIX,
                "Demo Republic", "league", "2026/27", True),
    Competition("demo-fb-cup", Sport.FOOTBALL, "Lakeside Challenge Cup" + DEMO_SUFFIX,
                "Demo Republic", "cup", "2026/27", True),
    Competition("demo-af-league", Sport.AMERICAN_FOOTBALL, "Northern Gridiron League" + DEMO_SUFFIX,
                "Demo Republic", "league", "2026", True),
    Competition("demo-bb-league", Sport.BASKETBALL, "Metro Hoops League" + DEMO_SUFFIX,
                "Demo Republic", "league", "2026/27", True),
    Competition("demo-ih-league", Sport.ICE_HOCKEY, "Glacier Hockey League" + DEMO_SUFFIX,
                "Demo Republic", "league", "2026/27", True),
    Competition("demo-tn-open", Sport.TENNIS, "Harbour Open" + DEMO_SUFFIX,
                "Demo Republic", "tour", "2026", True),
    Competition("demo-ck-series", Sport.CRICKET, "Savannah T20 Series" + DEMO_SUFFIX,
                "Demo Republic", "league", "2026/27", True),
]


def _team(team_id: str, sport: Sport, name: str, short: str, comps: tuple[str, ...]) -> Team:
    return Team(team_id, sport, name, short, "Demo Republic", comps, True)


_FB = ("demo-fb-league", "demo-fb-cup")
TEAMS: list[Team] = [
    _team("demo-fb-nbr", Sport.FOOTBALL, "Northbridge Rovers", "NBR", _FB),
    _team("demo-fb-ega", Sport.FOOTBALL, "Eastgate Athletic", "EGA", _FB),
    _team("demo-fb-rvt", Sport.FOOTBALL, "Riverside Town", "RVT", _FB),
    _team("demo-fb-kiu", Sport.FOOTBALL, "Kilima United", "KIU", _FB),
    _team("demo-fb-pwc", Sport.FOOTBALL, "Portwell City", "PWC", _FB),
    _team("demo-fb-hmf", Sport.FOOTBALL, "Highmoor FC", "HMF", _FB),
    _team("demo-af-tbl", Sport.AMERICAN_FOOTBALL, "Timber Bay Lumberjacks", "TBL", ("demo-af-league",)),
    _team("demo-af-gfc", Sport.AMERICAN_FOOTBALL, "Granite Falls Comets", "GFC", ("demo-af-league",)),
    _team("demo-af-pst", Sport.AMERICAN_FOOTBALL, "Prairie Storm", "PST", ("demo-af-league",)),
    _team("demo-af-lsh", Sport.AMERICAN_FOOTBALL, "Lakeshore Herons", "LSH", ("demo-af-league",)),
    _team("demo-bb-upv", Sport.BASKETBALL, "Uptown Volts", "UPV", ("demo-bb-league",)),
    _team("demo-bb-hbk", Sport.BASKETBALL, "Harbor Kites", "HBK", ("demo-bb-league",)),
    _team("demo-bb-cno", Sport.BASKETBALL, "Canyon Owls", "CNO", ("demo-bb-league",)),
    _team("demo-bb-dlp", Sport.BASKETBALL, "Delta Pilots", "DLP", ("demo-bb-league",)),
    _team("demo-ih-fvl", Sport.ICE_HOCKEY, "Frostvale Lynx", "FVL", ("demo-ih-league",)),
    _team("demo-ih-ilp", Sport.ICE_HOCKEY, "Iron Lake Pike", "ILP", ("demo-ih-league",)),
    _team("demo-ih-smr", Sport.ICE_HOCKEY, "Summit Ravens", "SMR", ("demo-ih-league",)),
    _team("demo-ih-cdb", Sport.ICE_HOCKEY, "Cedar Bay Otters", "CBO", ("demo-ih-league",)),
    # Tennis: the "team" is the player, so follows and pages work the same way.
    _team("demo-tn-amw", Sport.TENNIS, "Amani Mwangi", "MWA", ("demo-tn-open",)),
    _team("demo-tn-lok", Sport.TENNIS, "Lena Okafor", "OKA", ("demo-tn-open",)),
    _team("demo-tn-sli", Sport.TENNIS, "Signe Lindqvist", "LIN", ("demo-tn-open",)),
    _team("demo-tn-rta", Sport.TENNIS, "Rei Tanabe", "TAN", ("demo-tn-open",)),
    _team("demo-ck-rvf", Sport.CRICKET, "Rift Valley Falcons", "RVF", ("demo-ck-series",)),
    _team("demo-ck-cmr", Sport.CRICKET, "Coast Mariners", "CMR", ("demo-ck-series",)),
    _team("demo-ck-hll", Sport.CRICKET, "Highland Lions", "HLL", ("demo-ck-series",)),
    _team("demo-ck-lkf", Sport.CRICKET, "Lakeside Kingfishers", "LKF", ("demo-ck-series",)),
]

TEAMS_BY_ID = {t.id: t for t in TEAMS}
COMPETITIONS_BY_ID = {c.id: c for c in COMPETITIONS}

VENUES = {
    "demo-fb-nbr": "Northbridge Lane",
    "demo-fb-ega": "Eastgate Bowl",
    "demo-fb-rvt": "Riverside Meadow",
    "demo-fb-kiu": "Kilima Park",
    "demo-fb-pwc": "Portwell Park",
    "demo-fb-hmf": "Highmoor Ground",
    "demo-af-tbl": "Timber Bay Field",
    "demo-af-gfc": "Granite Dome",
    "demo-bb-upv": "Volt Arena",
    "demo-bb-cno": "Canyon Center",
    "demo-ih-fvl": "Frostvale Ice Hall",
    "demo-ih-smr": "Summit Rink",
    "demo-tn-amw": "Harbour Centre Court",
    "demo-tn-sli": "Harbour Court 2",
    "demo-ck-rvf": "Rift Oval",
    "demo-ck-hll": "Highland Oval",
}

FIRST_NAMES = [
    "Juma", "Teo", "Ilias", "Kofi", "Mateo", "Noah", "Ravi", "Sami", "Owen", "Kai",
    "Luca", "Emeka", "Arno", "Felix", "Dario", "Yusuf", "Bram", "Nico", "Pavel", "Omar",
]
LAST_NAMES = [
    "Achieng", "Brandt", "Castell", "Dimitrov", "Esposo", "Farrow", "Gathii", "Holm",
    "Ibarra", "Jansen", "Kamau", "Lindahl", "Moreau", "Nakamura", "Otieno", "Pereira",
    "Quist", "Rahman", "Sorensen", "Tavares", "Uhlig", "Vance", "Wekesa", "Yilmaz",
]

POSITIONS = {
    Sport.FOOTBALL: ["GK", "DF", "DF", "DF", "DF", "MF", "MF", "MF", "FW", "FW", "FW", "GK", "DF", "MF", "FW"],
    Sport.AMERICAN_FOOTBALL: ["QB", "RB", "WR", "WR", "TE", "K", "LB", "CB", "S", "DE"],
    Sport.BASKETBALL: ["PG", "SG", "SF", "PF", "C", "G", "F", "C"],
    Sport.ICE_HOCKEY: ["G", "D", "D", "C", "LW", "RW", "C", "D"],
    Sport.CRICKET: ["Batter", "Batter", "Wicketkeeper", "All-rounder", "All-rounder",
                    "Bowler", "Bowler", "Bowler", "Batter", "Bowler", "Bowler"],
}

NEWS = [
    # (key, kind, title, summary, hours_ago, team_ids, competition_ids, sport)
    ("n1", "preview", "Portwell City v Northbridge Rovers: what to watch",
     "Northbridge arrive top of the table; Portwell have won four straight at home.",
     5, ("demo-fb-pwc", "demo-fb-nbr"), ("demo-fb-league",), Sport.FOOTBALL),
    ("n2", "review", "Northbridge edge Eastgate in a five-card derby",
     "A late winner settled a tense evening at Northbridge Lane.",
     18, ("demo-fb-nbr", "demo-fb-ega"), ("demo-fb-league",), Sport.FOOTBALL),
    ("n3", "transfer", "Kilima United complete loan signing of young forward",
     "The 19-year-old joins until the end of the season.",
     30, ("demo-fb-kiu",), ("demo-fb-league",), Sport.FOOTBALL),
    ("n4", "analysis", "Why Riverside's high press keeps conceding late",
     "Riverside allow more shots after the 75th minute than any side in the division.",
     40, ("demo-fb-rvt",), ("demo-fb-league",), Sport.FOOTBALL),
    ("n5", "headline", "Lumberjacks quarterback cleared to play",
     "Timber Bay expect their starter back for the weekend.",
     8, ("demo-af-tbl",), ("demo-af-league",), Sport.AMERICAN_FOOTBALL),
    ("n6", "preview", "Volts v Kites: a rebounding battle",
     "Both sides rank in the top two for offensive rebounds.",
     6, ("demo-bb-upv", "demo-bb-hbk"), ("demo-bb-league",), Sport.BASKETBALL),
    ("n7", "review", "Lynx win in overtime as power play clicks",
     "Two power-play goals turned the game.",
     20, ("demo-ih-fvl",), ("demo-ih-league",), Sport.ICE_HOCKEY),
    ("n8", "headline", "Mwangi into Harbour Open semi-finals",
     "A straight-sets win set up a meeting with Okafor.",
     22, ("demo-tn-amw",), ("demo-tn-open",), Sport.TENNIS),
    ("n9", "analysis", "Falcons' death bowling is the series' best",
     "They concede 7.9 an over from 16 to 20.",
     26, ("demo-ck-rvf",), ("demo-ck-series",), Sport.CRICKET),
]
