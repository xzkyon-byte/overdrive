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

<p align="center"><b>Multi-platform ad management system · multi-tenant · self-hosted · dry-run first</b></p>

<p align="center">For teams running paid acquisition across multiple ad platforms: ad creation, task execution, creative and rule management, reporting, and a multi-tenant operations console.</p>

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

OVERDRIVE (`overdrive`, v1.0) is a self-hosted ad management system. The backend uses only the Python standard library and stores data in SQLite (WAL); the UI runs in a browser. It integrates with 8 channels — Meta, TikTok, Google Ads, Kwai, Taboola, Outbrain, Microsoft Ads, and Apple Search Ads — and covers ad creation, batch tasks, dry-run previews, creative and rule management, dashboards, and a multi-tenant platform console with role-based access control.

It is used by short-drama and web-novel exporters, app and game publishers, cross-border e-commerce brands, in-house marketing teams, agencies, and engineering teams building an internal ad platform.

The system runs in dry-run mode by default: it generates a complete request plan without sending write requests to ad platforms. New ads are created as drafts or paused; live delivery requires explicitly enabling `live` and human confirmation. Metrics that the platform does not return or the current account cannot access are shown as "permission missing / no data" instead of 0. User management, entitlement changes, password operations, and configuration changes are written to the audit log.

## Use Cases

One deployment can serve multiple teams and scenarios, with channels, strategies, and quotas configured per customer:

- **Short-drama / web-novel / content exporters**: multilingual creatives, bulk ad creation across accounts, drama archive, creative-fatigue monitoring
- **App / game publishers**: cross-channel user acquisition, per-channel permissions and quotas, sub-user collaboration
- **Cross-border e-commerce / DTC brands**: multi-region and multi-product campaigns, consolidated reporting, CSV export
- **Agencies / media-buying teams**: multi-tenant console with per-client channels, strategies, data, and audit views
- **In-house ad platforms**: MIT-licensed foundation for internal development and customization

## Core Capabilities

### Dashboard

The home screen is a dashboard scoped to the signed-in account: spend, impressions, clicks, conversions, CPA, and ROAS summaries; 7 / 14 / 30-day trends; channel breakdown; account ranking; guardrail and creative-fatigue signals; recent runs; and shortcuts. Data is filtered by role and only shows what the account is allowed to view.

### Multi-platform ad creation

A shared creation flow supports 8 channels and loads the corresponding form, field validation, and request plan per channel. It supports referencing custom audiences, geo packs, ad copy, tracking groups, and other resources, with required-field progress, parameter preview, and quota checks before submission.

### Tasks, previews & dry runs

- Task documents: save creation plans as reusable JSON, with visual editing and templates.
- Preview & run: generate the full request plan first, then simulate with dry-run; live execution requires an explicit `live` flag and human confirmation.
- Run records: task progress, succeeded / failed / skipped counts, and a JSONL ledger.

### Assets & strategy tooling

The asset library provides similarity tags, creative fatigue, and creative diagnostics. The resource pool manages geo packs, audience packs, copy packs, strategy groups, and tracking groups. Rules, growth planning, signal configuration, and safety guardrails turn recurring operations into reusable workflows.

### Multi-tenant platform console

A separate console for platform operators: customers (tenants) and plans, channel and advanced-strategy entitlements, a cross-customer spend dashboard, customer users and sub-users, password reset/view (super admin only, audited), audit logs, and team accounts.

### Roles & isolation

- **Platform side**: `super_admin` / `platform_op` — customer onboarding, entitlements, user management, and data viewing; no direct ad delivery.
- **Customer side**: `admin` / `operator` / `analyst` / `viewer`. Data is isolated between customers; the customer admin and all sub-users of one customer share that customer's data.
- **Sub-user scope**: a customer admin can set each sub-user's visible channels and available advanced strategies. Permissions can only narrow, never exceed what the platform granted the customer.

### Trilingual UI

The UI supports **中文 / English / 日本語**:

- Language switching is available on the sign-in page, desktop top bar, and mobile floating control; the choice is stored in `localStorage` and persists across reloads.
- UI text is translated by the local dictionary `web/i18n-dict.js` and runtime `web/i18n.js`, covering static HTML, JS-rendered text, and attributes such as `placeholder / title / aria-label`. Switching takes effect immediately without a reload.
- Business data such as customer names, account names, and notes stays in its original form.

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

The backend uses only the Python standard library and is split into modules by responsibility; the frontend is a build-free vanilla single-page app.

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
- **Missing metrics are never zeroed**: metrics the API does not return or the account cannot access are shown as "missing permission / no data". LLM and rule outputs are treated as suggestions, not executed directly.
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

> **If OVERDRIVE fits your ad operations, feel free to reach out on WeChat.**
>
> The project comes from real problems in multi-platform ad buying: inconsistent fields across channels, hesitation to enable live delivery, sub-user permissions that are hard to narrow, and platform and customer data getting mixed together. Add me on WeChat: [**Kyon9988**](docs/readme/wechat-qr.png) (click for the QR code), note **"OVERDRIVE + what you need"** (e.g. deployment / customization / general questions), and I'll send you:
>
> - The "Multi-platform ad console deployment checklist" (domain, reverse proxy, certificate auto-renewal, multi-tenant setup)
> - The trilingual dictionary and platform-console structure templates
> - Release and feature updates
>
> No group chats or broadcasts. If you only need the source code, it is all in the repository — no need to add me. If you want to apply the system to your own business, let's talk.

## Notes

- Released under the [MIT License](LICENSE) — free to use, modify, and distribute (please keep the copyright and license notice).
- The repository contains no real channel credentials, production config, databases, keys, or customer data.
- This project is not affiliated with or endorsed by Meta, TikTok, Google, or any ad platform; all names and trademarks belong to their respective owners.
