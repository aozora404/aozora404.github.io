# site commands (run `just` to list)
project := file_name(justfile_directory())
cf_env := env_var('HOME') / ".config/site-feed/cloudflare.env"
key_file := env_var('HOME') / ".config/site-feed/key"
state := env_var('HOME') / ".config/site-feed/deployments.json"

# list the recipes
default:
    @just --list --unsorted

# what home publishes right now: pages, projects, and anything left out (and why)
check:
    python3 feed/server.py --check
    @python3 -c "import glob, pathlib; conf = pathlib.Path('/etc/systemd/system/site-feed.service.d/websites.conf'); seen = set(conf.read_text().split()) if conf.exists() else None; new = [] if seen is None else [d for d in sorted(glob.glob(str(pathlib.Path('..').resolve() / '*/website'))) if 'BindReadOnlyPaths=' + d not in seen]; print('warning: the sandboxed feed cannot see', ', '.join(new), '- rerun platform-home/sandbox/setup.sh') if new else None"

# tests: feed service, shared routes, deploy guard
test:
    python3 -m unittest discover -s feed
    python3 -m unittest discover -s tools
    node --test edge/routes.test.js edge/worker.test.js

# run the feed in the foreground (the site-feed service normally does this)
feed *args:
    python3 feed/server.py {{args}}

# install wrangler (Cloudflare's CLI) into node_modules
deps:
    npm install --no-audit --no-fund

# the whole site locally at http://localhost:8787, against the running feed on this machine
dev: deps
    npx wrangler dev --var HOME_URL:http://127.0.0.1:8794 --ip 127.0.0.1

# publish the worker and the app to Cloudflare (recorded as home's, see tools/guard.py)
deploy: deps
    #!/usr/bin/env bash
    set -euo pipefail
    [[ -f "{{cf_env}}" ]] || { echo "missing {{cf_env}} (CLOUDFLARE_API_TOKEN=..., see README)" >&2; exit 1; }
    if [[ -f "{{state}}" ]]; then
      python3 tools/guard.py deploy
    else
      # first deploy: run wrangler in the open (it may ask for a workers.dev subdomain), then start the record
      set -a; . "{{cf_env}}"; set +a
      npx wrangler deploy
      python3 tools/guard.py baseline
    fi

# make the shared key (home <-> Cloudflare) and store it on both sides; run again to rotate
key: deps
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "$(dirname "{{key_file}}")"
    ( umask 077; python3 -c "import secrets; print(secrets.token_urlsafe(32))" > "{{key_file}}" )
    python3 tools/guard.py secret < "{{key_file}}"
    echo "Key stored in {{key_file}} and in the worker."
    # site-feed reads the key only at startup: restart it, or home refuses the worker (maintenance screen)
    platformctl="$HOME/aozora/projects/platform-home/platformctl.py"
    if [[ -f "$platformctl" ]]; then python3 "$platformctl" restart site-feed; else echo "Restart site-feed to load it."; fi

# fetch Source Serif 4 into public/assets/fonts (pinned release, subset when fontTools is installed)
fonts:
    python3 tools/fonts.py

# re-render the default link-preview image from tools/og.html (needs the fonts)
og:
    python3 tools/make_og.py

# start a recipe in tmux; check it with `job log <project>-<recipe>`
long recipe *args:
    job {{project}}-{{recipe}} just {{recipe}} {{args}}
