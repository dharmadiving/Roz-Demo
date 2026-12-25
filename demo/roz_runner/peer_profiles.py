"""Synthetic profile review and confirmation. No document storage."""

from __future__ import annotations

from functools import wraps
import hashlib
import json
import re
import shutil
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import uuid4



class PeerProfileError(ValueError):
    """A profile operation was invalid or not authorized."""


_PROFILE_ID = re.compile(r"^[0-9a-f]{32}$")
_ALLOWED_TOP_LEVEL = {
    "display_name",
    "legal_name",
    "contact",
    "target_roles",
    "locations",
    "remote_preference",
    "work_authorization",
    "sponsorship",
    "salary_range",
    "exclusions",
    "application_permissions",
    "safety_preferences",
}
_PROTECTED_TOP_LEVEL = {
    "profile_id",
    "resume",
    "status",
    "version",
    "review_hash",
    "confirmed_at",
    "confirmed_by",
    "confirmed_hash",
}
_REQUIRED_FIELDS = {
    "resume",
    "target_roles",
    "locations",
    "remote_preference",
    "work_authorization",
    "sponsorship",
    "salary_range",
    "exclusions",
    "application_permissions",
    "safety_preferences",
}
_CAPABILITIES = {"research", "tailor_materials", "prepare_fields", "upload_documents", "submit"}


def _synchronized(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapper


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime | None = None) -> str:
    return (value or _now()).astimezone(timezone.utc).isoformat()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _validate_profile_id(profile_id: str) -> str:
    if not isinstance(profile_id, str) or not _PROFILE_ID.fullmatch(profile_id):
        raise PeerProfileError("invalid_profile_id")
    return profile_id


def _validate_actor(profile_id: str, actor: str) -> None:
    if actor != profile_id:
        raise PeerProfileError("profile_access_denied")


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(handle.name)
    try:
        with handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)



class PeerProfileStore:
    def __init__(self, root: Path, retention_days: int = 30, clock=_now):
        if retention_days <= 0:
            raise PeerProfileError("invalid_retention_days")
        self.root = Path(root)
        self.retention_days = retention_days
        self.clock = clock
        self._lock = threading.RLock()

    def _profile_dir(self, profile_id: str) -> Path:
        return self.root / "profiles" / _validate_profile_id(profile_id)

    def _profile_path(self, profile_id: str) -> Path:
        return self._profile_dir(profile_id) / "profile.json"

    def _load(self, profile_id: str, actor: str) -> dict[str, Any]:
        _validate_profile_id(profile_id)
        _validate_actor(profile_id, actor)
        try:
            value = json.loads(self._profile_path(profile_id).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise PeerProfileError("profile_not_found") from exc
        if not isinstance(value, dict):
            raise PeerProfileError("invalid_profile_record")
        if value.get("candidate_kind") != "peer" or value.get("candidate_source") != "peer_intake":
            raise PeerProfileError("candidate_scope_violation")
        return value

    def _save(self, profile: dict[str, Any]) -> None:
        _atomic_json(self._profile_path(profile["profile_id"]), profile)

    def _audit(self, profile_id: str, event: str, actor: str, **details: Any) -> None:
        _validate_actor(profile_id, actor)
        path = self._profile_dir(profile_id) / "audit.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"event": event, "at": _timestamp(self.clock()), "actor": actor, **details}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")

    @_synchronized
    def create_profile(self, display_name: str) -> dict[str, Any]:
        display_name = str(display_name).strip()
        if not display_name or len(display_name) > 120:
            raise PeerProfileError("display_name_required")
        profile_id = uuid4().hex
        profile = {
            "profile_id": profile_id,
            "candidate_kind": "peer",
            "candidate_source": "peer_intake",
            "display_name": display_name,
            "legal_name": None,
            "contact": {},
            "target_roles": [],
            "locations": [],
            "remote_preference": "unknown",
            "work_authorization": {"status": "unknown", "source": "unanswered"},
            "sponsorship": {"required": "unknown", "source": "unanswered"},
            "salary_range": {"minimum": None, "maximum": None, "currency": "USD", "period": "annual"},
            "exclusions": [],
            "application_permissions": {name: False for name in _CAPABILITIES},
            "safety_preferences": {
                "stop_for_login_mfa_captcha": True,
                "stop_for_unknown_answers": True,
                "require_visible_confirmation": True,
                "allow_unattended_run": False,
            },
            "resume": {"filename": "synthetic.txt", "uploaded_at": _timestamp(self.clock()),
                       "sha256": hashlib.sha256(b"Synthetic Resume").hexdigest()},
            "status": "draft",
            "version": 1,
            "review_hash": None,
            "confirmed_at": None,
            "confirmed_by": None,
            "confirmed_hash": None,
            "created_at": _timestamp(self.clock()),
        }
        self._save(profile)
        self._audit(profile_id, "profile_created", profile_id)
        return profile

    def _validate_patch(self, patch: dict[str, Any]) -> None:
        if not isinstance(patch, dict):
            raise PeerProfileError("profile_patch_required")
        unknown = set(patch) - _ALLOWED_TOP_LEVEL
        if unknown:
            raise PeerProfileError("unsupported_profile_fields")
        if set(patch) & _PROTECTED_TOP_LEVEL:
            raise PeerProfileError("protected_profile_fields")
        if "display_name" in patch:
            display_name = str(patch["display_name"]).strip()
            if not display_name or len(display_name) > 120:
                raise PeerProfileError("invalid_peer_display_name")
        if "target_roles" in patch and (not isinstance(patch["target_roles"], list) or not patch["target_roles"] or not all(isinstance(item, str) and item.strip() for item in patch["target_roles"])):
            raise PeerProfileError("invalid_target_roles")
        if "locations" in patch and (not isinstance(patch["locations"], list) or not patch["locations"] or not all(isinstance(item, str) and item.strip() for item in patch["locations"])):
            raise PeerProfileError("invalid_locations")
        if "remote_preference" in patch and patch["remote_preference"] not in {"remote_preferred", "hybrid", "onsite", "unknown"}:
            raise PeerProfileError("invalid_remote_preference")
        if "salary_range" in patch:
            salary = patch["salary_range"]
            minimum = salary.get("minimum") if isinstance(salary, dict) else None
            maximum = salary.get("maximum") if isinstance(salary, dict) else None
            if (
                not isinstance(salary, dict)
                or type(minimum) not in {int, float}
                or type(maximum) not in {int, float}
                or minimum < 0
                or maximum < minimum
                or not isinstance(salary.get("currency"), str)
                or not isinstance(salary.get("period"), str)
            ):
                raise PeerProfileError("invalid_salary_range")
        for name, key in (("work_authorization", "status"), ("sponsorship", "required")):
            if name in patch:
                value = patch[name]
                if not isinstance(value, dict) or value.get(key) not in {"yes", "no", "unknown"}:
                    raise PeerProfileError(f"invalid_{name}")
        if "application_permissions" in patch:
            permissions = patch["application_permissions"]
            if not isinstance(permissions, dict) or set(permissions) - _CAPABILITIES or any(type(value) is not bool for value in permissions.values()):
                raise PeerProfileError("invalid_application_permissions")
        if "safety_preferences" in patch:
            safety = patch["safety_preferences"]
            if not isinstance(safety, dict) or any(type(value) is not bool for value in safety.values()):
                raise PeerProfileError("invalid_safety_preferences")
        if "exclusions" in patch and (not isinstance(patch["exclusions"], list) or not all(isinstance(item, str) for item in patch["exclusions"])):
            raise PeerProfileError("invalid_exclusions")

    def _merge(self, profile: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
        self._validate_patch(patch)
        result = dict(profile)
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(result.get(key), dict):
                merged = dict(result[key])
                merged.update(value)
                result[key] = merged
            else:
                result[key] = value
        result["status"] = "draft"
        result["version"] = int(profile["version"]) + 1
        result["review_hash"] = None
        result["confirmed_at"] = None
        result["confirmed_by"] = None
        result["confirmed_hash"] = None
        return result

    @_synchronized
    def save_draft(self, profile_id: str, payload: dict[str, Any], actor: str) -> dict[str, Any]:
        profile = self._load(profile_id, actor)
        profile = self._merge(profile, payload)
        self._save(profile)
        self._audit(profile_id, "draft_saved", actor, version=profile["version"])
        return profile

    @_synchronized
    def save_intake_for_review(self, profile_id: str, patch: dict[str, Any], actor: str) -> dict[str, Any]:
        previous = self._load(profile_id, actor)
        # The native controls edit amounts in the units displayed for this profile.
        patch = {**patch, "salary_range": {**previous["salary_range"], **patch["salary_range"]}}
        for key, answer in (("work_authorization", "status"), ("sponsorship", "required")):
            if previous[key][answer] == patch[key][answer]:
                patch[key] = previous[key]
        updated = self._merge(previous, patch)
        updated["status"] = "needs_review"
        updated["review_hash"] = self._review_hash(updated)
        self._save(updated)
        self._audit(profile_id, "draft_saved", actor, version=updated["version"])
        self._audit(profile_id, "profile_reviewed", actor, version=updated["version"])
        return {**updated, "missing_fields": self._missing_fields(updated)}

    def _missing_fields(self, profile: dict[str, Any]) -> list[str]:
        missing = []
        for field in sorted(_REQUIRED_FIELDS):
            value = profile.get(field)
            if field == "resume" and not value:
                missing.append(field)
            elif field in {"target_roles", "locations"} and (not isinstance(value, list) or not value):
                missing.append(field)
            elif field == "exclusions" and not isinstance(value, list):
                missing.append(field)
            elif field == "remote_preference" and value == "unknown":
                missing.append(field)
            elif field in {"work_authorization", "sponsorship"} and (
                not isinstance(value, dict)
                or value.get("status", value.get("required")) == "unknown"
            ):
                missing.append(field)
            elif field == "salary_range" and (
                not isinstance(value, dict)
                or type(value.get("minimum")) not in {int, float}
                or type(value.get("maximum")) not in {int, float}
                or value.get("minimum") < 0
                or value.get("maximum") < value.get("minimum")
            ):
                missing.append(field)
            elif field in {"application_permissions", "safety_preferences"} and not isinstance(value, dict):
                missing.append(field)
        return missing

    def _review_hash(self, profile: dict[str, Any]) -> str:
        included = {key: value for key, value in profile.items() if key not in {"status", "version", "review_hash", "confirmed_at", "confirmed_by", "confirmed_hash", "created_at"}}
        return hashlib.sha256(_canonical(included)).hexdigest()

    @_synchronized
    def review_snapshot(self, profile_id: str, actor: str) -> dict[str, Any]:
        profile = self._load(profile_id, actor)
        return {**profile, "missing_fields": self._missing_fields(profile)}

    @_synchronized
    def review(self, profile_id: str, actor: str, *, draft_only: bool = False) -> dict[str, Any]:
        profile = self._load(profile_id, actor)
        if draft_only and profile["status"] != "draft":
            return {**profile, "missing_fields": self._missing_fields(profile)}
        profile["status"] = "needs_review"
        profile["review_hash"] = self._review_hash(profile)
        self._save(profile)
        self._audit(profile_id, "profile_reviewed", actor, version=profile["version"])
        result = dict(profile)
        result["missing_fields"] = self._missing_fields(profile)
        return result

    @_synchronized
    def confirm(self, profile_id: str, version: int, review_hash: str, actor: str) -> dict[str, Any]:
        profile = self._load(profile_id, actor)
        if profile.get("status") != "needs_review":
            raise PeerProfileError("profile_not_ready_for_confirmation")
        if profile.get("version") != version or profile.get("review_hash") != review_hash:
            raise PeerProfileError("review_version_mismatch")
        missing = self._missing_fields(profile)
        if missing:
            raise PeerProfileError("missing_required_fields:" + ",".join(missing))
        profile["status"] = "confirmed"
        profile["confirmed_at"] = _timestamp(self.clock())
        profile["confirmed_by"] = actor
        profile["confirmed_hash"] = review_hash
        self._save(profile)
        self._audit(profile_id, "profile_confirmed", actor, version=profile["version"])
        return profile

    @_synchronized
    def get_profile(self, profile_id: str, actor: str) -> dict[str, Any]:
        return self._load(profile_id, actor)

    @_synchronized
    def get_confirmed(self, profile_id: str, actor: str) -> dict[str, Any]:
        profile = self._load(profile_id, actor)
        if profile.get("status") != "confirmed" or profile.get("confirmed_hash") != self._review_hash(profile):
            raise PeerProfileError("profile_not_confirmed")
        return profile

    @_synchronized
    def apply_material_edit(self, profile_id: str, patch: dict[str, Any], actor: str) -> dict[str, Any]:
        profile = self.save_draft(profile_id, patch, actor)
        profile["status"] = "needs_review"
        profile["review_hash"] = self._review_hash(profile)
        self._save(profile)
        self._audit(profile_id, "material_edit_requires_review", actor, version=profile["version"])
        return profile

    @_synchronized
    def delete_profile(self, profile_id: str, actor: str) -> dict[str, Any]:
        _validate_actor(profile_id, actor)
        profile_dir = self._profile_dir(profile_id)
        if not profile_dir.is_dir():
            raise PeerProfileError("profile_not_found")
        tombstone = {"profile_id": profile_id, "status": "deleted", "deleted_at": _timestamp(self.clock())}
        shutil.rmtree(profile_dir)
        _atomic_json(self.root / "tombstones" / f"{profile_id}.json", tombstone)
        return tombstone

