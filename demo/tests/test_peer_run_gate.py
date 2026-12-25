import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from roz_runner.peer_profiles import PeerProfileStore
from roz_runner.peer_run_gate import PeerRunBlocked, check_peer_run, require_peer_run


def payload():
    return {
        "target_roles": ["SOC Manager"],
        "locations": ["California"],
        "remote_preference": "remote_preferred",
        "work_authorization": {"status": "yes", "source": "peer"},
        "sponsorship": {"required": "no", "source": "peer"},
        "salary_range": {"minimum": 120000, "maximum": 180000, "currency": "USD", "period": "annual"},
        "exclusions": [],
        "application_permissions": {"research": True, "tailor_materials": True, "prepare_fields": False, "upload_documents": False, "submit": False},
        "safety_preferences": {"stop_for_login_mfa_captcha": True, "stop_for_unknown_answers": True, "require_visible_confirmation": True, "allow_unattended_run": False},
    }


class PeerRunGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PeerProfileStore(Path(self.tmp.name))
        created = self.store.create_profile("Peer")
        self.profile_id = created["profile_id"]
        self.store.save_draft(self.profile_id, payload(), self.profile_id)

    def tearDown(self):
        self.tmp.cleanup()

    def confirm(self):
        reviewed = self.store.review(self.profile_id, self.profile_id)
        self.store.confirm(self.profile_id, reviewed["version"], reviewed["review_hash"], self.profile_id)

    def test_confirmed_profile_allows_only_enabled_capability(self):
        self.confirm()
        allowed = check_peer_run(self.store, self.profile_id, self.profile_id, "research")
        self.assertEqual(allowed["status"], "allowed")
        self.assertEqual(allowed["capability"], "research")
        blocked = check_peer_run(self.store, self.profile_id, self.profile_id, "submit")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["blocker"], "capability_disabled")

    def test_gate_rejects_unconfirmed_expired_and_wrong_actor_profiles(self):
        draft = check_peer_run(self.store, self.profile_id, self.profile_id, "research")
        self.assertEqual(draft["blocker"], "profile_not_confirmed")
        self.confirm()
        future = datetime.now(timezone.utc) + timedelta(days=31)
        expired = check_peer_run(self.store, self.profile_id, self.profile_id, "research", now=future)
        self.assertEqual(expired["blocker"], "retention_expired")
        with self.assertRaises(PeerRunBlocked) as raised:
            require_peer_run(self.store, self.profile_id, "other", "research")
        self.assertEqual(raised.exception.code, "profile_access_denied")

    def test_unknown_material_answer_is_a_blocker(self):
        profile = self.store.get_profile(self.profile_id, self.profile_id)
        profile["work_authorization"] = {"status": "unknown", "source": "peer"}
        profile["status"] = "needs_review"
        profile["review_hash"] = None
        self.store._save(profile)
        result = check_peer_run(self.store, self.profile_id, self.profile_id, "research")
        self.assertEqual(result["blocker"], "unknown_required_answer")

    def test_unsafe_preferences_are_never_allowed(self):
        self.confirm()
        profile = self.store.get_profile(self.profile_id, self.profile_id)
        profile["safety_preferences"]["allow_unattended_run"] = True
        self.store._save(profile)
        result = check_peer_run(self.store, self.profile_id, self.profile_id, "research")
        self.assertEqual(result["blocker"], "unsafe_safety_preferences")


if __name__ == "__main__":
    unittest.main()
