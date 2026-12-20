# This is a project where I will be working on creating an app that will have a momentum tracker that will give notifications upon the users preference

## Running the API

```
source venv/bin/activate
pip install -r requirements.txt
uvicorn api:app --reload
```

Interactive docs: http://localhost:8000/docs

## Choosing the covered match

The free API plan covers about one match a day. Choose it the day before:

```
python feature.py 1557517          # cover a match
python feature.py --list           # see covered matches
python feature.py --remove 1557517 # stop covering it
```

The running server picks this up within 2 minutes and tracks the match on
its own (one request when added, then ~90–100 during the game).

## Endpoints

| Endpoint | What it does | API-Football requests |
|---|---|---|
| `POST /auth/signup`, `POST /auth/login`, `POST /auth/logout` | Accounts | 0 |
| `GET /me`, `PATCH /me` | Profile: favorite team, notify every time, alert window (5/10/15) | 0 |
| `GET /featured` | Covered matches, with whether this user gets alerts or should be asked | 0 |
| `POST /me/subscriptions/{id}`, `DELETE ...` | Turn alerts on/off for a covered match | 0 |
| `GET /matches/{id}` | Score, stats, 5/10/15-minute stats and alerts | 0 |
| `GET /teams/popular` | Clubs to pick a favorite from | 0 |
| `GET /teams/search?q=` | Search all clubs | 1 per new search |
| `GET /fixtures/today?date=&tz=` | A day's matches | 1 per 30 min (cached) |
| `POST /matches/0/track` | Start the demo match | 0 |

Fixture id `0` is a simulated demo match (about 4 minutes, no requests).
Accounts and covered matches are stored in `data/` (not committed).

Needs `API_FOOTBALL_KEY` set in a `.env` file.

## Tracking from the terminal

```
python tracker.py --fixture 1557517 --team both   # home | away | both
python tracker.py --demo                          # preview alert styles
```

## Tests

```
python -m unittest -v
```
