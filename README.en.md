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

<p align="center"><strong>Self-hosted ad management console</strong></p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#channel-support">Channel support</a> ·
  <a href="#everyday-use">Everyday use</a> ·
  <a href="#deployment">Deployment</a> ·
  <a href="#development-and-testing">Development and testing</a> ·
  <a href="#contact">Contact</a>
</p>

Use OVERDRIVE to prepare ads for several accounts at once. Choose the accounts, set budgets and select creatives, then review each API request before you run the task. You can use the web console or rerun a saved task file from the command line.

**Only Meta supports live ad creation.** You can configure tasks, preview requests and run simulations for all eight channels. OVERDRIVE blocks live writes to the other seven, even with `live` enabled.

## Quick start

Install Git and Python 3.9 or later. The backend uses the Python standard library, and the web interface needs no build step. The commands below use `python3` on macOS and Linux. On Windows, substitute `py -3`.

```bash
git clone https://github.com/xzkyon-byte/overdrive.git
cd overdrive
```

### Preview the sample ads

The repository includes a [sample configuration](config.example.json) and [two sample tasks](tasks.example.json). You can try them without signing in, supplying credentials or starting the web server.

```bash
python3 -m overdrive preview --config config.example.json --tasks tasks.example.json
```

Look for the request plans for `demo-alpha` and `demo-beta`. Check the last line against the expected summary.

```text
2 task(s), 3 ad unit(s). No requests sent.
```

To see what gets recorded during a run, replace `preview` with `run`.

```bash
python3 -m overdrive run --config config.example.json --tasks tasks.example.json
```

Check that `mode` is `dry-run` and `failed_steps` is an empty array. The `ledger` field points to a JSONL file in `runs/` with one line per step. Both commands run locally. Even if the simulation succeeds, the ad platform still needs to validate account permissions, creatives and budgets.

### Set up the web console

```bash
python3 -m overdrive ui --port 8765
```

Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). The console works independently of the command-line example. On your first visit, create a workspace for the people who will manage ads.

1. On **Create Admin Account**, create the platform super admin. Use that account to sign in to the **Platform Console**.
2. Under **Customers**, create a customer and choose its channels, strategies and quotas. If you work alone, create a customer for yourself.
3. In that customer's row, open **User / password** and add a user with the **Administrator** role. Sign out and sign back in as the new customer administrator.
4. Under **Channels**, add an ad account for this customer. In **Create Ads**, select the account and creatives and enter a budget. Review the plan under **Preview & Run**.

**Can you see customer management but no ad tools?** Platform users set up customers and grant permissions. Customer users prepare and run ad tasks. An ad account is the destination on Meta or another channel. The console checks that each task's `account_id` belongs to the current customer. The sample CLI tasks lack that association, so you can't use them unchanged to test the web workflow.

## Channel support

| Channel | Preview and dry run | Live ad creation |
| --- | --- | --- |
| Meta | Supported | Requires permission, valid credentials and live mode |
| TikTok, Google Ads, Kwai, Taboola, Outbrain, Microsoft Ads, Apple Search Ads | Supported | Unavailable |

### What each mode does

| Action | Result |
| --- | --- |
| `preview` | Shows the campaign, ad set, creative and ad parameters for each task. |
| `run` | Simulates execution by default and writes a local log. |
| Enable `live` in the web console | The customer needs permission for live execution. Confirm the prompt to send requests. |
| `run --live` on the command line | With valid credentials, this can send requests immediately. There is no confirmation prompt. |

> [!WARNING]
> Live creation changes the ad account, even when the new ads are paused. The samples use `PAUSED`. Keep `--live` out of the sample commands. For your own tasks, verify the target account, budget, ad count and status before you run them.

## Everyday use

- **Prepare a batch.** Save reusable copy, audiences, locations and landing pages in the resource pool. Preview how many ads the account and creative combinations will produce. Choose whether to set budgets at the campaign level (CBO) or ad set level (ABO).
- **Check results.** The run history shows which steps succeeded, failed or were skipped. The dashboard shows spend, clicks and conversions within your permissions. If you see “No data available,” check the API response and your read permissions before drawing conclusions. A missing value doesn't mean zero.
- **Manage a team.** The platform grants each customer access to channels and strategies. Customer administrators can narrow that access for operators, analysts and viewers. Members share their customer's data, so use a separate workspace for each client.

<details>
<summary>Strategies and roles</summary>

Grant access by plan or by feature. Options include budget management, shared resources and strategy groups, bulk combinations, automated rules and rollback, account spending limits, creative and signal diagnostics, growth planning, live execution and report exports. These permissions cannot enable live creation on unsupported channels.

| Scope | Roles | Responsibilities |
| --- | --- | --- |
| Platform | `super_admin`, `platform_op` | Customers, plans, users, permissions and audit logs |
| Customer | `admin`, `operator`, `analyst`, `viewer` | The customer's ad accounts, tasks, creatives and reports, subject to role permissions |

The console supports Simplified Chinese, English and Japanese. Customer names, account names and notes remain in their original language.

</details>

## Deployment

Create the super admin locally before giving your team access through an HTTPS reverse proxy. The console listens on the loopback interface at port `8765` by default. The [deployment checklist](docs/部署上线检查清单-OVERDRIVE.md) covers service installation, domain setup and rollback in Chinese.

- **Configuration.** For your own CLI tasks, copy `config.example.json` to `config.json` and edit it locally. Run `python3 -m overdrive doctor --config config.json` to inspect the settings. This offline check cannot validate credentials with the provider.
- **Backups.** Use SQLite's backup facility or stop the service before copying `data/`. Keep both `addesk.db` and its matching `.secret.key`. Include local configuration, task files and `runs/` as needed.
- **Access.** Restrict read access to runtime files and backups. The super admin can view saved passwords for some accounts. The audit log records these views. Check `git status` before committing, especially for `tasks.tenant*.json`, to avoid publishing customer tasks or credentials.

## Development and testing

```bash
python3 -m unittest discover -s tests
python3 -m compileall -q overdrive tests
```

If the scheduled report test returns zero rows, check the date in the [test fixture](tests/test_batch2.py). It uses `2026-12-18`, but the report covers the day of the test and the preceding six days. The assertion fails outside that window.

Node.js is only needed for JavaScript syntax checks. Run `node --check web/app.js`, `node --check web/parity.js` and `node --check web/platform.js` separately.

| Area | Where to start |
| --- | --- |
| CLI, task queue and run history | [cli.py](overdrive/cli.py), [queue.py](overdrive/queue.py), [storage.py](overdrive/storage.py) |
| Channel forms and live requests | [adapters.py](overdrive/adapters.py), [meta.py](overdrive/meta.py), [client.py](overdrive/client.py) |
| Web interface, login and customer permissions | [web/](web/), [webui.py](overdrive/webui.py), [iam.py](overdrive/iam.py), [tenancy.py](overdrive/tenancy.py) |
| Reports, rules and spending limits | [reports.py](overdrive/reports.py), [rules.py](overdrive/rules.py), [safety.py](overdrive/safety.py) |

The design notes on the [multi-tenant console](docs/平台后台-多租户运营控制台-开发文档.md) and [branding and site settings](docs/OVERDRIVE-品牌升级与全站设定开发文档.md) are in Chinese.

## Contact

To report a problem, open an [issue](https://github.com/xzkyon-byte/overdrive/issues) with the channel, run mode, steps to reproduce and a redacted error message. Omit passwords, access tokens and full customer configurations.

For deployment or customization, contact [Kyon9988](docs/readme/wechat-qr.png) on WeChat. Include “OVERDRIVE” and a brief description of what you need. You can ask for the deployment checklist, the three-language dictionary, a template for the platform console's directory structure or release updates.

OVERDRIVE is available under the [MIT License](LICENSE). It is independent of the advertising platforms and has no endorsement from them. All trademarks belong to their respective owners.
