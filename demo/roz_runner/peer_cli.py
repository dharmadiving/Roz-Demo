"""Offline readiness command for the peer onboarding package."""

from __future__ import annotations

import argparse
import json
import time
from tempfile import TemporaryDirectory
from pathlib import Path

from .peer_intake import MagicLinkBroker, PeerIntakeService, serve_peer_intake
from .peer_profiles import PeerProfileStore
from .peer_readiness import assess_peer_readiness


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Roz peer intake readiness and local demo commands")
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser("check", help="print a fail-closed readiness report")
    check.add_argument("--mode", choices=("local-demo", "production"), required=True)
    serve = subparsers.add_parser("serve", help="serve the loopback-only synthetic intake")
    serve.add_argument("--mode", choices=("local-demo", "production"), required=True)
    serve.add_argument("--invite-email", required=True)
    serve.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)
    if args.command == "check":
        print(json.dumps(assess_peer_readiness(args.mode), indent=2))
        return 0 if args.mode == "local-demo" else 2
    if args.command == "serve":
        if args.mode != "local-demo":
            print(json.dumps(assess_peer_readiness("production"), indent=2))
            return 2
        if args.invite_email != "peer@example.test":
            print(json.dumps({
                "mode": "local-demo",
                "status": "blocked",
                "blocker": "synthetic_invite_email_required",
                "next_action": "Use peer@example.test for the synthetic local demo.",
            }, indent=2))
            return 2
        report = assess_peer_readiness(args.mode)
        if report["status"] != "synthetic_only" or report["safe_to_enable"] is not False:
            print(json.dumps(report, indent=2))
            return 2
        with TemporaryDirectory(prefix="roz-peer-demo-") as directory:
            return _serve(args, Path(directory))
    return 2


def _serve(args: argparse.Namespace, data_root: Path) -> int:
    store = PeerProfileStore(data_root)
    broker = MagicLinkBroker()
    issuer = PeerIntakeService(store, broker)
    invite = issuer.start_invite(args.invite_email)
    server = serve_peer_intake(store, broker, port=args.port)
    print(json.dumps({
        "mode": "local-demo",
        "status": "synthetic_only",
        "base_url": server.base_url,
        "login_url": server.base_url + invite["login_url"],
        "expires_at": invite["expires_at"],
    }, indent=2), flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        return 0
    finally:
        server.close()


if __name__ == "__main__":
    raise SystemExit(main())
