"""Clubs to choose a favorite from.

Popular clubs are listed here with their API-Football ids, so picking one
costs no requests. Searching for other clubs uses one request per new
search, cached for the life of the server.
"""

from main import api_get

LOGO_URL = "https://media.api-sports.io/football/teams/{}.png"

# (API-Football team id, name, country)
POPULAR = [
    (42, "Arsenal", "England"),
    (66, "Aston Villa", "England"),
    (49, "Chelsea", "England"),
    (45, "Everton", "England"),
    (40, "Liverpool", "England"),
    (50, "Manchester City", "England"),
    (33, "Manchester United", "England"),
    (34, "Newcastle", "England"),
    (47, "Tottenham", "England"),
    (48, "West Ham", "England"),
    (529, "Barcelona", "Spain"),
    (541, "Real Madrid", "Spain"),
    (530, "Atletico Madrid", "Spain"),
    (157, "Bayern Munich", "Germany"),
    (165, "Borussia Dortmund", "Germany"),
    (85, "Paris Saint Germain", "France"),
    (496, "Juventus", "Italy"),
    (505, "Inter", "Italy"),
    (489, "AC Milan", "Italy"),
    (492, "Napoli", "Italy"),
]

_search_cache = {}


def team(team_id, name, country=None, logo=None):
    return {"id": team_id, "name": name, "country": country, "logo": logo or LOGO_URL.format(team_id)}


def popular():
    return [team(*t) for t in POPULAR]


def search(query):
    """Search all clubs by name (one API request per new search)."""
    q = query.strip().lower()
    if q in _search_cache:
        return _search_cache[q]
    results, _ = api_get("/teams", {"search": q})
    teams = [team(r["team"]["id"], r["team"]["name"], r["team"].get("country"), r["team"].get("logo"))
             for r in results if not r["team"].get("national")]
    _search_cache[q] = teams
    return teams
