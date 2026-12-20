import time

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from main import ApiFootballError, get_live_fixtures

app = FastAPI(title="Pulse API")

# Let the web app call this API from the browser during development.
# Add your deployed frontend's URL here when you have one.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",  # React / Next.js
        "http://localhost:5173",  # Vite
    ],
    allow_methods=["GET"],
    allow_headers=["*"],
)

# API-Football plans have a daily request limit, so reuse the last result
# for a short time instead of calling the API on every page load.
CACHE_SECONDS = 60
_cache = {"data": None, "fetched_at": 0.0}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/fixtures/live")
def live_fixtures():
    now = time.time()
    if _cache["data"] is None or now - _cache["fetched_at"] > CACHE_SECONDS:
        try:
            _cache["data"] = get_live_fixtures()
        except ApiFootballError as e:
            raise HTTPException(status_code=502, detail=str(e))
        _cache["fetched_at"] = now
    return _cache["data"]
