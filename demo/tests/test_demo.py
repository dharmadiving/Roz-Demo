import http.client
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from roz_runner.peer_intake import MagicLinkBroker, PeerIntakeError, PeerIntakeService, serve_peer_intake
from roz_runner.peer_profiles import PeerProfileStore


class CommandTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-ES", "run_roz.py", "peer-readiness", *args],
                              capture_output=True, timeout=8)

    def test_local_only(self):
        result = self.run_cli("check", "--mode", "local-demo")
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "synthetic_only")
        self.assertIs(report["safe_to_enable"], False)

    def test_production_denied(self):
        for action in ("check", "serve"):
            args = ["--invite-email", "peer@example.test"] if action == "serve" else []
            result = self.run_cli(action, "--mode", "production", *args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout)["status"], "blocked")

    def test_wrong_identity_denied(self):
        result = self.run_cli("serve", "--mode", "local-demo", "--invite-email", "other@example.test")
        self.assertEqual(result.returncode, 2)


class IntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = PeerProfileStore(Path(tmp.name))
        broker = MagicLinkBroker()
        self.service = PeerIntakeService(self.store, broker)
        self.invite = self.service.start_invite("peer@example.test")
        self.server = serve_peer_intake(self.store, broker)
        self.addCleanup(self.server.close)
        self.origin = self.server.base_url
        self.assertTrue(self.origin.startswith("http://127.0.0.1:"))
        self.headers = {}
        status, headers, _ = self.request(self.invite["login_url"])
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        self.headers = {"Cookie": headers["Set-Cookie"].split(";")[0], "Origin": self.origin,
                        "Content-Type": "application/x-www-form-urlencoded"}
        self.csrf = headers["X-Roz-CSRF"]

    def request(self, path, data=None, **headers):
        conn = http.client.HTTPConnection(self.origin[7:], timeout=4)
        try:
            conn.request("GET" if data is None else "POST", path,
                         None if data is None else urlencode(data), self.headers | headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read().decode()
        finally:
            conn.close()

    def test_single_use(self):
        self.assertEqual(self.request(self.invite["login_url"])[0], 401)

    def test_no_remote_binding_or_real_invites(self):
        with self.assertRaises(PeerIntakeError):
            serve_peer_intake(self.store, MagicLinkBroker(), host="0.0.0.0")
        with self.assertRaises(PeerIntakeError):
            self.service.start_invite("other@example.test")

    def test_request_limits(self):
        self.assertEqual(self.request("/", Host="other.example.test")[0], 400)
        for value, status in [("-1", 400), ("65537", 413), ("bad", 400)]:
            self.assertEqual(self.request("/", **{"Content-Length": value})[0], status)

    def test_form_protection(self):
        self.assertEqual(self.request("/api/form", {}, Origin="null")[0], 403)
        self.assertNotEqual(self.request("/api/form", {})[0], 200)
        self.assertNotEqual(self.request("/api/form", {"csrf_token": "invalid"})[0], 200)
        self.assertEqual(self.request("/api/resume", {})[0], 404)
        self.assertEqual(self.request("/api/form", {}, **{"Content-Type": "multipart/form-data"})[0], 415)

    def test_wizard(self):
        status, headers, page = self.request("/")
        self.assertEqual(status, 200)
        nonce = re.search(r'<script nonce="(\w+)">', page)[1]
        self.assertIn("nonce-" + nonce, headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn('<input type="file"', page)
        self.assertNotIn('name="contact_email"', page)
        self.assertEqual(page.count('data-step="'), 6)
        version = re.search(r'name="form_version" value="(\d+)"', page)[1]
        data = dict(csrf_token=self.csrf, form_version=version, target_roles="Analyst",
                    locations="Example City", remote_preference="remote_preferred",
                    work_authorization="yes", sponsorship="no", salary_minimum="50000",
                    salary_maximum="70000", **{"application_permissions.submit": "on",
                    "safety_preferences.allow_unattended_run": "true"})
        status, _, review = self.request("/api/form", data)
        self.assertEqual(status, 200)
        self.assertIn("Ready for confirmation", review)
        fields = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]+)"', review))
        path = "/api/confirm-form"
        self.assertNotIn("Demo complete", self.request(path, fields | {"review_hash": "stale"})[2])
        self.assertIn("Demo complete", self.request(path, fields)[2])
        pid = self.invite["profile_id"]
        profile = self.store.get_confirmed(pid, pid)
        self.assertFalse(profile["application_permissions"]["submit"])
        self.assertFalse(profile["safety_preferences"]["allow_unattended_run"])
        self.assertNotIn("Demo complete", self.request(path, fields)[2])

