# miele

Feasibility test for controlling a Miele **WSG 363** washing machine (techType `WSG363`,
XKM module `EK057S`) through the official **Miele 3rd Party API**.

Status (2026-12-13): **working** for read + basic actions. Not developed further for now.

## TL;DR

```bash
cp .env.example .env        # fill in MIELE_CLIENT_ID / MIELE_CLIENT_SECRET
python3 miele.py login      # one-time OAuth, interactive (browser + paste URL)
python3 miele.py devices    # list appliances (device id = fabNumber)
python3 miele.py state      # current state of first device
python3 miele.py actions    # actions the machine accepts *right now*
python3 miele.py stop       # start | stop | pause (refused if not offered)
python3 miele.py raw /devices/<id>/programs
```

Stdlib-only Python 3 (no pip installs). Logs go to stderr with `key=value` pairs
(HTTP method, URL, status, duration, error body).

## Key facts learned

### No local LAN API
The machine is on the LAN (192.168.0.203) but there is **no official local API**.
Everything goes through Miele's cloud: `https://api.mcs3.miele.com/v1`, OAuth 2.0,
Authorization Code grant only.

### Getting credentials
1. Developer account at <https://developer.miele.com>, register an app ->
   client ID + client secret.
2. The redirect URI registered in the portal must match `MIELE_REDIRECT_URI` exactly
   (we use `http://localhost/callback`).
3. The **first client ID was rejected** by both providers ("Client not found" /
   `invalid_client`). A second, newly generated one worked. If credentials are rejected,
   regenerate / wait for activation rather than debugging the code.

### OAuth provider: use `legacy` (for now)
Miele has two providers (see <https://developer.miele.com/docs/authorization>):

| Provider | Auth / Token URLs | Result for our client |
|---|---|---|
| `new` | `auth.domestic.miele-iot.com/partner/realms/mcs/protocol/openid-connect/{auth,token}` | HTTP 400 "Client not found." (even though BE is listed as supported) |
| `legacy` | `api.mcs3.miele.com/thirdparty/{login,token}` | **Works** |

`.env` therefore has `MIELE_PROVIDER=legacy`. Miele says legacy will be phased out;
if it stops working, try `new` again.

Quick check whether a client ID is recognised, without logging in:
open the login URL printed by `python3 miele.py login` (or curl it) - "Client not found"
or `invalid_client` means the credentials are the problem, a login form means they are OK.

### Login flow
- `login` prints a URL; log in with the normal Miele app account, country **Belgium**
  (`MIELE_VG=en-BE`).
- The browser is redirected to `http://localhost/callback?code=BE_...&state=miele` and
  shows "site cannot be reached" - **that is expected**. Copy that URL and paste it at the
  prompt (codes are single-use and short-lived).
- `token.json` (mode 600) is written; legacy tokens last **30 days** (`expires_in=2592000`)
  and are refreshed automatically with the refresh token. If refresh fails, rerun `login`.

### API behaviour observed on the WSG 363
- `GET /devices` returns one device keyed by its fabNumber.
- `remoteEnable`: `fullRemoteControl: true`, `mobileStart: false`.
- `GET/PUT /devices/{id}/programs` -> 400 "Device ... is not in the correct state" unless
  **MobileStart** is enabled on the machine (not tested further).
- `processAction` codes: `1`=start, `2`=stop, `3`=pause. Always read `GET /actions` first;
  unavailable actions are rejected with 400, e.g.
  `Action PAUSE is not available. Currently available Actions are: List(STOP)`.
- `PUT /actions {"powerOff": true}` / `{"powerOn": true}` work (204) when offered.
- `status` raw values seen: `1`=Off, `6`=Pause, `9`=Cancelled.
- **A 204 does not mean the machine obeyed.** Always re-read `/state` afterwards.

## Incident: program stuck in Pause (2026-12-13)

Symptom: a Cottons program sat in **Pause** since the morning (phase "Main wash",
remaining 51 min, elapsed 0, no fault/door signals, door openable). The machine would
not let us change any option (temperature, eco...) and offered no way to cancel.
Switching off for 1 h did not help - the paused program came back.

What the API could and could not do:

| Attempt | API | Machine |
|---|---|---|
| `processAction: 2` (stop), x3, watched 60 s | 204 | **ignored**, still Pause |
| `processAction: 3` / `1` (pause / start) | 400 not available | - |
| `powerOff` then `powerOn` | 204 / 204 | Off, then **back to the same paused program** |
| `GET/PUT /programs` | 400 not in correct state | - |

**Fix that worked (on the machine itself):**
1. Resume the paused program (let it run).
2. Turn the program selector to **Off**.
3. Turn it back to **Cotton** -> the machine asks whether to **cancel** the program -> confirm.

After that the API reported `status=Cancelled`, no pending actions, and new programs could
be configured normally. Lesson: a program in Pause may not be cancellable; get it running
first, then change the selector to trigger the cancel prompt.

## Files

| File | Purpose | In git |
|---|---|---|
| `miele.py` | CLI client (login, devices, state, actions, start/stop/pause, raw) | yes |
| `.env.example` | Config template | yes |
| `.env` | Real client ID/secret | **no** |
| `token.json` | OAuth tokens | **no** |
| `mynotes.md` | Personal scratch notes | **no** |

## Possible next steps (not done)
- Enable MobileStart on the machine and test `PUT /programs` (start a program with options).
- Wrap as a small service (poll state, notify when a wash finishes) with `GET /health`;
  register it in `~/inventory/inventory.csv` first to get a project ID / port.
- Alternatively use the Home Assistant Miele integration (same cloud API and credentials).
