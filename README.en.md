<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/logo-light.svg">
    <img alt="OVERDRIVE" src="docs/readme/logo-light.svg" width="320">
  </picture>
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <b>English</b> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.9%2B-0a84ff?style=flat-square" alt="Python 3.9+"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/dependencies-0-5e5ce6?style=flat-square" alt="Zero dependencies"></a>
  <a href="#channels--strategies"><img src="https://img.shields.io/badge/channels-8-0a84ff?style=flat-square" alt="8 channels"></a>
  <a href="#channels--strategies"><img src="https://img.shields.io/badge/strategies-9-5e5ce6?style=flat-square" alt="9 strategies"></a>
  <a href="#deployment"><img src="https://img.shields.io/badge/deployment-self--hosted-111827?style=flat-square" alt="Self-hosted"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-5e5ce6?style=flat-square" alt="MIT License"></a>
</p>

<p align="center"><b>Multi-platform ad operations hub · multi-tenant, self-hosted, dry-run by default.</b></p>

<p align="center">One console covering the whole loop — insights → ad creation → task runs → assets → strategies → risk control → review.<br>A self-hosted ad console for short-drama &amp; web-novel exporters, app and game growth teams, cross-border brands, and agencies.</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#use-cases">Use Cases</a> ·
  <a href="#core-capabilities">Core Capabilities</a> ·
  <a href="#channels--strategies">Channels &amp; Strategies</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#development--testing">Development &amp; Testing</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#author--contact">Contact</a>
</p>

---

OVERDRIVE (`overdrive`, v1.0) is an ad operations workbench for teams running paid acquisition across multiple platforms. Whether you are in short-drama or web-novel exports, app or game growth, cross-border e-commerce, brand marketing, or an agency running ads for clients — as long as you buy traffic across Meta, TikTok, Google Ads and peers, it pulls the most scattered parts of day-to-day ad ops into one self-hosted console: performance dashboards, multi-platform ad creation, tasks and dry-run previews, asset and strategy tooling, rules and guardrails, reporting, and a multi-tenant platform console for developers and platform operators.

Unlike tools that simply fire requests at ad platforms, OVERDRIVE is **dry-run first** by design: new ads default to draft/paused, real writes must be explicitly enabled and human-confirmed; missing metrics are labeled as missing permission / no data and never faked as 0; every high-risk action leaves an audit trail.

## Use Cases

OVERDRIVE is not tied to a single industry — its core is the "multi-platform + multi-account + multi-client" workflow:

- **Short-drama / web-novel / content exporters**: multilingual creatives, bulk ad creation across accounts, drama archive and creative-fatigue monitoring
- **App / game growth teams**: cross-channel user acquisition, per-channel permissions and quotas, sub-user collaboration
- **Cross-border e-commerce / DTC brands**: multi-region and multi-product campaigns, consolidated reporting and CSV export
- **Agencies / media-buying teams**: multi-tenant platform console — grant channels and strategies per client, review audits and data per client
- **In-house ad platforms**: MIT-licensed, zero third-party dependencies, self-hosted and easy to extend

## Core Capabilities

### Dashboard

The first screen after sign-in is the dashboard scoped to the current account: a KPI summary (spend, impressions, clicks, conversions, CPA, ROAS), 7 / 14 / 30-day trends, channel breakdown, account ranking, guardrail and creative-fatigue signals, recent runs, and quick actions. Each role only sees the data it is allowed to see.

### Multi-platform ad creation

One creation workflow covers 8 ad channels, switching form parameters, field validation, and request plans per channel. It supports referencing custom audiences, geo packs, ad copy, tracking groups, and other resources, with required-field progress, parameter preview, and quota checks before creation.

### Tasks, previews & dry runs

- Task documents: save creation plans as reusable JSON, with visual task editing and templates.
- Preview & run: generate the full request plan first, then simulate with dry-run; real execution requires an explicit `live` and human confirmation.
- Run records: task progress, succeeded / failed / skipped counts, and a JSONL ledger for traceability.

### Assets & strategy tooling

The asset library supports similarity tags, creative fatigue, and creative diagnostics; the resource pool manages geo packs, audience packs, copy packs, strategy groups, and tracking groups in one place; rules, growth planning, signal config, and safety guardrails turn media-buyer experience into reusable workflows.

### Multi-tenant platform console

A separate console for developers and platform operations teams: customer (tenant) onboarding and plans, channel and advanced-strategy entitlements, a cross-customer spend dashboard, customer user and sub-user management, password reset/view (super admin only, written to audit), audit logs, and team account management.

### Roles & isolation

- **Platform side**: `super_admin` / `platform_op` — only handle customer onboarding, entitlements, user management, and data viewing; no direct access to ad delivery.
- **Customer side**: `admin` / `operator` / `analyst` / `viewer`. Data is fully isolated between customers; the customer admin and all sub-users of the same customer share that customer's data.
- **Sub-user visibility**: a customer admin can set each sub-user's visible channels and available advanced strategies one by one; permissions can only narrow, never exceed what the platform granted to the customer.

### Trilingual UI

Built-in **中文 / English / 日本語** support:

- Language switching is available on the sign-in page, the desktop top bar, and a floating control on mobile; the choice is saved in the browser (`localStorage`) and persists across reloads.
- UI copy is translated by the local dictionary `web/i18n-dict.js` and runtime `web/i18n.js`, covering static HTML, JS-rendered text, and attributes such as `placeholder / title / aria-label`; switching takes effect instantly without a reload.
- Business data (customer names, account names, notes, etc. entered by users) stays in its original language and is never translated.

## Channels & Strategies

### Supported channels (8)

| Channel | Channel | Channel | Channel |
|---|---|---|---|
| Meta | TikTok | Google Ads | Kwai |
| Taboola | Outbrain | Microsoft Ads | Apple Search Ads |

### Advanced delivery strategies (9)

| Strategy | Description |
|---|---|
| CBO / ABO budget strategies | Switch between campaign budget (CBO) and ad-set budget (ABO), with CBO rule blocking |
| Resource pool & strategy groups | Reuse copy / audience / geo / landing page / tracking / deep-link resources and strategy group templates |
| Cross-product bulk scaling | Cross-product previews and dynamic naming across accounts × creatives × geo / audience combinations |
| Automated rule patrols & rollback | Multi-condition patrols, execution thresholds, dry-run proposals, and rollback |
| Risk guardrails / Kill Switch | Account-level stop-loss lines, volume guardrails, and circuit breakers |
| Creative fatigue & signal diagnostics | Creative fatigue, similarity diagnostics, learning-phase checks, and read-only CAPI / EMQ audits |
| Growth planning | ABO concept testing → CBO winner scaling planning workflow |
| Live delivery execution | Can be enabled to send real requests (still requires credentials and human confirmation) |
| Report export | CSV export and external report distribution |

When onboarding a customer, you can apply one of 4 quick plan tiers (Basic / Advanced / Pro / Flagship) or customize channels, strategies, quotas, and expiry item by item.

## Quick Start

**Requirements**: Python 3.9+ (standard library only, no third-party packages), a modern browser.

```bash
# 1. Prepare the config file (config.json is git-ignored and never committed)
cp config.example.json config.json

# 2. Start the private console (listens on 127.0.0.1 by default)
python -m overdrive ui --port 8765
```

Open `http://127.0.0.1:8765/`:

1. **First-time setup**: create the first platform super admin account;
2. **Onboard a customer**: in "Platform Console → Customer Management", create a customer, pick a plan or check channels/strategies, and set quota and expiry;
3. **Create a customer user**: add a customer admin from the customer row's "Users / Password"; to deliver ads, create your own internal customer and add a customer user, then sign in with that customer account;
4. **Start running ads**: once signed in with the customer account, the dashboard, ad creation, tasks, assets, reports, and more are available.

### CLI entry

Besides the web console, you can run config checks, plan previews, and dry runs from the command line:

```bash
python -m overdrive doctor   --config config.json
python -m overdrive preview  --config config.json --tasks tasks.example.json
python -m overdrive run      --config config.json --tasks tasks.example.json
# All of the above default to dry-run; real requests are sent only with an explicit --live and real credentials
```

## Architecture

The backend has zero third-party dependencies and is split into clear modules by responsibility; the frontend is a build-free vanilla single-page app.

| Module | Responsibility |
|---|---|
| `overdrive/webui.py` | HTTP console, static asset serving, login gate, tenant scoping, and permission checks |
| `overdrive/iam.py` | Users, roles, permissions, sessions, salted PBKDF2 hashing, and encrypted password copies |
| `overdrive/tenancy.py` | Customers (tenants), plans, channel & strategy catalog, entitlement normalization |
| `overdrive/platforms.py` | 8-channel catalog, ad accounts, and channel credential management |
| `overdrive/adapters.py` | Per-channel field definitions, validation, and request step builders |
| `overdrive/meta.py` / `client.py` | Meta Graph API client and delivery endpoints |
| `overdrive/reports.py` | Insights aggregation, daily/ad-set summaries, filters, and export |
| `overdrive/rules.py` / `safety.py` / `signals.py` / `growth.py` | Automated rules, guardrails, signals, and growth planning |
| `overdrive/jobs.py` / `queue.py` / `storage.py` | Task queue, dry-run/live execution, and ledgers |
| `overdrive/vault.py` / `secretbox.py` | Credential vault and reversible password encryption |
| `web/app.js` / `parity.js` / `platform.js` | Customer workspace, user & permissions, and platform console frontend logic |
| `web/index.html` / `style.css` | Single-page app markup and theme styles (light / dark, responsive) |

### Project structure

```text
overdrive/
├── overdrive/              # Python backend (console, adapters, tenancy, reports, guardrails, ...)
├── web/                    # Vanilla SPA frontend (incl. i18n.js / i18n-dict.js dictionaries)
├── tests/                  # unittest unit and regression tests
├── docs/                   # Development docs, deployment checklist, and local SVG assets
├── README.md / README.zh-TW.md / README.en.md / README.ja.md  # Docs in 4 languages (zh-Hans / zh-Hant / en / ja)
├── config.example.json     # Config template (no real credentials)
├── requirements.txt        # Zero-dependency declaration
├── tasks.example.json      # Example task document
└── __main__.py             # Module entry point
```

## Security & Design Principles

- **Dry-run by default**: no real ad requests are sent proactively; only an explicit `live` executes real writes, and it still requires human approval.
- **New ads default to paused/draft**: never auto-published, never auto-modify existing ad status.
- **Never fabricate missing data**: missing metrics are shown as "missing permission / no data", never treated as 0; LLM/rule output is a proposal, not a command.
- **RBAC deny-by-default**: every write endpoint goes through a unified permission gate; anonymous users only get identity probing, everything else is 403; the console stays hidden until identity is confirmed.
- **Tenant isolation**: business tables, accounts, reports, tasks, ledgers, and config keys are all scoped per customer; platform accounts never enter the ad delivery path.
- **Credential isolation**: login passwords are salted and hashed; the reversible password copy is encrypted with a separate key file (`data/.secret.key`); credentials never enter version control.
- **Session & login hardening**: sessions expire on idle (customers 7 days / platform staff 24 hours); login and bootstrap are throttled (10 failures per account or source per 15 minutes → 429); passwords use PBKDF2-SHA256 (600k iterations, legacy hashes upgrade automatically on login); every response carries a CSP header and server errors never echo stack traces.
- **Audit trail**: customer onboarding/entitlements, user and password operations, audit viewing, config changes, and other sensitive actions are written to the audit log and archived per customer.

## Development & Testing

```bash
# Run the full unit test suite
python -m unittest discover -s tests

# Syntax check
python -m compileall -q overdrive tests
```

- Tests require no real channel credentials; everything runs against local temp databases / test fixtures.
- Frontend changes need no build; JS syntax can be checked with `node --check web/app.js web/parity.js web/platform.js` (Node is a local check tool only and is not needed at runtime).
- Local runtime data is stored in `data/`, `config.json`, `runs/`, and `tasks.json`, all excluded by `.gitignore`; **do not commit them**.

## Deployment

- In production, bind the service to loopback (default `127.0.0.1:8765`) and reverse-proxy via Nginx / Caddy with HTTPS enabled.
- **First-time initialization must be done before public exposure** (the first super admin is created on the setup page while no users exist).
- When backing up, save both `data/addesk.db` and `data/.secret.key`; for SQLite WAL mode, use `sqlite3 ... ".backup"` or copy `addesk.db*` after stopping the service.
- For systemd, Nginx, certificate, upgrade, and rollback steps, see the [deployment checklist](docs/部署上线检查清单-OVERDRIVE.md) (Chinese).

## Documentation

- [OVERDRIVE Brand Upgrade & Site-wide Settings — Development Doc](docs/OVERDRIVE-品牌升级与全站设定开发文档.md) (Chinese)
- [Platform Console · Multi-tenant Operations Console — Development Doc](docs/平台后台-多租户运营控制台-开发文档.md) (Chinese)
- [Deployment Checklist](docs/部署上线检查清单-OVERDRIVE.md) (Chinese)

## Author & Contact

> **If OVERDRIVE is the console your team has been looking for, don't just star it — say hi.**
>
> I'm the author. OVERDRIVE comes from real pain running multi-platform ads: inconsistent fields across platforms, live delivery you don't dare to enable, sub-user permissions that are hard to contain, platform and customer data mixed together. Add me on WeChat: [**Kyon9988**](docs/readme/wechat-qr.png) (click for the QR code), note **"OVERDRIVE + what you want to do"** (e.g. deploy / customize / compare notes), and I'll send you:
>
> - The "Multi-platform ad console deployment checklist" (domain, reverse proxy, certificate auto-renewal, multi-tenant bootstrap)
> - The trilingual dictionary and platform-console structure templates
> - Early notices on new versions and features
>
> No group chats, no broadcasts — I only reply to people actually building. If you only want the source, it's all in the repo; no need to add me. If you want to bring this workflow into your own business, let's talk.

## Notes

- Released under the [MIT License](LICENSE) — free to use, modify, and distribute (please keep the copyright and license notice).
- The repository contains no real channel credentials, production config, databases, keys, or customer data.
- This project is not affiliated with or endorsed by Meta, TikTok, Google, or any ad platform; all names and trademarks belong to their respective owners.
