# Roz · Local job search and résumé tools

**0.5.0** · Desktop Chrome · No developer account or API key required

[Download the latest ZIP](https://github.com/dharmadiving/Roz-Demo/archive/refs/heads/main.zip)

## Start here

1. Extract the whole ZIP. Open [Roz-Local-Check.html](Roz-Local-Check.html) from disk in Chrome. Choose each layout and select **Run local test**. Look for five passing checks. This works offline with fictional data.
2. Read the [questionnaire and worked example](QUESTIONNAIRE.md). Copy [the blank questionnaire](QUESTIONNAIRE.txt) outside this folder or type directly into [Roz-Offline.html](Roz-Offline.html). Download the HTML files first if viewing on GitHub.
3. Install [Companion](Companion/) only for online search and supervised form filling. Review [security and permissions](SECURITY.md) before using a real profile. Test with fictional answers on the local page only.

Roz helps you find openings, build a résumé and fill selected application fields. You control which company gets your information. No Roz account or developer server is involved.

| When | Tool | What leaves your computer |
| --- | --- | --- |
| First setup | Open Roz-Offline.html from disk | The builder makes no network requests. |
| Each search | Companion in Chrome | Company sites see normal browsing traffic. The optional Greenhouse search sends board IDs and network metadata. |
| Before applying | Review the company, job and fields | Preview reads field labels locally. Filling puts the checked values into a live website that may collect them immediately. |
| Final review | Check the form, approve any attachment and submit yourself | You decide what to send. |

## 1. Prepare locally

Use a trusted computer and an unsynced folder. Do not save completed answers inside the extracted package or any source repository. Never send private material to GitHub, the maintainer or a public chat. Avoid cloud clipboard, browser sync, extensions that read forms and cloud spell checking.

Open **Roz-Offline.html** directly in your browser. Try the fictional example first. Clear it, then type your own answers into the blank sheet or import trusted DOCX or TXT text. For PDF, paste copied text. Review imported text for omissions and duplicates. Add the posting and important phrases. Build, edit and save a draft. The ATS estimate counts distinct selected phrases found in both the posting and draft, divided by selected phrases in the posting. Two matches out of four give 50%. Phrases outside the posting are excluded. Supply a posting and matching terms to see a score. Nothing here establishes eligibility or predicts a hiring decision.

[Questionnaire](QUESTIONNAIRE.md) and [optional chat prompt](RESUME-ATS.md) include fictional examples. Using an external chat sends text to that service. Skip chat for a local workflow.

## 2. Install the companion

1. Extract the ZIP. Review the files in Companion. Use a separate, unsynced Chrome profile on a desktop. Only install code from a source you trust.
2. Open chrome://extensions, enable Developer mode, choose **Load unpacked** and select the **Companion** folder containing manifest.json. Pin Roz from the extensions menu.
3. Open a public careers page that permits assisted use. Click the Roz toolbar button to grant temporary access to that tab and open the side panel. Click it again on each new tab or site. No access to your existing accounts is needed.
4. Use **Clear session** between applicants. Remove the extension from chrome://extensions when finished. Close the profile. This does not erase websites' copies, saved files, clipboard contents or browsing history.

## 3. Find a job

Enter titles separated by | or paste just the Roles, Locations and Exclusions lines from the questionnaire under **Use Roz search preferences**. Filters are case-insensitive substrings. Titles containing more target phrases rank higher, with a bonus for exact matches. Review salary, work arrangements, qualifications and exclusions yourself.

- **Scan current page** reads visible job links on the active careers page, including Ashby boards. Scroll or load more results, then scan again. Roz keeps up to 500 links per scan and combines results by URL for this session. It removes query strings and fragments. It accepts links on the current HTTPS origin and selected Ashby, Greenhouse and Lever hosts. Some custom pages, links, filters and paginated results may be missed. Clear the location filter if the link text lacks a location.
- **Search company boards** accepts up to ten Greenhouse board IDs. For a URL like job-boards.greenhouse.io/example, enter example. Allow access to boards-api.greenhouse.io if you want that search. Chrome may remember this permission. Roz requests public job titles and locations with no cookies or applicant details. Searches accumulate until cleared. Verify links independently before entering data.
- Open a result, verify the company and check your own application history for duplicates. Current matches are temporary. Roz does not track prior applications.

## 4. Fill a live application

Open the application form on jobs.ashbyhq.com, job-boards.greenhouse.io or boards.greenhouse.io. Click the Roz icon on that tab. Switching tabs or reloading the application clears previews, staged files and approvals. Your typed answers and shortlist remain until you clear the session. Enter only the details you intend to share in the side panel. **Preview matching fields** shows the destination and proposed answers. Check the values you approve, then click **Fill selected fields** once. Review the actual page after filling.

Only recognized, empty, visible text controls on supported top-level hosted pages are eligible. No embedded forms, sensitive declarations, password fields, CAPTCHA handling, email access or automated submission. Use the site yourself for everything else. Do not use this tool on a site that prohibits automation. Stop if the employer, URL or role differs from what you expected.

## 5. Attach one résumé if you choose

Open the document locally. Check the candidate, job, contents, comments, tracked changes and metadata. In **Attach a résumé**, choose a PDF, DOCX or TXT up to 3 MB. Click **Check destination**. Roz checks for a single empty, recognized résumé field without passing the file to the page. Check the filename and the company and job in the URL. If correct, tick the separate approval box and click **Attach approved résumé**. This can start an upload immediately. The site receives a generic filename like resume.pdf. The contents and embedded metadata are unchanged. Check the site for success. Do not retry blindly if a transfer is unconfirmed.

If the page changes or there is no recognized control, inspect the site yourself. Custom buttons, hidden inputs without visible associated labels, embedded forms and unsupported languages can require manual attachment. Clear the session when done.

**Privacy boundary** — the site and its own service providers can read and transmit values immediately. Clear session cannot undo that. Roz has no telemetry, remote code or persistent applicant database. Keep original documents outside the package. The companion and offline builder deliberately do not share applicant records automatically.

## Optional demo and verification

The [original Python intake demo](demo/README.md) is separate. Run its commands from the demo directory with fictional answers only. Its permissions are simulated.

To check a clean copy, use Python 3.12 or newer and a maintained Node.js release. From the extracted project root run the following. Neither tool is required for ordinary use.

    python -I -B tools/verify.py
    node tools/checks.cjs

The checks compare file hashes, review permissions and offline policies, and exercise the local scoring and search logic. Keep personal documents outside the project even if Git ignores them.

Earlier desktop tests covered live listing scans, field previews and résumé destination checks on sampled Ashby and Greenhouse pages. This build is tested locally with fictional forms and a local upload receiver. Vendor acceptance and live submission are unverified. Use a site only where assisted use is permitted.
