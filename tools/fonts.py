"""Fetch Source Serif 4 (SIL OFL) into public/assets/fonts/, subset to Latin with small caps kept.

Adobe's release is pinned to one commit. With fontTools (+ brotli) installed the files are
~150 KB each; without it the full variable WOFF2s are copied (~430 KB) and a note is printed.
  python3 tools/fonts.py
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = "https://github.com/adobe-fonts/source-serif"
COMMIT = "80d3f8894c09c937bebfa9011247d2e1c79fd6f4"
OUT = Path(__file__).resolve().parent.parent / "public/assets/fonts"
UNICODES = ("U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,"
            "U+2074,U+20AC,U+2122,U+2190-2199,U+2212,U+2215")
FEATURES = "kern,liga,smcp,c2sc,onum,lnum,pnum,tnum,ccmp,locl,mark,mkmk"


def run(*cmd, cwd=None):
    subprocess.run(cmd, cwd=cwd, check=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        run("git", "clone", "-q", "--filter=blob:none", "--no-checkout", REPO, str(src))
        run("git", "sparse-checkout", "set", "--no-cone", "/VAR/*.ttf", "/WOFF2/VAR/*.ttf.woff2", "/LICENSE.md", cwd=src)
        run("git", "checkout", "-q", COMMIT, cwd=src)
        shutil.copy(src / "LICENSE.md", OUT / "OFL.md")
        try:
            from fontTools import subset  # noqa: F401
            import brotli  # noqa: F401
            have_fonttools = True
        except ImportError:
            have_fonttools = False
        for style in ("Roman", "Italic"):
            dest = OUT / f"source-serif-4-{style.lower()}.woff2"
            if have_fonttools:
                run(sys.executable, "-m", "fontTools.subset", str(src / f"VAR/SourceSerif4Variable-{style}.ttf"),
                    f"--unicodes={UNICODES}", f"--layout-features={FEATURES}", "--flavor=woff2", f"--output-file={dest}")
            else:
                shutil.copy(src / f"WOFF2/VAR/SourceSerif4Variable-{style}.ttf.woff2", dest)
            print(f"{dest.name}: {dest.stat().st_size // 1024} KB")
    if not have_fonttools:
        print("note: fontTools/brotli not installed, so the full fonts were copied. For ~3x smaller files:\n"
              "  python3 -m pip install --user --break-system-packages fonttools brotli && python3 tools/fonts.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
