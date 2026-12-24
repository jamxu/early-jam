# early-jam

Open detection of newly registered scam, phishing and impersonation domains in Asia, for civil society.

early-jam flags new phishing, impersonation and scam domains days before global blocklists catch them, and shows every verdict with a verifiable, privacy-safe evidence record. It is built for human rights defenders, journalists, activists and civil society organisations in East and Southeast Asia, and for the digital security trainers and helpdesks who support them.

> **Status:** working prototype (Phase 0). The code was moved here from the prototype after a review for secrets and personal data; pipeline output and downloaded lists are not included. This repository contains no token, cryptocurrency or paid-subscription code. Some internal docs are still in Traditional Chinese; English docs are in progress.

## Why

Measured in Taiwan (sample of 2,000 domains from the government's 165 anti-fraud list, August to October 2026):

| Measure | Result |
| --- | --- |
| Flagged by Google Safe Browsing, after 165 had published them | 26 (1.3%) |
| Blocked by Taiwanese ISPs after listing | 1,404 (70%) |
| Domains on the full 165 list (~126,000) found in any international blocklist | ~330 |

ISP blocking only protects people who use the ISP's DNS resolver. People on public DNS or a VPN, which is what at-risk users are advised to use, get none of it.

Live measurements: https://jambrowser.com/progress

Install the extension: [Scam Jammer on the Chrome Web Store](https://chromewebstore.google.com/detail/scam-jammer/pjmopglnogfkaognpdchpljpbjaebcoj) (beta; also works in Edge).

## What's here

| Path | What it is |
| --- | --- |
| `gap-check/` | Detection pipeline (Python 3, standard library): scores each day's newly registered domains, checks live pages with content rules, and re-checks every flag for 60 days against Taiwanese ISP blocking, Google Safe Browsing and the 165 list to measure lead time |
| `shared/` | JavaScript modules shared by the pipeline and the extension: target parsing, hashing, Bloom filter, name scoring, page rules, linked-target extraction, contact masking, safe fetching |
| `extension/` | Browser extension prototype for Chrome, Edge and Firefox: checks domains on the device with a shared Bloom filter and sends at most an 8-character hash prefix on a possible hit |
| `tools/` | `sync-shared.mjs` copies shared modules into the extension; `popular.mjs` builds the popular-domain allowlist from the Tranco list |
| `test/` | Node tests for `shared/` and the extension |

Each rule is tested against popular legitimate sites before it may count as evidence.

## Getting started

Requires Node.js 22+ and Python 3.9+.

```bash
npm test              # Node and Python unit tests
npm run extension     # builds extension/dist/chrome and extension/dist/firefox
```

The pipeline's daily run needs a Google Safe Browsing API key and must run on a Taiwanese ISP connection without a VPN to measure ISP blocking; see `gap-check/README.md`. The extension talks to the prototype's public lookup API by default; pass `--api <url>` to `extension/build.mjs` to use your own.

## Privacy principles

- No browsing history is collected; most checks never leave the device.
- No accounts, cookies or user identifiers in the extension.
- Full URLs are sent only when a user explicitly asks for a page to be analysed.
- Personal data found on scam pages is masked before display.
- User-entered URLs are never sent to third-party scanning services.

## Roadmap

1. Months 1-3: open-source release; user research with civil society; opt-in protected-entity list.
2. Months 4-6: Certificate Transparency monitoring; look-alike (impersonation) detection; security audit.
3. Months 7-9: coverage beyond Taiwan; free open daily feed; extension localisation.
4. Months 10-12: partner pilots; open measurement report.

## License

Apache-2.0. See [LICENSE](LICENSE).
