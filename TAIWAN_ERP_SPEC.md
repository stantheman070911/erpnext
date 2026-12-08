# 台灣精簡 AI ERP 產品規格書（Draft）

> **定位：** 以 ERPNext v16 為依賴的台灣中小企業 ERP，灘頭堡為雙北供應餐廳的生鮮食材批發商。在地合規（電子發票、課稅別分開開立、繁體中文介面、記帳士唯讀帳號）是基本門檻；差異化在 LINE 叫貨與紙本出單：餐廳照常在 LINE 叫貨，倉管與司機只拿紙本，只有內勤登入 ERP。
> **架構原則：** 依序設定上游既有功能、在 `erpnext_tw` 補台灣缺口、再加上 LINE 叫貨。AI 只判讀叫貨訊息；訂單草稿（Draft）由伺服器程式寫入，提交由人執行。
> **文件優先序：** `AGENTS.md` ＞ 本規格 ＞ 外部參考（含 Orrerian 部落格）。
> **上游基準：** Frappe 16.63.1／ERPNext 16.62.0（`_upstream/`）。

---

## 〇、範圍、上游原則與開工決策

### 0.1 上游原則
- ERPNext／Frappe 以上游原版套件安裝為依賴；`_upstream/` 為唯讀參考；客製全部放在 `erpnext_tw/`。
- 擴充手段優先序：系統設定 → `Custom Field`／`Property Setter` → hooks／patch → 新 DocType（確有需要時）。
- 每項功能先查上游；上游已有者以設定完成。

### 0.2 上游內建功能（設定即可）
| 需求 | 上游功能 |
|---|---|
| `(供應商, 發票號碼)` 重複登錄阻擋 | Accounts Settings `check_supplier_invoice_uniqueness`（同會計年度內檢查 `bill_no`） |
| 可配置容許公差（秤重出貨實重超過訂單量，§3.6） | `over_delivery_receipt_allowance`、`over_billing_allowance`、`over_picking_allowance` ＋ 可超收角色 |
| 揀貨 | Pick List |
| 已接單未出貨／已出貨未開票／已開票未收款 | Sales Order Analysis、Delivered Items To Be Billed、Accounts Receivable |
| 採購三單比對、進貨未開票 | Purchase Order Analysis、Received Items To Be Billed |
| 毛利依品項／客戶／業務 | Gross Profit 報表（Group By Item Code／Customer／Sales Person） |
| 應收應付帳齡（依到期日） | Accounts Receivable／Payable（ageing based on Due Date） |
| 月結對帳單 | Process Statement Of Accounts |
| 多單位換算（含台斤，§3.6）、盤點、借出 | UOM Conversion、Stock Reconciliation、Stock Entry（調撥至借出倉） |
| 申報後鎖帳 | Accounting Period ＋ `closed_documents`（鎖定期間內禁止建立或取消過帳；`exempted_role` 設例外角色） |
| 開帳 | Opening Invoice Creation Tool、Stock Reconciliation、Journal Entry |
| 一次性品項報價 | Quotation Item 的 `item_code` 選填；Supplier Quotation／RFQ、Sales Order、Delivery Note 須填，成交時建立正式品項 |
| 到期提醒 | Notification（`Days Before`／`Days After`／`Value Change`） |
| REST API、Webhook、Report Builder、全域搜尋、確定性 GL／SLE、跨年度報表 | 原生 |
| 變更稽核軌跡 | Version（欄位異動，DocType 須開啟 `track_changes`）、Audit Trail、Access Log |
| 隱藏模組 | Module Profile、Block Module、Workspace |

### 0.3 開工決策
| # | 問題 | 決定 |
|---|---|---|
| a | 多租戶：一客戶一站台，或一站台多公司？ | **一客戶一站台**（同一 bench 多站台）。Item、Item Price、Price List 無 Company 欄位；Customer、Supplier 只有標示內部往來的 `represents_company`，不表示資料歸屬；User Permission 無法隔離；各類 Settings、模型金鑰、LINE channel 皆為全站共用。Frappe 依請求的主機名稱決定站台，隔離不需程式；客戶退租時的完整匯出即單一站台備份。 |
| b | 電子發票通道：哪一家加值中心？ | **綠界 ECPay**；光貿 Amego 為備選。簽約前以一天沙箱試作定案：免稅發票帶買受人統編開立、作廢、折讓、查詢；並取得書面確認：空白字軌代上傳的授權流程、B2B 存證費用、買受人通知與證明聯交付方式。串接方式與字軌處理見 §3.4。 |
| c | 存貨計價：移動平均或先進先出？ | **生鮮建為庫存品項，計價採移動平均**，於首筆庫存交易前由 `setup_company` 設定 Company `valuation_method`（§3.3；首筆庫存交易後不可更改；品項層級只能由先進先出轉成移動平均，無法反向）。所得稅法第 44 條、營利事業所得稅查核準則第 51 條允許；同種類存貨於同一會計年度須採同一方法；ERPNext 無按月加權平均。Pick List 與 Stock Reconciliation 只處理庫存品項，因此生鮮不設為非庫存品項。`allow_negative_stock` 維持預設 0；種子客戶確無法在出貨單提交前登錄進貨時，才逐品項開啟。導入前與記帳士確認年底存貨數字的計價方式。 |
| d | 種子客戶是否屬食品安全衛生管理法第 9 條公告須建立追溯追蹤系統者？ | **只向國內供應商進貨、轉售未加工生鮮者不屬公告範圍，不建置任何追溯功能。** 公告（衛授食字第 1131300891 號，2024-04-25）的生鮮相關類別只涵蓋輸入業者，或具工廠登記並適用食品安全管制系統準則的製造加工業者；第 24 款另需資本額 3,000 萬元。第 9 條第 1 項的來源文件保存，以原生進貨單據與供應商主檔滿足。向種子客戶確認三點：是否為任何食品的報關進口人（水產、肉類加工品、蔬果、殼蛋、黃豆／玉米／麥類）；是否具工廠登記從事截切、分裝、醃漬等加工且資本額達 3,000 萬元；是否曾被衛生局要求上傳「非追不可」。任一為是時，依 §6.1 建置。 |
| e | LINE 叫貨與電子發票的建置先後？ | **電子發票先上線。** 主檔遷移完成後，以雙月申報期首日為切換點，期間訂單由內勤手動建立。LINE 判讀以匯出對話離線重播，與上線準備並行；Webhook 於電子發票上線且重播通過後才對外啟用（§2.4）。加值中心簽約、財政部授權與字軌登錄於第一天啟動：同一字軌區間不得同時設定於兩套發票系統，切換為一次性。 |

### 0.4 開發環境前置
- `compose.yaml` 除 `bench serve` 外另啟動 background worker、scheduler 與 socketio：`frappe.enqueue`、LINE Webhook 處理與電子發票上傳重試皆依賴這些服務。
- `docker/dev-entrypoint.sh` 每次啟動執行 `bench compile-po-to-mo --locale zh_TW`，編譯全部 app 的 zh_TW 翻譯檔（未變更者略過），再執行 `bench --site <site> clear-cache`：合併後的翻譯快取在 Redis，只重新編譯不會更新。`sites` volume 不含已編譯的 `.mo`：未編譯時 Frappe 與 ERPNext 介面全為英文；`.po` 編譯成 `.mo` 後才生效（§3.2）。
- 測試：`bench --site <site> run-tests --app erpnext_tw`（站台須設 `allow_tests`）。尚未完成設定精靈的站台，由 `before_tests` hook 以上游「Taiwan - Chart of Accounts」執行設定精靈並執行 `setup_company`（`erpnext_tw/tests/fixtures.py`），其餘測試沿用此公司。站台設為綠界測試環境時，另執行 `erpnext_tw/tests/test_ecpay.py` 的測試環境案例（開立、作廢、折讓、回應遺失後重送）。
- 新站台的 `enable_mcp` 預設為 1。MCP 以使用者完整權限開放 delete、update、submit／cancel 等方法，本產品不使用此介面，`after_install` 將 `enable_mcp` 設為 0。

---

## 一、AI 整合

### 1.1 設計原則
- **單一功能**：AI 只用於判讀 LINE 叫貨訊息（§2.2、§2.4），產出訂單草稿。
- **直接呼叫模型**：背景工作將訊息與該客戶的品項及價格送交模型，取得結構化 JSON（品項、數量、單位）。模型不掛載工具，不讀寫資料庫。
- **輸入**：文字、圖片、語音。
- **只寫草稿由程式結構保證**：寫入一律由伺服器程式執行：
  - 只建立 `Sales Order`；
  - 一律以 `docstatus = 0` 建立，與模型輸出無關；
  - 逐行檢查品項代碼屬於該客戶的品項清單；無法比對或語意不明的行標記為待確認，不猜測；
  - 執行完整 `validate()`；
  - 原始訊息附於草稿，供業務審核。

### 1.2 權限邊界
- **唯讀資料**：已過帳單據（`docstatus = 1`）、GL Entry、Stock Ledger Entry、財務報表、帳齡表、系統與權限設定。
- **限由人執行**：影響庫存、應收應付、總帳或發票之單據的 Submit、Cancel、Delete。電子發票的開立、作廢、折讓隨人工提交或取消發票觸發（§3.4）。

---

## 二、LINE 串接

### 2.1 技術與資安
- **單一 Webhook**：`@frappe.whitelist(allow_guest=True)`；驗證 `X-Line-Signature`（HMAC-SHA256）；以 `webhookEventId` 去重；以 `frappe.enqueue` 交由 worker 處理（§0.4）。
- **對話綁定**：每個對話（1:1 或群組）以一次性驗證碼綁定至一個 Customer（餐廳），或綁定至一位 Frappe `User`（業務人員）。未綁定的對話不回應。
- **回覆方式**：`replyToken` 限用一次，須於約 1 分鐘內使用。叫貨確認以 reply 回覆，不計入方案訊息量。push 計入方案訊息量，只用於電子發票上傳失敗通知（§2.3）。
- **群組**：機器人在已綁定客戶的叫貨群組中運作，只回覆叫貨確認，不回答其他問題。

### 2.2 對內：業務轉傳
- 業務將客戶訊息或照片轉傳給機器人 → 訂單草稿（§1.1），回傳摘要與 ERP 連結。

### 2.3 通知
- **電子發票上傳失敗**：即時推播負責人。

### 2.4 對外：餐廳叫貨（灘頭堡場景）
- 餐廳老闆或主廚夜間在既有的叫貨群組或 1:1 對話中，以文字、圖片或語音叫貨，作法不變。叫貨常分多則訊息追加或修改；驗收以完整對話串計（§7）。
- 客戶一律由伺服器依對話綁定決定，忽略模型輸出的客戶。
- 送交模型的只有該客戶的品項與價格（原生 Pricing Rule 或客戶專屬價格表）；程式依 UOM Conversion 換算箱、台斤、包後建立訂單草稿（§1.1）。
- **回覆**：以固定範本產生，內容全部取自已儲存的訂單草稿，並列出待確認的行。
- 草稿建立後，通知該客戶的負責業務審核並提交。揀貨使用原生 Pick List（§3.3 列印格式）。
- **上線條件**：以種子客戶 50 串真實歷史叫貨對話重播，通過驗收（§7），且電子發票已上線（§0.3 e）後才對外啟用。重播資料須含對話中的圖片與語音。

---

## 三、合規與在地化

### 3.1 模組精簡
- **核心模組**：Setup、Accounts、Selling、Buying、Stock，加上 `erpnext_tw` 合規模組。
- **隱藏模組**：未設定時，僅具銷售、庫存、會計、採購角色的使用者可見 23 個模組（含 Manufacturing、CRM、Projects 與 Frappe 的 Build、Studio、Website）。`after_install` 建立 Module Profile「核心模組」，封鎖核心模組與 `ERPNext TW` 以外的全部模組；`User` 的 `validate` hook 將其套用於新使用者，具 System Manager 角色者除外（建立使用者、執行 Data Import 需要其他模組），日後加上 System Manager 角色時移除。在表單新增使用者時角色於儲存後才設定，Role Profile 的角色於 `validate` 帶入，因此不在 `before_insert` 判斷。封鎖模組只隱藏導覽，不改變單據權限。
- **國別模組**（`australia`、`italy`、`south_africa`、`turkey`、`united_arab_emirates`、`united_states`）僅在公司國別相符時生效，維持原狀。

### 3.2 語言與台灣用語
**語言**
- 只啟用 `zh-TW` 與 `en`：`after_install` 停用其他 Language。zh-TW 為預設；英文是使用者可選的語言，也是沒有台灣譯文的字串的顯示語言。瀏覽器要求 zh-CN 的訪客取得系統語言 zh-TW。
- `after_install` 與 `setup_wizard_complete` hook 都將 System Settings 語言設為 zh-TW。設定精靈依瀏覽器預選語言，選英文時會寫回英文。

**上游現況（v16 原始碼查核）**
- Frappe 以語言代碼的連字號判定父語言：zh-TW 先載入 `zh`（簡體）再以 `zh_TW` 覆蓋，zh_TW 缺譯而 zh 有譯的字串顯示簡體。`bench build` 會編譯全部語言的 `.mo`，不編譯 zh 無法防止。
- `bench compile-po-to-mo` 將 placeholder 與原文不符的譯文標為 fuzzy 並略過，效果等同缺譯。
- 在 zh-TW 介面顯示簡體的字串共 148 條：上游 zh_TW 含簡體字 144 條，只有 zh 譯文 4 條（含 placeholder 不符而被略過者）。未翻譯字串（ERPNext 1,586／12,092 條；Frappe 734／8,021 條）zh 也未翻譯，顯示英文。
- 上游 zh_TW 另有約 1,900 條使用中國用語或夾雜英文「Item」，如「Item 組」「採購入庫」「納稅登記號」「財年」。

**術語（以 `msgid` 為準）**
| 英文原文 | 上游現譯 | 台灣用語 |
|---|---|---|
| Item | Item（未翻） | 品項 |
| Item Code | Item 號 | 品號 |
| Item Name | Item 名稱 | 品名 |
| Item Group | Item 組 | 品項群組 |
| Projects | 項目 | 專案 |
| Journal Entry | 日記帳憑證 | 傳票 |
| Purchase Invoice | 採購發票 | 進項發票 |
| Sales Invoice | 銷售發票 | 銷項發票 |
| Delivery Note | 銷售出庫 | 出貨單 |
| Purchase Receipt | 採購入庫 | 進貨單 |
| Purchase Order | 採購訂單 | 採購單 |
| Material Request | 物料需求 | 請購單 |
| Stock Entry | 物料移動 | 庫存異動 |
| Stock Entry Type | 移動類型 | 庫存異動類型 |
| Stock Ledger | 物料憑證 | 庫存明細帳 |
| Stock Balance | 庫存餘額(收發存彙總表) | 庫存餘額 |
| Write Off | 內部銷帳 | 沖銷 |
| Kg | 千克 | 公斤 |
| Serial No | 序列號 | 序號 |
| Account | 帳號 | 會計科目 |
| Payment Entry | 收付款憑證 | 收付款單 |
| Bank Account | 銀行戶頭 | 銀行帳戶 |
| Fiscal Year | 財年 | 會計年度 |
| Tax ID | 納稅登記號 | 統一編號 |
| Tax Category | 稅種 | 課稅類別 |
| Net Total | 淨總計 | 未稅合計 |
| Rounded Total | 圓整後總金額 | 四捨五入後總計 |
| Conversion Factor | 轉換系數 | 換算係數 |
| Valuation Rate | 成本價 | 單位成本 |
| Valuation Method | 成本價計算方法 | 存貨計價方法 |
| Credit Note | 退款 | 銷貨退回／折讓 |
| Debit Note | 扣款 | 進貨退出／折讓 |
| Customer Group／Supplier Group | 客戶組／供應商組 | 客戶群組／供應商群組 |
| Supplier Invoice No／Bill No | 供應商發票號／發票號 | 供應商發票號碼／發票號碼 |
| Process Statement Of Accounts | 客戶對帳單批處理 | 批次產生對帳單 |
| Period Closing Voucher | 期末結帳憑證 | 期末結帳傳票 |

- **保留現譯**：`Check`（勾選，核取方塊欄位類型）；`Cheque`（支票，非美國站台的付款方式）；`Wire Transfer`（電匯，台灣銀行常用語）。
- **一詞多譯**（如 `Margin`）：以 `Property Setter` 修改特定欄位標籤。

**用語替換（套用於全部譯文）**
- 進銷存：物料移動→庫存異動、物料需求→請購單、物料組→品項群組、物料編碼／物料代碼／物料號→品號、物料名稱→品名、銷售出庫→出貨單、送貨單→出貨單、採購入庫／採購收貨單→進貨單、採購收貨→進貨、採購訂單→採購單、銷售發票→銷項發票、發貨→出貨、序列號→序號、批次號→批號、開票→開立發票、往來單位→往來對象、交易方→交易對象、客戶組／供應商組→客戶群組／供應商群組。譯文夾雜的英文「Item」→品項；英文 `msgid` 含 item 時，物料→品項（物料清單、原物料不變；其他「物料」指 materials，台灣同用）。
- 會計：收付款憑證→收付款單、日記帳憑證→傳票、會計憑證→會計分錄、庫存憑證→庫存異動、物料憑證→庫存明細帳、銀行戶頭→銀行帳戶、納稅登記號／稅號→統一編號、財年→會計年度、圓整→四捨五入、系數→係數、批處理→批次處理、賬→帳、審批→簽核。
- 介面（依臺灣在地化社群 L10N TW 詞彙表）：默認→預設、導入→匯入、導出→匯出、字段→欄位、模塊→模組、鏈接→連結、菜單→選單、服務器→伺服器、隊列→佇列、網絡→網路、軟件→軟體、硬件→硬體、禁用→停用、刷新→重新整理、搜索→搜尋、文檔→文件、網關→閘道器、綁定→繫結、插件→外掛程式、運行→執行、視頻→影片、屏幕→螢幕、實時→即時、兼容→相容、集成→整合、分辨率→解析度、信息→資訊、消息→訊息、支持→支援。
- 介面（其他台灣慣用語）：創建→建立、設置→設定、用戶→使用者（用戶端不變）、添加→新增、打印→列印、模板→範本、文本→文字、點擊→點選、激活→啟用、粘貼→貼上、優先級→優先順序、組件→元件、短信→簡訊、複選框→核取方塊、調度程序→排程器、調度→排程、門戶→入口網站、查看→檢視、發送→傳送、聯繫→聯絡、性能→效能、互聯網→網際網路、博客→部落格、視圖→檢視、數據→資料、市場營銷／營銷→行銷、渠道→通路、條形碼→條碼、郵箱→信箱、批量→批次、存儲→儲存。
- 依英文原文判斷：保存→儲存（Save）、登錄→登入（Log in）、註銷／退出登錄→登出（Log out）。台灣的「保存」「登錄」「註銷」另指保留、記錄、作廢（如註銷發票）。
- 不替換：文件（台灣指 document，file 為檔案）、項目（item；project 為專案）、類型、權限、地址（郵寄地址；位址只指網路位址）、代碼、帳號（使用者帳號）、憑證（SSL 憑證等）。

**做法**
1. 覆寫寫在 `erpnext_tw/locale/zh_TW.po`。Frappe 先載入 `zh` 再載入 `zh_TW`，各自依 app 安裝順序合併，後安裝的 app 優先，因此覆寫檔在 zh 已編譯時仍然生效。覆寫檔編譯為 `sites/assets/locale/zh_TW/LC_MESSAGES/erpnext_tw.mo` 後生效（§0.4）。
2. 範圍為全部 Frappe 與 ERPNext 字串，共約 2,050 條覆寫：
   - 含簡體字與只有 zh 譯文者：以 OpenCC `s2twp`（簡轉繁並轉台灣用語）轉換，再修正其誤轉：程式碼→代碼、型別→類型、專案→項目（`msgid` 不含 Project 時）、賬→帳。
   - 其餘譯文：套用上列術語與用語替換，結果與上游不同者寫入。
   - 上游已不使用的 `msgid`（不在 `main.pot`）不寫入；compile 規則略過的譯文（fuzzy、placeholder 不符）視為缺譯。
3. 上游升級後依相同步驟重新產生；測試失敗即表示需要重做。轉換與替換結果未經逐條人工校對，使用者回報的用語直接修改覆寫檔。
4. 測試（`erpnext_tw/tests/test_locale.py`）：
   - 覆寫檔每個 `msgid` 須存在於上游 `main.pot`（上游改字串後，覆寫會靜默失效），且 placeholder 與原文相符（否則 compile 略過該條）。
   - 依 Frappe 的載入順序合併上游 zh、zh_TW 與覆寫檔的原始 `.po`，套用 compile 規則後，所有上游使用中的字串譯文都不含簡體字。判定以中日韓統一表意文字中「GB2312 收錄、Big5 未收錄」者為簡體字。

### 3.3 會計科目、稅務、幣別與格式
- **會計科目表**：與首位合作記帳士確認科目與代碼，確保總帳匯出可匯入事務所軟體；以原生 Chart of Accounts Importer 匯入（自訂 app 無法加入設定精靈的科目表清單）。上游 `tw_chart_of_accounts.json` 不可直接使用：預設應收為 1132 應收票據貼現、預設應付為 2333 長期應付租賃負債，且無預設收入科目；存貨群組下只有 1229 備抵存貨跌價損失，無可用的存貨科目；進項稅額 1281、銷項稅額 2281 未設為 `Tax`。
- **營業稅科目與範本**：銷項稅額 2281、進項稅額 1281 分設科目。範本：
  - 銷項：應稅 5%（Sales Taxes and Charges Template「營業稅 5%」，2281，預設）、免稅（Item Tax Template「免稅」）。種子客戶無外銷，不設零稅率。
  - 進項：可扣抵 5%（Purchase Taxes and Charges Template「營業稅 5%」，1281，預設）。不可扣抵進項以含稅金額登錄、不套用範本，存貨品項的稅額因此併入成本。
  - Item Tax Template「免稅」將 2281 與 1281 的稅率設為 0；未設 Item Tax Template 的品項依範本課 5%。
  - 科目表定案後執行一次 `bench --site <site> execute erpnext_tw.install.setup_company --args '["<公司>"]'`：Company `valuation_method` 設為 Moving Average；1281、2281 設為 `Tax`；建立上述範本。設定精靈與 Chart of Accounts Importer 都會另建 5%「VAT」科目與「Taiwan Tax」範本，`setup_company` 將其刪除。Chart of Accounts Importer 會刪除公司全部科目與 Sales／Purchase Taxes and Charges Template，因此 `setup_company` 在匯入之後執行。設定精靈建立的「Taiwan Tax」Item Tax Template 連結 VAT 科目，會使 Importer 無法刪除該科目，`setup_wizard_complete` hook 將其刪除。匯入檔須有一個 Account Type 為 Tax 的負債群組；否則 Importer 另建「關稅與稅項」群組存放 VAT，`setup_company` 刪除 VAT 後留下空群組，須手動刪除。
  - Accounts Settings `add_taxes_from_item_tax_template` 預設為 1，會依 Item Tax Template 列出的每個科目加稅額列；`after_install` 將其設為 0，含免稅品項的銷貨發票才不會多出 1281 稅額列。
  - 預設範本只在表單中自動帶入；伺服器程式建立的單據（如 LINE 叫貨的 Sales Order 草稿，§1）須自行帶入預設範本。
- **課稅別分開開立**：應稅、零稅率、免稅分別開立發票（統一發票使用辦法第 8 條第 2 項）。
  - 種子客戶銷售生鮮食材。未經加工之生鮮農、林、漁、牧產物（蔬果、肉品、魚介）及稻米、麵粉免徵營業稅（營業稅法第 8 條第 1 項第 19–21 款）；加工品為應稅。
  - 品項課稅別由 Item Tax Template 決定。每張 Sales Invoice 只含一種課稅別：Sales Invoice 的 `validate` hook 拒絕各行 Item Tax Template 不一致者（未設定視為應稅）；出貨單同時含應稅與免稅品項時，依課稅別拆成兩張發票。
  - 種子客戶兼營應稅與免稅，申報 403（§3.5）。
- **新台幣與進位**：
  - 啟用 Currency TWD（站台預設停用）。
  - 單價與存貨計價單價維持 2 位小數（電子發票單價最多 7 位小數）。`currency_precision` 不設為 0：該設定適用全部 Currency 欄位，存貨計價單價也會取整。
  - 發票層級的銷售額與稅額為整數，依營業稅法第 14 條四捨五入至元。稅額：`after_install` 以 Property Setter 將 Sales／Purchase Taxes and Charges 的 `tax_amount` 精度設為 0，每張單據的稅額合計依 `rounding_method` 取整（未稅 50 元得 3 元，49 元得 2 元）。`round_row_wise_tax` 維持 0，稅額以單據合計計算。上游 regional round-off（`get_regional_round_off_accounts`）以 Python `round()` 計算（.5 取偶），不使用。
  - System Settings 的 `rounding_method` 預設為 `Banker's Rounding (legacy)`（.5 取最近偶數，如稅額 2.5 元得 2 元）；`after_install` 將其設為 `Commercial Rounding`（.5 進位）。安裝精靈完成時會寫回 `Banker's Rounding`，因此 `setup_wizard_complete` hook 再設一次。表單以啟動時載入的全域預設值計算，System Settings 儲存時才會同步；`after_install` 無法儲存（尚無時區），因此直接寫入兩者，hook 則儲存 System Settings。
  - 折扣：套用於 Grand Total 的折扣會將含稅總額拆回未稅與稅額，稅額取整後銷售額 + 稅額 ≠ 總計（1,000 元折 50 元得 952.38 + 48）。`after_install` 以 Property Setter 將報價、訂單、出貨、發票與採購單據的 `apply_discount_on` 預設為 Net Total（1,000 元折 50 元得 950 + 48 = 998）。
  - `smallest_currency_fraction_value = 1` 只影響 `rounded_total`。金額精度與數字格式由 System Settings（`currency_precision`、`number_format`）決定；站台未啟用 `use_number_format_from_currency`。
- **中文大寫金額**：電子發票無此需求。確認收據等列印需求後，以 Jinja helper 實作（`num2words` 不支援 `zh`／`zh_TW`，`in_words` 輸出英文）。
- **列印格式**：出貨單（餐廳簽收聯，兼作送貨單）與揀貨單。倉管與司機只拿紙本作業，不登入 ERP。
- **民國年**：系統日期格式維持西元（Frappe 日期格式為固定清單）。民國年以 `to_roc()`／`parse_roc()` 兩個 helper 實作，用於需要民國年的列印格式與網銀 CSV 匯入（§6）。

### 3.4 統一發票與電子發票
**開立時點（營業稅法第 32 條及營業人開立銷售憑證時限表）**
- 買賣業以發貨時為限開立發票；發貨前已收貨款者，於收款時先行開立。
- 每張出貨單於出貨當日開立發票。

**資料模型（延伸 ERPNext 原生單據）**
- **Sales Invoice**：`after_install` 以 Custom Field 加入發票號碼 `einvoice_number` 與上傳狀態 `einvoice_status`（待上傳／已上傳／上傳失敗），皆設 `no_copy` 與 `allow_on_submit`。`no_copy` 只在複製時排除；表單的 Amend 仍會帶入 `no_copy` 欄位，因此 `before_insert` hook 清空兩欄，作廢重開的新單不沿用原發票號碼。課稅別由 Item Tax Template 決定（§3.3）。
- **統編驗證**：Customer 的 `validate` hook 驗證 `tax_id` 的 8 碼格式與檢查碼，空白表示買受人無統編（Sales Invoice 的 `tax_id` 唯讀，由客戶帶入）。檢查碼規則（適用 2023 年 4 月起配發的新統編）：
  - 8 碼依序乘以權數 1、2、1、2、1、2、4、1，各乘積的十位與個位相加後加總；總和可被 5 整除即有效。
  - 第 7 碼為 7 時，乘積 28 的位數和為 10，分別以 1 與 0 計入兩組總和，任一組可被 5 整除即有效。
  - 此規則涵蓋舊規則（可被 10 整除），合法統編皆可通過；誤植者於上傳時由平台退回。
- **作廢重開**：原生 Cancel + Amend；取消時呼叫作廢；`amended_from` 記錄作廢重開關聯，新單取得新發票號碼。
- **銷貨退回**：分別建立 Delivery Note 退貨（入庫）與 Credit Note（沖減應收）。原發票由出貨單開立（`update_stock = 0`），入庫由 Delivery Note 退貨處理。Credit Note 的 `return_against` 指向原發票，折讓帶入原發票號碼與日期。
- **價格折讓**（品質折價、回饋）：Credit Note 使用非庫存品項「銷貨折讓」，可退數量維持不變。

**作廢、更正與折讓（統一發票使用辦法第 20、24 條）**
| 情形 | 法定處理 | 系統行為 |
|---|---|---|
| 開立錯誤（統編、金額等應記載事項錯誤） | 另行開立，原發票作廢（第 24 條）；已申報與未申報期間皆同 | 作廢重開。該期已在 Accounting Period 鎖帳時，由 `exempted_role` 例外角色執行，並將該期標記為需更正申報 |
| 銷貨退回、掉換貨物、折讓，該期未申報 | 收回收執聯與扣抵聯作廢（或以買受人出具的證明單代替），或開立折讓證明單（第 20 條） | 預設開立折讓證明單；未出貨即取消者作廢 |
| 銷貨退回、掉換貨物、折讓，該期已申報 | 開立銷貨退回或折讓證明單（第 20 條） | 只允許折讓 |

**加值中心整合（綠界 ECPay，§0.3 b）**
- 本系統呼叫綠界 B2C 電子發票 API（`/B2CInvoice/`，`erpnext_tw/ecpay.py`）：開立（Issue）、作廢（Invalid）、折讓（Allowance）、作廢折讓（AllowanceInvalid），以及查詢（GetIssue、GetAllowanceList）。訊息格式、平台上傳與買受人通知由綠界負責。
- 設定：`site_config.json` 的 `ecpay_url`、`ecpay_merchant_id`、`ecpay_hash_key`、`ecpay_hash_iv`；未設 `ecpay_merchant_id` 時不上傳。測試環境 `https://einvoice-stage.ecpay.com.tw` 使用綠界公開的測試商店 2000132，開立後直接標為已上傳，不實際上傳財政部。
- B2B 存證發票以開立 API 帶買受人統編（`CustomerIdentifier`）開立；課稅別 `TaxType` 為 `1`（應稅）或 `3`（免稅），每張一種。混合課稅別（`TaxType = 9`）須經核准，本系統不使用。
- 本系統不帶載具、不捐贈，一律 `Print = 1`，須帶買受人地址；證明聯的交付方式（列印或電子郵件）依綠界書面確認。買受人電子郵件或手機須至少一項（取自發票的聯絡人）。提交時不檢查這些欄位：缺少時由綠界拒絕，標為上傳失敗並通知。
- 金額：`vat = 0`（單價未稅）；`SalesAmount` 為含稅整數 `rounded_total`（Sales Invoice 不可勾選 Disable Rounded Total，validate hook 檢查）；`TaxAmount` 帶入帳上整數稅額（綠界接受與其計算相差 1 元內）；各行含稅 `ItemAmount` 依未稅金額比例分攤總額。折讓的 `ItemPrice` 為含稅單價。
- **字軌由客戶取得，綠界不代為取得**：
  - 客戶向國稅局取得字軌配號後，每期將區間登錄至綠界（每組 50 號）並設定啟用，才能開立。
  - 同一區間不得同時設定於其他發票系統（含 POS 與其他加值中心），以免重號；系統切換為一次性。
  - 空白字軌由綠界上傳，須客戶於財政部電子發票整合服務平台授權綠界，並逐區間設定。
- B2B 存證的註銷重開須於發票所屬期別次月 13 日前完成；逾期處理依綠界書面確認。
- 提交 Sales Invoice 時開立；取消時作廢；提交 Credit Note（須有 `return_against`）時開立折讓證明單，取消時作廢該折讓；Credit Note 的 `einvoice_number` 存折讓單號。`on_submit`／`on_cancel` hook 將 `einvoice_status` 設為待上傳並交由背景工作執行；排程每 10 分鐘重送待上傳與上傳失敗者。取消時綠界查無該發票（從未開立）則清空狀態；查到者作廢並記錄其號碼。上傳進行中取消時，作廢工作因同一 job id 未排入：該次上傳只記錄號碼、保留待上傳，由排程作廢。期初發票（`is_opening`，含其 Credit Note，§3.6）為遷移前已開立的應收，不經本系統開立或折讓。Credit Note 須先取消；其作廢折讓完成前即取消原發票時，綠界回覆 5070450（有折讓不可作廢），標為上傳失敗並通知，下次重試完成。
- 冪等：開立的 `RelateNumber` 為單據名稱加建立時間（站台重建或共用測試環境時不重複）；每次開立前先以 GetIssue 查詢，已開立者直接記錄其號碼。折讓 API 無唯一鍵：開立前以 GetAllowanceList 查詢原發票的折讓，有金額相同、未作廢且未被任何 Credit Note 記錄者即採用。作廢與作廢折讓重送時，綠界回覆已作廢過（5070453、2000063）視為完成。
- 上傳失敗即通知負責人（§2.3）：LINE 推播建置前，於開始失敗時寫入 Error Log，並以站內通知（Notification Log）通知單據建立者；之後的重試不重複通知（取消使狀態回到待上傳，作廢再失敗時另行通知）。

**法定時限與罰則（2025-01-01 起）**

| 項目 | 上傳期限 |
|---|---|
| 開立、更正、作廢、折讓證明單（買受人為營業人） | 發生日翌日起 7 日內 |
| 開立、更正、作廢、折讓證明單（買受人為非營業人） | 發生日翌日起 2 日內 |
| 空白未使用字軌號碼（由加值中心上傳） | 次期開始後 10 日內 |

- 期限末日遇假日不順延。作廢與折讓各以其發生日翌日起算。
- 因不可抗力未能依限傳輸者，得於事由消滅後 3 日內申請補傳。
- 罰則（營業稅法第 48 條之 2）：通知限期補正，並得處 1,500 元以上 15,000 元以下罰鍰。裁罰金額參考表：
  - 逾期或全部未據實上傳：第一次 3,000 元、第二次 9,000 元、第三次起每次 15,000 元；
  - 準時上傳但部分未據實：第一次 2,000 元、第二次 4,000 元、第三次起每次 15,000 元；
  - 一年內第三次以上、首次通知後即補正者：1,500 元。
- 減免：首次通知後依限補正，或於通知前自動補正者，免罰（稅務違章案件減免處罰標準第 16 條之 3）。折讓單輔導期已於 2025-06-30 結束。

### 3.5 營業稅申報
- **申報由記帳士辦理**：種子客戶兼營應稅與免稅，申報 403，並依營業稅法第 19 條第 3 項採比例或直接扣抵。記帳士自財政部電子發票整合服務平台下載進銷項媒體申報檔（營業人功能選單 → 查詢與下載 → 媒體申報檔下載），補入紙本憑證、剔除不可扣抵進項後申報。本系統提供記帳士唯讀帳號與匯出（§4）。
- **進項**：以 Purchase Invoice 登錄，重複由原生 `bill_no` 檢查阻擋（§0.2）；`check_supplier_invoice_uniqueness` 預設為 0，`after_install` 將其設為 1。
- **申報期限**：每兩個月一期，於次期開始 15 日內（含第 15 日）申報，無銷售額亦須申報（營業稅法第 35 條）；遇假日順延；逾期依第 49 條加徵滯報金。申報後以 Accounting Period 鎖帳。
- 客戶不經記帳士自行申報 401 時，加入進銷項 `.TXT` 匯出（§6）。

### 3.6 進銷存、收款、遷移與資料保存
- **銷貨單據鏈**：訂單 → 出貨 → 發票 → 收款，原生支援分批出貨。每張出貨單於出貨當日開立發票（§3.4）。待辦清單使用 §0.2 的原生報表。
- **秤重出貨**：生鮮品項依實重出貨。內勤依實重修改出貨單數量後提交，發票依實重開立；實重超過訂單量時適用 §0.2 容許公差。
- **台斤**：`setup_wizard_complete` hook 建立 UOM「台斤」與 UOM Conversion Factor（台斤 → Kg，0.6）；Kg 與 Mass 類別由設定精靈建立，因此不在 `after_install` 建立。庫存單位為 Kg 的品項加入台斤單位時，自動帶入換算係數 0.6；出貨 10 台斤扣庫存 6 公斤。箱、包等換算依品項設定於 Item 的單位表。LINE 叫貨依此換算（§2.4）。
- **每日時價**：以原生 Item Price 維護。
- **收款**：原生 Accounts Receivable 帳齡、Process Statement Of Accounts 月結對帳單、Payment Entry。
- **採購**：三單比對、小公司簡化版「進貨對發票」、預付款扣抵（原生）。廠商匯款帳號異動以 Notification（Value Change）提醒。
- **盤點**：先補漏單；仍查無原因者，以 Stock Reconciliation 認列盤盈虧。
- **成本計價**：移動平均；生鮮為庫存品項（§0.3 c）。
- **食品追溯**：不屬公告範圍，不建置（§0.3 d）。
- **遷移**：
  - 客戶與供應商：自財政部電子發票整合服務平台下載銷項與進項發票（營業人功能選單 → 查詢與下載 → 非即時查詢；XLSX／CSV；每次查詢最長 2 個月；需工商憑證），取名稱與統編建立 Customer 與 Supplier。平台資料不含收付款、庫存與價格，只用於建立客戶與供應商。
  - 品項與價格：取自客戶現有的 Excel，以原生 Data Import 匯入。
  - 編碼：匯入前先轉 UTF-8。Frappe 依序嘗試 `utf-8-sig`、`utf-8`、`windows-1250`、`windows-1252`，清單不含 Big5；Big5 檔會被 `windows-1250` 靜默解成亂碼。
  - 遷移範圍：主檔、開帳試算表、逐張未收未付、期初庫存。歷史交易留在舊系統。
  - 開帳日建議選雙月申報期首日（1/1、3/1、5/1、7/1、9/1、11/1）。
- **資料保存**：帳簿自年度決算後至少保存 10 年，憑證至少保存 5 年（稅捐稽徵機關管理營利事業會計帳簿憑證辦法第 26、27 條）。已過帳單據禁止刪除；客戶退租時提供完整資料匯出。

---

## 四、記帳士端

### 4.1 定位
- 營業稅申報（401／403）與帳簿由客戶委任的記帳士辦理（§3.5）。本系統提供唯讀帳號與匯出，與事務所既有的外帳及營所稅軟體並用。

### 4.2 外部記帳士唯讀帳號
- **計費**：每家客戶免費附贈一組，不計入付費名額。
- **實作**：角色「記帳士（唯讀）」，具 read、report、export、print 權限，可留 Comment。帳號只建在受任客戶的站台。
- **可執行項目（權限僅限於此）**：
  - 查看與匯出銷項／進項明細（含作廢重開關聯、折讓、上傳狀態、附件）、試算表、總帳、傳票、銀行對帳結果、帳齡表、存貨明細；
  - 匯出傳票與總帳 Excel／CSV，供事務所軟體匯入；
  - 留審核備註。
- 單據異動、系統設定、權限與 LINE 規則由客戶端使用者維護。

---

## 五、定位與產品政策

**定位**：合規是基本門檻。Orrerian 同樣以 ERPNext 為基礎，已提供 B2B 電子發票、401 摘要與媒體檔、記帳士唯讀帳號，月費 1,800 元起，合規功能與我們相當。差異化在生鮮食材批發商的 LINE 叫貨與紙本出單：餐廳照常在 LINE 群組叫貨，倉管與司機只拿揀貨單與出貨單，只有內勤登入 ERP。Orrerian 部落格部分內容與原始碼或法規不符（zh-TW 預設停用、「勾選→支票」、作廢／折讓判斷原則、翻譯數量），引用前須查核。

**競品痛點轉化的設計規則**
| 來源痛點 | 我們的規則 | 狀態 |
|---|---|---|
| 鼎新：無原始碼、客製併入維護合約、大改版重寫 | 擴充一律走 Custom Field／Property Setter／hooks／獨立模組 | 原則（§0.1） |
| 鼎新：背代號、EasyFlow 孤兒單、總帳脫節 | 全域搜尋；過帳即產生確定性 GL／SLE | 原生 |
| 鼎新：主管離職鎖死簽核 | 簽核代理人／管理員接管 | 範圍外（§6；Frappe Workflow 無原生代理） |
| 正航：封殺第三方工具、API 昂貴 | 標準 REST API 與 Webhook | 原生 |
| 正航：改報表要另購工具 | Report Builder | 原生 |
| 天心：先建正式料號才能報價 | 報價可用一次性品項 | 原生（§0.2） |
| 資通：防呆過度僵化 | 可配置容許公差與稽核軌跡 | 原生（§0.2） |
| 凌越：前後單據不連動、未年結鎖新年度 | 單據鏈連動、跨年度查詢 | 原生 |

**產品政策（商業規則）**：純雲端、依帳號授權；帳號可升可降；月約；公開支援價格；隨時一鍵匯出完整資料；歷史資料永遠可取回。

**由產品負責人決定**：開源授權、是否允許自架、因本系統造成第 48 條之 2 逾期上傳罰鍰時由我們負擔。

---

## 六、條件項目與範圍外

### 6.1 條件項目（觸發後才建置）
| 項目 | 觸發條件 | 做法 |
|---|---|---|
| 網銀 CSV 匯入 | 收款作業在本系統運作後 | 台灣網銀 CSV 先轉 UTF-8 並解析民國年，再交由原生 Bank Statement Import、Bank Transaction Rule（金額與 regex 規則）與 Bank Reconciliation Tool 處理 |
| 進銷項 `.TXT` 匯出 | 客戶不經記帳士自行申報 401 | 依營業稅電子資料申報繳稅作業要點產出 `統編.TXT`（ASCII，每筆 81 字元）。格式代號：電子發票銷項 `35`、進項 `25`；銷貨退回或折讓 `33`、進貨退出或折讓 `23`；三聯式紙本發票 `31`／`21` |
| 食品追溯 | 客戶為食品安全衛生管理法第 9 條公告類別之輸入業者，或具工廠登記之製造加工業者（第 24 款另需資本額 3,000 萬元）（§0.3 d） | 以批號與來源紀錄追溯，於電子發票品項備註帶入產品追溯系統串接碼，並每月 10 日前上傳「非追不可」 |

### 6.2 範圍外
依 AGENTS.md「拒絕推測性工程」，以下項目待具體客戶需求出現後再設計：
- 電商撥款報表拆帳（蝦皮／momo／SHOPLINE）：灘頭堡客戶不經營電商。
- 詢比議價多格式比價矩陣。
- 客票背書轉付、遠期支票、跳票沖回。
- B2C 電子發票：載具、愛心碼、證明聯列印、對獎。
- 13 週現金流預估匯出。
- 老闆晨報推播。
- 簽核代理人與管理員接管。
- 薪資、多階製造工單。

---

## 七、產品範圍與驗收標準

種子客戶為銷售生鮮食材的批發商：課稅別分開開立、秤重出貨與台斤換算自上線第一天適用（§3.3、§3.6）。

**產品範圍**
1. **LINE 叫貨**：單一 Webhook（簽章驗證、去重）；1:1 或群組對話綁定至 Customer；模型只取得該客戶的品項與價格；程式以 `docstatus = 0` 建立 Sales Order 草稿並標記待確認的行；以 reply 回覆確認；業務審核後提交（§1、§2）。
2. **紙本出單**：原生 Pick List 與餐廳簽收的出貨單列印格式；倉管與司機不登入 ERP（§3.3）。
3. **電子發票**：單一加值中心 API 開立、作廢、折讓與狀態查詢；Sales Invoice 存發票號碼與上傳狀態；Customer 統編檢查碼；依課稅別拆單；重試；上傳失敗才通知（§3.4）。
4. **收款**：原生帳齡、月結對帳單與 Payment Entry（§3.6）。
5. **設定**：系統語言 zh-TW、TWD 與整數稅額（`rounding_method = Commercial Rounding`）、進銷項稅額分設科目與範本、台斤換算、Company `valuation_method = Moving Average`、模組隱藏、`enable_mcp = 0`、全部介面字串的台灣用語覆寫（§3.2）；compose 加入 §0.4 服務。
6. **記帳士**：唯讀角色與匯出（§4）。
7. **遷移**：平台發票資料建立客戶與供應商（含統編）；品項與價格自客戶 Excel 以 Data Import 匯入（§3.6）。

**驗收標準**
| 項目 | 驗收標準 |
|---|---|
| 基礎設定 | 新站台開立應稅銷貨發票，稅額入 2281 且為整數；未稅 50 元的稅額為 3 元（.5 進位） |
| LINE 叫貨 | 重播種子客戶 50 串真實歷史叫貨對話：至少 95% 的行正確或被標記待確認；全部草稿為 `docstatus = 0`；任何客戶都無法取得其他客戶的資料 |
| 電子發票 | 加值中心測試環境跑通開立、作廢、折讓；模擬中斷後重試不產生重複號碼，且上傳失敗通知發出 |
| 收款 | 月結對帳單與客戶自有紀錄一致 |

**首位付費客戶範圍**：上列七項全部。LINE 叫貨通過重播驗收後才對外啟用。基礎設定先於其他項目完成。電子發票先上線，以雙月申報期首日切換；LINE 叫貨的重播與上線準備並行，Webhook 於電子發票上線且重播通過後對外啟用（§0.3 e）。

---

## 附錄：查核依據

**上游原始碼（`_upstream/`）**
- MCP：`frappe/frappe/mcp/`；`frappe/frappe/core/doctype/system_settings/system_settings.json`（`enable_mcp`、`additional_mcp_roles`）
- 語言：`frappe/frappe/geo/languages.csv`、`frappe/frappe/translate.py`（`get_parent_language`、翻譯合併順序、訪客語言判定）、`frappe/frappe/gettext/translate.py`（`_has_valid_placeholders`：compile 略過 placeholder 不符的譯文）、`frappe/frappe/commands/utils.py`（`bench build` 編譯全部語言）
- 科目表：`erpnext/.../chart_of_accounts/verified/tw_chart_of_accounts.json`、`erpnext/.../chart_of_accounts_importer/chart_of_accounts_importer.py`（`unset_existing_data`）；稅務範本：`erpnext/.../setup_wizard/data/country_wise_tax.json`、`erpnext/.../setup_wizard/operations/taxes_setup.py`、`erpnext/erpnext/accounts/doctype/accounts_settings/accounts_settings.py`（`add_taxes_from_item_tax_template`）、`erpnext/erpnext/public/js/controllers/transaction.js`（預設範本帶入）
- 退貨：`erpnext/erpnext/controllers/sales_and_purchase_return.py`；鎖帳：`erpnext/erpnext/accounts/general_ledger.py`（`validate_accounting_period`）
- 精度與進位：`frappe/frappe/model/meta.py`；`frappe/frappe/core/doctype/system_settings/system_settings.json`（`rounding_method`）；`frappe/frappe/desk/page/setup_wizard/setup_wizard.py`（`update_system_settings`）；`erpnext/erpnext/controllers/taxes_and_totals.py`（`rounded_total`）
- 多公司隔離：`erpnext/.../stock/doctype/item/item.json`、`selling/doctype/customer/customer.json`、`buying/doctype/supplier/supplier.json`、`stock/doctype/item_price/item_price.json`、`stock/doctype/price_list/price_list.json`
- 編碼：`frappe/frappe/core/doctype/file/file.py`（`FILE_ENCODING_OPTIONS`）
- 大寫金額：`frappe/frappe/utils/data.py`（`in_words` 呼叫 `num2words`）

**用語來源**
- [臺灣在地化社群 L10N TW 詞彙對照表](https://hackmd.io/@l10n-tw/glossaries)（介面用語）
- [OpenCC](https://github.com/BYVoid/OpenCC) `s2twp` 設定（簡轉繁並轉台灣用語）
- 台灣進銷存單據用語：[ERP 中小企業進銷存選購指南](https://actgsys.com/zh/blog/what-is-erp-sme-guide)（採購單、進貨驗收、出貨）、[iT 邦幫忙：收貨單與進貨單](https://ithelp.ithome.com.tw/articles/10425400)

**法規與公告**
- [營業稅法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340080)（第 8、14、19、32、35、48 條之 2、49 條）
- [統一發票使用辦法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340082)（第 8、20、24 條）
- [營業人開立銷售憑證時限表](https://law.moj.gov.tw/LawClass/LawGetFile.ashx?FileId=0000233502&lan=C)
- [電子發票存證資訊範圍及時限表（113-12-12 公告）](https://www.rootlaw.com.tw/Attach/L-Doc/A040070050041400-1131212-1000-001.pdf)
- [財政部賦稅署：自 114 年 1 月 1 日起依時限據實傳輸存證](https://www.dot.gov.tw/singlehtml/ch26?cntId=92588e5cc8a344c4ac560de582214ea0)
- [臺北國稅局：電子發票存證時限](https://www.ntbt.gov.tw/singlehtml/41ae3594197f4f69b47753ce08188516?cntId=758bda8f8e6944a4ad3e9158172d1349)
- [稅務違章案件裁罰金額或倍數參考表](https://law-out.mof.gov.tw/LawContent.aspx?id=GL009978)
- [稅務違章案件減免處罰標準](https://law-out.mof.gov.tw/LawContent.aspx?id=GL008764)
- [營業稅電子資料申報繳稅作業要點](https://law-out.mof.gov.tw/LawContent.aspx?id=GL009478)
- [北區國稅局：401 與 403 申報書適用對象](https://www.ntbna.gov.tw/singlehtml/9c40f54b54114037913038b959ac0dfb?cntId=ac2ccfcf11db4522b880f8133657845c)
- [財政部稅務問答：銷貨退回與統一發票使用辦法第 20 條](https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-q-and-a/national/profit-seeking-enterprise-income-tax/operating-income-calculation/DrV2Gm2)
- [財政部電子發票整合服務平台](https://www.einvoice.nat.gov.tw/)（發票與媒體申報檔下載）
- [營利事業所得稅查核準則](https://law-out.mof.gov.tw/LawContent.aspx?id=FL006027)
- [稅捐稽徵機關管理營利事業會計帳簿憑證辦法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=G0340010)
- [食品安全衛生管理法](https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=L0040001)；[應建立食品追溯追蹤系統之食品業者（衛授食字第 1131300891 號，2024-04-25）](https://www.fda.gov.tw/tc/newsContent.aspx?cid=3&id=30519)
- 綠界電子發票：[開立與課稅別](https://developers.ecpay.com.tw/7896/)、[字軌與配號設定](https://developers.ecpay.com.tw/7870/)、[空白字軌上傳](https://developers.ecpay.com.tw/64122/)、[B2B 存證註銷重開](https://developers.ecpay.com.tw/?p=49927)
- [LINE Messaging API reference](https://developers.line.biz/en/reference/messaging-api/)；[訊息則數計算（reply 不計入）](https://developers.line.biz/en/tips/2026/05/28/how-to-count-messages/)

**實作前需查證**
- 綠界書面確認：空白字軌代上傳的授權流程與是否預設開啟、B2B 存證費用、買受人通知與證明聯交付方式、逾發票所屬期別次月 13 日的作廢處理。
- LINE 匯出的對話檔是否含圖片與語音；匯出檔只有佔位文字時，重播資料另行收集。
- LINE 台灣方案的 push 免費額度與費用。

---

## 附錄：市場研究

> 以下為 PTT、Mobile01、Dcard、Threads、iThome 與廠商部落格的研究結果，作為背景參考，不屬於規格要求。來源多為廠商自述。

### 一、使用者抱怨

**導入後的服務**
- **維護約中斷後的高價計費**：使用鼎新 20 年的公司停止續約後，提問以每小時 4,800 元起算、最低一小時，帳單一次寄到（[Threads，2025](https://www.threads.com/@digi_lost/post/DOoKGKLiTTU)）。
- **隱藏的維護條款**：另一家廠商以「牌價」而非實際成交價的 20% 計算年維護費，每年接近購置成本的一半（[PTT MIS](https://www.ptt.cc/bbs/MIS/M.1547603533.A.9DB.html)）。
- **每個問題都變成付費客製**：上線後顧問對每個問題都開客製案，光規格就花了一個半月（[PTT MIS](https://www.ptt.cc/bbs/MIS/M.1401442345.A.7F1.html)）。

**導入失敗的原因在人，不在軟體**
- 需求向老闆蒐集，而非倉管人員；員工默默回到 Excel。某食品經銷商的倉儲模組上線後「幾乎沒在用」（[foreverwebs](https://foreverwebs.com/blog/erp-implementation-failure-reasons-2026)）。
- 顧問按時計費，沒結論的會議也要付錢；有買方開始限制顧問到場次數（[Mobile01](https://www.mobile01.com/topicdetail.php?f=651&t=5680014)）。

**離開舊系統同樣痛苦**
- 文中轉鼎新：「能把基本資料轉過來就已經萬幸」（[SoftPick](https://softpick.com.tw/product/winton-acc)）。難處在欄位對照，不在匯出。

**LINE 叫貨與月底對帳**
- LINE 群組訂單經多則訊息修改（「追加一箱」「改成兩箱」「今天不要番茄」），不清楚哪一版才是最終訂單（[OrderFlow Pro](https://line.m2buy.com/blog/goodbye-excel-food-wholesale/)）。
- 配送路線只存在資深司機腦中，司機請假就亂；月底收款要拿 LINE 對話與出貨單交叉核對（[actgsys](https://actgsys.com/zh/blog/food-wholesale-erp-line-ordering-2026)）。

**輕量工具有天花板**
- Ragic 長到 80 張表單仍做不到客戶分級定價，報表與手機版弱（[foreverwebs](https://foreverwebs.com/blog/ragic-review-when-to-switch-custom-system)、[Lark TW](https://lark.irent.com.tw/insights/ragic-review/)）。
- ECOUNT 無法客製（「要問韓國工程師，結果是不能修改」），且沒有 401 申報（[SoftPick](https://softpick.com.tw/product/ecount)）。

**記帳士端**
- 向客戶催收憑證是每月第一個瓶頸，並拖延之後所有工作（[agentai.tw](https://agentai.tw/workflows/bookkeeping-voucher-collection-flow/)）。電子發票資料記帳士可自平台下載，催收集中在紙本憑證與費用用途。

### 二、競品
- **批發商 LINE 叫貨與 AI 轉單**：[OrderUp B2B](https://www.orderupb2b.com/faq)（手寫訂單照片轉單並套用合約價）、[OrderFlow Pro](https://line.m2buy.com/line-order-system/)（自稱約 200 家批發客戶，會標記不清楚的行請人員確認）、[Dinkoko](https://actgsys.com/zh/blog/food-wholesale-erp-line-ordering-2026)、[高偉](https://www.gway.com.tw/blog/article.php?id=81)。
- **記帳事務所 LINE 收憑證與 AI 辨識**：[Buuking](https://aibuuking.com/line-voucher-upload/)、[Laushu](https://laushu.app/features/intake)、[Paqut](https://tw.paqut.net/blog/bookkeeper-client-document-collection/)、[碼海](https://mahitech.co/solutions/receipt-intake/)。
