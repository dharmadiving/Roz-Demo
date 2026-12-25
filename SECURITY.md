# Security and reporting

Use a clean, unsynced folder and a separate desktop browser profile. Keep completed questionnaires, downloads, résumés and notes outside the source folder. Never replace a tracked example with real details. Git ignore rules cannot protect edits to tracked files. Review the staged file list and diff before any commit.

## Trust boundaries

- The two local HTML tools run from disk. Their page policies block network connections and form submission. Use trusted files only. Your OS, other extensions, clipboard, downloaded files and browser settings remain outside these controls.
- Chrome runs the extension locally. The sidePanel permission displays the interface. activeTab and scripting let Roz inspect the tab you invoke it on and perform the operations you select. Review before filling. The optional Greenhouse board permission allows direct public job searches. Revoke it in extension settings when finished.
- Live pages can read data as soon as you fill a field or attach a file. Verify the employer, address, posting and selected fields first. Check document metadata. A local attachment indication cannot confirm server acceptance. Roz does not press Submit. Clear session does not retract data or remove site drafts.
- The separate Python demo is fictional only. See its own security guide.

## Release checks

Compare the ZIP digest against an independently trusted value before opening it. The included checksums detect changes relative to this copy. They are unsigned and cannot establish authorship. Run the README checks on a clean extraction. Review code and permission changes before regenerating checksums.

## Report a concern

Stop using the affected tool. Remove the extension and revoke site permissions if needed. Use GitHub private vulnerability reporting if available or a verified private maintainer channel. Share only the version, browser, impact and fictional reproduction steps. Keep documents, personal details, secrets and raw screenshots out of public issues.
