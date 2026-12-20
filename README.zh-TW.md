<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/logo-light.svg">
    <img alt="OVERDRIVE" src="docs/readme/logo-light.svg" width="320">
  </picture>
</p>

<p align="center">
  <a href="README.md">簡體中文</a> · <b>繁體中文</b> · <a href="README.en.md">English</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="#快速開始"><img src="https://img.shields.io/badge/Python-3.9%2B-0a84ff?style=flat-square" alt="Python 3.9+"></a>
  <a href="#快速開始"><img src="https://img.shields.io/badge/dependencies-0-5e5ce6?style=flat-square" alt="Zero dependencies"></a>
  <a href="#渠道與策略"><img src="https://img.shields.io/badge/channels-8-0a84ff?style=flat-square" alt="8 channels"></a>
  <a href="#渠道與策略"><img src="https://img.shields.io/badge/strategies-9-5e5ce6?style=flat-square" alt="9 strategies"></a>
  <a href="#部署"><img src="https://img.shields.io/badge/deployment-self--hosted-111827?style=flat-square" alt="Self-hosted"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-5e5ce6?style=flat-square" alt="MIT License"></a>
</p>

<p align="center"><b>多平台廣告投放營運中樞 · 多租戶、可自架設、預設試跑。</b></p>

<p align="center">一套後台，涵蓋「看資料 → 建立廣告 → 執行任務 → 管素材 → 定策略 → 控風險 → 回顧」全流程。<br>適合短劇／網文出海、App 與遊戲成長、跨境電商、品牌與代營運團隊的私有部署投放控制台。</p>

<p align="center">
  <a href="#快速開始">快速開始</a> ·
  <a href="#適用場景">適用場景</a> ·
  <a href="#核心能力">核心能力</a> ·
  <a href="#渠道與策略">渠道與策略</a> ·
  <a href="#架構">架構</a> ·
  <a href="#開發與測試">開發與測試</a> ·
  <a href="#文件">文件</a> ·
  <a href="#作者與聯絡">聯絡作者</a>
</p>

---

OVERDRIVE（`overdrive`，v1.0）是一套面向多平台投放團隊的廣告營運工作台。不論你是短劇／網文出海、App 與遊戲買量、跨境電商，還是品牌自投與代營運，只要同時在 Meta、TikTok、Google Ads 等渠道跑量，它都能把日常投放中最分散的幾件事收進同一個自架設後台：投放儀表板、多平台廣告建立、任務與試跑預覽、素材與策略工具、規則與風控、資料報表，以及面向開發者與營運方的多租戶平台後台。

和「直接往廣告平台發請求」的工具不同，OVERDRIVE 從設計上就是 **dry-run（試跑）優先**：新廣告預設為草稿／暫停，實際寫入操作必須明確開啟並經過人工確認；缺少的指標標示為權限不足／暫無資料，絕不偽造成 0；每一個高風險動作都有稽核紀錄。

## 適用場景

OVERDRIVE 不綁定單一行業，核心是「多平台 + 多帳戶 + 多客戶」的投放工作流：

- **短劇／網文／內容出海**：多語言素材、多帳戶批量建立廣告、劇目檔案與素材疲勞監控
- **App／遊戲成長**：跨渠道買量、分渠道權限與額度、子使用者協作
- **跨境電商／DTC 品牌**：多地區多產品投放、報表彙總與 CSV 匯出
- **代營運／投放團隊**：多租戶平台後台，依客戶開通渠道與策略、依客戶檢視稽核與資料
- **自建內部投放中台**：MIT 開源、零第三方相依、可私有部署，適合二次開發

## 核心能力

### 投放儀表板

登入後的首頁即目前帳號視角的投放儀表板：花費、曝光、點擊、轉換、CPA、ROAS 等 KPI 彙總，近 7 / 14 / 30 天趨勢、渠道分布、帳戶排行、護欄與素材疲勞訊號、最近執行紀錄與快速入口。不同角色的帳號只會看到自己有權檢視的資料。

### 多平台廣告建立

同一套建立流程涵蓋 8 個廣告渠道，依渠道切換對應的表單參數、欄位驗證與請求計畫。支援自訂受眾／地區包／文案／追蹤群組等資源參照，建立前提供必填欄位進度、參數預覽與數量額度檢查。

### 任務、預覽與試跑

- 任務文件：把建立計畫沉澱為可重複使用的 JSON，支援視覺化任務編輯與範本。
- 預覽與執行：先產生完整請求計畫，再以 dry-run 模擬執行；實際執行需要明確的 `live` 與人工確認。
- 執行紀錄：任務進度、成功／失敗／略過數量與 JSONL 台帳可追溯。

### 素材與策略工具

素材庫支援相似標籤、素材疲勞與素材診斷；資源池統一管理地區包、受眾包、文案包、策略群組與追蹤群組；規則、成長規劃、訊號設定與安全護欄把投手經驗固化為可重複使用的流程。

### 多租戶平台後台

面向開發者與平台營運團隊的獨立後台：客戶（租戶）開通與方案、渠道與進階策略授權、跨客戶花費看板、客戶使用者與子使用者管理、密碼重設／檢視（僅超級管理員，寫入稽核）、稽核日誌與團隊帳號管理。

### 權限與隔離

- **平台側**：`super_admin`（超級管理員）／ `platform_op`（平台營運），僅負責客戶開通、授權、使用者管理與檢視資料，不直接持有廣告投放入口。
- **客戶側**：`admin`（管理員）／ `operator`（投手）／ `analyst`（分析師）／ `viewer`（訪客）。客戶之間資料完全隔離，同一客戶的管理員與全部子使用者共用本客戶資料。
- **子使用者可見範圍**：客戶管理員可逐個設定子使用者的可見渠道與可用進階策略；權限只能收窄，不能超出平台為該客戶開通的範圍。

### 多語言介面

內建 **中文 / English / 日本語** 三語支援：

- 登入頁、桌面頂欄與行動裝置懸浮控制項均提供語言切換；選擇結果儲存在瀏覽器本機（`localStorage`），重新整理後保留。
- 介面文案透過本機字典 `web/i18n-dict.js` ＋ 執行階段 `web/i18n.js` 翻譯，涵蓋靜態 HTML、JS 動態渲染文字與 `placeholder / title / aria-label` 等屬性；切換語言即時生效，無需重新整理。
- 業務資料（客戶名、帳戶名、備註等使用者輸入）維持原文，不會被翻譯。

## 渠道與策略

### 已接入渠道（8）

| 渠道 | 渠道 | 渠道 | 渠道 |
|---|---|---|---|
| Meta | TikTok | Google Ads | Kwai |
| Taboola | Outbrain | Microsoft Ads | Apple Search Ads |

### 進階投放策略（9）

| 策略 | 說明 |
|---|---|
| CBO / ABO 預算策略 | 廣告活動預算（CBO）與廣告組合預算（ABO）切換、CBO 規則攔截 |
| 資源池與策略群組 | 文案／受眾／地區／到達頁／追蹤／深層連結資源重用與策略群組範本 |
| 交叉組合批量擴量 | 多帳戶 × 創意 × 地區／受眾組合的交叉預覽與動態命名 |
| 自動規則巡檢與還原 | 多條件巡檢、執行門檻、dry-run 提議與還原 |
| 風控護欄 / Kill Switch | 帳戶級停損線、數量護欄與斷路機制 |
| 素材疲勞與訊號診斷 | 素材疲勞、相似度診斷、學習期檢查與 CAPI / EMQ 唯讀稽核 |
| 成長規劃 | ABO 概念測試 → CBO 贏家擴量的規劃流程 |
| 實際投放執行 | 可開啟 live 發送實際請求（仍需憑證與人工確認） |
| 報表匯出 | CSV 匯出與外部報表派送 |

客戶開通時可透過 4 種方案快速設定（基礎版／進階版／專業版／旗艦版），也可逐項自訂渠道、策略、額度與有效期。

## 快速開始

**環境需求**：Python 3.9+（純標準函式庫，無需安裝第三方套件），現代瀏覽器。

```bash
# 1. 準備設定檔（config.json 已被 git 忽略，不會提交）
cp config.example.json config.json

# 2. 啟動私有控制台（預設僅監聽 127.0.0.1）
python -m overdrive ui --port 8765
```

開啟 `http://127.0.0.1:8765/`：

1. **首次初始化**：建立首個平台超級管理員帳號；
2. **開通客戶**：在「平台後台 → 客戶管理」建立客戶，選擇方案或勾選渠道／策略並設定額度與有效期；
3. **建立客戶使用者**：在客戶列「使用者／密碼」新增客戶管理員；如需投放，自建自營客戶並新增客戶使用者，再用該客戶帳號登入；
4. **開始投放**：客戶帳號登入後即可使用儀表板、建立廣告、任務、素材、報表等功能。

### CLI 入口

除 Web 控制台外，也可以用命令列做設定檢查、計畫預覽與試跑：

```bash
python -m overdrive doctor   --config config.json
python -m overdrive preview  --config config.json --tasks tasks.example.json
python -m overdrive run      --config config.json --tasks tasks.example.json
# 以上預設為 dry-run；只有明確加上 --live 且設定實際憑證後才會送出實際請求
```

## 架構

後端零第三方相依，依職責拆分為清晰模組；前端為無建置步驟的原生單頁應用程式。

| 模組 | 職責 |
|---|---|
| `overdrive/webui.py` | HTTP 控制台、靜態資源服務、登入閘門、租戶作用域與權限驗證 |
| `overdrive/iam.py` | 使用者、角色、權限、工作階段、PBKDF2 加鹽雜湊與密碼加密副本 |
| `overdrive/tenancy.py` | 客戶（租戶）、方案、渠道與策略目錄、授權正規化 |
| `overdrive/platforms.py` | 8 渠道目錄、投放帳戶與渠道憑證管理 |
| `overdrive/adapters.py` | 各渠道欄位定義、驗證、請求步驟建構 |
| `overdrive/meta.py` / `client.py` | Meta Graph API 用戶端與投放介面 |
| `overdrive/reports.py` | insights 彙總、按日／系列彙總、篩選與匯出 |
| `overdrive/rules.py` / `safety.py` / `signals.py` / `growth.py` | 自動規則、護欄、訊號與成長規劃 |
| `overdrive/jobs.py` / `queue.py` / `storage.py` | 任務佇列、試跑／執行與台帳 |
| `overdrive/vault.py` / `secretbox.py` | 憑證保險庫與密碼可逆加密 |
| `web/app.js` / `parity.js` / `platform.js` | 客戶側工作台、使用者與權限、平台後台前端邏輯 |
| `web/index.html` / `style.css` | 單頁應用程式結構與主題樣式（亮／暗色、響應式） |

### 專案結構

```text
overdrive/
├── overdrive/              # Python 後端（控制台、轉接器、租戶、報表、護欄等）
├── web/                    # 前端單頁應用程式（含 i18n.js / i18n-dict.js 三語字典）
├── tests/                  # unittest 單元與回歸測試
├── docs/                   # 開發文件、部署清單與本機 SVG 資源
├── README.md / README.zh-TW.md / README.en.md / README.ja.md  # 四語說明文件（簡體中文 / 繁體中文 / English / 日本語）
├── config.example.json     # 設定範本（不含實際憑證）
├── requirements.txt        # 無第三方相依宣告
├── tasks.example.json      # 任務文件範例
└── __main__.py             # 模組入口
```

## 安全與設計原則

- **預設試跑**：不主動送出實際廣告請求；只有明確的 `live` 才會執行實際寫入，且仍需人工核准。
- **新廣告預設暫停／草稿**：不自動發布、不自動修改既有廣告狀態。
- **缺失不造數**：缺失指標顯示為「權限不足／暫無資料」，絕不以 0 處理；LLM／規則輸出只是提議，不是命令。
- **RBAC 預設拒絕**：所有寫入介面經過統一權限閘道；未登入僅放行身分探測，其餘介面 403；前端預設隱藏後台，身分確認後才顯示。
- **租戶隔離**：業務資料表、帳戶、報表、任務、台帳與設定鍵均按客戶隔離；平台帳號不進入廣告投放鏈路。
- **憑證隔離**：登入密碼加鹽雜湊；可逆密碼副本使用獨立金鑰檔案（`data/.secret.key`）加密保存；憑證不進入版本控制。
- **工作階段與登入加固**：工作階段閒置過期（客戶 7 天／平台帳號 24 小時）；登入與初始化限速（同一帳號或來源 15 分鐘內失敗 10 次回傳 429）；密碼使用 PBKDF2-SHA256（60 萬次迭代，舊雜湊登入時自動升級）；全站附帶 CSP 回應標頭，伺服器異常不回顯堆疊。
- **稽核留痕**：客戶開通／授權、使用者與密碼操作、稽核檢視、設定變更等敏感動作寫入稽核日誌，並按客戶維度歸檔。

## 開發與測試

```bash
# 執行全量單元測試
python -m unittest discover -s tests

# 語法檢查
python -m compileall -q overdrive tests
```

- 測試不依賴實際渠道憑證，全部在本機暫存資料庫／測試樣板中執行。
- 前端修改無需建置；JS 語法可用 `node --check web/app.js web/parity.js web/platform.js` 檢查（Node 僅作本機驗證工具，執行階段不需要）。
- 本機執行資料保存在 `data/`、`config.json`、`runs/`、`tasks.json`，均已由 `.gitignore` 排除；**請勿提交**。

## 部署

- 正式環境建議僅將服務監聽在本機迴路位址（預設 `127.0.0.1:8765`），透過 Nginx / Caddy 反向代理並啟用 HTTPS。
- **首次初始化必須在公開暴露前完成**（首個超級管理員在無使用者時透過初始化頁建立）。
- 備份時需同時保存 `data/addesk.db` 與 `data/.secret.key`；SQLite WAL 模式建議使用 `sqlite3 ... ".backup"` 或停服後複製 `addesk.db*`。
- systemd、Nginx、憑證、升級與還原步驟見[部署上線檢查清單](docs/部署上线检查清单-OVERDRIVE.md)（簡體中文）。

## 文件

- [OVERDRIVE 品牌升級與全站設定開發文件](docs/OVERDRIVE-品牌升级与全站设定开发文档.md)（簡體中文）
- [平台後台 · 多租戶營運控制台開發文件](docs/平台后台-多租户运营控制台-开发文档.md)（簡體中文）
- [部署上線檢查清單](docs/部署上线检查清单-OVERDRIVE.md)（簡體中文）

## 作者與聯絡

> **如果 OVERDRIVE 正是你團隊在找的那套投放後台，別只點 Star —— 來聊兩句。**
>
> 我是 OVERDRIVE 的作者，這套東西來自多平台廣告投放裡踩過的坑：多平台欄位不統一、試跑不敢開、子使用者權限難收斂、平台與客戶資料混在一起。加微信 [**Kyon9988**](docs/readme/wechat-qr.png)（點擊看二維碼），備註 **「OVERDRIVE」+ 你想做的事**（例如：部署／二次開發／同行交流），我會直接發你：
>
> - 《多平台投放後台部署避坑清單》（網域、反向代理、憑證自動續期、多租戶初始化）
> - 三語詞典與平台後台的目錄結構範本
> - 後續版本更新與新功能優先通知
>
> 不建群、不群發，只回覆真正在做事的人。只想要原始碼的話，儲存庫裡都有，不必加；想把這套流程搬進自己的業務，歡迎來對一下路子。

## 說明

- 本專案採用 [MIT 授權條款](LICENSE) 開源，歡迎使用、修改與散布（請保留版權與授權聲明）。
- 儲存庫中不包含實際渠道憑證、正式設定、資料庫、金鑰或客戶資料。
- 本專案與 Meta、TikTok、Google 等廣告平台無隸屬或背書關係，相關名稱與商標歸各自所有者所有。
