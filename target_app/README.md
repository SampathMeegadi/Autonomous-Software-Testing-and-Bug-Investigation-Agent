# Demo Shop — bundled application under test

A small FastAPI web app the agent can test end to end without internet access, and whose
source the mutation runner mutates to measure how many injected bugs the generated suite catches.

```bash
# from this folder, using the backend virtualenv
python -m uvicorn app:app --port 8080
```

Features: login (with per-session lockout after 3 failures), account page, logout, registration
with field validation, products, cart with a 5-per-item limit, and checkout that requires login.

The agent learns this app's flows, test accounts and messages from
`backend/rag/corpus/demo_shop_*.md` — keep those docs in sync when you change the app.
Functions whose `def` line ends with `# no-mutate` are HTML/session plumbing and are excluded
from mutation testing.
