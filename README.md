# This is a project where I will be working on creating an app that will have a momentum tracker that will give notifications upon the users preference

## Running the API

```
source venv/bin/activate
pip install -r requirements.txt
uvicorn api:app --reload
```

Interactive docs: http://localhost:8000/docs

| Endpoint | What it does | API-Football requests |
|---|---|---|
| `GET /health` | Check the server is up | 0 |
| `GET /fixtures/live` | Live matches | 1 per minute at most (cached) |
| `GET /fixtures/today?date=&tz=` | A day's matches | 1 per 30 min (cached) |
| `POST /matches/{id}/track` | Start following a match in the background | ~90–100 per game |
| `GET /matches/{id}` | Score, stats, last-10-minute stats and alerts | 0 |
| `DELETE /matches/{id}/track` | Stop following | 0 |
| `GET /matches` | All matches being followed | 0 |

Fixture id `0` is a simulated demo match (about 4 minutes, no requests).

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
