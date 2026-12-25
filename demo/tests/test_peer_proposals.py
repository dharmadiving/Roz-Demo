import tempfile
import unittest
from pathlib import Path

from roz_runner.peer_profiles import PeerProfileError, PeerProfileStore
from roz_runner.peer_proposals import ProposalService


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


class ProposalServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = PeerProfileStore(Path(self.tmp.name))
        self.service = ProposalService(self.store)
        created = self.store.create_profile("Peer")
        self.profile_id = created["profile_id"]
        self.store.save_draft(self.profile_id, payload(), self.profile_id)
        reviewed = self.store.review(self.profile_id, self.profile_id)
        self.store.confirm(self.profile_id, reviewed["version"], reviewed["review_hash"], self.profile_id)

    def tearDown(self):
        self.tmp.cleanup()

    def test_chatgpt_proposal_is_inert_until_peer_applies_and_reviews_it(self):
        proposal = self.service.create_proposal(self.profile_id, {"target_roles": ["Incident Response Lead"]}, "chatgpt", self.profile_id)
        self.assertEqual(proposal["status"], "pending")
        self.assertEqual(self.store.get_profile(self.profile_id, self.profile_id)["target_roles"], ["SOC Manager"])

        applied = self.service.confirm_proposal(self.profile_id, proposal["proposal_id"], self.profile_id)
        self.assertEqual(applied["status"], "needs_review")
        self.assertEqual(applied["target_roles"], ["Incident Response Lead"])
        self.assertEqual(self.service.get_proposal(self.profile_id, proposal["proposal_id"], self.profile_id)["status"], "applied")

        reviewed = self.store.review(self.profile_id, self.profile_id)
        confirmed = self.store.confirm(self.profile_id, reviewed["version"], reviewed["review_hash"], self.profile_id)
        self.assertEqual(confirmed["status"], "confirmed")

    def test_proposal_rejects_unknown_fields_and_permission_expansion(self):
        with self.assertRaises(PeerProfileError):
            self.service.create_proposal(self.profile_id, {"unknown": "value"}, "chatgpt", self.profile_id)
        with self.assertRaises(PeerProfileError):
            self.service.create_proposal(self.profile_id, {"application_permissions": {"submit": True}}, "chatgpt", self.profile_id)
        with self.assertRaises(PeerProfileError):
            self.service.create_proposal(self.profile_id, {"target_roles": ["Other"]}, "chatgpt", "other")
        with self.assertRaises(PeerProfileError):
            self.service.create_proposal(self.profile_id, {"safety_preferences": {"allow_unattended_run": True}}, "chatgpt", self.profile_id)


if __name__ == "__main__":
    unittest.main()
