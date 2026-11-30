"""Website guard: home deploys the site, remembers every deployment it made, and raises the
alarm when Cloudflare shows one it didn't make (someone else has the API token).

  python3 tools/guard.py baseline  take every current deployment as home's  (just deploy, first time:
                                   that deploy runs wrangler directly so its prompts are visible)
  python3 tools/guard.py deploy    deploy now and remember it               (just deploy)
  python3 tools/guard.py secret    set SITE_KEY from stdin and remember the deployment that makes
                                   (a secret change is a deployment too)    (just key)
  python3 tools/guard.py daily     check for foreign deployments, alarm, then redeploy from this
                                   folder so any tampering lasts a day at most (site-guard service)

Why a list and not the author: everything done with the token shows the token owner's email, so
an attacker looks exactly like home. Only home can write the list (~/.config/site-feed/deployments.json).
Alarms go to the human through Shelves (an urgent request, shown by Aide); if that fails, a task.
The Cloudflare token comes from ~/.config/site-feed/cloudflare.env. For tests: WRANGLER overrides
the wrangler command, SITE_GUARD_CONF the config folder, SITE_GUARD_ALARM_FILE where alarms go.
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
STATE = CONF / "deployments.json"
CF_ENV = CONF / "cloudflare.env"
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


def wrangler(*args: str, stdin: str | None = None) -> str:
    if "WRANGLER" in os.environ:
        cmd = shlex.split(os.environ["WRANGLER"])
    else:
        if not (ROOT / "node_modules/.bin/wrangler").exists():
            subprocess.run(["npm", "install", "--no-audit", "--no-fund"], cwd=ROOT, check=True)
        cmd = [str(ROOT / "node_modules/.bin/wrangler")]
    r = subprocess.run(cmd + list(args), cwd=ROOT, env=cf_env(), capture_output=True, text=True, input=stdin)
    if r.returncode:
        raise GuardError(f"wrangler {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[-600:]}")
    return r.stdout


def deployments() -> list[dict]:
    out = wrangler("deployments", "list", "--json")
    data = json.loads(out[out.find("["):])          # skip any banner lines before the JSON
    if not all(isinstance(d, dict) and "id" in d for d in data):
        raise GuardError("unexpected `wrangler deployments list --json` output")
    return sorted(data, key=lambda d: d.get("created_on", ""))


def known() -> set[str] | None:
    return set(json.loads(STATE.read_text())["ids"]) if STATE.is_file() else None


def remember(ids) -> None:
    CONF.mkdir(parents=True, exist_ok=True)
    ids = sorted((known() or set()) | set(ids))
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"ids": ids}, indent=1))
    tmp.replace(STATE)


def as_home(*args: str, stdin: str | None = None) -> None:
    """Run a wrangler command that creates a deployment, and remember exactly the one it created
    (the list before and after are compared, so a deployment someone else makes meanwhile is not
    mistaken for home's)."""
    before = {d["id"] for d in deployments()}
    wrangler(*args, stdin=stdin)
    new = [d["id"] for d in deployments() if d["id"] not in before]
    if len(new) != 1:
        raise GuardError(f"expected one new deployment, found {len(new)}; nothing recorded (daily check will report it)")
    remember(new)


def deploy(message: str) -> None:
    as_home("deploy", "--message", message)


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


def daily() -> int:
    try:
        mine = known()
        deps = deployments()
        if mine is None:                                  # first run: what exists now is home's
            remember(d["id"] for d in deps)
            print(f"first run: {len(deps)} deployment(s) taken as home's")
        else:
            foreign = [d for d in deps if d["id"] not in mine]
            if foreign:
                lines = "; ".join(f"{d['id'][:8]} at {d.get('created_on', '?')} via {d.get('source', '?')}" for d in foreign)
                alarm("Website: Cloudflare shows deployment(s) home did not make: " + lines + ". Someone else may have "
                      "the Cloudflare API token. Home has redeployed the site from the repo. Now: revoke the token "
                      "(dash.cloudflare.com > My Profile > API Tokens), make a new one, put it in "
                      "~/.config/site-feed/cloudflare.env, run `just key` in projects/site, and check the dashboard "
                      "for other Workers or routes you didn't make.", urgent=True)
                remember(d["id"] for d in foreign)        # alarm once per deployment, not every day
                print(f"ALARM: {len(foreign)} foreign deployment(s): {lines}")
        deploy("site-guard daily redeploy")
        print("redeployed")
        return 0
    except (GuardError, subprocess.CalledProcessError, json.JSONDecodeError) as e:
        alarm(f"Website guard could not check or redeploy the site: {e}. Common causes: the Cloudflare token "
              "was revoked or changed, or Cloudflare was unreachable. Run `just deploy` in projects/site to see.",
              urgent=False)
        print(f"error: {e}", file=sys.stderr)
        return 1


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "daily":
        return daily()
    try:
        if cmd == "deploy":
            deploy("deploy from home")
            print("deployed and recorded")
        elif cmd == "baseline":
            deps = deployments()
            remember(d["id"] for d in deps)
            print(f"{len(deps)} deployment(s) taken as home's")
        elif cmd == "secret":
            as_home("secret", "put", "SITE_KEY", stdin=sys.stdin.read())
            print("SITE_KEY set; its deployment recorded as home's")
        else:
            print(__doc__)
            return 2
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
