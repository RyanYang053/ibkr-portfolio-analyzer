# Security

## Report a vulnerability

Please report it privately with
[**Report a vulnerability**](https://github.com/RyanYang053/ibkr-portfolio-analyzer/security/advisories/new) on the
Security tab, not in a public issue. Include the version, the steps and what an attacker could do. Never send real
statements, tokens or account numbers. Fixes are made for the latest version.

## What the app protects

| Risk | Protection |
| --- | --- |
| Orders | There is no code that places, changes or cancels one. The Gateway connection is opened read-only. |
| Other people on the network | The app listens on 127.0.0.1 only. |
| Other programs and websites on your computer | A new random token on every launch, in an `HttpOnly`, `SameSite=Strict` cookie. Requests with a foreign `Host` or `Origin` are refused. |
| Secrets | The Flex token and AI keys go to the system keychain. They are not logged, exported or sent to the browser. |
| Malicious import files | XML with a DTD or entities is refused. |
| Shared pages | Reports contain no scripts and make no requests. Without amounts means the amounts are not in the file. |
| Backups | With a passphrase, AES-256-GCM with a key from scrypt. No readable copy remains. |

## What it does not protect against

Someone who can already read your files, or malware running under your account. The database on disk is not encrypted, so
use your system's disk encryption.

## What leaves your computer

- Ticker symbols and dates, to Yahoo Finance, for prices, news, fundamentals and exchange rates.
- Your token and query ID, to IBKR, when you sync.
- Company names, to the US SEC, only by experimental API routes that the pages do not use.
- What you ask and the figures needed to answer, to an AI service, only if you connect one.
