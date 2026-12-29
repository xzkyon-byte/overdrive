<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/logo-light.svg">
    <img alt="OVERDRIVE" src="docs/readme/logo-light.svg" width="320">
  </picture>
</p>

<p align="center">
  <b>简体中文</b> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center"><strong>自托管广告投放控制台</strong></p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#渠道与策略">渠道与策略</a> ·
  <a href="#日常使用">日常使用</a> ·
  <a href="#部署">部署</a> ·
  <a href="#开发与测试">开发与测试</a> ·
  <a href="#作者与联系">作者与联系</a>
</p>

如果你要给多个广告账户批量建广告，可以先在 OVERDRIVE 里选账户、填预算、配素材，查看每一步将发给广告平台的请求，再决定是否执行。你可以用浏览器操作，也可以用命令行重复运行同一份任务。

**先确认你的渠道支持哪一步。** 8 个渠道都能配置任务、预览请求和模拟执行。目前只有 Meta 接通了真实广告创建。其他 7 个渠道即使开启 `live`，执行器也会拒绝写入。

## 快速开始

需要 Git 和 Python 3.9 或更高版本。后端只用 Python 标准库，网页无需构建。以下命令在 macOS 和 Linux 上使用 `python3`，Windows 可换成 `py -3`。

```bash
git clone https://github.com/xzkyon-byte/overdrive.git
cd overdrive
```

### 用示例任务预览广告

无需注册、配置渠道密钥或启动网页。仓库自带[示例配置](config.example.json)和[两条任务](tasks.example.json)。

```bash
python3 -m overdrive preview --config config.example.json --tasks tasks.example.json
```

输出中可以看到 `demo-alpha` 和 `demo-beta` 的请求计划。最后一行会显示任务数和广告单元数。

```text
2 task(s), 3 ad unit(s). No requests sent.
```

把 `preview` 换成 `run`，再看看任务执行后会留下哪些记录。

```bash
python3 -m overdrive run --config config.example.json --tasks tasks.example.json
```

确认 `mode` 为 `dry-run`、`failed_steps` 为空数组。`ledger` 指向 `runs/` 下的 JSONL 文件，每行记录一个步骤。两条示例命令都不会向广告平台发请求。模拟成功只说明本地流程走通了，平台还没有校验账户权限、素材或预算。

### 打开网页控制台

```bash
python3 -m overdrive ui --port 8765
```

打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。网页和命令行可以分别使用。首次进入网页时，还需要给投放人员建一个工作空间。

1. 在「初始化管理员账号」创建平台超级管理员。用它登录「平台后台」。
2. 进入「客户管理」，点「新建客户」，选择渠道、策略和额度。个人使用也要为自己建一个客户。
3. 在该客户行点「用户 / 密码」，添加一个客户管理员。退出平台账号，改用新建的客户账号登录。
4. 在「渠道接入」添加属于该客户的广告账户。进入「创建广告」，选择账户和素材，填写预算，再到「预览与运行」检查计划。

**登录后只看到客户管理？** 平台账号负责开通客户和分配权限。客户账号负责投放。广告账户则是 Meta 等渠道实际接收任务的账户。网页会检查任务的 `account_id` 是否属于当前客户，命令行示例没有绑定你的客户，不能直接用来验证网页投放。

## 渠道与策略

| 渠道 | 请求预览与模拟 | 真实创建广告 |
| --- | --- | --- |
| Meta | 支持 | 需授权、有效凭据和真实执行模式 |
| TikTok、Google Ads、Kwai、Taboola、Outbrain、Microsoft Ads、Apple Search Ads | 支持 | 暂未接通 |

### 从预览到真实执行

| 操作 | 结果 |
| --- | --- |
| `preview` | 展开任务，检查广告系列、广告组、创意及广告参数 |
| `run` | 默认模拟执行，生成本地运行记录 |
| 网页开启 `live` | 需要客户具备真实执行权限，按页面提示确认后才会发起真实请求 |
| 命令行 `run --live` | 凭据有效时可直接发送真实请求，没有网页的确认弹窗 |

> [!WARNING]
> 真实创建会改变广告账户中的资源。示例任务使用 `PAUSED`。使用自己的任务前，请复核账户、预算、数量和状态。不要把 `--live` 加到示例命令里。

## 日常使用

- **批量建广告**。把文案、受众、地域和落地页保存到资源池。组合多个账户和素材时，先看会生成多少广告，再决定用广告系列预算（CBO）还是广告组预算（ABO）。
- **检查运行结果**。在运行记录里看成功、失败和跳过的步骤。看板按账号权限展示消耗、点击和转化等指标。看到「暂无数据」时，先检查平台返回值和读取权限，缺失值不能当作 0。
- **管理团队**。平台为每个客户开通渠道和策略。客户管理员可在此范围内给投手、分析师和访客分配权限。同一客户的成员共享客户数据，代运营不同客户时请分开建客户空间。

<details>
<summary>展开查看策略和角色</summary>

平台可按套餐或逐项授权。策略包括预算管理、资源与策略组、批量组合、自动规则与回滚、账户止损、素材与信号诊断、增长规划、真实执行和报表导出。策略授权不会改变上表中的渠道支持范围。

| 范围 | 角色 | 管理对象 |
| --- | --- | --- |
| 平台 | `super_admin`、`platform_op` | 客户、套餐、用户、授权与审计记录 |
| 客户 | `admin`、`operator`、`analyst`、`viewer` | 当前客户的投放账户、任务、素材和报表，具体操作取决于权限 |

控制台可切换简体中文、英语和日语。客户名、账户名和备注保持原文。

</details>

## 部署

先在本机完成超级管理员初始化，再通过配置了 HTTPS 的反向代理提供团队访问。控制台监听回环地址，默认端口为 `8765`。服务安装、域名配置和回滚步骤见[部署上线检查清单](docs/部署上线检查清单-OVERDRIVE.md)。

- **配置**。使用自己的命令行任务时，可复制 `config.example.json` 为 `config.json`，在本地填入渠道配置。运行 `python3 -m overdrive doctor --config config.json` 检查配置。该命令不联网验证凭据。
- **备份**。使用 SQLite 备份功能或停服后复制 `data/`，保留 `addesk.db` 及其配套密钥 `.secret.key`。按需备份本地配置、任务文件和 `runs/`。
- **访问控制**。限制运行目录和备份的读取权限。超级管理员可以查看部分账号的已保存密码，相关操作会写入审计记录。提交前检查 `git status`，尤其注意 `tasks.tenant*.json`，避免把客户任务或凭据传到仓库。

## 开发与测试

```bash
python3 -m unittest discover -s tests
python3 -m compileall -q overdrive tests
```

如果定时报表测试提示行数为 0，请检查 [测试样本](tests/test_batch2.py) 的日期。样本固定在 `2026-12-18`，报表只统计运行当天及之前 6 天。样本过期后，这项测试会失败。

仅在检查前端脚本语法时需要 Node.js。逐个运行 `node --check web/app.js`、`node --check web/parity.js` 和 `node --check web/platform.js`。

| 要修改的部分 | 代码入口 |
| --- | --- |
| 命令行、任务队列和运行记录 | [cli.py](overdrive/cli.py)、[queue.py](overdrive/queue.py)、[storage.py](overdrive/storage.py) |
| 渠道表单与真实请求 | [adapters.py](overdrive/adapters.py)、[meta.py](overdrive/meta.py)、[client.py](overdrive/client.py) |
| 网页、登录和客户权限 | [web/](web/)、[webui.py](overdrive/webui.py)、[iam.py](overdrive/iam.py)、[tenancy.py](overdrive/tenancy.py) |
| 报表、规则和止损 | [reports.py](overdrive/reports.py)、[rules.py](overdrive/rules.py)、[safety.py](overdrive/safety.py) |

更多设计细节见[多租户运营控制台](docs/平台后台-多租户运营控制台-开发文档.md)和[品牌与全站设置](docs/OVERDRIVE-品牌升级与全站设定开发文档.md)。

## 作者与联系

遇到问题，请在 [Issues](https://github.com/xzkyon-byte/overdrive/issues) 说明渠道、运行模式、复现步骤和脱敏报错。请勿附上账号密码、访问令牌或完整客户配置。

部署和二次开发可加微信 [Kyon9988](docs/readme/wechat-qr.png)，备注「OVERDRIVE」和来意。可索取部署清单、三语词典与平台后台目录模板，或了解版本更新。

代码采用 [MIT 许可证](LICENSE)。本项目与各广告平台无隶属或背书关系，相关商标归各自所有者所有。
