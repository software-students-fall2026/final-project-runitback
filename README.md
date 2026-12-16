# RunItBack

RunItBack will help groups split expenses and record repayments. The Flask
API exposes a health endpoint. No accounts,
database or credentials are needed.

## Run locally

Use Python 3.12 and start in the repository root.
These commands use a Unix-compatible shell on macOS or Linux.

### API

```sh
cd api
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [the health endpoint](http://127.0.0.1:5002/api/health). Expect HTTP 200
and `{"status":"ok"}`.

## Run the tests

Run from the repository root to check coverage for each installed application.

```sh
api/.venv/bin/python -m coverage run --source=api --omit='*/tests/*,*/.venv/*' -m pytest api
api/.venv/bin/python -m coverage report -m --fail-under=80
```
