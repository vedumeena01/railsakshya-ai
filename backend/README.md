# Backend

FastAPI on `http://127.0.0.1:8010`, one worker, SQLite. Contract: [contracts/API_CONTRACT.md](../contracts/API_CONTRACT.md).

| File | Purpose |
|---|---|
| `api.py` | Endpoints, input checks, access roles |
| `service.py` | Work queue, judging, reviews, restart recovery |
| `store.py` | Append-only database and hash-chained activity log |
| `present.py` | Engine results in the form of the contract |
| `report.py` | Evidence and daily reports |
| `contract.py` | Data types; `contracts/openapi.yaml` is generated from them |
| `config.py` | Settings from environment variables, see `.env.example` |

Take the `judging` lock before a database transaction, never the other way round (`tests/test_api.py` checks this).
