"""Deploy guard for home's Cloudflare Workers: home deploys them, remembers every deployment it
made, and raises the alarm when Cloudflare shows one it didn't make (someone else has the API token).
Workers: `site` (this folder) and `play` (lan-tabletop/deploy/play, the tabletop's play address).

  python3 tools/guard.py [--worker W] baseline     take every current deployment as home's
  python3 tools/guard.py [--worker W] deploy       deploy now and remember it   (just deploy / just play-deploy)
  python3 tools/guard.py [--worker W] secret NAME  set secret NAME from stdin and remember the deployment
                                                   that makes (a secret change is a deployment too)
                                                   (just key: SITE_KEY / just play-secret: HOME_KEY)
  python3 tools/guard.py daily                     every worker: check for foreign deployments, alarm,
                                                   then redeploy it from its folder so tampering lasts a
                                                   day at most (site-guard service)
W defaults to site; `secret` without NAME means SITE_KEY.

Why a list and not the author: everything done with the token shows the token owner's email, so
an attacker looks exactly like home. Only home can write the list (~/.config/site-feed/deployments.json).
Alarms go to the human through Shelves (an urgent request, shown by Aide); if that fails, a task.
The Cloudflare token comes from ~/.config/site-feed/cloudflare.env. For tests: WRANGLER overrides
the wrangler command, SITE_GUARD_CONF the config folder, SITE_GUARD_ALARM_FILE where alarms go,
PLAY_DIR the play worker's folder.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONF = Path(os.environ.get("SITE_GUARD_CONF", Path.home() / ".config/site-feed"))
CF_ENV = CONF / "cloudflare.env"
PLAY_DIR = Path(os.environ.get("PLAY_DIR") or ROOT.parent / "lan-tabletop" / "deploy" / "play")
# worker -> (folder its wrangler config lives in, home's record of its deployments)
WORKERS = {
    "site": (ROOT, CONF / "deployments.json"),
    "play": (PLAY_DIR, CONF / "deployments-play.json"),
}
SHELVES_PY = Path("/opt/shelves/venv/bin/python")
PROJECT = "site"


class GuardError(Exception):
    pass


def cf_env() -> dict[str, str]:
    env = dict(os.environ)
    if CF_ENV.is_file():
        for line in CF_ENV.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("'\"")
    return env


def wrangler(*args: str, stdin: str | None = None, worker: str = "site") -> str:
    if "WRANGLER" in os.environ:
        cmd = shlex.split(os.environ["WRANGLER"])
    else:
        if not (ROOT / "node_modules/.bin/wrangler").exists():
            subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
        cmd = [str(ROOT / "node_modules/.bin/wrangler")]
    r = subprocess.run(cmd + list(args), cwd=WORKERS[worker][0], env=cf_env(), capture_output=True, text=True,
                       input=stdin)
    if r.returncode:
        raise GuardError(f"wrangler {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return r.stdout


def deployments(worker: str = "site") -> list[dict]:
    out = wrangler("deployments", "list", "--json", worker=worker)
    data = json.loads(out[out.find("["):])          # skip any banner lines before the JSON
    if not all(isinstance(d, dict) and "id" in d for d in data):
        raise GuardError("unexpected `wrangler deployments list --json` output")
    return sorted(data, key=lambda d: d.get("created_on", ""))


def known(worker: str = "site") -> set[str] | None:
    state = WORKERS[worker][1]
    return set(json.loads(state.read_text())["ids"]) if state.is_file() else None


def remember(ids, worker: str = "site") -> None:
    state = WORKERS[worker][1]
    CONF.mkdir(parents=True, exist_ok=True)
    ids = sorted((known(worker) or set()) | set(ids))
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps({"ids": ids}, indent=1))
    tmp.replace(state)


def as_home(*args: str, stdin: str | None = None, worker: str = "site") -> None:
    """Run a wrangler command that creates a deployment, and remember exactly the one it created
    (the list before and after are compared, so a deployment someone else makes meanwhile is not
    mistaken for home's). A worker home has never recorded starts from what exists now, so its
    first deploy through the guard doesn't turn its earlier deployments into a false alarm."""
    before = {d["id"] for d in deployments(worker)}
    if known(worker) is None:
        remember(before, worker)
    wrangler(*args, stdin=stdin, worker=worker)
    new = [d["id"] for d in deployments(worker) if d["id"] not in before]
    if len(new) != 1:
        raise GuardError(f"expected one new deployment, found {len(new)}; nothing recorded (daily check will report it)")
    remember(new, worker)


def deploy(message: str, worker: str = "site") -> None:
    as_home("deploy", "--message", message, worker=worker)


def alarm(text: str, urgent: bool) -> None:
    """An urgent request on the human's phone (via Shelves' needs-you feed); a task if that fails."""
    kind = "blocker" if urgent else "question"
    if "SITE_GUARD_ALARM_FILE" in os.environ:          # tests
        with open(os.environ["SITE_GUARD_ALARM_FILE"], "a") as f:
            f.write(f"{kind}: {text}\n")
        return
    code = ("import sys\nfrom shelves import config as C\nfrom shelves.cli import _store\n"
            "_store(C.load(None)).ask(sys.argv[1], 'shelves', sys.argv[2], sys.argv[3])")
    try:
        subprocess.run([str(SHELVES_PY), "-c", code, PROJECT, kind, text], check=True, capture_output=True, timeout=60)
        return
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        subprocess.run(["shelves", "task", "add", PROJECT, text[:120], "--goal", text, "--priority", "1",
                        "--by", "site-guard", "--if-none-open"], check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        print(f"ALARM (could not reach Shelves): {text}", file=sys.stderr)


LABEL = {"site": "Website", "play": "Tabletop play address"}
REPAIR = {"site": "run `just key` in projects/site", "play": "run `just key` in projects/site and `just play-secret` in projects/lan-tabletop"}


def daily_one(worker: str) -> int:
    label = LABEL[worker]
    try:
        mine = known(worker)
        deps = deployments(worker)
        if mine is None:                                  # first run: what exists now is home's
            remember((d["id"] for d in deps), worker)
            print(f"{worker}: first run: {len(deps)} deployment(s) taken as home's")
        else:
            foreign = [d for d in deps if d["id"] not in mine]
            if foreign:
                lines = "; ".join(f"{d['id'][:8]} at {d.get('created_on', '?')} via {d.get('source', '?')}" for d in foreign)
                alarm(f"{label}: Cloudflare shows deployment(s) home did not make: " + lines + ". Someone else may have "
                      "the Cloudflare API token. Home has redeployed it from the repo. Now: revoke the token "
                      "(dash.cloudflare.com > My Profile > API Tokens), make a new one, put it in "
                      f"~/.config/site-feed/cloudflare.env, {REPAIR[worker]}, and check the dashboard "
                      "for other Workers or routes you didn't make.", urgent=True)
                remember((d["id"] for d in foreign), worker)   # alarm once per deployment, not every day
                print(f"{worker}: ALARM: {len(foreign)} foreign deployment(s): {lines}")
        deploy("site-guard daily redeploy", worker)
        print(f"{worker}: redeployed")
        return 0
    except (GuardError, subprocess.CalledProcessError, json.JSONDecodeError) as e:
        alarm(f"{label} guard could not check or redeploy the {worker} worker: {e}. Common causes: the Cloudflare "
              "token was revoked or changed, or Cloudflare was unreachable. Run `just deploy` in projects/site "
              "(or `just play-deploy` in projects/lan-tabletop) to see.", urgent=False)
        print(f"{worker}: error: {e}", file=sys.stderr)
        return 1


def daily() -> int:
    """Every worker whose folder exists here; one failing doesn't skip the others."""
    results = [daily_one(w) for w, (folder, _) in WORKERS.items() if (folder / "wrangler.jsonc").is_file()]
    return 1 if any(results) else 0


def main() -> int:
    args = sys.argv[1:]
    worker = "site"
    if args[:1] == ["--worker"] and len(args) > 1:
        worker, args = args[1], args[2:]
    if worker not in WORKERS:
        print(f"unknown worker {worker!r} (have: {', '.join(WORKERS)})", file=sys.stderr)
        return 2
    cmd = args[0] if args else ""
    if cmd == "daily":
        return daily()
    try:
        if cmd == "deploy":
            deploy("deploy from home", worker)
            print(f"{worker}: deployed and recorded")
        elif cmd == "baseline":
            deps = deployments(worker)
            remember((d["id"] for d in deps), worker)
            print(f"{worker}: {len(deps)} deployment(s) taken as home's")
        elif cmd == "secret":
            name = args[1] if len(args) > 1 else "SITE_KEY"
            as_home("secret", "put", name, stdin=sys.stdin.read(), worker=worker)
            print(f"{worker}: {name} set; its deployment recorded as home's")
        else:
            print(__doc__)
            return 2
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
