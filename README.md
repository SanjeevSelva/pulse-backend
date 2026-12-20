# This is a project where I will be working on creating an app that will have a momentum tracker that will give notifications upon the users preference

## Running the API

```
source venv/bin/activate
pip install -r requirements.txt
uvicorn api:app --reload
```

- `GET /health` – check the server is up
- `GET /fixtures/live` – current live matches (cached for 60 seconds)
- Interactive docs: http://localhost:8000/docs

Needs `API_FOOTBALL_KEY` set in a `.env` file.
