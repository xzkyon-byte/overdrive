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

<p align="center"><strong>自架式廣告投放管理介面</strong></p>

<p align="center">
  <a href="#快速開始">快速開始</a> ·
  <a href="#渠道與策略">渠道與策略</a> ·
  <a href="#日常使用">日常使用</a> ·
  <a href="#部署">部署</a> ·
  <a href="#開發與測試">開發與測試</a> ·
  <a href="#作者與聯絡">作者與聯絡</a>
</p>

要替多個廣告帳戶一次建立多則廣告，可以先在 OVERDRIVE 選擇帳戶、設定預算、挑選素材，逐步檢查準備送到廣告平台的請求，再決定是否執行。你可以在瀏覽器操作，也可以從命令列重複執行同一份任務檔。

**目前只有 Meta 能實際建立廣告。** 8 個渠道都能設定任務、預覽請求及模擬執行。其餘 7 個渠道即使啟用 `live`，系統也會拒絕寫入。

## 快速開始

請先安裝 Git 和 Python 3.9 以上版本。後端只用 Python 標準函式庫，前端不需要建置。以下指令在 macOS 和 Linux 使用 `python3`，Windows 可改用 `py -3`。

```bash
git clone https://github.com/xzkyon-byte/overdrive.git
cd overdrive
```

### 用範例任務預覽廣告

儲存庫提供[設定檔範例](config.example.json)和[兩筆範例任務](tasks.example.json)。不用註冊帳號、設定 API 金鑰或啟動網頁服務，就能先試跑。

```bash
python3 -m overdrive preview --config config.example.json --tasks tasks.example.json
```

輸出會列出 `demo-alpha` 和 `demo-beta` 預計送出的請求。請確認最後一行顯示以下訊息。

```text
2 task(s), 3 ad unit(s). No requests sent.
```

接著把 `preview` 換成 `run`，看看執行後會留下哪些紀錄。

```bash
python3 -m overdrive run --config config.example.json --tasks tasks.example.json
```

確認 `mode` 為 `dry-run`，且 `failed_steps` 是空陣列。`ledger` 指向 `runs/` 下的 JSONL 檔案，每行記錄一個步驟。這兩道指令都不會向廣告平台送出請求。模擬成功代表本機流程正常，廣告平台還沒驗證帳戶權限、素材或預算。

### 開啟網頁管理介面

```bash
python3 -m overdrive ui --port 8765
```

開啟 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。網頁和命令列可以分開使用。第一次使用網頁時，請先替廣告操作人員建立工作區。以下選單名稱沿用簡體中文介面。

1. 在「初始化管理员账号」建立平台超級管理員帳號，用這個帳號登入「平台后台」。
2. 進入「客户管理」，點選「新建客户」，設定渠道、策略和額度。即使只有自己使用，也要為自己建立一個客戶工作區。
3. 在該客戶那一列點選「用户 / 密码」，新增一位客戶管理員。登出平台帳號，改用剛建立的客戶帳號登入。
4. 在「渠道接入」新增屬於該客戶的廣告帳戶。進入「创建广告」，選擇帳戶和素材、填寫預算，再到「预览与运行」檢查預計送出的內容。

**登入後只看得到客戶管理？** 平台帳號負責建立客戶和分配權限，客戶帳號負責操作廣告。廣告帳戶則是 Meta 等平台實際接收任務的帳戶。網頁會檢查每筆任務的 `account_id` 是否屬於目前的客戶。命令列範例未綁定你的客戶，無法直接拿來測試網頁投放。

## 渠道與策略

| 渠道 | 預覽與模擬執行 | 實際建立廣告 |
| --- | --- | --- |
| Meta | 支援 | 須取得授權、提供有效憑證並啟用實際執行模式 |
| TikTok、Google Ads、Kwai、Taboola、Outbrain、Microsoft Ads、Apple Search Ads | 支援 | 尚未支援 |

### 從預覽到實際執行

| 操作 | 結果 |
| --- | --- |
| `preview` | 展開任務，顯示廣告活動、廣告組合、創意和廣告的參數。 |
| `run` | 預設模擬執行，在本機產生執行紀錄。 |
| 網頁啟用 `live` | 客戶須有實際執行權限，在畫面上確認後才會送出請求。 |
| 命令列執行 `run --live` | 憑證有效時可直接送出請求，不會跳出確認視窗。 |

> [!WARNING]
> 實際建立廣告會變更廣告帳戶的內容，即使廣告處於暫停狀態也一樣。範例任務的狀態為 `PAUSED`。請勿在範例指令加上 `--live`。執行自己的任務前，請先核對帳戶、預算、廣告數量和狀態。

## 日常使用

- **批次建立廣告**。將文案、受眾、地區和到達網頁存入資源池。組合多個帳戶和素材時，先確認會建立幾則廣告，再決定要用廣告活動預算（CBO）或廣告組合預算（ABO）。
- **檢查執行結果**。執行紀錄會列出成功、失敗和略過的步驟。儀表板會依帳號權限顯示花費、點擊和轉換等指標。遇到「暂无数据」時，先檢查平台回傳內容和讀取權限，別把缺漏的數值當成 0。
- **管理團隊**。平台為每個客戶啟用渠道和策略，客戶管理員可在授權範圍內為廣告操作人員、分析師和訪客設定權限。同一客戶的成員共用資料，替多個客戶代操時，請分別建立工作區。

<details>
<summary>展開查看策略與角色</summary>

平台可套用方案或逐項授權。可設定的項目包括預算管理、資源與策略群組、批次組合、自動規則與復原、帳戶停損、素材與訊號診斷、成長規劃、實際執行和報表匯出。授權後，各渠道仍受上表所列的功能限制。

| 範圍 | 角色 | 管理項目 |
| --- | --- | --- |
| 平台 | `super_admin`、`platform_op` | 客戶、方案、使用者、授權與稽核紀錄 |
| 客戶 | `admin`、`operator`、`analyst`、`viewer` | 依權限操作該客戶的廣告帳戶、任務、素材和報表 |

介面可切換簡體中文、英語和日語。客戶名稱、帳戶名稱和備註會保留原文。

</details>

## 部署

先在本機建立超級管理員，再透過已設定 HTTPS 的反向代理開放團隊存取。服務只監聽本機迴路位址，預設連接埠為 `8765`。安裝服務、設定網域和還原舊版本的步驟請參閱[部署上線檢查清單](docs/部署上线检查清单-OVERDRIVE.md)。

- **設定**。若要從命令列執行自己的任務，可將 `config.example.json` 複製為 `config.json`，在本機填入渠道設定。執行 `python3 -m overdrive doctor --config config.json` 可檢查設定，這道指令不會連線至廣告平台驗證憑證。
- **備份**。使用 SQLite 備份功能，或先停止服務再複製 `data/`。請保留 `addesk.db` 和對應的金鑰檔 `.secret.key`，並視需要備份本機設定、任務檔和 `runs/`。
- **存取權限**。限制執行目錄和備份的讀取權限。超級管理員可檢視部分帳號已儲存的密碼，系統會留下稽核紀錄。提交前請用 `git status` 檢查變更，特別留意 `tasks.tenant*.json`，避免將客戶任務或憑證上傳到儲存庫。

## 開發與測試

```bash
python3 -m unittest discover -s tests
python3 -m compileall -q overdrive tests
```

若排程報表測試顯示 0 筆，請先核對[測試資料](tests/test_batch2.py)的日期。範例日期固定為 `2026-12-18`，報表只統計執行當天和前 6 天。範例日期超出範圍後，這項測試就會失敗。

只有檢查前端指令碼語法時才需要 Node.js。請分別執行 `node --check web/app.js`、`node --check web/parity.js` 和 `node --check web/platform.js`。

| 要修改的部分 | 相關程式碼 |
| --- | --- |
| 命令列、任務佇列和執行紀錄 | [cli.py](overdrive/cli.py)、[queue.py](overdrive/queue.py)、[storage.py](overdrive/storage.py) |
| 渠道表單與實際請求 | [adapters.py](overdrive/adapters.py)、[meta.py](overdrive/meta.py)、[client.py](overdrive/client.py) |
| 網頁、登入和客戶權限 | [web/](web/)、[webui.py](overdrive/webui.py)、[iam.py](overdrive/iam.py)、[tenancy.py](overdrive/tenancy.py) |
| 報表、規則和停損 | [reports.py](overdrive/reports.py)、[rules.py](overdrive/rules.py)、[safety.py](overdrive/safety.py) |

設計細節請參閱[多租戶管理介面](docs/平台后台-多租户运营控制台-开发文档.md)和[品牌與全站設定](docs/OVERDRIVE-品牌升级与全站设定开发文档.md)。

## 作者與聯絡

遇到問題，請在 [Issues](https://github.com/xzkyon-byte/overdrive/issues) 說明渠道、執行模式、重現步驟，並附上已遮蔽敏感資訊的錯誤訊息。請勿附上帳號密碼、存取權杖或完整的客戶設定。

如需討論部署或客製化開發，可加微信 [Kyon9988](docs/readme/wechat-qr.png)，備註「OVERDRIVE」和來意。可索取部署清單、三語詞典與平台後台目錄範本，或詢問版本更新資訊。

本專案採用 [MIT 授權條款](LICENSE)，與各廣告平台無隸屬關係，也未獲其背書。相關商標均歸各自的權利人所有。
