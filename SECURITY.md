# Security policy

## Supported versions

Security fixes are released for the **latest minor version** only. Upgrade with
`pip install --upgrade lambroute`.

| Version | Supported |
|---|---|
| latest 0.1.x | ✅ |
| anything older | ❌ |

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Report privately through GitHub:
**[Security → Report a vulnerability](https://github.com/HAPPY-CHANDRU-RAJU/lambroute/security/advisories/new)**.

Include what you can of:

- the affected version and the API Gateway event type (REST, HTTP API 1.0/2.0);
- a minimal handler or event that reproduces the problem;
- the impact you expect (for example: information disclosure, auth bypass, denial of service).

What to expect:

| Step | Target |
|---|---|
| Acknowledgement | within 3 working days |
| Initial assessment | within 7 days |
| Fix released for confirmed issues | as soon as practical, usually within 30 days |

You'll be credited in the advisory unless you prefer otherwise. Fixes are published
as a new PyPI release and a GitHub Security Advisory.

## Scope

In scope: the `lambroute` package (Python code and the Rust routing extension) and
its release pipeline. For example: request parsing, routing, validation, error
responses leaking internal details, authentication helpers, CORS handling, the
generated OpenAPI/Swagger pages, and the integrity of published artifacts.

Out of scope: vulnerabilities in your own handlers, in AWS services, or in optional
third-party dependencies (report those upstream; we will update our minimum
versions once a fix exists).

## Verifying releases

Every release is built and published by GitHub Actions from `main`, never from a
developer machine:

- PyPI files carry PEP 740 attestations (shown as *Verified* on PyPI);
- GitHub release assets have build-provenance attestations:
  `gh attestation verify <file> --repo HAPPY-CHANDRU-RAJU/lambroute`;
- each GitHub release includes `SHA256SUMS`.
