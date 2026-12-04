"""mqedit — edit a Moodle quiz generator script in the browser, then regenerate its XML."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import webbrowser
from pathlib import Path

from .server import App, serve


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mqedit", description=__doc__)
    ap.add_argument("script", nargs="?", default="generate_moodle_quiz.py",
                    help="Generator script (default: generate_moodle_quiz.py)")
    ap.add_argument("--port", type=int, default=8765, help="Port (0 = any free port)")
    ap.add_argument("--python", default=shutil.which("python3") or sys.executable,
                    help="Python used to run the generator (default: python3 on PATH)")
    ap.add_argument("--xml", type=Path, help="Generated XML file (default: from write_quiz(...))")
    ap.add_argument("--validator", type=Path, default=os.environ.get("MQEDIT_VALIDATOR"),
                    help="Optional validator script, called as `python VALIDATOR file.xml` "
                         "(default: $MQEDIT_VALIDATOR)")
    ap.add_argument("--no-browser", action="store_true", help="Do not open a browser")
    args = ap.parse_args(argv)

    script = Path(args.script)
    if not script.is_file():
        ap.error(f"{script} not found")
    validator = Path(args.validator).expanduser() if args.validator else None
    if validator and not validator.is_file():
        print(f"warning: validator {validator} not found, ignoring", file=sys.stderr)
        validator = None

    app = App(script, args.python, args.xml, validator)
    try:
        httpd, url = serve(app, args.port)
    except OSError:
        httpd, url = serve(app, 0)
    print(f"mqedit: {script.resolve()}\n        {url}  (Ctrl+C beendet)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
