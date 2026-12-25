"""Verify an unpacked release before running its tools."""
import base64
import hashlib
import json
from html.parser import HTMLParser
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def inventory(folder):
    for p in folder.iterdir():
        if p == root / ".git":
            continue
        require(not p.is_symlink() and not p.is_junction(), "Linked path")
        if p.is_dir():
            yield from inventory(p)
        else:
            require(p.is_file(), "Unexpected file type")
            yield p.relative_to(root).as_posix()


def read(name):
    return (root / name).read_text(encoding="utf8")


allowed = {s[2:] for s in read(".gitignore").splitlines() if s.startswith("!/")}
require(set(inventory(root)) == allowed, "Missing or unexpected release files")
sensitive = re.compile(
    r"(?i)(?:[a-z]:[\\/]Users[\\/]|/(?:home|Users)/[^/\s]+/|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{20,}|AKIA[A-Z0-9]{16}|"
    r"[\w.+-]+@(?!example\.test\b)[\w.-]+\.[a-z]{2,}\b)"
)
sums = []
for name in sorted(allowed - {"SHA256SUMS"}):
    data = (root / name).read_bytes()
    require(not sensitive.search(data.decode("utf8")), "Review possible sensitive material in " + name)
    sums.append(hashlib.sha256(data).hexdigest() + "  " + name + "\n")

m = json.loads(read("Companion/manifest.json"))
require(set(m) == set("manifest_version version name description minimum_chrome_version action "
                      "side_panel background permissions optional_host_permissions content_security_policy".split())
        and m["manifest_version"] == 3 and m["permissions"] == ["sidePanel", "activeTab", "scripting"]
        and m["optional_host_permissions"] == ["https://boards-api.greenhouse.io/*"]
        and m["content_security_policy"] == {"extension_pages":
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src https://boards-api.greenhouse.io; "
            "object-src 'none'; base-uri 'none'; form-action 'none'"}, "Extension policy changed")
js = "\n".join(read(n) for n in allowed if n.endswith(".js"))
require(js.count("fetch(") == 1 and
        "fetch('https://boards-api.greenhouse.io/v1/boards/'+id+'/jobs',{credentials:'omit',redirect:'error'" in js,
        "Review network access")
class LocalPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.in_script = False
        self.policy = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("http-equiv", "").lower() == "content-security-policy":
            require(self.policy is None and not self.scripts, "Misplaced or duplicate page policy")
            self.policy = attributes.get("content")
        if tag == "script":
            require(not attrs and not self.scripts, "Unexpected script")
            self.scripts.append("")
            self.in_script = True

    def handle_data(self, data):
        if self.in_script:
            self.scripts[-1] += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False


for file in ("Roz-Offline.html", "Roz-Local-Check.html"):
    html = read(file)
    page = LocalPage()
    page.feed(html)
    page.close()
    scripts = page.scripts
    require(len(scripts) == 1 and not page.in_script, file)
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    policy = page.policy
    require(policy and all(rule in policy.split("; ") for rule in (
        "default-src 'none'", "connect-src 'none'", "form-action 'none'", "script-src 'sha256-" + digest + "'"))
        and "location.protocol" in scripts[0] and "'file:'" in scripts[0]
        and not re.search(r"\bfetch\s*\(", scripts[0]), "Offline policy changed in " + file)
    js += "\n" + scripts[0]
require(not re.search(r"localStorage|sessionStorage|chrome\.storage|indexedDB|sendBeacon|XMLHttpRequest|"
                      r"WebSocket|\.innerHTML\s*=|\.(?:submit|requestSubmit)\s*\(", js), "Review script access")
require(read("SHA256SUMS") == "".join(sums), "Checksum mismatch")
print("Verified", len(sums), "files, sensitive patterns, permissions and local page policies.")
