# OVERDRIVE · 超频投放中枢 — 部署上线检查清单

> 适用版本：v1.0（`OverdriveServer/1.0`，纯 Python 标准库，无第三方依赖）
> 本文用于上线前逐项核对；带 ☐ 的项需在服务器上逐条确认后再对外开放。


> **开源与分享提醒**：仓库不包含任何默认账号、默认密码或真实凭据；部署后请确认 `.gitignore` 生效（`data/`、`config.json`、`runs/`、`tasks.json` 不进版本库）。

---

## 1. 运行环境

- [ ] **Python**：建议 3.10+（开发与验收使用 3.13，代码启用 `from __future__ import annotations`；3.9 未实测）。
- [ ] 无需 `pip install`，仅标准库；`requirements.txt` 仅说明无依赖。
- [ ] 服务只监听回环 `127.0.0.1:8765`（`serve()` 强制校验，不允许绑定 `0.0.0.0`）；对外必须经 **Nginx / Caddy 反向代理 + HTTPS**。
- [ ] 系统时区、时间同步正常（审计/报表/到期日使用服务器本地时间）。

### 启动命令

```bash
cd /opt/overdrive      # 或实际部署目录
python -m overdrive ui --port 8765      # 默认 127.0.0.1:8765
```

### systemd 示例（Linux）

```ini
[Unit]
Description=OVERDRIVE Ads Console
After=network.target

[Service]
WorkingDirectory=/opt/overdrive
ExecStart=/usr/bin/python3 -m overdrive ui --port 8765
Restart=on-failure
RestartSec=3
# 仅运行账号可读写项目目录
User=overdrive
Group=overdrive

[Install]
WantedBy=multi-user.target
```

### Nginx 反向代理示例

```nginx
server {
    listen 443 ssl http2;
    server_name ads.example.com;
    # ssl_certificate / ssl_certificate_key 略

    client_max_body_size 64m;          # 素材上传上限（按需调整）

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

---

## 2. 上线前必做（阻断项）

- [ ] **首次初始化先于公网暴露**：全新空库时 `/api/iam/bootstrap` 允许创建第一个 `super_admin`。请在防火墙/内网环境先打开页面完成初始化，确认已初始化（`/api/iam/me` → `bootstrap.initialized=true`）后再暴露域名；避免陌生人抢先注册超级管理员。
- [ ] **管理员账号与密码**：本仓库不提供任何默认账号或默认密码，首个超级管理员在首次初始化时由部署者自行创建。初始化后立即在「平台后台 → 系统设置 → 我的账号安全」使用强密码（建议 ≥12 位，含大小写字母、数字与符号），不要在文档、脚本或版本库中保存真实密码。
- [ ] **清理演示/测试数据**：如在该实例上做过试用，上线前删除测试客户、测试用户、示例报表/规则/运行台账/审计记录与占位投放账户，并执行 `VACUUM` 压缩数据库；清理前先完整备份旧库与密钥文件。
- [ ] **配置真实凭据**：`config.json` 中 `access_token` 为 `REPLACE_ME`（或其他占位符）时 `live_ready=false`，只能干跑，界面与干跑功能不受影响。需要真实投放时，在「平台后台 → 系统设置 / 渠道接入」补齐各渠道凭据，并确认「真实执行」仍默认关闭、新广告默认 PAUSED、写操作需人工确认。
- [ ] **检查渠道默认配置**：平台后台「系统设置 → 新客户默认配置」确认默认套餐/渠道/策略/有效期符合商务方案。
- [ ] **备份密钥文件**：`data/.secret.key` 丢失会导致「查看客户密码」不可用（只能重置密码恢复），务必备份并限制权限（Linux：`chmod 600 data/.secret.key`，目录 `700`）。

---

## 3. 数据备份与恢复

需要随包保留/备份的文件：

| 路径 | 说明 |
|---|---|
| `data/addesk.db`（及运行时的 `-wal` / `-shm`） | 全部业务数据：用户、租户、规则、报表、审计等 |
| `data/.secret.key` | 密码可逆副本的加密密钥（不与数据库同处备份更安全） |
| `data/platforms.json` | 各渠道投放账户与客户归属 |
| `data/assets/` | 上传的素材文件 |
| `config.json` | 实例级配置（含渠道凭据/令牌时按密钥管理） |
| `runs/` | 运行台账（JSONL） |
| `tasks.json` / `tasks.tenant*.json` | 客户任务文档 |

- [ ] **热备份请用 SQLite 在线备份**（WAL 模式下直接拷贝 `.db` 可能丢失最近写入）：

```bash
sqlite3 data/addesk.db ".backup '/backup/overdrive/addesk-$(date +%F).db'"
```

  或停服务后连同 `data/addesk.db*` 一起拷贝。
- [ ] 备份恢复演练一次：停服 → 替换 DB → 启动 → 检查登录、客户列表、审计日志、密码查看正常。
- [ ] 建议每日定时备份并异地保存，保留 ≥7 天。

---

## 4. 安全加固

- [ ] **HTTPS 终止在反代**，8765 端口不对公网开放（安全组/防火墙只放行 443/80）。
- [ ] 目录权限：项目目录归运行账号所有；`data/`、`config.json`、`data/.secret.key` 仅运行账号可读（Linux `chmod 700 data && chmod 600 data/.secret.key config.json`）。
- [ ] 反向代理可额外限制后台路径来源 IP（如只需要内部运营使用）：对 `/#platform` 仅是前端路由，无法按路径限制；可在 Nginx 层按来源 IP 白名单限制整站或 `/api/platform/`。
- [x] 已内置：服务端 RBAC deny-by-default、租户数据隔离、平台账号禁止广告操作、登录 PBKDF2-SHA256（**60 万次迭代**，`pbkdf2$迭代数$盐$摘要` 版本化格式，旧哈希登录时自动升级）、密码查看写审计、**未登录所有业务/诊断接口 403（仅身份探测 `GET /api/iam/me` 与登录/登出/初始化公开）**、静态目录防穿越（`Path.is_relative_to` 校验，`../`、`data/`、`config.json`、同前缀兄弟目录均 404）、安全响应头（`X-Content-Type-Options` / `X-Frame-Options` / `Referrer-Policy` / **`Content-Security-Policy`（`script-src 'self'`，内联主题脚本已外置为 `/theme.js`）**）、隐藏 Python 版本、`HEAD /` 健康检查 200。
- [x] 已内置（安全加固）：**会话空闲过期**（客户 7 天 / 平台账号 24 小时，过期即删令牌并写 `session_expired` 审计）；**登录与初始化限速**（同一 用户名 + 来源 IP 在 15 分钟内失败 10 次 → 429，成功登录清零；bootstrap 按来源 IP 限 15 分钟 10 次）；**JSON 请求体上限 2 MB**（超限 413），素材上传 200 MB 上限且分块流式落盘；**服务端异常只回 `{"error":"服务器内部错误","ref":…}`**，traceback 仅写服务端日志；登录不存在用户也走一遍哈希（时序对齐）。
- [ ] 会话令牌存于浏览器 localStorage、随 `X-Session` 发送（自定义头天然免疫 CSRF，前提是保持 CSP 不被放开）；**不要**在反代层缓存 `/api/` 响应（对 `/api/` 一律 `proxy_no_cache`）。限速计数在单进程内存中，若改为多进程/多实例部署需改为共享存储。
- [ ] 定期检查平台后台「审计日志」：重点动作（查看客户密码、创建/重置用户、开通/修改客户、凭据变更）是否异常。
- [ ] 对外发布前做一次端口与接口探测：未登录访问 `/api/audit`、`/api/platform/*`、`/api/reports/*`、`/api/doctor`、`/api/me` 与任意写接口都应 403（仅 `/api/iam/me` 200 返回未登录状态；本机实测通过）。

---

## 5. 功能与权限验收（上线前冒烟）

- [ ] 平台超管登录 → 落地「平台后台」，侧栏 6 模块（运营看板 / 客户管理 / 用户管理 / 审计日志 / 团队管理 / 系统设置）逐一点开无报错。
- [ ] 新建一个真实客户（套餐/渠道/策略/到期日/额度）→ 为客户创建管理员 → 用该客户管理员登录，确认仅看到本客户数据与已开通渠道/策略。
- [ ] 客户管理员创建子用户并限定可见渠道/策略 → 子用户登录确认看不到未授权模块，越权接口 403。
- [ ] 客户管理员重置子用户密码（手动设置）→ 旧密码 401、新密码 200。
- [ ] 审计日志：选择该客户 → 客户管理员与子用户的操作均出现且操作人正确。
- [ ] 上传一张素材、创建一条规则、生成一次干跑任务与运行台账，均正常；真实执行保持关闭。
- [ ] 桌面 1440 / 移动 480、亮/暗主题无错位、无 console error。
- [ ] 自动化回归：`python -m unittest discover -s tests` → 209 项全部通过（部署前在服务器上跑一次；含 `tests/test_hardening.py` 14 项加固回归、`tests/test_notifications.py` 7 项通知中心回归与 `tests/test_batch2.py` 5 项剧目/定时报表回归）。

---

## 6. 已知限制 / 上线后观察

- `HEAD /` 已支持（供 LB 健康检查返回 200）；**没有**独立 `/healthz`，可直接探测 `HEAD /`。
- 已移除「以访客身份继续（只读）」入口：产品改为**纯登录制**，未登录只显示启动校验层 → 登录屏；后台 DOM 默认隐藏（`#appRoot[hidden]`），登录确认后才显示并加载数据，避免「先显示后台再弹登录」和信息暴露。审计日志属于客户管理员账号的操作记录，需登录后查看。
- 服务单进程 `ThreadingHTTPServer`；并发量高时建议反代开启限流与超时；数据写入 SQLite WAL，适合中小规模团队，不适合高并发写入。
- 定时报表快照：`serve()` 内后台线程每 30 秒巡检到期计划（单进程；多实例部署需只让一台跑调度），CSV 写到 `<ledger_dir>/reports/`（按 `t<租户>-s<计划>-<时间>.csv` 命名，仅本租户可下载），不会自动清理，建议纳入定期归档；`/api/reports/schedules*` 受「报表导出 `report_export`」策略与 `run.dry` 权限双重约束。
- 备份 `data/.secret.key` 与 `addesk.db` 同等重要；轮换密钥需重新保存各用户密码（当前未提供自动轮换工具）。
- 客户侧首次进入「预览与运行」若任务文档是示例且未指定本客户投放账户，会提示「任务缺少投放账户」——这是预期校验（防止误投他人账户），先在「创建广告」选择本客户账户即可。
- 平台账号（超管/运营）不能投放广告；投放请按「客户管理 → 给自营客户建客户账号 → 退出后用客户账号登录」流程。

---

## 7. 全新上线（推荐：清掉开发数据）

若当前 `data/` 为开发测试数据，正式部署可重新初始化：

```bash
# 1) 停服务并备份旧数据
systemctl stop overdrive
mv data /opt/overdrive/backup-data-$(date +%F)
mv runs /opt/overdrive/backup-runs-$(date +%F)
mkdir -p data runs && mkdir -p data/assets

# 2) 配置（按需）：
cp config.example.json config.json   # 或保留原 config.json

# 3) 启动 → 浏览器打开 http://127.0.0.1:8765/ （先不要暴露公网）
python -m overdrive ui --port 8765
#    首次打开页面按引导创建第一个超级管理员账号（bootstrap）

# 4) 用该账号登录 → 平台后台配置默认套餐/渠道凭据 → 开放反代 HTTPS 访问
```

> 如果希望保留现有客户与数据：跳过本节，但仍须完成 §2 的改密、清理测试账号/台账与替换占位账户。

---

## 8. 升级与回滚

- 升级：备份 `data/`、`config.json`、`data/.secret.key` → 替换代码（`overdrive/`、`web/`）→ 重启服务；数据库新增列/表在启动时自动迁移（`ALTER TABLE`，可重复执行）。
- 回滚：停服 → 恢复旧代码 + 备份的 `data/` → 启动 → 验证登录与核心页面。
- 每次升级后执行：`python -m unittest discover -s tests` 与 §5 冒烟清单。

---

*最后检查时间：2026-12-18 · 检查人：OVERDRIVE 开发支持*
