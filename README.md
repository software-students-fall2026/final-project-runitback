# RunItBack

The Flask web app checks the Flask API over HTTP. For feature work see [API.md](API.md) and the
[shared example](tests/dinner.json). Run `web/.venv/bin/python -m pytest tests/test_contracts.py`
in the web environment below to check the example. Authentication and
group features are still in development.

## Run locally

Use Python 3.12 and two terminals. Start each in the repository root.
These commands use a Unix-compatible shell on macOS or Linux.

### Terminal 1 — API

```sh
cd api
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [the health endpoint](http://127.0.0.1:5002/api/health). Expect HTTP 200
and `{"status":"ok"}`.

### Terminal 2 — web app

```sh
cd web
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

After the first installation, start each service from its own directory with
`source .venv/bin/activate` followed by `python app.py`.

## Check the connection

1. Open [RunItBack](http://127.0.0.1:5001/). Expect **Backend API: Connected**
   and a new `GET /api/health` with status 200 in terminal 1.
2. Press Control+C in terminal 1 only. Refresh the web page. Expect
   **Backend API: Unavailable**. Terminal 2 should still be running.
3. Run `python app.py` again in terminal 1. Refresh the web page. Expect
   **Backend API: Connected** and another request in the API log.
4. Press Control+C in both terminals to stop the servers.

## Change the API address

The web app reads `API_URL` at startup and defaults to `http://127.0.0.1:5002`.
Set it to the API base URL. The web app appends `/api/health` and accepts a
trailing slash. To try a different port, stop both servers, then run these
commands in their respective terminals with the environments still active.

- In `api/`, run `python -m flask --app app run --port 5082`.
- In `web/`, run `API_URL=http://127.0.0.1:5082/ python app.py`.

Refresh the web page and check the request in the API log. The override
applies only to that command. Restart both with `python app.py` to use the defaults.

## Run the tests

After installing both environments, run the following from the repository
root. The web environment currently includes all dependencies needed by the
API and privacy tests. Neither server needs to be running.

```sh
web/.venv/bin/python -m coverage run --source=api,web --omit='*/tests/*,*/.venv/*' -m pytest
web/.venv/bin/python -m coverage report -m
```

Check the 80% threshold separately for each application from the root.

```sh
api/.venv/bin/python -m coverage run --source=api --omit='*/tests/*,*/.venv/*' -m pytest api
api/.venv/bin/python -m coverage report -m --fail-under=80
web/.venv/bin/python -m coverage run --source=web --omit='*/tests/*,*/.venv/*' -m pytest web
web/.venv/bin/python -m coverage report -m --fail-under=80
```

Inside either subsystem with its environment active, `python -m pytest tests`
runs just that suite. Web tests simulate responses and check the exact URL
requested. Use the browser steps above to check the live connection.
