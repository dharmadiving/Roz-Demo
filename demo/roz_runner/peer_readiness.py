"""Local demonstration only."""


def assess_peer_readiness(mode):
    local = mode == "local-demo"
    return {
        "mode": mode,
        "status": "synthetic_only" if local else "blocked",
        "safe_to_enable": False,
        "real_friend_use": False,
        "blockers": ["loopback_only" if local else "production_disabled"],
    }
