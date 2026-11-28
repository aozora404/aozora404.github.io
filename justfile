# site commands (run `just` to list)
project := file_name(justfile_directory())

# list the recipes
default:
    @just --list --unsorted

# build the site into _site/ (fails on missing translations or broken internal links)
build:
    python3 tools/build.py

# build, then serve _site/ at http://localhost:8000 (on the tailnet: http://home:8000)
preview port="8000": build
    python3 -m http.server {{port}} --directory _site

# start a recipe in tmux; check it with `job log <project>-<recipe>`
long recipe *args:
    job {{project}}-{{recipe}} just {{recipe}} {{args}}
