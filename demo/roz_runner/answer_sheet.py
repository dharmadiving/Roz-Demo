"""Keep fictional planning notes in the browser. Only reviewed intake fields have form names."""
from html import escape
import json
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "QUESTIONNAIRE.md"
SAMPLE = DOC.read_text(encoding="utf-8").split("```text", 1)[1].split("```", 1)[0].strip()
KEYS = [line.partition(":")[0] for line in SAMPLE.splitlines() if line and not line.startswith("#")]

PANEL = """
<details id="builder" hidden>
  <summary style="cursor:pointer;font-weight:700">Build from answers</summary>
  <p>Use one fictional candidate only. Never paste a real résumé, personal details or credentials.
  The brief and résumé stay in this tab. Only the editable intake fields go to the local demo on review.</p>
  <div class="field">
    <label for="answers">Paste the questionnaire or edit the sample</label>
    <textarea rows="9" id="answers" maxlength="24000" spellcheck="false" autocomplete="off"></textarea>
  </div>
  <template id="sample-sheet">""" + escape(SAMPLE) + """</template>
  <button type="button" class="wizard-back" id="use-sample">Load sample</button>
  <button type="button" class="review-button" id="build-draft">Build draft</button>
  <p id="build-message" role="status"></p>
  <div id="draft-panel" hidden>
    <p>Copy before leaving the form. Changing the intake later will not update this draft.</p>
    <div class="field"><label for="brief">Search brief</label><textarea id="brief" rows="7" readonly></textarea></div>
    <div class="field"><label for="resume-draft">First résumé draft</label>
      <textarea id="resume-draft" rows="12" spellcheck="false"></textarea></div>
    <p id="coverage" role="status"></p>
    <p>Coverage measures exact phrases only. It cannot predict hiring or confirm qualifications.
    Include only terms supported by experience.</p>
  </div>
</details>
"""

SCRIPT = "const sheetKeys = " + json.dumps(KEYS) + ";\n" + r"""
function readSheet(text) {
    const values = new Map(), jobs = [];
    if (text.length > 24000) throw Error('Shorten the sheet to 24,000 characters.');
    for (const [i, raw] of text.split(/\r?\n/).entries()) {
        const line = raw.trim();
        if (!line || line.startsWith('#')) continue;
        const at = line.indexOf(':');
        const key = line.slice(0, at).trim(), value = line.slice(at + 1).trim();
        if (at < 1 || !sheetKeys.includes(key) || values.has(key))
            throw Error('Check the field name or duplicate on line ' + (i+1) + '. Only Work may repeat.');
        if (key === 'Work') {
            if (!value) continue;
            const parts = value.split('|').map(s => s.trim());
            if (parts.length < 4 || parts.some(x => !x))
                throw Error('Work needs role | organization alias | dates | evidence.');
            jobs.push(parts.slice(0,3).join(' — ') + '\n' + parts.slice(3).map(s => '- ' + s).join('\n'));
        } else values.set(key, value);
    }
    const get = k => values.get(k) || '';
    const list = k => get(k).split('|').map(s => s.trim()).filter(Boolean);
    const choice = (k, allowed) => {
        const v = get(k).toLowerCase() || 'unknown';
        if (!allowed.includes(v)) throw Error('Check ' + k + '. Use ' + allowed.join(', ') + '.');
        return v;
    };
    if (!list('Roles').length) throw Error('Add at least one target role.');
    for (const k of ['Minimum','Maximum']) {
        if (get(k) && !/^[0-9]{1,9}$/.test(get(k))) throw Error('Use whole annual USD amounts without commas.');
    }
    if (get('Maximum') && Number(get('Minimum')) > Number(get('Maximum')))
        throw Error('Maximum must be at least the minimum.');
    const fields = {
        target_roles:list('Roles').join('\n'), locations:list('Locations').join('\n'),
        exclusions:list('Exclusions').join('\n'), salary_minimum:get('Minimum'), salary_maximum:get('Maximum'),
        remote_preference:choice('Arrangement',['unknown','remote_preferred','hybrid','onsite']),
        work_authorization:choice('US work authorization',['unknown','yes','no']),
        sponsorship:choice('Sponsorship needed',['unknown','yes','no'])
    };
    const sections = ['Sample Peer | peer@example.test',get('Headline')];
    function section(name, lines) {
        const content = lines.filter(Boolean).join('\n');
        if (content) sections.push(name.toUpperCase() + '\n' + content);
    }
    section('Summary',[get('Summary')]);
    section('Skills',[[...list('Skills'), ...list('Tools')].join(', ')]);
    section('Experience',[...jobs,get('Leadership and team size')]);
    for (const k of ['Projects','Education','Certifications','Portfolio highlights','Languages'])
        section(k,list(k));
    const brief = sheetKeys.filter(k => !['Job posting','ATS terms'].includes(k) &&
        (sheetKeys.indexOf(k) < sheetKeys.indexOf('Headline') ||
         sheetKeys.indexOf(k) >= sheetKeys.indexOf('Job sources')))
        .map(k => k + ': ' + (get(k) || 'Unanswered')).join('\n');
    return {fields, brief, draft:sections.filter(Boolean).join('\n\n'), posting:get('Job posting'), terms:list('ATS terms')};
}
function coverage(sheet, draft) {
    const norm = s => s.toLowerCase().replace(/[^\p{L}\p{N}+#]+/gu,' ').trim();
    const has = (s,t) => (' '+norm(s)+' ').includes(' '+t+' ');
    const terms = [...new Set(sheet.terms.map(norm).filter(Boolean))];
    const eligible = terms.filter(t => has(sheet.posting,t));
    if (!eligible.length) return 'No score yet. Add a posting and exact ATS terms from it, then rebuild.';
    const missing = eligible.filter(t => !has(draft,t));
    const matched = eligible.length - missing.length;
    return 'Keyword coverage ' + Math.round(100*matched/eligible.length) + '% (' + matched + '/' +
        eligible.length + '). Missing phrases: ' + (missing.join(', ') || 'none') +
        '. Excluded because absent from the posting: ' + (terms.filter(t => !eligible.includes(t)).join(', ') || 'none') + '.';
}
function setupBuilder() {
    const el = id => document.getElementById(id);
    const form = document.querySelector('.wizard-form');
    const input = el('answers'), output = el('resume-draft'), message = el('build-message');
    el('builder').hidden = false;
    let current;
    function update() {
        if (current) el('coverage').textContent = coverage(current,output.value);
    }
    output.addEventListener('input',update);
    el('use-sample').addEventListener('click', () => {
        if (input.value.trim() && !window.confirm('Replace the answer sheet with fictional sample answers?')) return;
        input.value = el('sample-sheet').content.textContent;
        message.textContent = 'Sample loaded. Choose Build draft to replace the intake fields and draft.';
    });
    el('build-draft').addEventListener('click', () => {
        try {
            const sheet = readSheet(input.value);
            if ((current || form.elements.target_roles.value) &&
                !window.confirm('Replace the intake fields and draft and clear all simulated permissions?')) return;
            for (const [key,value] of Object.entries(sheet.fields)) form.elements.namedItem(key).value = value;
            for (const box of form.querySelectorAll('input[type=checkbox]')) box.checked = false;
            current = sheet;
            el('brief').value = sheet.brief;
            output.value = sheet.draft;
            el('draft-panel').hidden = false;
            update();
            message.textContent = 'Draft ready. Check the evidence and copy your draft. Choose Next to review the intake.';
        } catch (err) {
            message.textContent = 'Nothing changed. ' + err.message;
        }
    });
}
setupBuilder();
"""
