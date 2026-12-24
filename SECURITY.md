# Security and privacy

This release is a single-user simulation. Only use fictional answers on a trusted, single-user computer. Never enter credentials, contact details, real resumes or sensitive data. Free text cannot reliably be classified. Use a private browser window without extensions or autofill.

The local server accepts IPv4 loopback only. Do not expose it through a tunnel, proxy, container port mapping or shared host. Local HTTP has no TLS. Other local processes, extensions and services on the same host may see session information. Cookies are not isolated by port. Avoid running other local web services during the demo. The temporary folder contains plaintext synthetic data. An abrupt exit may leave it behind. Browser history and terminal scrollback may retain a link.

The invitation is single-use and expires. The server checks the request host, form origin, session, anti-forgery token and confirmation version. There is no production mode, document storage, remote provider or live action. The demo does not defend against a compromised machine or resource exhaustion.

Use GitHub private vulnerability reporting under Security if enabled. Otherwise contact the maintainer privately before sharing details. Do not post private data, invite links, credentials or sensitive reports in public issues.

Use a patched Python interpreter and browser. This project has no third-party runtime packages. Review CI action pins separately before release.
