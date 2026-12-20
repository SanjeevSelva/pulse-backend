import time
from contextlib import asynccontextmanager
from datetime import date as date_type, timedelta

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import featured
import teams
from main import ApiFootballError, api_get
from matches import DEMO_FIXTURE_ID, MatchRegistry, summarize_fixture
from users import UserError, Users, alert_status

registry = MatchRegistry()
users = Users()


@asynccontextmanager
async def lifespan(_app):
    # Track covered matches (chosen with feature.py) in the background.
    registry.start_featured_watcher()
    yield


app = FastAPI(title="Pulse API", lifespan=lifespan)

# Let the web app call this API from the browser during development.
# Add your deployed frontend's URL here when you have one.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",  # React / Next.js
        "http://localhost:5173",  # Vite
    ],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["*"],
)

# API-Football plans have a daily request limit, so reuse results for a
# while instead of calling the API on every page load.
TODAY_CACHE_SECONDS = 30 * 60
FUTURE_CACHE_SECONDS = 6 * 60 * 60  # tomorrow's list barely changes; voting reads it often
_today_cache = {}  # date -> {"data", "fetched_at"}


# ---------- Auth ----------

def _token(authorization):
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def optional_user(authorization: str | None = Header(None)):
    return users.user_for_token(_token(authorization))


def current_user(user=Depends(optional_user)):
    if user is None:
        raise HTTPException(status_code=401, detail="Please log in.")
    return user


class Credentials(BaseModel):
    email: str
    password: str


class FavoriteTeam(BaseModel):
    id: int
    name: str
    logo: str | None = None


class ProfileUpdate(BaseModel):
    favorite_teams: list[FavoriteTeam] | None = None  # [] = no favorites
    auto_notify: bool | None = None
    window_minutes: int | None = None
    onboarded: bool | None = None


class Vote(BaseModel):
    fixture_id: int


class Subscribe(BaseModel):
    team: str = "both"


def _user_error(e):
    return HTTPException(status_code=400, detail=str(e))


@app.post("/auth/signup")
def sign_up(body: Credentials):
    try:
        token, user = users.sign_up(body.email, body.password)
    except UserError as e:
        raise _user_error(e)
    return {"token": token, "user": user}


@app.post("/auth/login")
def log_in(body: Credentials):
    try:
        token, user = users.log_in(body.email, body.password)
    except UserError as e:
        raise HTTPException(status_code=401, detail=str(e))
    return {"token": token, "user": user}


@app.post("/auth/logout")
def log_out(authorization: str | None = Header(None)):
    users.log_out(_token(authorization) or "")
    return {"ok": True}


@app.get("/me")
def me(user=Depends(current_user)):
    return user


@app.patch("/me")
def update_me(body: ProfileUpdate, user=Depends(current_user)):
    try:
        return users.update(
            user["id"],
            favorite_teams=None if body.favorite_teams is None else [t.model_dump() for t in body.favorite_teams],
            auto_notify=body.auto_notify,
            window_minutes=body.window_minutes,
            onboarded=body.onboarded,
        )
    except UserError as e:
        raise _user_error(e)


# ---------- Teams ----------

@app.get("/teams/popular")
def popular_teams():
    return teams.popular()


@app.get("/teams/search")
def search_teams(q: str = Query(..., min_length=3), user=Depends(current_user)):
    """Uses one API request per new search."""
    try:
        return teams.search(q)
    except ApiFootballError as e:
        raise HTTPException(status_code=502, detail=str(e))


# ---------- Covered matches and alerts ----------

def _covered_match(fixture_id, user):
    state = registry.get(fixture_id) or {}
    fixture = state.get("fixture")
    item = {"fixture_id": fixture_id, "fixture": fixture, "tracking": state.get("tracking", "starting")}
    if user:
        item["alerts"] = alert_status(user, fixture, users.subscription(user["id"], fixture_id))
    return item


@app.get("/featured")
def covered_matches(user=Depends(optional_user)):
    """Matches that get alerts, with whether this user gets them / should be asked."""
    return [_covered_match(e["fixture_id"], user) for e in featured.entries()]


@app.post("/me/subscriptions/{fixture_id}")
def subscribe(fixture_id: int, body: Subscribe, user=Depends(current_user)):
    if not featured.is_featured(fixture_id):
        raise HTTPException(status_code=400, detail="Alerts aren't available for this match.")
    try:
        users.subscribe(user["id"], fixture_id, body.team)
    except UserError as e:
        raise _user_error(e)
    return _covered_match(fixture_id, user)


@app.delete("/me/subscriptions/{fixture_id}")
def unsubscribe(fixture_id: int, user=Depends(current_user)):
    users.decline(user["id"], fixture_id)
    return _covered_match(fixture_id, user)


@app.get("/matches/{fixture_id}")
def match_state(fixture_id: int, user=Depends(optional_user)):
    """Open to guests too; logged-in users also get their alert settings."""
    state = registry.get(fixture_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Alerts aren't available for this match.")
    if user and featured.is_featured(fixture_id):
        state["my_alerts"] = alert_status(user, state["fixture"], users.subscription(user["id"], fixture_id))
    return state


@app.post("/matches/{fixture_id}/track")
def track_match(fixture_id: int):
    """Only the demo can be started from the app. Real matches are chosen
    with feature.py, so users can't use up the daily request limit."""
    if fixture_id != DEMO_FIXTURE_ID:
        raise HTTPException(status_code=403, detail="Matches are chosen with feature.py.")
    return registry.track(fixture_id)


# ---------- Fixtures ----------

@app.get("/health")
def health():
    return {"status": "ok"}


def _fixtures_for(day):
    """A day's matches: one API request, then cached (30 min; 6 h for future days)."""
    key = day.isoformat()
    ttl = FUTURE_CACHE_SECONDS if day > date_type.today() else TODAY_CACHE_SECONDS
    cached = _today_cache.get(key)
    if cached is None or time.time() - cached["fetched_at"] > ttl:
        try:
            fixtures, remaining = api_get("/fixtures", {"date": key})
        except ApiFootballError as e:
            raise HTTPException(status_code=502, detail=str(e))
        cached = {
            "data": {"fixtures": [summarize_fixture(f) for f in fixtures], "remaining_requests": remaining},
            "fetched_at": time.time(),
        }
        _today_cache[key] = cached
    return cached["data"]


@app.get("/fixtures/today")
def fixtures_today(date: date_type | None = None):
    """All of a day's matches.

    Open to guests, so only yesterday, today and tomorrow are allowed: that
    caps how many requests strangers can cause. Kickoff times are returned as
    timestamps, so the app shows them in the viewer's own timezone.
    """
    today = date_type.today()
    day = date or today
    if abs((day - today).days) > 1:
        raise HTTPException(status_code=400, detail="Only yesterday, today or tomorrow.")
    return _fixtures_for(day)


# ---------- Voting for tomorrow's streamed match ----------

def _vote_day():
    return date_type.today() + timedelta(days=1)


@app.get("/votes")
def vote_standings(user=Depends(optional_user)):
    """Tomorrow's vote: standings, this user's vote, and whether it's decided.
    The most votes doesn't decide it on its own: the owner picks with feature.py."""
    day = _vote_day()
    by_id = {f["id"]: f for f in _fixtures_for(day)["fixtures"]}
    tally = users.tally(day.isoformat())
    streamed = [e["fixture_id"] for e in featured.entries() if e["fixture_id"] in by_id]
    return {
        "date": day.isoformat(),
        "total_votes": sum(n for _, n in tally),
        "standings": [{"fixture": by_id[fid], "votes": n} for fid, n in tally if fid in by_id],
        "my_vote": users.my_vote(user["id"], day.isoformat()) if user else None,
        "decided": by_id[streamed[0]] if streamed else None,
    }


@app.post("/votes")
def cast_vote(body: Vote, user=Depends(current_user)):
    day = _vote_day()
    if body.fixture_id not in {f["id"] for f in _fixtures_for(day)["fixtures"]}:
        raise HTTPException(status_code=400, detail="You can only vote for one of tomorrow's matches.")
    users.vote(user["id"], day.isoformat(), body.fixture_id)
    return vote_standings(user)


@app.delete("/votes")
def remove_vote(user=Depends(current_user)):
    users.remove_vote(user["id"], _vote_day().isoformat())
    return vote_standings(user)
