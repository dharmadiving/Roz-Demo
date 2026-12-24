"""Verify or build only the reviewed demo files. Never publish."""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = """
.gitattributes .gitignore .github/workflows/verify.yml AGENTS.md LICENSE README.md SECURITY.md
run_roz.py roz_runner/__init__.py roz_runner/peer_cli.py roz_runner/peer_intake.py
roz_runner/peer_profiles.py roz_runner/peer_proposals.py roz_runner/peer_readiness.py
roz_runner/peer_run_gate.py tests/test_demo.py tests/test_peer_proposals.py tests/test_peer_run_gate.py
tools/release.py tests/test_release.py
QUESTIONNAIRE.md RESUME-ATS.md roz_runner/answer_sheet.py tests/test_answers.py
""".split()
FORBIDDEN = re.compile(
    r"(?i)(?:[a-z]:[\\/]users[\\/]|/(?:home|users)/[a-z0-9_-]+/|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[a-z0-9]{24,}|github_pat_[a-z0-9_]{20,}|"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|sk-[a-z0-9_-]{25,}|"
    r"\b\d{3}-\d{2}-\d{4}\b|\b\d{3}[-. ]\d{3}[-. ]\d{4}\b)"
)


def check(name, text):
    if FORBIDDEN.search(text) or any(not address.lower().endswith("@example.test")
                                   for address in re.findall(r"[\w.+-]+@[\w.-]+\.\w+", text)):
        raise ValueError("Private data review required in " + name)
    if not name.endswith(".py"):
        return
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom):
            modules = [] if node.level else [node.module]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            root = module.split(".")[0]
            if root not in sys.stdlib_module_names and root not in {"roz_runner", "tools"}:
                raise ValueError("Unexpected dependency in " + name)
            if name.startswith("roz_runner/") and root in {
                "subprocess", "socket", "webbrowser", "ctypes", "ftplib", "smtplib", "pickle"
            }:
                raise ValueError("Review required in " + name)


def collect():
    data = {}
    for name in sorted(FILES):
        path = ROOT / name
        if path.resolve() != path or not path.is_file() or path.is_symlink():
            raise ValueError("Missing or redirected input " + name)
        text = path.read_text(encoding="utf-8")
        check(name, text)
        data[name] = text.encode()
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bundle(data):
    manifest = "".join(f"{digest(value)}  {key}\n" for key, value in data.items())
    entries = {**data, "SHA256SUMS": manifest.encode()}
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, content in entries.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    with zipfile.ZipFile(stream) as archive:
        if archive.namelist() != list(entries) or archive.testzip() is not None:
            raise ValueError("ZIP integrity failure")
        for name, value in entries.items():
            if archive.read(name) != value:
                raise ValueError("Content mismatch " + name)
    return stream.getvalue()


def test_clean(blob):
    with tempfile.TemporaryDirectory() as directory:
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            archive.extractall(directory)
        cmd = [sys.executable, "-ES"]
        report = subprocess.check_output(cmd + ["run_roz.py", "peer-readiness", "check",
                                                "--mode", "local-demo"], cwd=directory, timeout=15)
        result = json.loads(report)
        if result["status"] != "synthetic_only" or result["safe_to_enable"] is not False:
            raise ValueError("Readiness check failed")
        subprocess.run(cmd + ["-m", "unittest", "discover", "-s", "tests"],
                       check=True, cwd=directory, timeout=120)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    data = collect()
    blob = bundle(data)
    if bundle(collect()) != blob:
        raise ValueError("Rebuild mismatch")
    manifest = ROOT / "SHA256SUMS"
    if manifest.exists():
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            if manifest.read_bytes() != archive.read("SHA256SUMS"):
                raise ValueError("Extracted manifest mismatch")
    if args.test or args.build:
        test_clean(blob)
    if args.build:
        folder = ROOT / "dist"
        folder.mkdir(exist_ok=True)
        path = folder / "Roz-local-demo-rc2.zip"
        sidecar = path.with_suffix(".sha256")
        for target in (folder, path, sidecar):
            if target.resolve() != target or target.is_symlink():
                raise ValueError("Redirected output")
        path.write_bytes(blob)
        sidecar.write_bytes(f"{digest(blob)}  {path.name}\n".encode())
    print(len(data), "reviewed paths, SHA-256", digest(blob))


if __name__ == "__main__":
    main()
