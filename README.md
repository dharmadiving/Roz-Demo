# Roz · Local demo

Try a supervised job-search intake on your own computer with fictional data. Review preferences and simulated permissions, edit your answers, and explicitly confirm the version you reviewed. The demo ends there. It has no employer, browser automation, email, upload or submission connector.

## Quick start

Extract the ZIP in a new folder. Use a maintained, patched Python 3.12 or newer. No pip install, API key or account is required. From the extracted folder run the following. On Linux use python3 if needed.

    python -ES run_roz.py peer-readiness check --mode local-demo

Continue only if status is synthetic_only and safe_to_enable is false.

    python -ES run_roz.py peer-readiness serve --mode local-demo --invite-email peer@example.test

Open the printed 127.0.0.1 login URL once in a private browser window. Keep that link private. Choose Continue. Use the built-in fictional identity and try these example answers.

| Field | Fictional answer |
|---|---|
| Role and location | Analyst in Example City |
| Work arrangement | Remote preferred |
| Salary range | 50000 to 70000 |
| Authorized to work | Yes |
| Sponsorship | No |
| Simulated permission | Research roles |

Review the sample document and settings. Confirm the profile to finish. No applications are sent. Close the private window and press Ctrl+C once in the terminal to clean up the temporary folder. For a new session restart the command and use its new link.

## Verification

    python -ES tools/release.py
    python -ES -m unittest discover -s tests
    python -ES tools/release.py --build

The last command builds a ZIP and SHA-256 sidecar under dist. Compare the digest with one obtained from a trusted source. See SECURITY.md for limitations and reporting.
