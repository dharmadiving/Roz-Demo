"""Fail-closed authorization gate before a peer profile can start a Roz run."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .peer_profiles import PeerProfileError, PeerProfileStore, _CAPABILITIES


class PeerRunBlocked(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _block(code: str, profile_id: str, capability: str) -> dict[str, Any]:
    return {"status": "blocked", "blocker": code, "profile_id": profile_id, "capability": capability}


def check_peer_run(
    store: PeerProfileStore,
    profile_id: str,
    actor: str,
    capability: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    if capability not in _CAPABILITIES:
        return _block("invalid_capability", profile_id, capability)
    try:
        profile = store.get_profile(profile_id, actor)
    except PeerProfileError as exc:
        return _block(str(exc), profile_id, capability)
    if profile.get("status") == "revoked":
        return _block("profile_revoked", profile_id, capability)
    work_auth = profile.get("work_authorization", {}).get("status")
    sponsorship = profile.get("sponsorship", {}).get("required")
    if work_auth == "unknown" or sponsorship == "unknown":
        return _block("unknown_required_answer", profile_id, capability)
    safety = profile.get("safety_preferences", {})
    required_safety = {
        "stop_for_login_mfa_captcha": True,
        "stop_for_unknown_answers": True,
        "require_visible_confirmation": True,
        "allow_unattended_run": False,
    }
    if any(safety.get(name) is not expected for name, expected in required_safety.items()):
        return _block("unsafe_safety_preferences", profile_id, capability)
    if profile.get("status") != "confirmed" or profile.get("confirmed_hash") != store._review_hash(profile):
        return _block("profile_not_confirmed", profile_id, capability)
    resume = profile.get("resume") or {}
    if not resume:
        return _block("missing_resume", profile_id, capability)
    try:
        uploaded = datetime.fromisoformat(str(resume["uploaded_at"])).astimezone(timezone.utc)
    except (KeyError, TypeError, ValueError):
        return _block("invalid_resume_metadata", profile_id, capability)
    current = (now or store.clock()).astimezone(timezone.utc)
    if uploaded < current - timedelta(days=store.retention_days):
        return _block("retention_expired", profile_id, capability)
    if not bool(profile.get("application_permissions", {}).get(capability, False)):
        return _block("capability_disabled", profile_id, capability)
    return {
        "status": "allowed",
        "profile_id": profile_id,
        "capability": capability,
        "version": profile["version"],
        "confirmation_hash": profile["confirmed_hash"],
        "next_action": "simulate permission check only",
    }


def require_peer_run(
    store: PeerProfileStore,
    profile_id: str,
    actor: str,
    capability: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    result = check_peer_run(store, profile_id, actor, capability, now=now)
    if result["status"] != "allowed":
        raise PeerRunBlocked(result["blocker"])
    return result


def make_peer_run_guard(store: PeerProfileStore, profile_id: str, actor: str, capability: str):
    """Return the callback accepted by InteractiveApplicationRun.start()."""

    return lambda: check_peer_run(store, profile_id, actor, capability)
