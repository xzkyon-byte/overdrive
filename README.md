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

<p align="center">
  <a href="#快速开始"><img src="https://img.shields.io/badge/Python-3.9%2B-0a84ff?style=flat-square" alt="Python 3.9+"></a>
  <a href="#快速开始"><img src="https://img.shields.io/badge/dependencies-0-5e5ce6?style=flat-square" alt="Zero dependencies"></a>
  <a href="#渠道与策略"><img src="https://img.shields.io/badge/channels-8-0a84ff?style=flat-square" alt="8 channels"></a>
  <a href="#渠道与策略"><img src="https://img.shields.io/badge/strategies-9-5e5ce6?style=flat-square" alt="9 strategies"></a>
  <a href="#部署"><img src="https://img.shields.io/badge/deployment-self--hosted-111827?style=flat-square" alt="Self-hosted"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-5e5ce6?style=flat-square" alt="MIT License"></a>
</p>

<p align="center"><b>多平台广告投放运营中枢 · 多租户、可私有部署、默认试跑。</b></p>

<p align="center">一套后台，覆盖「看数 → 建广告 → 跑任务 → 管素材 → 定策略 → 控风险 → 复盘」全流程。<br>适合短剧 / 网文出海、App 与游戏增长、跨境电商、品牌与代运营团队的私有部署投放控制台。</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#适用场景">适用场景</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#渠道与策略">渠道与策略</a> ·
  <a href="#架构">架构</a> ·
  <a href="#开发与测试">开发与测试</a> ·
  <a href="#文档">文档</a> ·
  <a href="#作者与联系">联系作者</a>
</p>

---

OVERDRIVE（`overdrive`，v1.0）是一套面向多平台投放团队的广告运营工作台。不管你是短剧 / 网文出海、App 与游戏买量、跨境电商，还是品牌自投与代运营，只要同时在 Meta、TikTok、Google Ads 等渠道跑量，它都能把日常投放中最分散的几件事收进同一个私有部署后台：投放看板、多平台广告创建、任务与试跑预览、素材与策略工具、规则与风控、数据报表，以及面向开发/运营方的多租户平台后台。

和「直接往广告平台发请求」的工具不同，OVERDRIVE 从设计上就是 **dry-run 优先**：新广告默认草稿/暂停，真实写操作必须显式开启并经过人工确认；缺失指标标为权限缺失/暂无数据，不伪造为 0；每一个高风险动作都有审计留痕。

## 适用场景

OVERDRIVE 不绑定单一行业，核心是「多平台 + 多账户 + 多客户」的投放工作流：

- **短剧 / 网文 / 内容出海**：多语言素材、多账户批量建广告、剧目档案与素材疲劳监控
- **App / 游戏增长**：跨渠道买量、分渠道权限与配额、子用户协作
- **跨境电商 / DTC 品牌**：多地区多产品投放、报表汇总与 CSV 导出
- **代运营 / 投放团队**：多租户平台后台，按客户开通渠道与策略、按客户看审计与数据
- **自建内部投放中台**：MIT 开源、零第三方依赖、可私有部署，适合二次开发

## 核心能力

### 投放看板

登录后的首屏即当前账号视角的投放看板：消耗、展示、点击、转化、CPA、ROAS 等 KPI 汇总，近 7 / 14 / 30 天走势、渠道分布、账户排行、护栏与素材疲劳信号、最近运行记录与快捷入口。不同角色的账号只看到自己有权查看的数据。

### 多平台广告创建

同一套创建工作流覆盖 8 个广告渠道，按渠道切换对应的表单参数、字段校验与请求计划。支持自定义受众/地域包/文案/监测组等资源引用，创建前提供必填项进度、参数预览与数量额度校验。

### 任务、预览与干跑

- 任务文档：把创建计划沉淀为可复用的 JSON，支持可视化任务编辑与模板。
- 预览与运行：先生成完整请求计划，再以 dry-run 模拟执行；真实执行需要显式 `live` 与人工确认。
- 运行记录：任务进度、成功/失败/跳过数量与 JSONL 台账可追溯。

### 素材与策略工具

素材库支持相似标签、素材疲劳与素材诊断；资源池统一管理地域包、人群包、文案包、策略组与监测组；规则、增长规划、信号配置与安全护栏把投手经验固化为可复用流程。

### 多租户平台后台

面向开发者与平台运营团队的独立控制台：客户（租户）开通与套餐、渠道与高级策略授权、跨客户消耗看板、客户用户与子用户管理、密码重置/查看（仅超管，写审计）、审计日志与团队账号管理。

### 权限与隔离

- **平台侧**：`super_admin`（超级管理员）/ `platform_op`（平台运营），仅负责客户开通、授权、用户管理与查看数据，不直接持有广告投放入口。
- **客户侧**：`admin`（管理员）/ `operator`（投手）/ `analyst`（分析师）/ `viewer`（访客）。客户之间数据完全隔离，同一客户管理员与全部子用户共享本客户数据。
- **子用户可见范围**：客户管理员可逐个设置子用户的可见渠道与可用高级策略；权限只能收窄，不能越出平台为该客户开通的范围。

### 多语言界面

内置 **中文 / English / 日本語** 三语支持：

- 登录页、桌面顶栏与移动端悬浮控件均提供语言切换；选择结果保存在浏览器本地（`localStorage`），刷新后保持。
- 界面文案通过本地词典 `web/i18n-dict.js` + 运行时 `web/i18n.js` 翻译，覆盖静态 HTML、JS 动态渲染文本与 `placeholder / title / aria-label` 等属性；切换语言即时生效，无需刷新。
- 业务数据（客户名、账户名、备注等用户输入）保持原文，不会被翻译。

## 渠道与策略

### 已接入渠道（8）

| 渠道 | 渠道 | 渠道 | 渠道 |
|---|---|---|---|
| Meta | TikTok | Google Ads | Kwai |
| Taboola | Outbrain | Microsoft Ads | Apple Search Ads |

### 高级投放策略（9）

| 策略 | 说明 |
|---|---|
| CBO / ABO 预算策略 | 系列预算（CBO）与广告组预算（ABO）切换、CBO 规则拦截 |
| 资源池与策略组 | 文案 / 受众 / 地域 / 落地页 / 监测 / 深链资源复用与策略组模板 |
| 叉乘批量扩量 | 多账户 × 创意 × 地域 / 受众组合的叉乘预览与动态命名 |
| 自动规则巡检与回滚 | 多条件巡检、执行门槛、dry-run 提议与回滚 |
| 风控护栏 / Kill Switch | 账户级止损线、数量护栏与熔断 |
| 素材疲劳与信号诊断 | 素材疲劳、相似度诊断、学习期检查与 CAPI / EMQ 只读审计 |
| 增长规划 | ABO 概念测试 → CBO 赢家扩量的规划工作流 |
| 真实投放执行 | 允许开启 live 发送真实请求（仍需凭据与人工确认） |
| 报表导出 | CSV 导出与外部报表分发 |

客户开通时可通过 4 档套餐快捷配置（基础版 / 进阶版 / 专业版 / 旗舰版），也可逐项自定义渠道、策略、额度与有效期。

## 快速开始

**环境要求**：Python 3.9+（纯标准库，无需安装第三方包），现代浏览器。

```bash
# 1. 准备配置文件（config.json 已被 git 忽略，不会提交）
cp config.example.json config.json

# 2. 启动私有控制台（默认仅监听 127.0.0.1）
python -m overdrive ui --port 8765
```

打开 `http://127.0.0.1:8765/`：

1. **首次初始化**：创建首个平台超级管理员账号；
2. **开通客户**：在「平台后台 → 客户管理」新建客户，选择套餐或勾选渠道/策略并设置额度与有效期；
3. **创建客户用户**：在客户行「用户 / 密码」添加客户管理员；如需投放，自建自营客户并添加客户用户，再用该客户账号登录；
4. **开始投放**：客户账号登录后即可使用看板、创建广告、任务、素材、报表等功能。

### CLI 入口

除 Web 控制台外，也可以用命令行做配置体检、计划预览与干跑：

```bash
python -m overdrive doctor   --config config.json
python -m overdrive preview  --config config.json --tasks tasks.example.json
python -m overdrive run      --config config.json --tasks tasks.example.json
# 以上默认 dry-run；只有显式追加 --live 且配置真实凭据后才会发送真实请求
```

## 架构

后端零第三方依赖，按职责拆分为清晰模块；前端为无构建步骤的原生单页应用。

| 模块 | 职责 |
|---|---|
| `overdrive/webui.py` | HTTP 控制台、静态资源服务、登录闸门、租户作用域与权限校验 |
| `overdrive/iam.py` | 用户、角色、权限、会话、PBKDF2 加盐哈希与密码加密副本 |
| `overdrive/tenancy.py` | 客户（租户）、套餐、渠道与策略目录、授权归一化 |
| `overdrive/platforms.py` | 8 渠道目录、投放账户与渠道凭据管理 |
| `overdrive/adapters.py` | 各渠道字段定义、校验、请求步骤构建 |
| `overdrive/meta.py` / `client.py` | Meta Graph API 客户端与投放接口 |
| `overdrive/reports.py` | insights 聚合、按日/系列汇总、筛选与导出 |
| `overdrive/rules.py` / `safety.py` / `signals.py` / `growth.py` | 自动规则、护栏、信号与增长规划 |
| `overdrive/jobs.py` / `queue.py` / `storage.py` | 任务队列、干跑/运行执行与台账 |
| `overdrive/vault.py` / `secretbox.py` | 凭据保险库与密码可逆加密 |
| `web/app.js` / `parity.js` / `platform.js` | 客户侧工作台、用户与权限、平台后台前端逻辑 |
| `web/index.html` / `style.css` | 单页应用结构与主题样式（亮 / 暗色、响应式） |

### 项目结构

```text
overdrive/
├── overdrive/              # Python 后端（控制台、适配器、租户、报表、护栏等）
├── web/                    # 前端单页应用（含 i18n.js / i18n-dict.js 三语词典）
├── tests/                  # unittest 单元与回归测试
├── docs/                   # 开发文档、部署清单与本地 SVG 资源
├── README.md / README.zh-TW.md / README.en.md / README.ja.md  # 四语说明文档（简体中文 / 繁體中文 / English / 日本語）
├── config.example.json     # 配置模板（不含真实凭据）
├── requirements.txt        # 无第三方依赖声明
├── tasks.example.json      # 任务文档示例
└── __main__.py             # 模块入口
```

## 安全与设计原则

- **默认干跑**：不主动发送真实广告请求；只有显式 `live` 才会执行真实写入，且仍需人工审批。
- **新广告默认暂停/草稿**：不自动发布、不自动修改已有广告状态。
- **缺失不造数**：缺失指标显示为「权限缺失 / 暂无数据」，绝不按 0 处理；LLM/规则输出只是提议，不是命令。
- **RBAC 默认拒绝**：所有写接口经过统一权限网关；未登录仅放行身份探测，其余接口 403；前端默认隐藏后台，身份确认后才显示。
- **租户隔离**：业务表、账户、报表、任务、台账与配置键均按客户隔离；平台账号不进入广告投放链路。
- **凭据隔离**：登录密码加盐哈希；可逆密码副本使用独立密钥文件（`data/.secret.key`）加密保存；凭据不进入版本库。
- **会话与登录加固**：会话空闲过期（客户 7 天 / 平台账号 24 小时）；登录与初始化限速（同一账号或来源 15 分钟内失败 10 次返回 429）；密码使用 PBKDF2-SHA256（60 万次迭代，旧哈希登录时自动升级）；全站附带 CSP 响应头，服务端异常不回显堆栈。
- **审计留痕**：客户开通/授权、用户与密码操作、审计查看、配置变更等敏感动作写入审计日志，并按客户维度归档。

## 开发与测试

```bash
# 运行全量单元测试
python -m unittest discover -s tests

# 语法检查
python -m compileall -q overdrive tests
```

- 测试不依赖真实渠道凭据，全部在本地临时库/测试夹具中运行。
- 前端改动无需构建；JS 语法可用 `node --check web/app.js web/parity.js web/platform.js` 检查（Node 仅作本地校验工具，运行时不需要）。
- 本地运行数据保存在 `data/`、`config.json`、`runs/`、`tasks.json`，均已由 `.gitignore` 排除；**请勿提交**。

## 部署

- 生产环境建议仅将服务监听在回环地址（默认 `127.0.0.1:8765`），通过 Nginx / Caddy 反向代理并启用 HTTPS。
- **首次初始化必须在公网暴露前完成**（首个超级管理员在无用户时通过初始化页创建）。
- 备份时需同时保存 `data/addesk.db` 与 `data/.secret.key`；SQLite WAL 模式建议使用 `sqlite3 ... ".backup"` 或停服后拷贝 `addesk.db*`。
- systemd、Nginx、证书、升级与回滚步骤见 [部署上线检查清单](docs/部署上线检查清单-OVERDRIVE.md)。

## 文档

- [OVERDRIVE 品牌升级与全站设定开发文档](docs/OVERDRIVE-品牌升级与全站设定开发文档.md)
- [平台后台 · 多租户运营控制台开发文档](docs/平台后台-多租户运营控制台-开发文档.md)
- [部署上线检查清单](docs/部署上线检查清单-OVERDRIVE.md)

## 作者与联系

> **如果 OVERDRIVE 正好是你团队在找的那套投放后台，别只点 Star —— 来聊两句。**
>
> 我是 OVERDRIVE 的作者，这套东西来自多平台广告投放里踩过的坑：多平台字段不统一、干跑不敢开、子用户权限难收口、平台和客户数据混在一起。加微信 [**Kyon9988**](docs/readme/wechat-qr.png)（点击看二维码），备注 **「OVERDRIVE」+ 你想做的事**（例如：部署 / 二次开发 / 同行交流），我会直接发你：
>
> - 《多平台投放后台部署避坑清单》（域名、反代、证书自动续期、多租户初始化）
> - 三语词典与平台后台的目录结构模板
> - 后续版本更新与新功能优先通知
>
> 不建群、不群发，只回复真正在做事的人。只想要源码的话，仓库里都有，不必加；想把这套流程搬进自己业务，欢迎来对一下路子。

## 说明

- 本项目采用 [MIT 许可证](LICENSE) 开源，欢迎使用、修改与分发（请保留版权与许可声明）。
- 仓库中不包含真实渠道凭据、生产配置、数据库、密钥或客户数据。
- 本项目与 Meta、TikTok、Google 等广告平台无隶属或背书关系，相关名称与商标归各自所有者所有。
