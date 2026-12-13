#!/usr/bin/env python3
"""Minimal Miele 3rd Party API client (stdlib only) for feasibility testing.

Usage:
  python3 miele.py login      # one-time OAuth2 authorization (paste redirect URL)
  python3 miele.py devices    # list devices (find your WSG 363 id)
  python3 miele.py state [ID] # state of one device (default: first device)
  python3 miele.py actions [ID]
  python3 miele.py raw PATH   # GET any path under /v1, e.g. raw /devices

Config comes from .env in this dir: MIELE_CLIENT_ID, MIELE_CLIENT_SECRET,
optional MIELE_REDIRECT_URI, MIELE_PROVIDER (new|legacy), MIELE_VG (e.g. en-GB).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILE = os.path.join(HERE, "token.json")
API = "https://api.mcs3.miele.com/v1"
PROVIDERS = {
    "new": ("https://auth.domestic.miele-iot.com/partner/realms/mcs/protocol/openid-connect/auth",
            "https://auth.domestic.miele-iot.com/partner/realms/mcs/protocol/openid-connect/token"),
    "legacy": ("https://api.mcs3.miele.com/thirdparty/login",
               "https://api.mcs3.miele.com/thirdparty/token"),
}


def log(level, msg, **kv):
    extra = " ".join(f"{k}={v}" for k, v in kv.items())
    print(f"{time.strftime('%H:%M:%S')} {level} [miele] {msg} {extra}".rstrip(), file=sys.stderr)


def load_env():
    path = os.path.join(HERE, ".env")
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))
    cfg = {
        "id": os.environ.get("MIELE_CLIENT_ID"),
        "secret": os.environ.get("MIELE_CLIENT_SECRET"),
        "redirect": os.environ.get("MIELE_REDIRECT_URI", "http://localhost/callback"),
        "provider": os.environ.get("MIELE_PROVIDER", "new"),
        "vg": os.environ.get("MIELE_VG", "en-GB"),
    }
    if not cfg["id"] or not cfg["secret"]:
        sys.exit("Missing MIELE_CLIENT_ID / MIELE_CLIENT_SECRET in .env")
    if cfg["provider"] not in PROVIDERS:
        sys.exit("MIELE_PROVIDER must be 'new' or 'legacy'")
    log("INFO", "config", provider=cfg["provider"], redirect=cfg["redirect"], vg=cfg["vg"],
        client_id=cfg["id"][:4] + "...")
    return cfg


def http(method, url, data=None, headers=None):
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read().decode()
            log("INFO", "http ok", method=method, url=url.split("?")[0], status=r.status,
                ms=int((time.time() - t0) * 1000))
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        log("ERROR", "http failed", method=method, url=url.split("?")[0], status=e.code,
            ms=int((time.time() - t0) * 1000), body=e.read().decode()[:300])
        sys.exit(1)
    except urllib.error.URLError as e:
        log("ERROR", "network failed", url=url.split("?")[0], msg=e.reason)
        sys.exit(1)


def save_token(tok):
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    with open(TOKEN_FILE, "w") as f:
        json.dump(tok, f, indent=2)
    os.chmod(TOKEN_FILE, 0o600)


def login(cfg):
    auth_url, token_url = PROVIDERS[cfg["provider"]]
    q = {"response_type": "code", "client_id": cfg["id"],
         "redirect_uri": cfg["redirect"], "state": "miele", "vgInformationSelector": cfg["vg"]}
    if cfg["provider"] == "new":
        q["scope"] = "openid"
    print("\n1) Open this URL in a browser and log in with your Miele account:\n")
    print(auth_url + "?" + urllib.parse.urlencode(q))
    print("\n2) After consent the browser is redirected to your redirect URI (the page may fail"
          "\n   to load - that's fine). Paste the full URL from the address bar:\n")
    redirected = input("> ").strip()
    code = urllib.parse.parse_qs(urllib.parse.urlparse(redirected).query).get("code", [None])[0]
    if not code:
        sys.exit("No 'code' parameter found in that URL")
    tok = http("POST", token_url, {
        "grant_type": "authorization_code", "code": code, "redirect_uri": cfg["redirect"],
        "client_id": cfg["id"], "client_secret": cfg["secret"], "vgInformationSelector": cfg["vg"]},
        {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    save_token(tok)
    log("INFO", "login ok, token saved", file=TOKEN_FILE, expires_in=tok.get("expires_in"))


def access_token(cfg):
    if not os.path.exists(TOKEN_FILE):
        sys.exit("No token yet - run: python3 miele.py login")
    tok = json.load(open(TOKEN_FILE))
    if time.time() < tok["expires_at"]:
        return tok["access_token"]
    log("INFO", "access token expired, refreshing")
    new = http("POST", PROVIDERS[cfg["provider"]][1], {
        "grant_type": "refresh_token", "refresh_token": tok["refresh_token"],
        "client_id": cfg["id"], "client_secret": cfg["secret"]},
        {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    new.setdefault("refresh_token", tok["refresh_token"])
    save_token(new)
    return new["access_token"]


def api_get(cfg, path):
    return http("GET", API + path, headers={
        "Authorization": "Bearer " + access_token(cfg), "Accept": "application/json",
        "Accept-Language": "en"})


# processAction codes from the Miele API docs
PROCESS_ACTIONS = {"start": 1, "stop": 2, "pause": 3}


def api_put(cfg, path, payload):
    return http("PUT", API + path, json.dumps(payload).encode(), {
        "Authorization": "Bearer " + access_token(cfg), "Content-Type": "application/json",
        "Accept": "application/json"})


def process_action(cfg, name, dev):
    code = PROCESS_ACTIONS[name]
    offered = api_get(cfg, f"/devices/{dev}/actions").get("processAction", [])
    if code not in offered:
        log("ERROR", "action not offered by machine in its current state",
            action=name, code=code, offered=offered)
        sys.exit(2)
    log("INFO", "sending action", device=dev, action=name, code=code)
    api_put(cfg, f"/devices/{dev}/actions", {"processAction": code})
    time.sleep(3)
    st = api_get(cfg, f"/devices/{dev}/state")
    log("INFO", "state after action", status=st["status"]["value_localized"],
        program=st["ProgramID"]["value_localized"])


def first_device(cfg):
    devs = api_get(cfg, "/devices")
    if not devs:
        sys.exit("No devices returned")
    return next(iter(devs))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    cfg = load_env()
    if cmd == "login":
        return login(cfg)
    if cmd == "devices":
        out = api_get(cfg, "/devices")
    elif cmd in ("state", "actions"):
        dev = args[0] if args else first_device(cfg)
        out = api_get(cfg, f"/devices/{dev}/{cmd}")
    elif cmd in PROCESS_ACTIONS:
        return process_action(cfg, cmd, args[0] if args else first_device(cfg))
    elif cmd == "raw" and args:
        out = api_get(cfg, args[0])
    else:
        sys.exit(__doc__)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
