"""Optional conversational proposal boundary for peer profile edits."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from .peer_profiles import PeerProfileError, PeerProfileStore, _atomic_json, _timestamp


class ProposalService:
    def __init__(self, store: PeerProfileStore):
        self.store = store

    def _path(self, profile_id: str, proposal_id: str) -> Path:
        if not proposal_id or "/" in proposal_id or "\\" in proposal_id or len(proposal_id) > 80:
            raise PeerProfileError("invalid_proposal_id")
        return self.store._profile_dir(profile_id) / "proposals" / f"{proposal_id}.json"

    def _load(self, profile_id: str, proposal_id: str, actor: str) -> dict[str, Any]:
        self.store.get_profile(profile_id, actor)
        try:
            value = json.loads(self._path(profile_id, proposal_id).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PeerProfileError("proposal_not_found") from exc
        if not isinstance(value, dict):
            raise PeerProfileError("invalid_proposal")
        return value

    def create_proposal(self, profile_id: str, proposed_patch: dict[str, Any], source: str, actor: str) -> dict[str, Any]:
        profile = self.store.get_profile(profile_id, actor)
        if source not in {"chatgpt", "web-assistant"}:
            raise PeerProfileError("unsupported_proposal_source")
        self.store._validate_patch(proposed_patch)
        if "safety_preferences" in proposed_patch:
            raise PeerProfileError("proposal_safety_preferences_forbidden")
        permissions = proposed_patch.get("application_permissions", {})
        current_permissions = profile.get("application_permissions", {})
        for key, value in permissions.items():
            if value and not current_permissions.get(key, False):
                raise PeerProfileError("proposal_permission_expansion")
        if not proposed_patch:
            raise PeerProfileError("empty_proposal")
        proposal = {
            "proposal_id": uuid4().hex,
            "profile_id": profile_id,
            "source": source,
            "status": "pending",
            "base_version": profile["version"],
            "patch": proposed_patch,
            "created_at": _timestamp(self.store.clock()),
            "applied_at": None,
        }
        _atomic_json(self._path(profile_id, proposal["proposal_id"]), proposal)
        self.store._audit(profile_id, "profile_proposal_created", actor, proposal_id=proposal["proposal_id"], source=source)
        return proposal

    def get_proposal(self, profile_id: str, proposal_id: str, actor: str) -> dict[str, Any]:
        return self._load(profile_id, proposal_id, actor)

    def confirm_proposal(self, profile_id: str, proposal_id: str, actor: str) -> dict[str, Any]:
        proposal = self._load(profile_id, proposal_id, actor)
        if proposal.get("status") != "pending":
            raise PeerProfileError("proposal_not_pending")
        profile = self.store.get_profile(profile_id, actor)
        if profile.get("version") != proposal.get("base_version"):
            raise PeerProfileError("proposal_version_mismatch")
        updated = self.store.apply_material_edit(profile_id, proposal["patch"], actor)
        proposal["status"] = "applied"
        proposal["applied_at"] = _timestamp(self.store.clock())
        _atomic_json(self._path(profile_id, proposal_id), proposal)
        self.store._audit(profile_id, "profile_proposal_applied", actor, proposal_id=proposal_id, version=updated["version"])
        return updated
