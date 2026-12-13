---
inclusion: always
---

# Miele project context

- Goal: control a Miele WSG 363 washing machine via the **Miele 3rd Party cloud API**
  (`https://api.mcs3.miele.com/v1`). There is no local LAN API; the machine's LAN IP is irrelevant.
- Full findings, OAuth quirks and the "stuck in Pause" incident: #[[file:README.md]]
- Client: `miele.py` (stdlib-only Python). Config in `.env` (never commit), tokens in `token.json` (never commit, never print).
- OAuth: use `MIELE_PROVIDER=legacy`; the new provider returned "Client not found" for our client.
  `login` is interactive (browser + paste redirected URL) - the user must run it, not the agent.
- Before any `PUT /actions`, read `GET /actions` and only send what is offered; after it, re-read `/state`
  (a 204 does not guarantee the machine obeyed).
- Ask the user before sending actions that change the physical machine (start/stop/pause/power).
- Not a service yet: no port / inventory ID. If it becomes one, register it in `~/inventory/inventory.csv`
  first and add the standard `/health` endpoint.
