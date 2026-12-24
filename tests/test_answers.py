import json
import shutil
import subprocess
import unittest
from html.parser import HTMLParser

from roz_runner.answer_sheet import PANEL, SAMPLE, SCRIPT


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = []

    def handle_starttag(self, tag, attrs):
        if tag in {"input", "textarea", "select", "button"}:
            self.names.append(dict(attrs).get("name"))


class AnswerTests(unittest.TestCase):
    def test_no_posted_draft_fields(self):
        controls = Controls()
        controls.feed(PANEL)
        self.assertGreaterEqual(len(controls.names), 5)
        self.assertFalse(any(controls.names))
        self.assertNotIn("innerHTML", SCRIPT)
        self.assertNotIn("fetch(", SCRIPT)
        self.assertNotIn("localStorage", SCRIPT)

    @unittest.skipUnless(shutil.which("node"), "Optional browser logic tests require Node")
    def test_sample_and_input_boundaries(self):
        logic = SCRIPT.removesuffix("setupBuilder();\n")
        cases = r"""
const assert = require('node:assert/strict');
const nodes = {};
function control(id) {
    return nodes[id] ||= {value:'', hidden:true, addEventListener(name,fn){this[name]=fn;}};
}
const permission = {checked:true};
const document = {
    getElementById:control, querySelector:()=>({
        elements:{namedItem:control,target_roles:control('target_roles')},
        querySelectorAll:()=>[permission]
    })
};
control('sample-sheet').content={textContent:sample};
setupBuilder();
control('use-sample').click();
control('build-draft').click();
assert.equal(control('draft-panel').hidden,false);
assert.equal(permission.checked,false);
assert.equal(control('salary_minimum').value,'80000');
assert.match(control('resume-draft').value,/35 alerts/);
control('resume-draft').value='Python';
control('resume-draft').input();
assert.match(control('coverage').textContent,/25%/);
control('answers').value='submit: yes';
control('build-draft').click();
assert.equal(control('salary_minimum').value,'80000');
assert.match(control('build-message').textContent,/Nothing changed/);
const sheet = readSheet(sample);
assert.equal(sheet.fields.salary_minimum,'80000');
assert.equal(sheet.fields.remote_preference,'remote_preferred');
assert.equal(sheet.fields.work_authorization,'yes');
assert.equal(sheet.fields.sponsorship,'no');
assert.equal(sheet.fields.target_roles.split('\n').length,2);
assert.match(sheet.brief,/Two weeks/);
assert.match(sheet.draft,/35 alerts/);
assert.doesNotMatch(sheet.draft,/80000|Sponsorship|Two weeks/);
assert.match(coverage(sheet,sheet.draft),/100% \(4\/4\)/);
assert.match(coverage(sheet,'Python'),/25% \(1\/4\)/);
const partial=readSheet('Roles: Analyst');
assert.equal(partial.fields.sponsorship,'unknown');
assert.match(coverage(partial,''),/No score/);
assert.match(coverage({terms:['Go','GO','Rust'],posting:'Go'},'Google'),/0% \(0\/1\)/);
for (const bad of ['Roles: A\nRoles: B','Roles: A\nsubmit: yes','Roles: A\n__proto__: x',
                   'Roles: A\nMinimum: 99\nMaximum: 2','Roles: A\nWork: bad','Roles: A\nArrangement: any',
                   'Roles: A\nUS work authorization: maybe','Roles: A\nMinimum: -10','Roles: A\nSponsorship needed: true'])
    assert.throws(()=>readSheet(bad));
"""
        result = subprocess.run(["node", "-"], input=logic + "\nconst sample=" +
                                json.dumps(SAMPLE) + ";\n" + cases, encoding="utf-8",
                                capture_output=True, timeout=12)
        self.assertEqual(result.returncode, 0, result.stderr[:500])

