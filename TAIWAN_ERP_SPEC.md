# 台灣精簡 AI ERP 產品規格書（Draft）

> **定位：** 以 ERPNext v16 為依賴的台灣中小企業 ERP。五項重點：在地合規、AI 自動化、LINE 串接、鼎新／Excel 無痛遷移、記帳士協作。灘頭堡為雙北 B2B 食材批發。
> **架構原則：** 依序設定上游既有功能、在 `erpnext_tw` 補台灣缺口、疊加 AI 與 LINE。AI 只寫入草稿（Draft），由單據驗證與人工把關。
> **文件優先序：** `AGENTS.md` ＞ 本規格 ＞ 外部參考（含 Orrerian 部落格）。
> **上游基準：** Frappe 16.63.1／ERPNext 16.62.0（`_upstream/`）。

---

## 〇、範圍、上游原則與待決事項

### 0.1 上游原則
- ERPNext／Frappe 以上游原版套件安裝為依賴；`_upstream/` 為唯讀參考；客製全部放在 `erpnext_tw/`。
- 擴充手段優先序：系統設定 → `Custom Field`／`Property Setter` → hooks／patch → 新 DocType（確有需要時）。
- 每項功能先查上游；上游已有者以設定完成。

### 0.2 上游內建功能（設定即可）
| 需求 | 上游功能 |
|---|---|
| `(供應商, 發票號碼)` 重複登錄阻擋 | Accounts Settings `check_supplier_invoice_uniqueness`（同會計年度內檢查 `bill_no`） |
| FEFO 批號先到期先出 | Stock Settings 批號挑選依 `Expiry` |
| 可配置容許公差 | `over_delivery_receipt_allowance`、`over_billing_allowance`、`over_picking_allowance` ＋ 可超收角色 |
| 已接單未出貨／已出貨未開票／已開票未收款 | Sales Order Analysis、Delivered Items To Be Billed、Accounts Receivable |
| 採購三單比對、進貨未開票 | Purchase Order Analysis、Received Items To Be Billed |
| 毛利依品項／客戶／業務 | Gross Profit 報表（Group By Item Code／Customer／Sales Person） |
| 應收應付帳齡（依到期日） | Accounts Receivable／Payable（ageing based on Due Date） |
| 月結對帳單 | Process Statement Of Accounts |
| 銀行對帳配對、併付、部分收款、手續費 | Bank Statement Import、Bank Reconciliation Tool、Bank Transaction Rule（金額與 regex 規則）、自動對帳、Payment Entry 扣除項 |
| 到岸成本分攤 | Landed Cost Voucher |
| 多單位換算、盤點、借出 | UOM Conversion、Stock Reconciliation、Stock Entry（調撥至借出倉） |
| 安全存量 | Item Reorder ＋ Stock Settings `auto_indent` |
| 申報後鎖帳 | Accounting Period ＋ `closed_documents`（鎖定期間內禁止建立或取消過帳；`exempted_role` 設例外角色） |
| 開帳 | Opening Invoice Creation Tool、Stock Reconciliation、Journal Entry |
| 一次性品項報價 | Quotation Item 的 `item_code` 選填；Supplier Quotation／RFQ、Sales Order、Delivery Note 須填，成交時建立正式品項 |
| 到期提醒 | Notification（`Days Before`／`Days After`／`Value Change`） |
| REST API、Webhook、Report Builder、全域搜尋、確定性 GL／SLE、跨年度報表 | 原生 |
| 變更稽核軌跡 | Version（欄位異動，DocType 須開啟 `track_changes`）、Audit Trail、Access Log |
| 隱藏模組 | Module Profile、Block Module、Workspace |

### 0.3 待決事項（開工前由產品負責人決定）
| # | 問題 | 建議預設（最小範圍） |
|---|---|---|
| a | 多租戶：一客戶一站台，或一站台多公司？ | **一客戶一站台**。Item、Customer、Supplier、Item Price、Price List 無 Company 欄位，User Permission 無法隔離；各類 Settings、Flow 模型與金鑰、LINE channel 皆為全站共用。一站台多公司僅用於同一負責人的關係企業。 |
| b | 電子發票通道：哪一家加值中心？ | 串接單一加值中心。 |
| c | 種子客戶是否銷售未經加工的生鮮農、林、漁、牧產物或米、麵粉（營業稅法第 8 條免稅）？是否需秤重品項？ | Phase 2 前確認，同時確認秤重改價。有任何免稅銷售即為兼營營業人，適用 403，並納入比例／直接扣抵；全為應稅則只做 401。 |
| d | 存貨計價：移動平均或先進先出？ | 移動平均（所得稅法第 44 條、營利事業所得稅查核準則第 51 條允許；同種類存貨於同一會計年度須採同一方法；ERPNext 無按月加權平均）。導入前與記帳士確認。 |
| e | 種子客戶的品項與規模，是否屬食品安全衛生管理法第 9 條公告須建立追溯追蹤系統者？ | 確認後再開發。適用時以批號與來源紀錄追溯，並於 MIG 明細 `Remark` 帶入產品追溯系統串接碼。 |

### 0.4 開發環境前置
- `compose.yaml` 目前只執行 `bench serve`，需加入 background worker、scheduler、socketio 與 flow-server。`frappe.enqueue`、排程推播、上傳重試、Flow 及其桌面對話皆依賴這些服務。
- `docker/dev-entrypoint.sh` 需編譯翻譯檔（`bench compile-po-to-mo --app erpnext_tw` 或 `bench build`）；`.po` 編譯成 `.mo` 後才生效（§3.2）。
- 新站台的 `enable_mcp` 預設為 1。MCP 以使用者完整權限開放 delete、update、submit／cancel 等方法，與 §1.3「AI 只寫草稿」衝突，因此 `after_install` 將 `enable_mcp` 設為 0。

---

## 一、AI 整合（Frappe Flow）

### 1.1 設計原則
- **以 Frappe Flow 為基礎**：Frappe v16 內建 `frappe/flow`（Agent、Tool、Model、Provider、Trigger、Session、Run、Knowledge Base）。`erpnext_tw` 以 hooks `flow_agents`、`flow_tools`、`flow_triggers` 宣告台灣 ERP Agent 及其工具。
- **工具即權限邊界**：Agent 只能呼叫自身掛載的工具；掛載的工具即其能力上限（白名單見 §1.3）。
- **稽核**：`Flow Run`（`tool_calls`、`input`、`output`、`usage`）記錄 AI 行為，Version 記錄欄位異動。白名單 DocType 須開啟 `track_changes`（Quotation 預設關閉，以 Property Setter 開啟）。
- **圖片／PDF**：使用 Flow Session Attachment。圖片採 Image 模式，由支援影像的模型判讀；模型不支援影像時，以內建 `rapidocr` 擷取文字。PDF 以文字擷取（Inline）。
- **風險**：`frappe-flow==0.1.28` 仍屬早期版本，API 可能變動。自訂程式碼限於 Agent 宣告與 `create_draft`，以降低升級成本。

### 1.2 AI 功能（依優先序）
1. **自然語言查帳與營運問答（唯讀）**：以 `run_report` 查詢原生報表，例如「A 客戶逾期應收多少？」「某品項可用庫存？」「本月哪個品項毛利降最多？」。
2. **訊息與檔案轉單據草稿**：
   - LINE 文字、語音轉文字、照片或 PDF 訂單 → 比對客戶與品項主檔 → 報價單或訂單草稿。
   - 進項發票照片 → 擷取統編、發票號碼、日期、金額、品名 → 預判扣抵代號（§3.5）；品名模糊（餐飲、超商）時詢問用途。
3. **申報前異常解釋**：說明稽核報告（§3.5）的異常與銀行對帳未配對項目。
4. **排錯副駕**：以唯讀工具說明單據卡關原因，例如前置單未過帳、科目未設定。

鼎新匯入採固定欄位對照（§3.6），銀行配對採 Bank Transaction Rule（§0.2）。兩者人工流程穩定後，再評估由 AI 處理任意格式（§6）。

### 1.3 權限邊界
- **有效權限 = 登入使用者權限 ∩ Agent 工具白名單**。Flow 工具以 Session 擁有者身分執行，越權存取由 Frappe 原生權限阻擋。
- **工具白名單**：Flow 內建唯讀工具 `read_records`、`run_report`、`describe`、`find_doctypes`，加上自訂 `create_draft`。
- **只寫草稿由 `create_draft` 本身保證**：Trigger Session 一律自動核准；Public Agent 的訪客對話以自動模式開始；一般 Session 預設為 Auto（由輔助模型判斷核准）。因此限制實作在工具內：
  - 只接受白名單 DocType：`Quotation`、`Sales Order`、`Delivery Note`、`Purchase Order`、`Purchase Receipt`、`Purchase Invoice`；
  - 一律以 `docstatus = 0` 建立，與輸入值無關（以 `docstatus = 1` 新增會觸發過帳）；
  - 執行完整 `validate()`。
- **叫貨 Agent**（§2.4）只掛載 `create_order_draft`，同樣強制 `docstatus = 0`，並以伺服器端綁定的客戶建立訂單。
- **保證範圍限 `erpnext_tw` Agent**：Flow 內建 Assistant 掛載 `create`、`update`、`delete`、`run_action`（submit／cancel）與 `execute`，因此：
  - Assistant 的 `roles` 設為 System Manager（`Agent.sync` 不覆寫 `roles`）；
  - Flow User 角色只授予需使用 `erpnext_tw` Agent 的使用者；Flow User 自建的 Trigger 只能使用其可讀取的 Agent。
- **唯讀資料**：已過帳單據（`docstatus = 1`）、GL Entry、Stock Ledger Entry、財務報表、帳齡表、系統與權限設定。
- **限由人執行**：影響庫存、應收應付、總帳或發票字軌之單據的 Submit、Cancel、Delete；電子發票開立、作廢、折讓的上傳。AI 在這些環節只準備草稿或發出提醒。

---

## 二、LINE 串接

### 2.1 技術與資安
- **單一 Webhook**：`@frappe.whitelist(allow_guest=True)`；驗證 `X-Line-Signature`（HMAC-SHA256）；以 `webhookEventId` 去重；以 `frappe.enqueue` 交由 worker 處理（§0.4）。
- **身分綁定**：以一次性驗證碼將 `line_user_id` 綁定至 Frappe `User`。Webhook 以 Guest 身分執行；背景工作先 `frappe.set_user(綁定使用者)`，再建立 Flow Session，使 Session 擁有者與工具執行身分皆為該使用者。
- **回覆方式**：`replyToken` 限用一次，須於約 1 分鐘內使用。時限內可完成的簡短回覆用 reply；經佇列處理的 Flow 結果（含 §2.4 夜間叫貨）用 push。push 計入方案訊息量，主動推播只用於簽核與關鍵告警。
- **群組**：機器人只在 1:1 對話與內部群組回應；內部群組須 `@機器人` 觸發；含外部客戶或廠商的群組停用。

### 2.2 對內功能
- **一句話查營運（唯讀）**：逾期帳款、未出貨訂單、可用庫存、本月暫估銷貨額。
- **拍照或轉傳建草稿**：
  - 客戶訊息 → 報價單或訂單草稿，回傳摘要與 ERP 連結。
  - 進項發票或報銷照片 → 詢問用途 → 帶扣抵代號的進項草稿。
- **Flex Message 簽核卡片**：`[核准過帳]`／`[退回修改]`／`[在 ERP 開啟]`。「核准過帳」屬人工動作：由主管本人觸發，以其綁定身分與自身權限執行 Submit。postback 須驗證 `source.userId` 為該單據指定核准人的綁定帳號。

### 2.3 推播與預警
- **電子發票上傳到期**：開立、更正、作廢、折讓證明單在期限前 3 天內仍未上傳成功者，每日推播負責人（期限見 §3.4）。
- **已出貨未開票**：出貨當日未開立發票即告警（適用於未經統一發票使用辦法第 15 條之 1 核准彙開者，§3.4）。
- **空白字軌上傳**：次期開始後 10 日內（§3.4）。
- **申報期限**：401／403 於次期開始 15 日內申報，無銷售額亦須申報（§3.5）。
- **庫存**：低於安全存量（原生 Reorder）、即期品（原生 Batch Item Expiry Status）、負庫存。

### 2.4 對外：餐飲叫貨（灘頭堡場景）
- 餐廳老闆或主廚夜間以 1:1 對話傳送文字、圖片或語音叫貨。外部 LINE 帳號綁定至 Customer。
- **叫貨 Agent**：與內部 Agent 分開，只掛載 `create_order_draft` 一個工具，無 `read_records`、`run_report` 等查詢工具。
  - 客戶一律由伺服器依綁定關係決定，忽略模型輸出的客戶。
  - 工具只查詢品項主檔與該客戶的價格（原生 Pricing Rule 或客戶專屬價格表），換算箱／斤／包後建立訂單草稿。
- **執行身分**：專用使用者「LINE 叫貨」，權限僅限讀取品項與價格、建立 Sales Order 草稿，並以 User Permission 限定於該客戶。
- **回覆**：以固定範本產生，內容全部取自已建立的訂單草稿。
- 草稿建立後，通知該客戶的負責業務審核並過帳。揀貨使用原生 Pick List。

---

## 三、合規與在地化

### 3.1 模組精簡
- **核心模組**：Setup、Accounts、Selling、Buying、Stock，加上 `erpnext_tw` 合規模組。
- **隱藏模組**：Quality Management、Maintenance、Telephony、EDI、Portal、Manufacturing、Subcontracting、Projects、Support、CRM 等，以 Module Profile、Block Module 與 Workspace 隱藏。
- **國別模組**（`australia`、`italy`、`south_africa`、`turkey`、`united_arab_emirates`、`united_states`）僅在公司國別相符時生效，維持原狀。

### 3.2 語言與台灣用語
**現況（v16 原始碼查核）**
- `zh-TW` 已啟用（`languages.csv` 與 Language 表皆為 `enabled=1`），站台 System Settings 語言則為空；`after_install` 將其設為 `zh-TW`。
- 未翻譯字串：ERPNext 1,586／12,092 條；Frappe 734／8,021 條。
- 含簡體字（以「GB2312 收錄、Big5 未收錄」的字元判定）：ERPNext 143 條；Frappe 0 條。

**術語修正（以 `msgid` 為準）**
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

- **保留現譯**：`Check`（勾選，核取方塊欄位類型）；`Cheque`（支票，非美國站台的付款方式）；`Wire Transfer`（電匯，台灣銀行常用語）。
- **一詞多譯**（如 `Margin`）：以 `Property Setter` 修改特定欄位標籤。

**做法**
1. 覆寫寫在 `erpnext_tw/locale/zh_TW.po`。Frappe 先載入 `zh` 再載入 `zh-TW`，各自依 app 安裝順序合併，後安裝的 app 優先。覆寫檔編譯為 `sites/assets/locale/zh_TW/LC_MESSAGES/erpnext_tw.mo` 後生效（§0.4）。
2. 處理順序：(a) 上表術語；(b) 含簡體字字串：以 OpenCC `s2twp` 離線產生候選，人工校對後寫入；(c) 灘頭堡流程畫面的未翻譯字串。範圍限可見模組。
3. 測試：覆寫檔每個 `msgid` 須存在於上游（上游改字串後，覆寫會靜默失效）；譯文不含簡體字。
4. 修正同步提交至上游翻譯平台（Crowdin `frappe` 專案），使覆寫檔逐版縮小。

### 3.3 會計科目、稅務、幣別與格式
- **會計科目表**：依經濟部《商業會計項目表》112 年版建立 CSV（含完整 `account_type` 對應），以原生 Chart of Accounts Importer 匯入（自訂 app 無法加入設定精靈的科目表清單）。
  - 上游 `tw_chart_of_accounts.json` 屬舊制：缺少 `Round Off`、`Asset Received But Not Billed`、`Capital Work in Progress`、`Service Received But Not Billed` 等科目類型；進項稅額 1281、銷項稅額 2281 未設為 `Tax`。
  - 科目代碼與首位合作記帳士確認，確保總帳匯出可匯入事務所軟體。
  - 穩定後提交上游，取代舊表。
- **營業稅科目與範本**：進項、銷項分設科目（上游設定精靈只建立單一 5%「VAT」科目，無法產出 401）。範本：
  - 銷項：應稅 5%、零稅率、免稅。
  - 進項：可扣抵 5%；不可扣抵（稅額記入費用科目；存貨品項以 `Valuation and Total` 併入成本）。
- **課稅別分開開立**：應稅、零稅率、免稅分別開立發票（統一發票使用辦法第 8 條第 2 項）。每張 Sales Invoice 只含一種課稅別；品項課稅別由 Item Tax Template 決定，混合時依課稅別拆單。
- **新台幣與進位**：
  - 啟用 Currency TWD（站台預設停用）。
  - 單價至少保留 2 位小數（MIG 單價最多 7 位），以 Property Setter 設定單價欄位精度。
  - 發票層級的銷售額與稅額為整數，依營業稅法第 14 條四捨五入至元。
  - `smallest_currency_fraction_value = 1` 只影響 `rounded_total`。金額精度與數字格式由 System Settings（`currency_precision`、`number_format`）決定；站台未啟用 `use_number_format_from_currency`。
- **中文大寫金額**：電子發票無此需求。確認收據、傳票等列印需求後，以 Jinja helper 實作（`num2words` 不支援 `zh`／`zh_TW`，`in_words` 輸出英文）。
- **列印格式**：收入、支出、轉帳傳票；中文 A4 進銷貨單據。
- **民國年**：系統日期格式維持西元（Frappe 日期格式為固定清單）。民國年以 `to_roc()`／`parse_roc()` 兩個 helper 實作，用於三處：
  - 401／403 期別篩選（如「115 年 07-08 期」）與媒體申報檔的民國年月；
  - 銀行 CSV 等匯入檔的民國年日期解析；
  - 需要民國年的列印格式。

### 3.4 統一發票與電子發票
**開立時點（營業稅法第 32 條及營業人開立銷售憑證時限表）**
- 買賣業以發貨時為限開立發票；發貨前已收貨款者，於收款時先行開立。
- 預設每張出貨單於出貨當日轉開發票，避免漏開。
- 月結彙開僅限依統一發票使用辦法第 15 條之 1 經稽徵機關核准者。公司層級設定標記核准後，才開放彙開。

**資料模型（延伸 ERPNext 原生單據）**
- **Sales Invoice**：以 Custom Field 加入發票號碼、格式代號、課稅別（應稅／零稅率／免稅，每張一種）、上傳狀態（待上傳／已上傳／上傳失敗）、買受人收受狀態。發票號碼與上傳狀態設 `no_copy` 與 `allow_on_submit`。上傳期限依發生日與買受人類型計算。
- **統編驗證**：於 Customer 的 `tax_id` 驗證 8 碼格式與檢查碼（Sales Invoice 的 `tax_id` 唯讀，由客戶帶入）。檢查碼規則（適用 2023 年 4 月起配發的新統編）：
  - 8 碼依序乘以權數 1、2、1、2、1、2、4、1，各乘積的十位與個位相加後加總；總和可被 5 整除即有效。
  - 第 7 碼為 7 時，乘積 28 的位數和為 10，分別以 1 與 0 計入兩組總和，任一組可被 5 整除即有效。
  - 此規則涵蓋舊規則（可被 10 整除），合法統編皆可通過；誤植者於上傳時由平台退回。
- **作廢重開**：原生 Cancel + Amend；`amended_from` 記錄作廢重開關聯，新單取得新發票號碼。
- **銷貨退回**：分別建立 Delivery Note 退貨（入庫）與 Credit Note（沖減應收）。原發票由出貨單開立（`update_stock = 0`），入庫由 Delivery Note 退貨處理。Credit Note 的 `return_against` 指向原發票，G0401 帶入原發票號碼與日期。
- **價格折讓**（品質折價、回饋）：Credit Note 使用非庫存品項「銷貨折讓」，可退數量維持不變。
- **買受人收受**：上傳期限內，確認營業人買受人已收受開立、更正、作廢、折讓之資訊；買受人未設定收受方式者，由賣方通知（統一發票使用辦法第 7 條）。
- **字軌與號碼**：格式為 2 碼英文字軌加 8 碼數字（`[A-Z]{2}\d{8}`）。
  - 加值中心未代為配號時，建立小型 DocType（期別、字軌、起訖號、下一號），確保號碼連續且唯一，並處理換期。
  - 依時序開立（第 8 條）：號碼順序與發票日期順序一致；開出較晚日期的號碼後，禁止回溯開立。
  - 只開當期發票（第 21 條）：字軌須屬發票日期所在的雙月期別。
  - 期末產出空白字軌清單。

**作廢、更正與折讓（統一發票使用辦法第 20、24 條）**
| 情形 | 法定處理 | 系統行為 |
|---|---|---|
| 開立錯誤（統編、金額等應記載事項錯誤） | 另行開立，原發票作廢（第 24 條）；已申報與未申報期間皆同 | 作廢重開。該期已在 Accounting Period 鎖帳時，由 `exempted_role` 例外角色執行，並將該期標記為需更正申報 |
| 銷貨退回、掉換貨物、折讓，該期未申報 | 收回收執聯與扣抵聯作廢（或以買受人出具的證明單代替），或開立折讓證明單（第 20 條） | 預設開立折讓證明單；未出貨即取消者作廢 |
| 銷貨退回、掉換貨物、折讓，該期已申報 | 開立銷貨退回或折讓證明單（第 20 條） | 只允許折讓 |

**加值中心整合（MIG 4.1，單一加值中心）**
- 訊息：`F0401` 開立、`F0501` 作廢、`F0701` 註銷、`G0401` 折讓開立、`G0501` 折讓作廢、`E0402` 空白未使用字軌號碼。更正的傳送方式依所選加值中心規格確認。
- 版本：Turnkey 3.2.1 起僅支援 MIG 4.1；4.1 之前的版本自 2026-01-01 起停止支援。
- 冪等：送出未獲回應時，先查詢平台狀態再重送；失敗由排程重試。
- 每期申報前，比對系統與平台的開立及作廢張數。

**法定時限與罰則（2025-01-01 起）**

| 項目 | 上傳期限 |
|---|---|
| 開立、更正、作廢、折讓證明單（買受人為營業人） | 發生日翌日起 7 日內 |
| 開立、更正、作廢、折讓證明單（買受人為非營業人） | 發生日翌日起 2 日內 |
| 空白未使用字軌號碼（`E0402`） | 次期開始後 10 日內 |

- 期限末日遇假日不順延。作廢與折讓各以其發生日翌日起算。
- 因不可抗力未能依限傳輸者，得於事由消滅後 3 日內申請補傳。
- 罰則（營業稅法第 48 條之 2）：通知限期補正，並得處 1,500 元以上 15,000 元以下罰鍰。裁罰金額參考表：
  - 逾期或全部未據實上傳：第一次 3,000 元、第二次 9,000 元、第三次起每次 15,000 元；
  - 準時上傳但部分未據實：第一次 2,000 元、第二次 4,000 元、第三次起每次 15,000 元；
  - 一年內第三次以上、首次通知後即補正者：1,500 元。
- 減免：首次通知後依限補正，或於通知前自動補正者，免罰（稅務違章案件減免處罰標準第 16 條之 3）。折讓單輔導期已於 2025-06-30 結束。
- 系統逐張計算上傳期限並追蹤狀態，到期前 3 天起每日通知（§2.3）。

### 3.5 進項扣抵與營業稅申報
- **進項憑證子表**：Purchase Invoice 加子表，欄位為格式代號、發票號碼、日期、賣方統編、未稅金額、稅額、扣抵代號、延後扣抵標記。
  - 一張進項單可對應多張不同統編與日期的憑證（如報銷）。
  - 子表以 `(賣方統編, 發票號碼)` 檢查重複（原生 `bill_no` 檢查只涵蓋單頭）。
- **扣抵代號（媒體申報檔欄位）**：`1` 可扣抵進貨及費用、`2` 可扣抵固定資產、`3` 不可扣抵進貨及費用、`4` 不可扣抵固定資產。銷項紀錄此欄留空。
  - 不可扣抵情形（營業稅法第 19 條）：未依規定取得並保存憑證、非供本業及附屬業務使用、交際應酬、酬勞員工個人（尾牙、聚餐、旅遊）、自用乘人小汽車（購置、維修、油資、停車）。
  - 依費用科目預設扣抵代號；油資依車輛區分。
- **員工報銷**：以 Purchase Invoice 處理，員工設為供應商（系統未安裝 HRMS）。
- **申報前稽核**：檢查統編格式、稅額誤差、重複進項、漏設課稅別或扣抵代號；異常歸零後才申報。
- **申報檔（營業稅電子資料申報繳稅作業要點，113-04-12 修正）**：
  - `統編.TXT`：進銷項明細，ASCII，每筆 81 字元。
  - `統編.TET_U`：申報書資料，112 欄，以 `|` 分隔。
  - `統編.T02`：零稅率銷售額清單，每筆 83 字元，有零稅率銷售時產出。
  - `T01`、`T07`、`T08_U` 依適用情形產出。
  - 格式代號：電子發票銷項 `35`、進項 `25`；銷貨退回或折讓 `33`、進貨退出或折讓 `23`；三聯式紙本發票 `31`／`21`。
- **401／403**：專營應稅營業人申報 401；兼營免稅者申報 403，並依營業稅法第 19 條第 3 項採比例或直接扣抵（依待決事項 (c)）。
- **申報期限**：每兩個月一期，於次期開始 15 日內（含第 15 日）申報，無銷售額亦須申報（營業稅法第 35 條）；遇假日順延；逾期依第 49 條加徵滯報金。申報後以 Accounting Period 鎖帳。
- **延後扣抵**：當期未申報的進項可延至次期；再延須敘明理由；扣抵期間以 10 年為限（施行細則第 29 條）。

### 3.6 進銷存、對帳、遷移與資料保存
- **銷貨單據鏈**：報價 → 訂單 → 出貨 → 發票 → 收款，原生支援分批出貨。發票於出貨當日開立，月結彙開限已核准者（§3.4）。三張待辦清單使用 §0.2 的原生報表。
- **採購**：三單比對、小公司簡化版「進貨對發票」、預付款扣抵、到岸成本（原生）。廠商匯款帳號異動以 Notification（Value Change）提醒。
- **盤點**：先補漏單；仍查無原因者，以 Stock Reconciliation 認列盤盈虧。
- **成本計價**：依待決事項 (d)。
- **食品追溯**：依待決事項 (e)。
- **銀行對帳**：台灣網銀 CSV 先轉 UTF-8 並解析民國年，再交由原生 Bank Statement Import 與 Bank Transaction Rule 處理。
- **鼎新／Excel 遷移**：
  - 編碼：匯入前先轉 UTF-8。Frappe 依序嘗試 `utf-8-sig`、`utf-8`、`windows-1250`、`windows-1252`，清單不含 Big5；Big5 檔會被 `windows-1250` 靜默解成亂碼。
  - `COPMA`／`INVMB`／`PURMA` 為已知格式：建立固定欄位對照的 Data Import 範本，由原生 Data Import 驗證。
  - 遷移範圍：主檔、開帳試算表、逐張未收未付、期初庫存。歷史交易留在舊系統。
  - 開帳日建議選雙月申報期首日（1/1、3/1、5/1、7/1、9/1、11/1）。
- **資料保存**：帳簿自年度決算後至少保存 10 年，憑證至少保存 5 年（稅捐稽徵機關管理營利事業會計帳簿憑證辦法第 26、27 條）。已過帳單據禁止刪除；客戶退租時提供完整資料匯出。
- **食品生鮮進階項目**（秤重改價、台斤換算、每日時價）：依待決事項 (c)（§6）。

---

## 四、記帳士端

### 4.1 定位
- Phase 1 提供免費的記帳士協作工作台，與事務所既有的外帳及營所稅軟體並用，作為 B2B2B 獲客與留存管道。

### 4.2 工作台
- **單一客戶檢視**：在各客戶站台以 Workspace 與原生報表呈現月結進度、電子發票健康度（待上傳、失敗、即將逾期、空白字軌）、申報稽核異常數。
- **多客戶總覽**：一客戶一站台架構下的獨立跨站服務，以記帳士在各站台的唯讀帳號經 REST API 讀取上述摘要。記帳士受任兩家以上客戶時建置。
- **進銷項檢視**：進項明細並列品項、原始憑證附件、AI 預判扣抵代號、員工用途備註。
- **交付**：下載申報檔（§3.5）；匯出傳票與總帳 Excel／CSV，供事務所軟體匯入。
- **催件**：標記缺件或疑問時，透過 LINE 提醒客戶內勤。

### 4.3 外部記帳士唯讀帳號
- **計費**：每家客戶免費附贈一組，不計入付費名額。
- **實作**：角色「記帳士（唯讀）」，具 read、report、export、print 權限，可留 Comment。帳號只建在受任客戶的站台；同一站台有多家關係企業時，再以 User Permission 限定受任公司。
- **可執行項目（權限僅限於此）**：
  - 查看與匯出銷項／進項明細（含作廢重開關聯、折讓、上傳狀態、附件）、試算表、總帳、傳票、銀行對帳結果、帳齡表、存貨明細、稽核報告；
  - 下載申報檔；
  - 留審核備註。
- 單據異動、系統設定、權限與 AI／LINE 規則由客戶端使用者維護。

---

## 五、競品痛點轉化的設計規則

| 來源痛點 | 我們的規則 | 狀態 |
|---|---|---|
| 鼎新：無原始碼、客製併入維護合約、大改版重寫 | 擴充一律走 Custom Field／Property Setter／hooks／獨立模組 | 原則（§0.1） |
| 鼎新：背代號、EasyFlow 孤兒單、總帳脫節 | 全域搜尋；過帳即產生確定性 GL／SLE | 原生 |
| 鼎新：主管離職鎖死簽核 | 簽核代理人／管理員接管 | 暫緩（§6；Frappe Workflow 無原生代理） |
| 正航：封殺第三方工具、API 昂貴 | 標準 REST API 與 Webhook；AI 經 Frappe 權限與 `validate()` 寫草稿 | 原生＋§1.3 |
| 正航：改報表要另購工具 | Report Builder 加 AI 唯讀查詢 | 原生＋§1.2 |
| 正航：費用單綁單頭，無法一單多發票 | 進項憑證子表 | 需開發（§3.5） |
| 天心：先建正式料號才能報價 | 報價可用一次性品項 | 原生（§0.2） |
| 資通：防呆過度僵化 | 可配置容許公差與稽核軌跡 | 原生（§0.2） |
| 凌越：前後單據不連動、未年結鎖新年度 | 單據鏈連動、跨年度查詢 | 原生 |

**產品政策（商業規則）**：純雲端、依帳號授權；帳號可升可降；隨時一鍵匯出完整資料；歷史資料永遠可取回。

**Orrerian（直接競品）**：同樣以 ERPNext 為基礎，已提供 B2B 電子發票、401 摘要與媒體檔、記帳士唯讀帳號，月費 1,800 元起，合規功能與我們相當。我們的差異化在 AI、LINE、鼎新遷移與記帳士協作工作台。其部落格部分內容與原始碼或法規不符（zh-TW 預設停用、「勾選→支票」、作廢／折讓判斷原則、翻譯數量），引用前須查核。

---

## 六、暫緩項目（Parking Lot）

依 AGENTS.md「拒絕推測性工程」，以下項目待具體客戶需求出現後再設計：
- 電商撥款報表 AI 拆帳（蝦皮／momo／SHOPLINE）：灘頭堡客戶不經營電商。
- AI 詢比議價多格式比價矩陣。
- 客票背書轉付、遠期支票、跳票沖回。
- B2C 電子發票：載具、愛心碼、證明聯列印、對獎。
- 食品秤重改價、台斤換算、每日時價批量更新：依待決事項 (c)。
- 13 週現金流預估匯出。
- 老闆晨報推播。
- 簽核代理人與管理員接管。
- AI 任意格式匯入與 AI 銀行配對：固定對照與規則流程穩定後再評估。
- 薪資、多階製造工單。

---

## 七、實作順序

每一階段通過最小驗證後，才進入下一階段。

| Phase | 內容 | 驗證 |
|---|---|---|
| 0 | 決定 §0.3；compose 加入 worker、scheduler、socketio、flow-server；entrypoint 編譯翻譯；`after_install` 關閉 MCP | 背景工作與排程可執行；新站台 `enable_mcp = 0` |
| 1 | 設定：系統語言、啟用 TWD 與精度、科目表匯入、稅務範本、§0.2 設定、模組隱藏、翻譯覆寫檔與其測試 | 新站台開一張銷貨發票，稅額入 2281 且為整數；不可扣抵進項稅額入費用 |
| 2 | 合規資料模型：開立時點規則、Sales Invoice 欄位、統編驗證、課稅別拆單、進項憑證子表、扣抵代號、Accounting Period 鎖帳、民國年 helper、列印格式、稽核報告、申報檔（依 (c) 為 401 或 403） | 以一期測試資料產出 `.TXT`、`.TET_U`（與 `.T02`），記帳士比對無誤 |
| 3 | 電子發票：單一加值中心、開立／作廢／註銷／折讓／折讓作廢、空白字軌、冪等重試、期限與收受追蹤、時序檢查、平台對帳 | 加值中心測試環境跑完各訊息；回溯開立被拒；已申報期間退貨只能折讓；錯誤更正須經例外角色 |
| 4 | 遷移與銀行：Big5 轉碼、鼎新固定對照範本、開帳流程、網銀 CSV 正規化與對帳規則 | 以一份真實鼎新匯出檔完成開帳並借貸平衡 |
| 5 | AI：Flow Agent、唯讀工具、`create_draft`、圖片辨識進項、Assistant 角色限縮 | `create_draft` 拒絕非白名單 DocType，且任何輸入都產生 `docstatus = 0`；一般 Flow User 無法使用內建 Assistant |
| 6 | LINE：Webhook、綁定、查詢、建草稿、簽核卡片、推播、叫貨 Agent | 同一事件重送只處理一次；外部群組不回應；非指定核准人的簽核被拒；叫貨訊息無法取得其他客戶的資料或價格 |
| 7 | 記帳士：唯讀角色、站台帳號、跨站總覽 | 記帳士帳號只能讀取受任客戶資料 |

---

## 附錄：查核依據

**上游原始碼（`_upstream/`）**
- Flow：`frappe/frappe/flow/`（`assistant/assistant.py` 內建 Assistant 工具；`lib/session.py` 核准模式；`daemon/callback.py` 工具執行身分與白名單；`lib/trigger.py` 的 `flow_triggers`）；`frappe/hooks.md`（`flow_agents`／`flow_tools`）
- MCP：`frappe/frappe/mcp/`；`frappe/frappe/core/doctype/system_settings/system_settings.json`（`enable_mcp`、`additional_mcp_roles`）
- 語言：`frappe/frappe/geo/languages.csv`、`frappe/frappe/translate.py`（翻譯合併順序）
- 科目表：`erpnext/.../chart_of_accounts/verified/tw_chart_of_accounts.json`；稅務範本：`erpnext/.../setup_wizard/data/country_wise_tax.json`
- 退貨：`erpnext/erpnext/controllers/sales_and_purchase_return.py`；鎖帳：`erpnext/erpnext/accounts/general_ledger.py`（`validate_accounting_period`）
- 精度：`frappe/frappe/model/meta.py`；`erpnext/erpnext/controllers/taxes_and_totals.py`（`rounded_total`）
- 多公司隔離：`erpnext/.../stock/doctype/item/item.json`、`selling/doctype/customer/customer.json`、`buying/doctype/supplier/supplier.json`、`stock/doctype/item_price/item_price.json`、`stock/doctype/price_list/price_list.json`
- 編碼：`frappe/frappe/core/doctype/file/file.py`（`FILE_ENCODING_OPTIONS`）
- 大寫金額：`frappe/frappe/utils/data.py`（`in_words` 呼叫 `num2words`）

**法規與公告**
- [營業稅法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340080)（第 8、14、19、32、35、48 條之 2、49 條）
- [統一發票使用辦法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340082)（第 7、8、15 條之 1、20、21、24 條）
- [營業人開立銷售憑證時限表](https://law.moj.gov.tw/LawClass/LawGetFile.ashx?FileId=0000233502&lan=C)
- [電子發票存證資訊範圍及時限表（113-12-12 公告）](https://www.rootlaw.com.tw/Attach/L-Doc/A040070050041400-1131212-1000-001.pdf)
- [財政部賦稅署：自 114 年 1 月 1 日起依時限據實傳輸存證](https://www.dot.gov.tw/singlehtml/ch26?cntId=92588e5cc8a344c4ac560de582214ea0)
- [臺北國稅局：電子發票存證時限](https://www.ntbt.gov.tw/singlehtml/41ae3594197f4f69b47753ce08188516?cntId=758bda8f8e6944a4ad3e9158172d1349)
- [稅務違章案件裁罰金額或倍數參考表](https://law-out.mof.gov.tw/LawContent.aspx?id=GL009978)
- [稅務違章案件減免處罰標準](https://law-out.mof.gov.tw/LawContent.aspx?id=GL008764)
- [營業稅電子資料申報繳稅作業要點](https://law-out.mof.gov.tw/LawContent.aspx?id=GL009478)
- [北區國稅局：401 與 403 申報書適用對象](https://www.ntbna.gov.tw/singlehtml/9c40f54b54114037913038b959ac0dfb?cntId=ac2ccfcf11db4522b880f8133657845c)
- [財政部稅務問答：銷貨退回與統一發票使用辦法第 20 條](https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-q-and-a/national/profit-seeking-enterprise-income-tax/operating-income-calculation/DrV2Gm2)
- [電子發票 MIG V4.0](https://www.einvoice.nat.gov.tw/static/ptl/ein_upload/download/325.pdf)；[Turnkey 使用說明（MIG 4.1 支援）](https://www.einvoice.nat.gov.tw/static/ptl/ein_upload/download/321.pdf)
- [營利事業所得稅查核準則](https://law-out.mof.gov.tw/LawContent.aspx?id=FL006027)
- [稅捐稽徵機關管理營利事業會計帳簿憑證辦法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340010)
- [食品安全衛生管理法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0040001)
- [LINE Messaging API reference](https://developers.line.biz/en/reference/messaging-api/)

**實作前需查證**
- 財政部關於 MIG 4.1 之前版本停止支援的公告原文。
- 電子發票字軌號碼的配發單位（每本張數）。
- 營業人買受人之電子發票作廢的時間限制。
- 商業會計處理準則修正後，是否有新於 112 年版的《商業會計項目表》。
- LINE reply 訊息在台灣方案是否計入訊息量。

---

## 待審：使用者抱怨與競品研究（To Be Reviewed）

> 以下為 PTT、Mobile01、Dcard、Threads、iThome 與廠商部落格的研究結果，尚未經產品負責人審查，**不屬於本規格的有效內容**。採納之項目再寫入正文。來源中的數字多為廠商自述，引用前須查證。

### 一、§5 尚未涵蓋的抱怨

**導入後的服務**
- **維護約中斷後的高價計費**：使用鼎新 20 年的公司停止續約後，提問以每小時 4,800 元起算、最低一小時，帳單一次寄到（[Threads，2025](https://www.threads.com/@digi_lost/post/DOoKGKLiTTU)）。
- **隱藏的維護條款**：另一家廠商以「牌價」而非實際成交價的 20% 計算年維護費，每年接近購置成本的一半（[PTT MIS](https://www.ptt.cc/bbs/MIS/M.1547603533.A.9DB.html)）。
- **每個問題都變成付費客製**：上線後顧問對每個問題都開客製案，光規格就花了一個半月（[PTT MIS](https://www.ptt.cc/bbs/MIS/M.1401442345.A.7F1.html)）。

**導入失敗的原因在人，不在軟體**
- 需求向老闆蒐集，而非倉管人員；員工默默回到 Excel。某食品經銷商的倉儲模組上線後「幾乎沒在用」（[foreverwebs](https://foreverwebs.com/blog/erp-implementation-failure-reasons-2026)）。
- 顧問按時計費，沒結論的會議也要付錢；有買方開始限制顧問到場次數（[Mobile01](https://www.mobile01.com/topicdetail.php?f=651&t=5680014)）。

**離開舊系統同樣痛苦**
- 文中轉鼎新：「能把基本資料轉過來就已經萬幸」（[SoftPick](https://softpick.com.tw/product/winton-acc)）。難處在欄位對照，不在匯出。

**人工打單是可量測的錯誤來源**
- 某蔬菜批發商：新進打單人員初期錯誤率約 20%，一個月後約 12%，三個月後約 8%（[OrderUp](https://www.orderupb2b.com/post/handwritten-order-to-online-order)）。
- LINE 群組訂單經多則訊息修改（「追加一箱」「改成兩箱」「今天不要番茄」），不清楚哪一版才是最終訂單（[OrderFlow Pro](https://line.m2buy.com/blog/goodbye-excel-food-wholesale/)）。
- 配送路線只存在資深司機腦中，司機請假就亂；月底收款要拿 LINE 對話與出貨單交叉核對（[actgsys](https://actgsys.com/zh/blog/food-wholesale-erp-line-ordering-2026)）。

**輕量工具有天花板**
- Ragic 長到 80 張表單仍做不到客戶分級定價，報表與手機版弱（[foreverwebs](https://foreverwebs.com/blog/ragic-review-when-to-switch-custom-system)、[Lark TW](https://lark.irent.com.tw/insights/ragic-review/)）。
- ECOUNT 無法客製（「要問韓國工程師，結果是不能修改」），且沒有 401 申報（[SoftPick](https://softpick.com.tw/product/ecount)）。

**記帳士端**
- 向客戶催收憑證是每月第一個瓶頸，並拖延之後所有工作。有廠商稱經手 30–40 家客戶者每月耗時 4–6 小時（[agentai.tw](https://agentai.tw/workflows/bookkeeping-voucher-collection-flow/)）。

### 二、影響定位的發現
**「AI ＋ LINE」在 2026 年已不是差異化。** 每一項差異化都已有單點產品：
- **批發商 LINE 叫貨與 AI 轉單**：[OrderUp B2B](https://www.orderupb2b.com/faq)（手寫訂單照片轉單並套用合約價）、[OrderFlow Pro](https://line.m2buy.com/line-order-system/)（自稱約 200 家批發客戶）、[Dinkoko](https://actgsys.com/zh/blog/food-wholesale-erp-line-ordering-2026)、[高偉](https://www.gway.com.tw/blog/article.php?id=81)。
- **記帳事務所 LINE 收憑證與 AI 辨識**：[Buuking](https://aibuuking.com/line-voucher-upload/)、[Laushu](https://laushu.app/features/intake)、[Paqut](https://tw.paqut.net/blog/bookkeeper-client-document-collection/)、[碼海](https://mahitech.co/solutions/receipt-intake/)。

這些都是**片段**：OrderUp 在訂單成立後就停止，Buuking 從收到憑證照片才開始。沒有人涵蓋整條鏈：**LINE 訂單 → 出貨 → 電子發票 → 收款 → 401 → 記帳士**。工具之間的縫隙就是 2016 年那套作法還活著的地方：重複輸入、月底重建、催收憑證。

建議將 §5 的差異化「AI、LINE、鼎新遷移與記帳士協作工作台」改為：**一條相連的資料流，帳務由營業事件自然產生。**

### 三、願景：記帳是營運的副產品
2016 年的作法把會計當成**重建**：事情發生在 LINE、紙本與 Excel，再由人重建進 ERP，月底記帳士再重建一次。2026 年每筆紀錄都可以**在發生當下就結構化**：
- 訂單訊息成為草稿。
- 出貨成為發票，並上傳平台。
- 銀行明細自動配對。
- 401 隨時可出。

月結從重建帳務變成**確認例外**。人只看需要判斷的事：不清楚的訂單行、未配對的收款、上傳失敗。

### 四、把轉換成本降到接近零
| 轉換成本 | 消除方式 |
|---|---|
| **遷移**（最大的顧慮） | **從政府已有的資料開始。** B2B 發票幾乎全為電子發票，財政部電子發票整合服務平台已存有客戶的銷項與進項發票。第一天下載即可重建客戶與供應商（含統編）、品項（取自發票明細）、401 草稿與應收應付輪廓；鼎新／Excel 匯出只用來補缺。*（需確認營業人如何下載自己的發票資料：經平台或經加值中心。）* |
| **再訓練** | 多數員工不必打開 ERP：客戶照舊在 LINE 下單，業務轉傳照片，倉管拿列印的揀貨單，記帳士用唯讀入口。列印格式沿用現行出貨單與中一刀表單。 |
| **客戶與供應商改變作法** | 不必改變：同樣的 LINE 對話、同樣在平台上的發票。OrderUp 與 OrderFlow 的訴求「客戶不用改習慣」是對的，我們做到同樣的事且沒有整合縫隙。 |
| **切換風險與雙系統並行** | **影子模式**：以客戶的真實資料（平台發票、銀行 CSV、LINE 訂單）與現行系統並行，在切換**之前**就產出 401 草稿與應收帳齡。記帳士比對一個申報期，下一期首日切換。價值在切換前就出現。 |
| **記帳士關係** | 記帳士是**推薦**換系統的人。若銷項發票在本系統開立、進項發票從平台拉取，記帳士就不必催憑證，正是 Buuking 與 Laushu 在賣的痛點。免費工作台讓記帳士成為銷售通路。 |
| **怕再被綁住**（Threads 與 PTT 的不滿） | 開源、隨時匯出全部資料、允許自架、月約、公開支援價格。再進一步：**因本系統造成第 48 條之 2 逾期上傳罰鍰者，由我們負擔。** 既有廠商不會跟進，且直接回應 2025 年新的罰則風險。 |

### 五、擬寫入正文的項目
1. **Phase 4**：以「自電子發票平台匯入」作為主要遷移來源，鼎新／Excel 為補充。先確認資料取得方式。
2. **影子模式**：並行一個申報期，由記帳士簽核比對結果。
3. **§5**：將「差異化在 AI、LINE…」改為相連資料流的定位，並列出 OrderUp、OrderFlow、Buuking、Laushu 為單點產品競品。
4. **產品政策**：加入公開支援價格、不採高價綁約維護、逾期上傳罰鍰保證（商業決策，由產品負責人決定）。

**風險**：AI 轉單須優於人工 8–20% 的錯誤率，且對不確定的行應標記而非猜測。OrderFlow Pro 已會標記不清楚的行請人員確認，這是最低標準。
