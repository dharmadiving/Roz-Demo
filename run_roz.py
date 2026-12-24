"""Start the offline demo. No external providers are available."""

import sys
from roz_runner.peer_cli import main

if __name__ == "__main__":
    if sys.argv[1:2] != ["peer-readiness"]:
        sys.exit("Use python run_roz.py peer-readiness check --mode local-demo")
    raise SystemExit(main(sys.argv[2:]))
