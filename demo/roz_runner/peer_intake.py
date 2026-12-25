"""Standalone loopback intake flow for isolated peer profiles."""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import math
import re
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .answer_sheet import PANEL, SCRIPT
from .peer_profiles import PeerProfileError, PeerProfileStore


class PeerIntakeError(ValueError):
    pass


_ARRANGEMENTS = {"unknown": "Unknown", "remote_preferred": "Remote preferred", "hybrid": "Hybrid", "onsite": "Onsite"}
_ELIGIBILITY = {"unknown": "Unknown", "yes": "Yes", "no": "No"}
_PERMISSIONS = {
    "research": "Research roles", "tailor_materials": "Tailor materials",
    "prepare_fields": "Prepare sample fields",
}
_SAFETY_LABELS = {
    "stop_for_login_mfa_captcha": "Stop for login, MFA, or CAPTCHA", "stop_for_unknown_answers": "Stop for unknown answers",
    "require_visible_confirmation": "Require visible confirmation", "allow_unattended_run": "Allow unattended runs",
}
_FORM_ERRORS = {
    "invalid_peer_display_name": ("display-name", "Enter a peer display name of up to 120 characters."),
    "invalid_target_roles": ("target-roles", "Enter at least one target role."),
    "invalid_locations": ("locations", "Enter at least one preferred location."),
    "invalid_remote_preference": ("remote-preference", "Choose a listed work arrangement."),
    "invalid_work_authorization": ("work-authorization", "Choose Yes, No, or Unknown for work authorization."),
    "invalid_sponsorship": ("sponsorship", "Choose Yes, No, or Unknown for sponsorship."),
    "invalid_salary_minimum": ("salary-minimum", "Enter a nonnegative number for the minimum salary."),
    "invalid_salary_maximum": ("salary-maximum", "Enter a nonnegative number for the maximum salary."),
    "invalid_salary_range": ("salary-maximum", "Enter a maximum salary at least as high as the minimum."),
    "stale_form": ("display-name", "This form is out of date. Review the latest saved answers before editing again."),
}


def _escape(value: Any) -> str:
    return html.escape("" if value is None else str(value))


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MagicLinkBroker:
    """Short-lived, one-time invite links; raw tokens are never persisted."""

    def __init__(self, ttl_seconds: int = 900, clock=_now):
        if ttl_seconds <= 0:
            raise PeerIntakeError("invalid_magic_link_ttl")
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self._links: dict[str, dict[str, Any]] = {}

    def issue(self, email: str, profile_id: str) -> str:
        email = str(email).strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise PeerIntakeError("invalid_email")
        token = secrets.token_urlsafe(32)
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        self._links[digest] = {
            "email": email,
            "profile_id": profile_id,
            "expires_at": self.clock() + timedelta(seconds=self.ttl_seconds),
        }
        return token

    def consume(self, token: str) -> dict[str, str]:
        if not isinstance(token, str) or not token:
            raise PeerIntakeError("invalid_magic_link")
        digest = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
        record = self._links.pop(digest, None)
        if record is None:
            raise PeerIntakeError("invalid_or_used_magic_link")
        if self.clock() >= record["expires_at"]:
            raise PeerIntakeError("magic_link_expired")
        return {"email": record["email"], "profile_id": record["profile_id"]}


@dataclass
class _Session:
    profile_id: str
    email: str
    csrf: str
    expires_at: datetime


class PeerIntakeService:
    def __init__(self, store: PeerProfileStore, broker: MagicLinkBroker, session_ttl_seconds: int = 1800, clock=_now, secure_cookie: bool = False, allowed_origin: str | None = None):
        self.store = store
        self.broker = broker
        self.session_ttl_seconds = session_ttl_seconds
        self.clock = clock
        self.secure_cookie = secure_cookie
        self.allowed_origin = allowed_origin
        self._sessions: dict[str, _Session] = {}

    def start_invite(self, email: str) -> dict[str, str]:
        if email != "peer@example.test":
            raise PeerIntakeError("synthetic_invite_email_required")
        profile = self.store.create_profile("Sample Peer")
        self.store.save_draft(profile["profile_id"], {"contact": {"email": email.strip().lower()}}, profile["profile_id"])
        token = self.broker.issue(email, profile["profile_id"])
        expires_at = self.broker._links[hashlib.sha256(token.encode("ascii")).hexdigest()]["expires_at"]
        return {
            "profile_id": profile["profile_id"],
            "invite_token": token,
            "login_url": "/login?token=" + token,
            "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
        }

    def _new_session(self, identity: dict[str, str]) -> tuple[str, _Session]:
        token = secrets.token_urlsafe(32)
        session_key = hashlib.sha256(token.encode("ascii")).hexdigest()
        session = _Session(
            profile_id=identity["profile_id"],
            email=identity["email"],
            csrf=secrets.token_urlsafe(24),
            expires_at=self.clock() + timedelta(seconds=self.session_ttl_seconds),
        )
        self._sessions[session_key] = session
        return token, session

    @staticmethod
    def _header(headers: dict[str, str], name: str) -> str | None:
        wanted = name.lower()
        for key, value in headers.items():
            if key.lower() == wanted:
                return value
        return None

    def _session(self, headers: dict[str, str]) -> tuple[str, _Session]:
        cookie = self._header(headers, "Cookie") or ""
        values = {}
        for item in cookie.split(";"):
            key, separator, value = item.strip().partition("=")
            if separator:
                values[key] = value
        token = values.get("roz_session", "")
        key = hashlib.sha256(token.encode("ascii", errors="ignore")).hexdigest()
        session = self._sessions.get(key)
        if session is None or self.clock() >= session.expires_at:
            raise PeerIntakeError("session_required")
        return token, session

    @staticmethod
    def _json_response(status: int, value: dict[str, Any], extra: dict[str, str] | None = None) -> Response:
        headers = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"}
        if extra:
            headers.update(extra)
        return Response(status, headers, json.dumps(value, ensure_ascii=False).encode("utf-8"))

    def _login(self, token: str) -> Response:
        try:
            identity = self.broker.consume(token)
            session_token, session = self._new_session(identity)
        except PeerIntakeError as exc:
            return self._json_response(401, {"status": "blocked", "blocker": str(exc)})
        cookie_flags = " HttpOnly; SameSite=Strict; Max-Age=" + str(self.session_ttl_seconds)
        if self.secure_cookie:
            cookie_flags += "; Secure"
        return Response(
            200,
            {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store",
                "Set-Cookie": f"roz_session={session_token};" + cookie_flags,
                "X-Roz-CSRF": session.csrf,
            },
            b'<!doctype html><html lang="en"><title>Roz profile sign-in</title><main>'
            b'<h1>Roz profile sign-in complete</h1><a href="/">Continue to the intake form</a></main></html>',
        )

    @staticmethod
    def _styles() -> str:
        return """
.intake-wizard {
    --ink: #17213a;
    --muted: #4c5870;
    --accent: #4540ac;
    --teal: #99f8df;
    --surface: #fbfaf7;
    --border: #d6dcea;
    margin: 0;
    color: var(--ink);
    background: radial-gradient(ellipse at top right, #29265b, #141c34 55%, #101728);
    font: 1rem/1.55 system-ui, sans-serif;
    overflow-wrap: anywhere;
}
.intake-wizard * { box-sizing: border-box; }
.intake-wizard :focus-visible {
    outline: 3px solid #137b72;
    outline-offset: 4px;
    box-shadow: 0 0 0 2px #fff;
}
.intake-wizard .wizard-shell {
    max-width: 72rem;
    margin-inline: auto;
    padding: clamp(1rem, 5vw, 4.5rem);
}
.intake-wizard .wizard-header {
    padding-block-end: clamp(1.75rem, 5vw, 3.5rem);
    color: #e0e5f9;
}
.intake-wizard .wizard-brand {
    margin: 0 0 1.25rem;
    color: var(--teal);
    font-weight: 750;
    letter-spacing: .035em;
}
.intake-wizard h1 {
    margin: 0;
    color: #fff;
    font-size: clamp(2.15rem, 6vw, 4rem);
    line-height: 1.05;
    letter-spacing: -.045em;
}
.intake-wizard .wizard-header p:last-child { margin-bottom: 0; }
.intake-wizard .wizard-layout {
    display: grid;
    grid-template-columns: minmax(0, 15rem) minmax(0, 1fr);
    align-items: start;
    gap: clamp(1rem, 4vw, 3rem);
}
.intake-wizard .wizard-sidebar {
    position: sticky;
    top: 1.25rem;
    display: grid;
    gap: 1rem;
    color: #f6f7ff;
}
.intake-wizard .wizard-sidebar nav, .intake-wizard .trust-panel {
    padding: 1rem 1.25rem;
    border: 1px solid #515c7a;
    border-radius: 1rem;
    background: #222c47;
}
.intake-wizard .wizard-progress {
    margin: 0;
    padding-inline-start: 1.6rem;
    font-weight: 650;
}
.intake-wizard .wizard-progress li::marker { color: var(--teal); }
.intake-wizard .wizard-progress a {
    display: block;
    padding: .55rem .2rem;
    color: #f6f7ff;
    text-underline-offset: .2em;
}
.intake-wizard .wizard-progress a:hover { color: var(--teal); }
.intake-wizard .wizard-progress a[aria-current="step"] {
    color: var(--teal);
    text-decoration-thickness: .15em;
}
.intake-wizard .trust-panel h2 { margin: 0; color: var(--teal); font-size: 1rem; }
.intake-wizard .trust-panel p { margin: .5rem 0 0; color: #e0e5f9; font-size: .9rem; }
.intake-wizard .wizard-form { display: grid; gap: 1rem; min-width: 0; }
.intake-wizard #wizard-status, .intake-wizard .wizard-form noscript p {
    margin: 0;
    color: #e0e5f9;
}
.intake-wizard #wizard-status { font-weight: 650; }
.intake-wizard .step-card {
    min-width: 0;
    padding: clamp(1rem, 4vw, 2rem);
    border: 1px solid var(--border);
    border-radius: 1.2rem;
    background: var(--surface);
    box-shadow: 0 .75rem 2rem #08102733;
    scroll-margin-block-start: 1rem;
}
.intake-wizard .step-card:target { border-color: var(--teal); }
.intake-wizard .step-card h2 { margin: 0 0 .4rem; font-size: 1.4rem; line-height: 1.25; }
.intake-wizard .step-note { margin: 0 0 1.15rem; color: var(--muted); }
.intake-wizard .field-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 1rem;
}
.intake-wizard .field-wide { grid-column: 1 / -1; }
.intake-wizard .field { min-width: 0; }
.intake-wizard .field label { display: block; margin-bottom: .3rem; font-weight: 650; }
.intake-wizard .field :is(input, select, textarea) {
    width: 100%;
    min-height: 2.75rem;
    padding: .65rem .75rem;
    border: 1px solid #8a95ac;
    border-radius: .6rem;
    color: var(--ink);
    background: #fff;
    font: inherit;
}
.intake-wizard textarea { resize: vertical; }

.intake-wizard .permission-options {
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
}
.intake-wizard .permission-options legend { margin: 0 0 .5rem; padding: 0; font-weight: 650; }
.intake-wizard .permission-options label {
    display: flex;
    align-items: center;
    gap: .65rem;
    min-height: 2.75rem;
    padding: .55rem .75rem;
    border: 1px solid var(--border);
    border-radius: .6rem;
    background: #fff;
    cursor: pointer;
}
.intake-wizard .permission-options input { margin: 0; accent-color: var(--accent); }
.intake-wizard .wizard-controls { display: flex; flex-wrap: wrap; gap: .75rem; }
.intake-wizard .review-button, .intake-wizard .wizard-back {
    min-height: 2.75rem;
    padding: .7rem 1.15rem;
    border: 0;
    border-radius: .65rem;
    background: var(--accent);
    color: #fff;
    font: inherit;
    font-weight: 700;
    cursor: pointer;
}
.intake-wizard .review-button { margin-inline-start: auto; }
.intake-wizard .review-button:hover { background: #35308b; }
.intake-wizard .wizard-back { background: #e9e7ff; color: #302879; }
.intake-wizard .wizard-back:hover { background: #d8d4ff; }
.intake-wizard .field-error, .intake-wizard .error-summary { color: #812325; }
.intake-wizard .field-error { margin: .3rem 0 0; }
.intake-wizard .error-summary { background: #fff4f1; border-color: #a63b32; }
.intake-wizard [aria-invalid="true"] { border-color: #a63b32; }
.intake-wizard .review-stack { max-width: 50rem; display: grid; gap: 1rem; }
.intake-wizard .step-card a { color: #39359a; text-underline-offset: .2em; }
.intake-wizard .step-card dl { margin: 0 0 1rem; }
.intake-wizard .step-card dt { margin-top: .7rem; color: var(--muted); font-size: .95rem; }
.intake-wizard .step-card dd { margin: 0; white-space: pre-line; font-weight: 600; }
.intake-wizard .review-button:disabled { opacity: .6; cursor: default; }
@media (max-width: 48rem) {
    .intake-wizard .wizard-layout { grid-template-columns: minmax(0, 1fr); }
    .intake-wizard .wizard-sidebar { position: static; }
    .intake-wizard .wizard-progress {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr));
        column-gap: 1.6rem;
    }
}
@media (max-width: 36rem) {
    .intake-wizard .field-grid { grid-template-columns: minmax(0, 1fr); }
}
"""

    def _form(self, session: _Session, fields: dict[str, list[str]] | None = None,
              error: tuple[str, str] | None = None) -> Response:
        profile = self.store.get_profile(session.profile_id, session.profile_id)
        salary = profile["salary_range"]
        values = {
            "target_roles": "\n".join(profile["target_roles"]), "locations": "\n".join(profile["locations"]),
            "exclusions": "\n".join(profile["exclusions"]), "remote_preference": profile["remote_preference"],
            "salary_minimum": salary["minimum"], "salary_maximum": salary["maximum"],
            "work_authorization": profile["work_authorization"]["status"], "sponsorship": profile["sponsorship"]["required"],
        }
        permissions = profile["application_permissions"]
        if fields is not None:
            values = {key: self._first(fields, key) for key in values}
            permissions = {key: self._boolean(fields, "application_permissions." + key) for key in _PERMISSIONS}

        form_version = self._first(fields, "form_version", str(profile["version"])) if fields is not None else str(profile["version"])

        def value(key: str) -> str:
            return _escape(values[key])

        def options(key: str, labels: dict[str, str]) -> str:
            return "".join(f'<option value="{key_value}"{" selected" if values[key] == key_value else ""}>{label}</option>'
                           for key_value, label in labels.items())

        error_id, message = error or ("", "")

        def accessible(control_id: str, hint: str = "") -> str:
            descriptions = [hint] if hint else []
            invalid = control_id == error_id
            if invalid:
                descriptions.append("field-error")
            described = f' aria-describedby="{" ".join(descriptions)}"' if descriptions else ""
            return described + (' aria-invalid="true" autofocus' if invalid else "")

        error_summary = ""
        if error:
            error_summary = (f'<div class="step-card error-summary" role="alert"><h2>Check your answer</h2>'
                             f'<a id="field-error" href="#{error_id}">{_escape(message)}</a></div>')
        permission_options = "".join(
            f'<label for="permission-{key.split("_")[0]}"><input type="checkbox" id="permission-{key.split("_")[0]}" '
            f'name="application_permissions.{key}"{" checked" if permissions.get(key) else ""}> {label}</label>'
            for key, label in _PERMISSIONS.items()
        )
        navigation = r"""
(() => {
    const form = document.querySelector('.wizard-form');
    const steps = Array.from(form.querySelectorAll('[data-step]'));
    const links = Array.from(document.querySelectorAll('.wizard-progress a'));
    const status = document.getElementById('wizard-status');
    const back = document.getElementById('wizard-back');
    const next = document.getElementById('wizard-next');
    const review = form.querySelector('button[type="submit"]');
    let current = 0;
    function showStep(index, moveFocus = false) {
        current = index;
        steps.forEach((step, i) => {
            step.hidden = i !== current;
            if (i === current) {
                links[i].setAttribute('aria-current', 'step');
            } else {
                links[i].removeAttribute('aria-current');
            }
        });

        status.textContent = `Step ${current + 1} of ${steps.length}`;
        back.hidden = current === 0;
        next.hidden = current === steps.length - 1;
        review.hidden = !next.hidden;
        if (location.hash !== links[current].hash) {
            history.replaceState(history.state, '', links[current].hash);
        }

        if (moveFocus) {
            const heading = steps[current].querySelector('h2');
            heading.tabIndex = -1;
            heading.focus();
        }
    }

    const errorNote = document.createElement('p');
    errorNote.id = 'wizard-error';
    errorNote.className = 'field-error';
    errorNote.setAttribute('role', 'alert');

    function clearError(control) {
        control.setCustomValidity('');
        control.removeAttribute('aria-invalid');
        const hints = (control.getAttribute('aria-describedby') || '').split(' ')
            .filter(id => id && id !== errorNote.id && id !== 'field-error');
        if (hints.length) control.setAttribute('aria-describedby', hints.join(' '));
        else control.removeAttribute('aria-describedby');
        if (control.parentElement === errorNote.parentElement) errorNote.remove();
    }

    function validateStep(index) {
        const minimum = form.elements.salary_minimum.value.trim();
        for (const control of steps[index].querySelectorAll('input:not([type=hidden]), textarea, select')) {
            clearError(control);
            const amount = control.value.trim();
            if (control.required && !amount) control.setCustomValidity('Enter ' + control.labels[0].textContent + '.');
            else if (control.name.startsWith('salary_') && (!Number.isFinite(Number(amount)) || Number(amount) < 0))
                control.setCustomValidity('Enter a nonnegative number.');
            else if (control.name === 'salary_maximum' && Number(amount) < Number(minimum))
                control.setCustomValidity('Enter a maximum salary at least as high as the minimum.');
            if (control.checkValidity()) continue;
            showStep(index);
            control.setAttribute('aria-invalid', 'true');
            control.setAttribute('aria-describedby', [control.getAttribute('aria-describedby'), errorNote.id].filter(Boolean).join(' '));
            control.parentElement.append(errorNote);
            errorNote.textContent = control.validationMessage;
            control.focus();
            control.reportValidity();
            return false;
        }
        return true;
    }

    function advance() {
        if (validateStep(current)) showStep(current + 1, true);
    }

    form.addEventListener('input', event => {
        if (event.target.matches('[aria-invalid="true"]')) clearError(event.target);
    });
    back.addEventListener('click', () => showStep(current - 1, true));
    next.addEventListener('click', advance);
    links.forEach((link, index) => {
        link.addEventListener('click', (event) => {
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            showStep(index, true);
        });
    });
    form.addEventListener('submit', (event) => {
        // Enter in a field can activate the submit button even when it is hidden.
        if (current < steps.length - 1) {
            event.preventDefault();
            advance();
        } else if (!steps.every((_, index) => validateStep(index))) {
            event.preventDefault();
        }
    });

    function linkedStep() {
        const target = document.getElementById(location.hash.slice(1));
        return target ? steps.indexOf(target.closest('[data-step]')) : -1;
    }
    window.addEventListener('hashchange', () => {
        const index = linkedStep();
        if (index >= 0) showStep(index, true);
    });
    const errorLink = document.getElementById('field-error');
    const invalid = form.querySelector('[aria-invalid="true"]');
    function focusError() {
        showStep(steps.indexOf(invalid.closest('[data-step]')));
        invalid.focus();
    }
    if (errorLink && invalid) errorLink.addEventListener('click', event => {
        event.preventDefault();
        focusError();
    });
    // Native constraint validation still applies when scripting is disabled.
    form.noValidate = true;
    status.hidden = false;
    if (invalid) focusError();
    else showStep(Math.max(0, linkedStep()));
})();
"""
        body = f"""<!doctype html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Roz peer profile intake</title>
    <style>{self._styles()}</style>
</head>
<body class="intake-wizard">
    <main class="wizard-shell">
        <header class="wizard-header">
            <p class="wizard-brand">Roz / Peer intake</p>
            <h1>Set up your job search</h1>
            <p>Local demo / Fictional answers only</p>
        </header>
        <div class="wizard-layout">
            <div class="wizard-sidebar">
                <nav aria-label="Intake progress">
                    <ol class="wizard-progress">
                        <li><a href="#step-identity">Identity</a></li>
                        <li><a href="#step-preferences">Job preferences</a></li>
                        <li><a href="#step-eligibility">Eligibility</a></li>
                        <li><a href="#step-resume">Resume</a></li>
                        <li><a href="#step-permissions">Permissions</a></li>
                        <li><a href="#step-review">Review</a></li>
                    </ol>
                </nav>
                <aside class="trust-panel" id="safety_preferences" aria-labelledby="safety-title">
                    <h2 id="safety-title">Privacy and safety</h2>
                    <p>Roz always stops for login, MFA, CAPTCHA, unknown answers, and final submission.</p>
                </aside>
            </div>
            <form class="wizard-form" action="/api/form" method="post" autocomplete="off">
                <input type="hidden" name="csrf_token" value="{html.escape(session.csrf)}">
                <input type="hidden" name="form_version" value="{_escape(form_version)}">
                {error_summary}
                <p id="wizard-status" role="status" hidden>Step 1 of 6</p>
                <noscript>
                    <p>All sections are shown below. Choose Review profile when you’re ready.</p>
                </noscript>
                <section class="step-card" id="step-identity" data-step="identity" aria-labelledby="identity-title">
                    <h2 id="identity-title">Demo identity</h2>
                    {PANEL}
                    <p id="display-name">Sample Peer / peer@example.test</p>
                    <p>Use fictional answers only. Never enter personal details.</p>
                </section>
                <section class="step-card" id="step-preferences" data-step="preferences" aria-labelledby="preferences-title">
                    <h2 id="preferences-title">Job preferences</h2>
                    <p class="step-note" id="list-guidance">Enter one role, location, or exclusion per line.</p>
                    <div class="field-grid">
                        <div class="field">
                            <label for="target-roles">Target roles</label>
                            <textarea id="target-roles" name="target_roles" rows="3" required{accessible('target-roles', 'list-guidance')}>{value('target_roles')}</textarea>
                        </div>
                        <div class="field">
                            <label for="locations">Preferred locations</label>
                            <textarea id="locations" name="locations" rows="3" required{accessible('locations', 'list-guidance')}>{value('locations')}</textarea>
                        </div>
                        <div class="field field-wide">
                            <label for="remote-preference">Work arrangement</label>
                            <select id="remote-preference" name="remote_preference"{accessible('remote-preference')}>
                                {options('remote_preference', _ARRANGEMENTS)}
                            </select>
                        </div>
                        <div class="field">
                            <label for="salary-minimum">Minimum {_escape(salary['period'])} salary ({_escape(salary['currency'])})</label>
                            <input id="salary-minimum" name="salary_minimum" inputmode="decimal" required
                                   value="{value('salary_minimum')}"{accessible('salary-minimum')}>
                        </div>
                        <div class="field">
                            <label for="salary-maximum">Maximum {_escape(salary['period'])} salary ({_escape(salary['currency'])})</label>
                            <input id="salary-maximum" name="salary_maximum" inputmode="decimal" required
                                   value="{value('salary_maximum')}"{accessible('salary-maximum')}>
                        </div>
                        <div class="field field-wide">
                            <label for="exclusions">Exclusions</label>
                            <textarea id="exclusions" name="exclusions" rows="3" aria-describedby="list-guidance">{value('exclusions')}</textarea>
                        </div>
                    </div>
                </section>
                <section class="step-card" id="step-eligibility" data-step="eligibility" aria-labelledby="eligibility-title">
                    <h2 id="eligibility-title">Eligibility</h2>
                    <p class="step-note">Choose Unknown for any answer you still need to verify.</p>
                    <div class="field-grid">
                        <div class="field">
                            <label for="work-authorization">Authorized to work in the U.S.?</label>
                            <select id="work-authorization" name="work_authorization"{accessible('work-authorization')}>
                                {options('work_authorization', _ELIGIBILITY)}
                            </select>
                        </div>
                        <div class="field">
                            <label for="sponsorship">Need employer sponsorship now or later?</label>
                            <select id="sponsorship" name="sponsorship"{accessible('sponsorship')}>
                                {options('sponsorship', _ELIGIBILITY)}
                            </select>
                        </div>
                    </div>
                </section>
                <section class="step-card" id="step-resume" data-step="resume" aria-labelledby="resume-title">
                    <h2 id="resume-title">Synthetic resume</h2>
                    <p>This step uses a built-in sample. Your draft stays in step 1. Copy it before review. File uploads are disabled.</p>
                </section>
                <section class="step-card" id="step-permissions" data-step="permissions" aria-labelledby="permissions-title">
                    <h2 id="permissions-title">Permissions</h2>
                    <p class="step-note">Simulate permissions for this example. All external actions are disabled.</p>
                    <fieldset class="permission-options" id="application_permissions">
                        <legend>Application permissions</legend>
                        <div class="field-grid">
                            {permission_options}
                        </div>
                    </fieldset>
                    <div class="safety-controls" id="safety-controls" aria-labelledby="safety-controls-title">
                        <h3 id="safety-controls-title">Safety stops</h3>
                        <p>Safety stops are always on: Roz pauses for login, MFA, CAPTCHA, unknown answers, and final submission.</p>
                    </div>
                </section>
                <section class="step-card" id="step-review" data-step="review" aria-labelledby="review-title">
                    <h2 id="review-title">Review</h2>
                    <p class="step-note">Review your fictional profile before confirming the simulation.</p>
                    <input type="hidden" name="safety_preferences.stop_for_login_mfa_captcha" value="true">
                    <input type="hidden" name="safety_preferences.stop_for_unknown_answers" value="true">
                    <input type="hidden" name="safety_preferences.require_visible_confirmation" value="true">
                    <input type="hidden" name="safety_preferences.allow_unattended_run" value="false">
                </section>
                <div class="wizard-controls">
                    <button id="wizard-back" class="wizard-back" type="button" hidden>Back</button>
                    <button id="wizard-next" class="review-button" type="button" hidden>Next</button>
                    <button class="review-button" type="submit" name="action" value="review">Review profile</button>
                </div>
            </form>
        </div>
    </main>
    <script>{navigation}\n{SCRIPT}</script>
</body>
</html>""".encode("utf-8")
        return Response(400 if error else 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, body)

    @staticmethod
    def _media_type(content_type: str) -> str:
        return content_type.partition(";")[0].strip().lower()

    @staticmethod
    def _form_data(content_type: str, body: bytes) -> dict[str, list[str]]:
        if PeerIntakeService._media_type(content_type) != "application/x-www-form-urlencoded":
            raise PeerIntakeError("unsupported_form_content_type")
        return parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=64)

    @staticmethod
    def _first(fields: dict[str, list[str]], name: str, default: str = "") -> str:
        return fields.get(name, [default])[0]

    def _boolean(self, fields: dict[str, list[str]], name: str, default: bool = False) -> bool:
        return self._first(fields, name, "true" if default else "false").lower() in {"1", "true", "on", "yes"}

    def _form_patch(self, fields: dict[str, list[str]]) -> dict[str, Any]:
        def lines(name: str) -> list[str]:
            return [item.strip() for item in self._first(fields, name).splitlines() if item.strip()]

        def amount(name: str) -> float | int:
            raw = self._first(fields, name).strip()
            try:
                number = int(raw) if raw.isdecimal() else float(raw)
                if not math.isfinite(number) or number < 0:
                    raise ValueError
            except (ValueError, OverflowError) as exc:
                raise PeerIntakeError("invalid_" + name) from exc
            return number
        patch = {
            "display_name": "Sample Peer",
            "target_roles": lines("target_roles"),
            "locations": lines("locations"),
            "remote_preference": self._first(fields, "remote_preference", "unknown"),
            "work_authorization": {"status": self._first(fields, "work_authorization", "unknown"), "source": "peer"},
            "sponsorship": {"required": self._first(fields, "sponsorship", "unknown"), "source": "peer"},
            "salary_range": {"minimum": amount("salary_minimum"), "maximum": amount("salary_maximum")},
            "exclusions": lines("exclusions"),
            "application_permissions": {name: self._boolean(fields, "application_permissions." + name) for name in _PERMISSIONS},
            "safety_preferences": {
                "stop_for_login_mfa_captcha": True,
                "stop_for_unknown_answers": True,
                "require_visible_confirmation": True,
                "allow_unattended_run": False,
            },
        }
        return patch

    def _review_page(self, profile: dict[str, Any], csrf: str, error: str = "") -> Response:
        def answer(value: Any) -> str:
            if isinstance(value, bool):
                return "Yes" if value else "No"
            if isinstance(value, list):
                return "\n".join(_escape(item) for item in value) or "None"
            return _escape(value) if value is not None and value != "" else "Not supplied"

        def section(title: str, step: str, rows: list[tuple[str, Any]]) -> str:
            answers = "".join(f"<dt>{_escape(label)}</dt><dd>{answer(value)}</dd>" for label, value in rows)
            return (f'<section class="step-card"><h2>{title}</h2><dl>{answers}</dl>'
                    f'<a href="/#step-{step}">Edit {title.lower()}</a></section>')

        salary = profile["salary_range"]
        auth, sponsorship = profile["work_authorization"], profile["sponsorship"]
        resume = profile["resume"] or {}
        groups = [
            section("Identity", "identity", [
                ("Display name", profile["display_name"]), ("Legal name", profile.get("legal_name")),
                *((key.replace("_", " ").capitalize(), val) for key, val in profile["contact"].items()),
            ]),
            section("Job preferences", "preferences", [
                ("Target roles", profile["target_roles"]), ("Preferred locations", profile["locations"]),
                ("Work arrangement", _ARRANGEMENTS[profile["remote_preference"]]),
                ("Minimum salary", salary["minimum"]), ("Maximum salary", salary["maximum"]),
                ("Currency", salary["currency"]), ("Pay period", salary["period"]), ("Exclusions", profile["exclusions"]),
            ]),
            section("Eligibility", "eligibility", [
                ("Authorized to work in the U.S.?", _ELIGIBILITY[auth["status"]]), ("Work authorization source", auth.get("source")),
                ("Need employer sponsorship now or later?", _ELIGIBILITY[sponsorship["required"]]), ("Sponsorship source", sponsorship.get("source")),
            ]),
            section("Resume", "resume", [
                ("Resume file", resume.get("filename")), ("Sample created", resume.get("uploaded_at")),
                ("File fingerprint (SHA-256)", resume.get("sha256")),
            ]),
            section("Permissions", "permissions", [(label, profile["application_permissions"].get(key)) for key, label in _PERMISSIONS.items()]),
        ]
        safety = "".join(f'<dt>{_escape(_SAFETY_LABELS.get(key, key))}</dt><dd>{answer(val)}</dd>'
                         for key, val in profile["safety_preferences"].items())
        missing = profile["missing_fields"]
        reviewed = profile["status"] == "needs_review" and bool(profile["review_hash"])
        status = "Ready for confirmation" if reviewed else "Review your draft in the intake form."
        if missing:
            status = "Missing: " + ", ".join(key.replace("_", " ") for key in missing)
        if profile["status"] == "confirmed":
            status = "Profile confirmed"
        version = _escape(profile["version"])
        confirm = ""
        if reviewed:
            confirm = f"""<form action="/api/confirm-form" method="post">
                <input type="hidden" name="csrf_token" value="{_escape(csrf)}">
                <input type="hidden" name="version" value="{version}">
                <input type="hidden" name="review_hash" value="{_escape(profile['review_hash'])}">
                <p>Confirm version {version} to finish the simulation. No real permissions are granted.</p>
                <button class="review-button" type="submit"{' disabled' if missing else ''}>Confirm Roz profile</button></form>"""
        elif profile["status"] == "draft":
            confirm = f"""<form action="/api/form" method="post">
                <input type="hidden" name="csrf_token" value="{_escape(csrf)}">
                <input type="hidden" name="action" value="review_saved">
                <button class="review-button" type="submit">Review saved answers</button></form>"""
        alert = f'<p class="step-card error-summary" role="alert">{_escape(error)}</p>' if error else ""
        body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Roz profile review</title><style>{self._styles()}</style></head>
<body class="intake-wizard"><main class="wizard-shell">
<header class="wizard-header"><p class="wizard-brand">Roz / Peer intake</p><h1>Review private Roz profile</h1>
<p>Version {version} &middot; {_escape(status)}</p></header><div class="review-stack">{alert}{''.join(groups)}
<section class="step-card"><h2>Safety preferences</h2><p>These safety stops are always on.</p><dl>{safety}</dl><a href="/#step-permissions">Edit safety preferences</a></section>
<div class="step-card"><a href="/">Return to intake</a>{confirm}</div></div></main></body></html>""".encode()
        return Response(400 if error else 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, body)

    def handle(self, method: str, path: str, headers: dict[str, str], body: bytes) -> Response:
        parsed = urlsplit(path)
        if len(body) > 65536:
            return self._json_response(413, {"status": "blocked", "blocker": "request_too_large"})
        if parsed.path == "/login" and method == "GET":
            token = parse_qs(parsed.query).get("token", [""])[0]
            return self._login(token)
        try:
            _, session = self._session(headers)
            if method == "POST":
                if self._header(headers, "Origin") != self.allowed_origin:
                    raise PeerIntakeError("origin_forbidden")
                fields = self._form_data(self._header(headers, "Content-Type") or "", body)
                tokens = fields.get("csrf_token", [])
                if len(tokens) != 1 or not hmac.compare_digest(tokens[0].encode(), session.csrf.encode()):
                    raise PeerIntakeError("csrf_required")
            profile_id = session.profile_id
            if parsed.path == "/" and method == "GET":
                return self._form(session)
            if parsed.path == "/api/form" and method == "GET":
                return self._form(session)
            if parsed.path == "/api/form" and method == "POST":
                if self._first(fields, "action") == "review_saved":
                    return self._review_page(self.store.review(profile_id, profile_id, draft_only=True), session.csrf)
                try:
                    current = self.store.get_profile(profile_id, profile_id)
                    if self._first(fields, "form_version") != str(current["version"]):
                        return self._form(session, None, _FORM_ERRORS["stale_form"])
                    reviewed = self.store.save_intake_for_review(profile_id, self._form_patch(fields), profile_id)
                except (PeerIntakeError, PeerProfileError) as exc:
                    problem = _FORM_ERRORS.get(str(exc))
                    if problem is None:
                        raise
                    return self._form(session, fields, problem)
                return self._review_page(reviewed, session.csrf)
            if parsed.path == "/review" and method == "GET":
                return self._review_page(self.store.review_snapshot(profile_id, profile_id), session.csrf)
            if parsed.path == "/api/confirm-form" and method == "POST":
                try:
                    version = int(self._first(fields, "version"))
                    self.store.confirm(profile_id, version, self._first(fields, "review_hash"), profile_id)
                except (ValueError, PeerProfileError) as exc:
                    if isinstance(exc, PeerProfileError) and str(exc) not in {"review_version_mismatch", "profile_not_ready_for_confirmation"} and not str(exc).startswith("missing_required_fields:"):
                        raise
                    message = ("Complete the missing answers before confirming." if str(exc).startswith("missing_required_fields:")
                               else "Review the current saved version before confirming.")
                    return self._review_page(self.store.review_snapshot(profile_id, profile_id), session.csrf, message)
                return Response(200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"},
                                b'<!doctype html><html lang="en"><title>Roz</title><main><h1>Demo complete</h1>'
                                b'<p>Profile confirmed. Nothing was sent. Close this tab and press Ctrl+C in the terminal.</p></main></html>')
            return self._json_response(404, {"status": "blocked", "blocker": "route_not_found"})
        except PeerProfileError as exc:
            code = str(exc)
            status = 403 if "access_denied" in code else 400
            if code == "session_required":
                status = 401
            return self._json_response(status, {"status": "blocked", "blocker": code})
        except PeerIntakeError as exc:
            code = str(exc)
            status = 401 if code == "session_required" else 403 if code in {"origin_forbidden", "csrf_required"} else 400
            return self._json_response(status, {"status": "blocked", "blocker": code})
        except (KeyError, TypeError, ValueError) as exc:
            return self._json_response(400, {"status": "blocked", "blocker": "invalid_request:" + type(exc).__name__})


class ServerHandle:
    def __init__(self, server: ThreadingHTTPServer, thread: threading.Thread):
        self.server = server
        self.thread = thread
        self.base_url = f"http://{server.server_address[0]}:{server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def serve_peer_intake(store: PeerProfileStore, broker: MagicLinkBroker, host: str = "127.0.0.1", port: int = 0, secure_cookies: bool = False) -> ServerHandle:
    if host != "127.0.0.1":
        raise PeerIntakeError("loopback_only")
    service = PeerIntakeService(store, broker, secure_cookie=secure_cookies)

    request_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 5
        server_version = "Roz"
        sys_version = ""

        def end_headers(self):
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                             "script-src 'nonce-" + getattr(self, "nonce", "disabled") +
                             "'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            super().end_headers()

        def _respond(self) -> None:
            expected = service.allowed_origin.removeprefix("http://")
            if len(self.headers.get_all("Cookie", [])) > 1 or self.headers.get_all("Host") != [expected] or "Transfer-Encoding" in self.headers:
                return self.send_error(400)
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) > 1 or not re.fullmatch(r"[0-9]{1,8}", self.headers.get("Content-Length", "0")):
                return self.send_error(400)
            length = int(self.headers.get("Content-Length", "0"))
            if length > 65536:
                return self.send_error(413)
            if self.command == "POST":
                if self.headers.get_all("Origin") != [service.allowed_origin]:
                    return self.send_error(403)
                if self.path not in {"/api/form", "/api/confirm-form"}:
                    return self.send_error(404)
                if len(self.headers.get_all("Content-Type", [])) != 1 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    return self.send_error(415)
            elif length:
                return self.send_error(400)
            try:
                body = self.rfile.read(length)
                if len(body) != length:
                    return self.send_error(400)
                with request_lock:
                    response = service.handle(self.command, self.path, dict(self.headers), body)
            except (ValueError, KeyError, TypeError, OverflowError):
                return self.send_error(400)
            self.nonce = secrets.token_hex(16)
            payload = response.body.replace(b"<script>", f'<script nonce="{self.nonce}">'.encode(), 1)
            self.send_response(response.status)
            for name, value in response.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):  # noqa: N802
            self._respond()

        def do_POST(self):  # noqa: N802
            self._respond()

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer((host, port), Handler)
    service.allowed_origin = f"http://{server.server_address[0]}:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, name="roz-peer-intake", daemon=True)
    thread.start()
    return ServerHandle(server, thread)
