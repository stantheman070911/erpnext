# 台灣精簡 AI ERP 產品規格書（Draft Spec）

> **定位：** 以 ERPNext v16 為依賴（不 fork），打造「台灣在地合規 + AI 自動化 + LINE 串接 + 無痛遷移（鼎新／Excel）+ 記帳士協作」的中小企業 ERP。灘頭堡：雙北 B2B 食材批發。
> **架構原則：** 先用上游既有功能（設定優先），再在 `erpnext_tw` 補台灣缺口，最後疊加 AI 與 LINE；所有 AI 寫入僅限草稿（Draft），由單據驗證與人工作最後把關。
> **文件優先序：** `AGENTS.md` ＞ 本規格 ＞ 外部參考（含 Orrerian 部落格）。內容衝突時依 `AGENTS.md` 處理。
> **上游基準：** Frappe 16.63.1／ERPNext 16.62.0（`_upstream/`）。

---

## 〇、 範圍、上游原則與待決事項

### 0.1 上游原則（對齊 AGENTS.md）
- ERPNext／Frappe 不 fork、不 vendor；`_upstream/` 僅供閱讀，**永不修改**。所有客製放在 `erpnext_tw/`。
- 擴充手段依序優先：系統設定 → `Custom Field`／`Property Setter` → hooks／patch → 新 DocType（僅在確有需要時）。
- 每項功能先回答「上游是否已有」；已有就設定，不重寫。

### 0.2 上游已內建，直接設定（不開發）
| 需求 | 上游功能 |
|---|---|
| `(供應商, 發票號碼)` 重複登錄阻擋 | Accounts Settings `check_supplier_invoice_uniqueness`（同會計年度內檢查 `bill_no`） |
| FEFO 批號先到期先出 | Stock Settings 批號挑選依 `Expiry` |
| 可配置容許公差（取代一刀切鎖死） | `over_delivery_receipt_allowance`、`over_billing_allowance`、`over_picking_allowance` ＋ 可超收角色 |
| 已接單未出貨／已出貨未開票／已開票未收款 | Sales Order Analysis、Delivered Items To Be Billed、Accounts Receivable |
| 採購三單比對、進貨未開票 | Purchase Order Analysis、Received Items To Be Billed |
| 毛利依品項／客戶／業務 | Gross Profit 報表（Group By Item Code／Customer／Sales Person） |
| 應收應付帳齡（依到期日） | Accounts Receivable／Payable（ageing based on Due Date） |
| 月結對帳單 | Process Statement Of Accounts |
| 銀行對帳配對、併付、部分收款、手續費 | Bank Statement Import、Bank Reconciliation Tool、Bank Transaction Rule（金額與 regex 規則）、自動對帳、Payment Entry 扣除項 |
| 到岸成本分攤 | Landed Cost Voucher |
| 多單位換算、盤點、借出 | UOM Conversion、Stock Reconciliation、Stock Entry（調撥至借出倉） |
| 安全存量 | Item Reorder ＋ Stock Settings `auto_indent` |
| 申報後鎖帳 | Accounting Period ＋ `closed_documents` |
| 開帳 | Opening Invoice Creation Tool、Stock Reconciliation、Journal Entry |
| 一次性品項報價 | Quotation Item 的 `item_code` 非必填（Supplier Quotation／RFQ 仍必填） |
| 到期提醒 | Notification（`Days Before`／`Days After`） |
| REST API、Webhook、Report Builder、全域搜尋、確定性 GL／SLE、跨年度報表 | 原生 |
| 變更稽核軌跡 | Version（追蹤欄位異動）、Audit Trail、Access Log |
| 隱藏模組 | Module Profile、Block Module、Workspace |

### 0.3 待決事項（開工前由產品負責人決定）
| # | 問題 | 建議預設（依「最小範圍」） |
|---|---|---|
| a | 多租戶：一客戶一站台，或一站台多公司？ | 一站台多公司（記帳士總覽可用原生 User Permission）；如需一客戶一站台，跨站總覽列入暫緩 |
| b | 電子發票通道：哪一家加值中心？ | 只接一家加值中心，不自建 Turnkey |
| c | 種子客戶是純應稅（401）或應稅＋免稅兼營（403）？是否需秤重品項？ | 先做 401；403 與秤重改價待種子客戶確認 |
| d | 存貨計價：移動平均或先進先出？ | 移動平均（所得稅法第 44 條允許；ERPNext 無月加權平均），導入前與記帳士確認 |

### 0.4 開發環境前置
- 目前 `compose.yaml` 只執行 `bench serve`，沒有 background worker、scheduler 與 flow-server。`frappe.enqueue`、排程推播、上傳重試與 Flow 都依賴它們，必須先補齊。
- 開發站台目前 `enable_mcp = 1`。MCP 以使用者完整權限開放 delete 與 submit／cancel 等方法呼叫，與 §1.3 的「僅限草稿」不相容。正式環境預設關閉，或以 `additional_mcp_roles` 限縮。

---

## 一、 AI Integration（建構在 Frappe Flow 上）

### 1.1 核心設計原則
- **不自建工具層**：Frappe v16 內建 `frappe/flow`（Agent、Tool、Model、Provider、Trigger、Session、Run、Knowledge Base）。`erpnext_tw` 透過 hooks `flow_agents`、`flow_tools`、`flow_triggers` 宣告一個台灣 ERP Agent 與其工具。
- **工具即權限邊界**：Agent 只掛載 Flow 內建唯讀工具（`read_records`、`run_report`、`describe`、`find_doctypes`）與一個自訂 `create_draft` 工具。
- **模型分流**：使用 Flow Settings 的 `small_model` 處理簡單查詢；主力模型處理單據辨識與推理。不另寫路由。
- **可稽核性**：使用 `Flow Run`（`tool_calls`、`input`、`output`、`usage`）加上 Version 的欄位異動紀錄，不另建稽核用 DocType。
- **圖片／PDF**：使用 Flow Session Attachment（Image 模式，內建 `rapidocr`）。
- **風險**：`frappe-flow==0.1.28` 仍屬早期版本，API 可能變動。自訂程式碼僅限 Agent 宣告與 `create_draft`，降低升級成本。

### 1.2 AI 功能清單（依優先序）
- **自然語言查帳與營運問答（唯讀）**：「A 客戶逾期應收多少？」「某品項可用庫存？」「本月哪個品項毛利掉最多？」以 `run_report` 對原生報表查詢。
- **非結構化訊息／檔案 → 單據草稿（僅草稿）**：
  - LINE 文字、語音轉文字、照片或 PDF 訂單 → 比對客戶與品項主檔 → 產出報價單／訂單草稿。
  - 進項發票照片 → 擷取統編、發票號碼、日期、金額、品名 → 預判扣抵代號（§3.5）；品名模糊（餐飲、超商）時主動詢問用途。
- **申報前異常解釋**：解釋稽核報告（§3.5）列出的異常與銀行對帳未配對項目。
- **AI 排錯副駕**：說明單據卡關原因（哪張前置單未過帳、哪個科目未設定），使用 Flow 內建 Assistant 能力。
- *以下不由 AI 處理*：鼎新匯入先用固定欄位對照（§3.6）；銀行配對先用 Bank Transaction Rule（§0.2）。兩者人工流程穩定後，才評估 AI 處理任意格式（§6）。

### 1.3 權限邊界
- **權限 = 登入使用者自身權限 ∩ Agent 工具白名單**。Flow 工具以 Session 擁有者身分執行，越權查詢由 Frappe 原生權限擋下。
- **在工具層強制，而非依賴確認視窗**：Trigger 與 public Session 會自動核准工具呼叫，因此「僅限草稿」必須由工具本身保證。
  - `create_draft` 只接受白名單 DocType，強制 `docstatus = 0`，並走完整 `validate()`。
  - 白名單：`Quotation`、`Sales Order`、`Delivery Note`、`Purchase Order`、`Purchase Receipt`、`Purchase Invoice`。
  - Agent **不掛載** Flow 內建的 `execute`、`create`、`update`、`delete` 與單據動作工具。
- **一律唯讀**：已過帳單據（`docstatus = 1`）、GL Entry、Stock Ledger Entry、財務報表、帳齡表、系統與權限設定。
- **絕對禁止 AI 執行**：`Submit`、`Cancel`、`Delete` 任何影響庫存、應收應付、總帳或發票字軌的單據；開立、作廢或折讓上傳財政部（AI 只能準備草稿或發出提醒）。

---

## 二、 LINE 串接功能

### 2.1 技術與資安基礎
- **單一 Webhook**：`@frappe.whitelist(allow_guest=True)`，驗證 `X-Line-Signature`（HMAC-SHA256），以 `webhookEventId` 去重，`frappe.enqueue` 交由 worker 處理（需 §0.4 的 worker）。
- **身分綁定**：`line_user_id` 對應 Frappe `User`，於系統內以一次性驗證碼綁定。訊息交由 Flow Session 處理，Session 擁有者即綁定的使用者。
- **成本與群組隔離**：
  - 一般回覆使用免費 `replyToken`；計費的 push 僅用於簽核與關鍵告警。
  - 群組內須明確 `@機器人` 才觸發。含外部客戶或廠商的群組，不回傳毛利、總帳或欠款明細。

### 2.2 對內功能
- **一句話查營運（唯讀）**：逾期帳款、未出貨訂單、可用庫存、本月暫估銷貨額。
- **拍照／轉傳建草稿（僅草稿）**：客戶訊息 → 報價單或訂單草稿，回傳摘要與 ERP 連結；進項發票或報銷照片 → 追問用途 → 帶扣抵代號的進項草稿。
- **Flex Message 簽核卡片**：`[核准過帳]`／`[退回修改]`／`[在 ERP 開啟]`。
  - 按下「核准過帳」是**人的動作**：以該主管的綁定身分與其自身權限執行 Submit，不經 AI 工具。

### 2.3 自動化推播與預警
- **電子發票上傳到期**：開立、更正、作廢、折讓證明單，於期限前 3 天內仍未上傳成功者，每日推播給負責人（期限見 §3.4）。
- **空白字軌上傳提醒**：次期開始後 10 日內（§3.4）。
- **庫存與營運告警**：低於安全存量（原生 Reorder）、即期品（原生 Batch Item Expiry Status）、負庫存、已出貨未開票。
- **老闆晨報（可選）**：昨日銷貨、今日到期應收應付、逾期名單。

### 2.4 對外／餐飲叫貨（灘頭堡場景）
- 接收餐廳老闆或主廚夜間傳來的文字、圖片或語音叫貨，AI 解析品項、箱／斤／包換算與客戶合約價（原生 Pricing Rule／客戶專屬價格表），凌晨產出訂單草稿；揀貨由原生 Pick List 處理。

---

## 三、 Compliance & Localization

### 3.1 精簡：隱藏而非刪除
- 國別模組（`australia`、`italy`、`south_africa`、`turkey`、`united_arab_emirates`、`united_states`）只在公司國別相符時生效，對台灣公司本來就不作用，**不需處理**。
- 不需要的模組（Quality Management、Maintenance、Telephony、EDI、Portal、Shopping Cart、Manufacturing、Projects、Support、CRM 等）以 Module Profile／Block Module 與 Workspace **隱藏**，不刪除上游程式碼。
- 核心 Spine：Setup、Accounts、Selling、Buying、Stock，加上 `erpnext_tw` 合規模組。

### 3.2 語言與台灣用語
**現況（v16 原始碼查核）：**
- `zh-TW` 已啟用（`languages.csv` 的 `enabled=1`），但站台 System Settings 語言為空。處理方式：於 `after_install` 設為 `zh-TW`。
- 未翻譯：ERPNext 12,092 條中 1,586 條；Frappe 8,021 條中 734 條。
- 含簡體字：粗估 ERPNext 約 258 條、Frappe 約 93 條（字元啟發式掃描）。

**術語修正（以 `msgid` 為準）：**
| 英文原文 | 上游現譯 | 台灣用語 |
|---|---|---|
| Item | Item（未翻） | 品項 |
| Item Code | Item 號 | 品號 |
| Item Name | Item 名稱 | 品名 |
| Projects | 項目 | 專案 |
| Journal Entry | 日記帳憑證 | 傳票 |
| Purchase Invoice | 採購發票 | 進項發票 |
| Delivery Note | 銷售出庫 | 出貨單 |
| Stock Entry | 物料移動 | 庫存異動 |
| Write Off | 內部銷帳 | 沖銷 |
- **不改**：`Check`（勾選）是核取方塊欄位類型，譯法正確；付款方式在非美國站台為 `Cheque`，已譯為「支票」。`Wire Transfer`（電匯）為台灣銀行常用語，保留。
- **一詞多譯**：如 `Margin`，以 `Property Setter` 修改特定欄位標籤，不改翻譯檔。

**做法：**
1. 於 `erpnext_tw/locale/zh_TW.po` 覆寫。Frappe 依安裝順序合併翻譯，後安裝的 app 覆蓋前者。
2. 優先順序：(a) 上表術語；(b) 含簡體字字串，以 OpenCC `s2twp` 一次性離線產生候選後人工校對（不加入執行期依賴）；(c) 灘頭堡流程畫面的未翻字串。隱藏模組的字串不處理。
3. 一個測試：覆寫檔每個 `msgid` 必須仍存在於上游（上游改字串後覆寫會靜默失效），且覆寫譯文不含簡體字。
4. 修正同步回饋上游翻譯，讓覆寫檔逐版縮小。

### 3.3 會計科目、幣別、格式與民國年
- **會計科目表**：上游已有 `tw_chart_of_accounts.json`，但屬舊制，且缺少 `Round Off`、`Asset Received But Not Billed`、`Capital Work in Progress`、`Service Received But Not Billed` 等科目類型；進項稅額 1281、銷項稅額 2281 未設為 `Tax`。
  - 依經濟部《商業會計項目表》112 年版建立 CSV（含完整 `account_type` 對應），以原生 **Chart of Accounts Importer** 匯入。自訂 app 無法加入設定精靈的科目表清單，因此不覆寫設定精靈。
  - 科目代碼與第一位合作記帳士確認，確保總帳匯出可匯入事務所軟體。
  - 穩定後提交上游取代舊表，減少自行維護。
- **營業稅科目與範本**：上游設定精靈只建立單一「VAT」5% 科目，無法計算 401；本系統將進項與銷項分開，並建立以下範本：
  - 銷項：應稅 5%、零稅率、免稅。
  - 進項：可扣抵 5%；不可扣抵（稅額記入費用科目；存貨品項用 `Valuation and Total` 併入成本）。
  - 品項層級以 Item Tax Template 處理應稅與免稅混合。
- **新台幣**：Currency TWD 設 `smallest_currency_fraction_value = 1`、整數格式。
- **中文大寫金額**：已實測 `num2words` 不支援 `zh`／`zh_TW`，`in_words` 會退回英文。需自寫一個 Jinja helper 供列印格式使用。
- **列印格式**：收入／支出／轉帳傳票、中文 A4 進銷貨單據。
- **民國年**：**不改系統日期格式**（Frappe 日期格式為固定清單，改動需修改核心）。只在三處處理：
  - 401 期別篩選（如 `115 年 07-08 期`）與媒體申報檔的民國年月；
  - 銀行 CSV 等匯入檔的民國年日期解析；
  - 需要的列印格式。

  實作為 `to_roc()`／`parse_roc()` 兩個 helper。

### 3.4 統一發票與電子發票
**資料模型（延伸 ERPNext 單據，不另建平行單據）：**
- Sales Invoice 以 Custom Field 加上發票號碼、格式代號、課稅別（應稅／零稅率／免稅）、上傳狀態（待上傳／已上傳／上傳失敗）、上傳期限。買方統編沿用原生 `tax_id`，加 8 碼格式與檢查碼驗證。
- **作廢重開** = 原生 Cancel + Amend（`amended_from` 即作廢重開關聯）。
- **折讓** = 原生 Credit Note（`is_return`），已同步處理退貨入庫與應收沖減，另加 G0401 上傳與買方確認狀態。
- **字軌（2 英文字 + 8 碼數字，每本 50 張）**：僅在加值中心不代為配號時，才建一個小型 DocType（期別、字軌、起訖號、下一號），確保不跳號、不重號，並處理換本與換期。期末產出空白字軌清單。

**作廢或折讓的判斷（依統一發票使用辦法第 20 條）：**
- 法律分界是「**該期銷售額是否已申報**」：
  - 尚未申報：可作廢（收回收執聯與扣抵聯，或以買受人出具的證明單代替）。
  - 已申報：須開立銷貨退回或折讓證明單。
- 系統規則：該期在 Accounting Period 標記為已申報後，**禁止作廢**，只能折讓。
- 公司政策預設（未申報期間）：開立錯誤（統編錯、金額錯、未出貨取消）走作廢重開；事後退貨、品質折價、回饋走折讓。

**加值中心整合（MIG 4.1，只接一家）：**
- 訊息：`F0401` 開立、`F0501` 作廢、`G0401` 折讓開立、`G0501` 折讓作廢；`F0701` 註銷與更正依所選加值中心規格確認。MIG 4.1 以前的版本自 2026-01-01 起停止支援。
- 冪等防護：送出未獲回應時，重送前先查詢平台狀態；失敗由排程重試。
- 出貨單一鍵轉開發票，避免漏開。
- 每期申報前比對系統與平台的開立及作廢張數。

**法定時限與罰則（2025-01-01 起，財政部賦稅署公告）：**
- 買受人為營業人：開立、更正、作廢、折讓證明單開立的**翌日起 7 日內**上傳；非營業人：翌日起 **2 日內**。
- 期限末日為假日**不延長**。作廢與折讓各自從發生日的翌日起算。
- 空白字軌與配號資訊：**次期開始後 10 日內**上傳。
- 罰則：營業稅法第 48 條之 2，除通知限期補正外，處 1,500 元以上 15,000 元以下罰鍰。輔導期免罰僅適用折讓單。
- 系統行為：計算每張的上傳期限，追蹤狀態，到期前 3 天起每日通知（§2.3）。

### 3.5 進項扣抵與 401 申報
- **進項憑證子表**：Purchase Invoice 加子表，欄位為格式代號、發票號碼、日期、賣方統編、未稅金額、稅額、扣抵代號、延後扣抵標記。
  - 一張進項單可對應多張不同統編與日期的憑證（如報銷）。
  - 子表以 `(賣方統編, 發票號碼)` 另做重複檢查；原生 `bill_no` 檢查只涵蓋單頭。
- **扣抵代號（營業稅法第 19 條）**：`可扣抵進貨及費用`、`可扣抵固定資產`、`不可扣抵`。
  - 不可扣抵情形：未依規定取得並保存憑證、非供本業及附屬業務使用、交際應酬、酬勞員工個人（尾牙、聚餐、旅遊）、自用乘人小汽車（購置、維修、油資、停車）。
  - 依費用科目預設扣抵代號；油資依車輛區分。
- **員工報銷**：未安裝 HRMS，報銷以 Purchase Invoice（員工為供應商）處理，不另建單據。
- **申報前稽核**：統編格式、稅額誤差、重複進項、漏設稅別或扣抵代號，修到零。
- **401 摘要與媒體申報檔（TXT）**：撰寫前先取得並固定賦稅署媒體申報檔格式說明（檔名為統編 8 碼加 `.TXT`），每張憑證帶格式代號。
- **申報期限**：每兩個月一期，次月 15 日前；遇假日順延。申報後以 Accounting Period 鎖帳。
- **延後扣抵**：當期未申報的進項可延至次期，再延須敘明理由；扣抵年限待記帳士確認。
- **403 兼營**：暫緩，依待決事項 (c) 決定（§6）。

### 3.6 進銷存、對帳與遷移
- **單據鏈**：報價 → 訂單 → 出貨 → 發票 → 收款，支援分批出貨與月結合併開票，皆為原生功能。三張待辦清單使用原生報表（§0.2）。
- **採購**：三單比對與小公司簡化版「進貨對發票」、預付款扣抵、到岸成本，皆為原生功能。廠商匯款帳號異動以 Notification（Value Change）提醒。
- **盤點**：先補漏單，查無原因才以 Stock Reconciliation 做盤盈虧。
- **成本計價**：依待決事項 (d)。
- **銀行對帳**：台灣網銀 CSV 先轉 UTF-8 並解析民國年，再交原生 Bank Statement Import 與 Bank Transaction Rule。
- **鼎新／Excel 遷移**：
  - 編碼：Frappe 的檔案編碼清單沒有 Big5，`windows-1252` 會把 Big5 解成亂碼而不報錯，因此**匯入前必須先轉 UTF-8**。
  - `COPMA`／`INVMB`／`PURMA` 為已知格式，先做固定欄位對照的 Data Import 範本，交原生 Data Import 驗證。
  - 遷移範圍：主檔、開帳試算表、逐張未收未付、期初庫存；不搬歷史交易。
  - 開帳日建議選雙月申報期首日（1/1、3/1、5/1、7/1、9/1、11/1）。
- 食品生鮮進階項目（秤重改價、台斤換算、每日時價）依待決事項 (c)（§6）。

---

## 四、 記帳士端

### 4.1 定位
- Phase 1 不取代事務所外帳或營所稅軟體，而是提供免費的記帳士協作工作台，作為 B2B2B 獲客與留存管道。

### 4.2 工作台
- **多客戶總覽**：月結進度、電子發票健康度（待上傳、失敗、即將逾期、空白字軌）、401 稽核異常數。
  - 一站台多公司：以原生 Workspace、報表加上 User Permission 實作。
  - 一客戶一站台：需另建跨站服務，列入暫緩（§6）。
- **進銷項檢視**：進項明細並列品項、原始憑證附件、AI 預判扣抵代號、員工用途備註。
- **交付**：下載 401 摘要與媒體申報檔；匯出傳票／總帳 Excel／CSV 供事務所軟體匯入。
- **催件**：標記缺件或疑問時，透過 LINE 提醒客戶內勤。

### 4.3 外部記帳士唯讀帳號
- **計費**：每家客戶免費附贈一組，不計入付費名額。
- **實作**：一個角色「記帳士（唯讀）」，具 read、report、export、print 權限，可留 Comment；以 User Permission 限定受任公司。
- **允許**：查看與匯出銷項／進項明細（含作廢重開關聯、折讓、上傳狀態、附件）、試算表、總帳、傳票、銀行對帳結果、帳齡表、存貨明細、稽核報告；下載 401 摘要與媒體檔；留審核備註。
- **禁止**：新增、修改、刪除、過帳或作廢任何單據；修改設定、權限或 AI／LINE 規則；查看未受任公司的資料。

---

## 五、 競品研究轉化的設計鐵律

僅保留可執行的規則；已由上游滿足者標為「原生」。

| 來源痛點 | 我們的規則 | 狀態 |
|---|---|---|
| 鼎新：無原始碼、客製併入維護合約、大改版重寫 | 不改核心，擴充走 Custom Field／Property Setter／hooks／獨立模組 | 原則（§0.1） |
| 鼎新：背代號、EasyFlow 孤兒單、總帳脫節 | 全域搜尋；過帳即產生確定性 GL／SLE | 原生 |
| 鼎新：主管離職鎖死簽核 | 簽核代理人／管理員接管 | 暫緩（§6；Frappe Workflow 無原生代理） |
| 正航：封殺第三方工具、API 昂貴 | 標準 REST API、Webhook；AI 只透過 Frappe 權限與 `validate()` 寫草稿 | 原生＋§1.3 |
| 正航：改報表要另購工具 | Report Builder 加 AI 唯讀查詢 | 原生＋§1.2 |
| 正航：費用單綁單頭，無法一單多發票 | 進項憑證子表 | 需開發（§3.5） |
| 天心：先建正式料號才能報價 | 報價可用一次性品項 | 原生（§0.2） |
| 資通：防呆過度僵化 | 可配置容許公差加稽核軌跡 | 原生（§0.2） |
| 凌越：前後單據不連動、未年結鎖新年度 | 單據鏈連動、跨年度查詢 | 原生 |

**產品政策（非技術需求）**：純雲端帳號授權，無硬體綁定；帳號可升可降；隨時一鍵匯出完整資料；不以停止維護鎖住歷史資料。

**Orrerian（直接競品）**：同樣以 ERPNext 為基礎，已提供 B2B 電子發票、401 摘要與媒體檔、記帳士唯讀帳號，月費 1,800 元起。合規功能無差異化，我們的差異化在 AI、LINE、鼎新遷移與記帳士協作工作台。其部落格部分內容（zh-TW 預設停用、「勾選→支票」、作廢／折讓判斷原則、翻譯數量）與原始碼或法規不符，引用前需查核。

---

## 六、 暫緩項目（Parking Lot）

依 AGENTS.md「拒絕推測性工程」，以下項目在出現具體客戶需求前不設計、不預留結構：
- 電商撥款報表 AI 拆帳（蝦皮／momo／SHOPLINE）：灘頭堡非電商。
- AI 詢比議價多格式比價矩陣。
- 客票背書轉付、遠期支票、跳票沖回：**不預留資料結構**。
- B2C 電子發票：載具、愛心碼、證明聯列印、對獎。
- 403 兼營申報與比例扣抵：依待決事項 (c)。
- 食品秤重改價、台斤換算、每日時價批量更新：依待決事項 (c)。
- 13 週現金流預估匯出。
- 簽核代理人與管理員接管。
- 跨站台記帳士總覽：依待決事項 (a)。
- AI 任意格式匯入與 AI 銀行配對：待固定對照與規則流程穩定運作後再評估。
- 薪資、多階製造工單。

---

## 七、 實作順序

每一階段先跑最小驗證，通過後才進下一階段。

| Phase | 內容 | 驗證 |
|---|---|---|
| 0 | 決定 §0.3；compose 補 worker、scheduler、flow-server；正式環境 MCP 預設關閉 | 背景工作與排程可執行 |
| 1 | 只改設定：系統語言、TWD、科目表匯入、稅務範本、§0.2 設定、模組隱藏、翻譯覆寫檔與其測試 | 新站台開一張銷貨發票，稅額入 2281；不可扣抵進項稅額入費用 |
| 2 | 合規資料模型：Sales Invoice 欄位、統編驗證、進項憑證子表、扣抵代號、Accounting Period 鎖帳、民國年 helper、大寫金額、列印格式、稽核報告、401 摘要與媒體檔 | 以一期測試資料產出 401 媒體檔，記帳士比對無誤 |
| 3 | 電子發票：單一加值中心、開立／作廢／折讓／折讓作廢、冪等重試、期限追蹤、空白字軌、平台對帳 | 加值中心測試環境完整跑過各訊息；已申報期間無法作廢 |
| 4 | 遷移與銀行：Big5 轉碼、鼎新固定對照範本、開帳流程、網銀 CSV 正規化與對帳規則 | 以一份真實鼎新匯出檔完成開帳並借貸平衡 |
| 5 | AI：Flow Agent、唯讀工具、`create_draft`、圖片辨識進項 | 以非白名單 DocType 或 `docstatus=1` 呼叫 `create_draft` 被拒 |
| 6 | LINE：Webhook、綁定、查詢、建草稿、簽核卡片、推播 | 重送同一事件不重複處理；群組未 @ 不觸發 |
| 7 | 記帳士：唯讀角色、User Permission、工作台 | 記帳士帳號無法存取未受任公司，也無法寫入 |

---

## 附錄：查核依據

**上游原始碼（`_upstream/`）**
- Flow 與 MCP：`frappe/frappe/flow/`、`frappe/frappe/mcp/`、`frappe/hooks.md`（`flow_agents`／`flow_tools`／`flow_triggers`）
- 語言：`frappe/frappe/geo/languages.csv`、`frappe/frappe/translate.py`（翻譯合併順序）
- 科目表：`erpnext/.../chart_of_accounts/verified/tw_chart_of_accounts.json`；稅務範本：`erpnext/.../setup_wizard/data/country_wise_tax.json`
- 編碼：`frappe/frappe/core/doctype/file/file.py`（`FILE_ENCODING_OPTIONS`）
- 大寫金額：`frappe/frappe/utils/data.py`（`in_words` 呼叫 `num2words`）

**法規與公告**
- [財政部賦稅署：自 114 年 1 月 1 日起依時限據實傳輸存證](https://www.dot.gov.tw/singlehtml/ch26?cntId=92588e5cc8a344c4ac560de582214ea0)
- [臺北國稅局：電子發票存證時限](https://www.ntbt.gov.tw/singlehtml/41ae3594197f4f69b47753ce08188516?cntId=758bda8f8e6944a4ad3e9158172d1349)
- [財政部稅務問答：銷貨退回與統一發票使用辦法第 20 條](https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-q-and-a/national/profit-seeking-enterprise-income-tax/operating-income-calculation/DrV2Gm2)
- [營業稅申報媒體作業規定](https://law-out.mof.gov.tw/LawContent.aspx?id=GL009478)
- [財政部電子發票 MIG 文件](https://www.einvoice.nat.gov.tw/static/ptl/ein_upload/download/9.pdf)
- [營利事業所得稅查核準則](https://law-out.mof.gov.tw/LawContent.aspx?id=FL006027)

**尚未查證（實作前需確認）**
- 逾期上傳裁罰級距「3,000／9,000／15,000 元」（僅查到「部分未據實」級距 2,000／4,000／15,000 元）。
- 媒體申報檔格式代號與欄位長度（需取得賦稅署格式說明原文）。
- 進項延後扣抵年限（Orrerian 稱 10 年，引用施行細則第 29 條）。
- `F0701` 註銷與更正在所選加值中心的支援方式。
- 變更存貨計價方法是否需事先核准。
