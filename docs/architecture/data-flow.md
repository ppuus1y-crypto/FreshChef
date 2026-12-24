# FreshChef 資料流與前後端分工

目標：15 分鐘內看懂這個 app 在做什麼、前後端怎麼分、資料怎麼走。內容以 `refactor/architecture-restructure` 分支的實際程式碼為準，每張圖都標出真實檔名與函式。

相關文件：[API 位置對照](api-map.md)、[程式碼地圖](codebase-map.md)、[類別圖](class-diagrams.md)、[系統設計](system-design.md)。

目錄

1. [一句話看懂](#1-一句話看懂)
2. [前後端分離全貌](#2-前後端分離全貌)
3. [前端內部資料流](#3-前端內部資料流)
4. [後端請求生命週期](#4-後端請求生命週期)
5. [核心業務流程](#5-核心業務流程)
6. [資料落地](#6-資料落地)
7. [外部服務邊界](#7-外部服務邊界)
8. [30 秒導讀](#8-30-秒導讀)

---

## 1. 一句話看懂

FreshChef 是「AI 冰箱」：使用者拍照或手動把食材放進虛擬冰箱，系統追蹤效期，依庫存、家人忌口與廚具推薦今天吃什麼，並把一週晚餐的缺料變成採買清單與即時比價。

三張縮圖。

**縮圖 A：用戶價值鏈**

```mermaid
flowchart LR
    A["食材進來<br/>拍照辨識或手動登記"] --> B["管理<br/>庫存與效期提醒"]
    B --> C["吃什麼<br/>今日推薦與一週菜單"]
    C --> D["買什麼<br/>採買清單與比價"]
    D -->|"買回家入庫"| A
```

**縮圖 B：三層分工**

```mermaid
flowchart LR
    U["瀏覽器<br/>TypeScript 畫面與路由"] -->|"HTTP JSON<br/>/api/v1"| S["FastAPI<br/>驗證 規則 交易"]
    S --> P[("PostgreSQL<br/>唯一的事實來源")]
    S -.->|"可選 有開關"| X["外部服務<br/>Gemini 食譜網站 賣場"]
```

**縮圖 C：一次操作的資料走向**

```mermaid
flowchart LR
    E["使用者操作"] --> F["feature module<br/>(frontend/src/*.ts)"]
    F --> G["api.ts<br/>加 Bearer 解信封"]
    G --> H["router + rules<br/>(backend/*.py)"]
    H --> I[("交易 commit")]
    I --> J["{success, data}"]
    J --> F
    F --> K["innerHTML 重繪"]
```

三條記住就好：

- 事實都在 PostgreSQL。前端不保存業務資料，只存登入 token 與少量 UI 暫存。
- 所有 API 路徑都在 `/api/v1`，成功回 `{"success":true,"data":...}`，失敗回 `{"success":false,"error":{"code","message"}}`。
- 外部服務（Gemini、食譜網站、賣場、SMTP）全部可關。關掉時系統退回規則運算，不會壞。

---

## 2. 前後端分離全貌

### 2.1 部署拓樸

```mermaid
flowchart TB
    subgraph Browser["瀏覽器"]
        M["index.html<br/>會員端 member.ts"]
        AD["admin.html<br/>管理端 admin.ts"]
    end
    subgraph Edge["入口層 二選一"]
        NG["nginx :8080<br/>deploy/nginx.conf"]
        VT["Vite dev/preview<br/>frontend/vite.config.ts"]
    end
    subgraph Api["FastAPI backend.main:app :8000"]
        RT["routers 與 rules"]
        MD["media route<br/>/media/avatars"]
    end
    PG[("PostgreSQL")]
    DK[("disk<br/>avatars 與 market cache")]
    EXT["外部服務<br/>見第 7 節"]

    M --> NG
    AD --> NG
    M --> VT
    AD --> VT
    NG -->|"靜態檔 try_files"| NG
    NG -->|"/api /media /docs /openapi.yaml"| RT
    VT -->|"proxy /api /media"| RT
    RT --> PG
    RT --> DK
    MD --> DK
    RT -.-> EXT
```

重點：

- 前端是 Vite 多頁（MPA）：`vite.config.ts` 的 `rollupOptions.input` 有 `member`（`index.html`）與 `admin`（`admin.html`）兩個入口，各自 bundle，登入狀態互不相通。
- 正式環境（`compose.full.yaml`）：`web` 容器是 nginx，只服務靜態檔；`/api/`、`/media/`、`/docs`、`/redoc`、`/openapi.yaml|json` 反向代理到 `api:8000`。nginx 限制 body 8 MiB、`proxy_read_timeout 150s`（要大於 Gemini 辨識的 90 秒），並回傳 CSP `connect-src 'self'`，所以瀏覽器只能打同源。
- 開發環境：`npm run dev` 的 Vite（5173）用 `proxy` 把 `/api`、`/media` 轉到 `127.0.0.1:8000`。
- 跨網域部署（例如前端放 Pages）：build 時設 `VITE_API_ORIGIN`（必須是 HTTPS origin，`api.ts` 啟動時檢查），後端設 `FRESHCHEF_PAGES_ORIGIN`，`backend/main.py` 最後加上 `CORSMiddleware`（只允許 `Authorization`、`Content-Type`，並 expose `X-Request-ID`）。
- API 容器是 `read_only`，需要寫的路徑只有兩個 volume：頭像目錄與賣場價格快取（見第 6 節）。啟動順序：`postgres` healthy → `migrate`（alembic）完成 → `api` healthy → `web`。

### 2.2 誰負責什麼

| 面向 | 前端負責 | 後端負責 | 契約 |
|---|---|---|---|
| 畫面渲染 | 全部。手寫 DOM（`innerHTML` 字串加 `escape()`），沒有框架 | 不產生 HTML | 後端只回 JSON |
| 路由 | `member.ts` 用 `location.hash`（`#4`、`#5/recognize`…）；`admin.ts` 用 `#members` 等 | 不知道頁面 | 前後端無共用路由 |
| 輸入驗證 | 體驗用：`required`、`maxlength`、`minlength=8`、圖片 5 MiB、`api.ts` 檢查路徑格式 | 權威驗證：Pydantic schemas（`*_schemas.py`）、`rules` 檔、DB 約束；違反回 400 `VALIDATION_ERROR` | 前端驗證是重複的，可以繞過，後端不信任 |
| 認證 token | 存 `sessionStorage`，key 為 `freshchef-modern.member.token` 與 `freshchef-modern.admin.token`；`api.ts` 加 `Authorization: Bearer`；401/403 時清 token 並導回登入 | 簽發 HS256 JWT（`backend/security.py` `issue()`）；每次請求再查 `user_sessions` 是否被撤銷 | `POST /auth/login` 回 `{access_token, token_type, expires_in}`，TTL 3600 秒 |
| 角色隔離 | `api(role, path)` 強制：admin 只能打 `/admin/*`，member 不能 | `require("user")` 與 `require("admin")`，JWT 的 `aud` 為 `freshchef-user` 或 `freshchef-admin` | 兩種角色的 token 不能互用 |
| 日期與時區 | 只負責顯示：`toLocaleString('zh-TW',{timeZone:'Asia/Taipei'})`、`dashboard.ts` 用 `Intl.DateTimeFormat('sv-SE')` 取台北日期 | 所有「今天」都是 `today_tw()`（`inventory_rules.py`），效期狀態由後端算 | 日期欄位為 `YYYY-MM-DD`，時間戳為 UTC ISO 加 `Z` |
| i18n | 沒有 i18n 框架，介面文字直接寫在 `.ts`，繁體中文為唯一語言；`titles` 表在 `member.ts` | 錯誤訊息也是繁體中文，錯誤碼（`code`）才是穩定介面 | 前端依 `code`/status 判斷，不解析 `message` |
| 食物比對、同義詞、效期規則 | 幾乎不做。例外：`intake-storage.ts` 從包裝文字抽保存方式、`market_rules.ts` 算價格合計 | `synonyms.py`、`storage_rules.json`、`inventory_rules.py`、`recipe_rules.py` | 前端把結果當資料顯示 |
| 錯誤追蹤 | 顯示 `x-request-id`（`errorText()` 附「請求編號」） | `ObservabilityMiddleware` 為每個請求產生 32 位 hex ID | `X-Request-ID` header |

### 2.3 契約

- 版本與前綴：`/api/v1`。原始契約是 `docs/FreshChef_API_V1.3.5.yaml`（60 支操作），後端以 `/openapi.yaml` 原樣提供；Swagger（`/docs`）用的是 `main.py` 的 `openapi()`，只保留「程式碼真的有實作」的路徑，並併入 `docs/W2_M2_API.yaml`（辨識）與 `docs/W2_PHOTO_INTAKE_API.yaml`（照片入庫）。
- 週菜單草稿相關端點（`/meal-plans/draft|swap|confirm`）、`/shopping/live-prices`、`/shopping/restock` 等是契約之後新增，不在原 60 支裡，細節見 [API 位置對照](api-map.md)。
- 信封：`backend/api/envelope.py` 的 `ok(data)` 與 `message()`；錯誤由 `main.py` 的 exception handlers 統一轉成信封，驗證錯誤是 400 而不是 FastAPI 預設的 422。
- 常見錯誤碼：`VALIDATION_ERROR`(400)、`UNAUTHORIZED`(401)、`FORBIDDEN`(403)、`NOT_FOUND`(404)、`CONFLICT`(409)、`FILE_TOO_LARGE`(413)、`RATE_LIMITED`(429)、`M2_QUOTA_EXCEEDED`(429)、`NO_FEASIBLE_PLAN`/`LOW_BUDGET`(422)、`INTERNAL_ERROR`(500)、`SERVICE_UNAVAILABLE`(503)。
- 前端型別是手寫在各 `.ts`（例如 `api.ts` 的 `User`、`Token`），不是由 OpenAPI 產生，所以改欄位時要手動兩邊對。

---

## 3. 前端內部資料流

### 3.1 資料流

```mermaid
flowchart TB
    H["index.html<br/>script member.ts"] --> MB["member.ts<br/>bootstrap() 與 render()"]
    MB -->|"token 存在"| ME["GET /users/me<br/>取得 user"]
    MB --> HR["location.hash<br/>解析 page 與 sub"]
    HR --> GD{"登入狀態與<br/>公開頁判斷"}
    GD -->|"未登入"| AUTH["authPage()<br/>登入 註冊 忘記密碼"]
    GD -->|"已登入"| FM["feature modules<br/>createXxx(ctx)"]
    FM --> API["api.ts<br/>api(role, path, options)"]
    AUTH --> API
    API -->|"fetch /api/v1"| NET["後端"]
    API <--> SS[("sessionStorage<br/>token 與暫存")]
    FM --> CM["common.ts<br/>el escape toast bindForm"]
    FM --> DOM["root.innerHTML<br/>重繪"]
    API -.->|"401 403"| UN["onUnauthorized<br/>clearSession()"]
    UN --> MB
```

運作要點：

- `member.ts` 的 `ctx: ViewContext` 傳給每個 feature module（`root`、`go`、`toast`、`active`、`bindForm`）。`epoch` 是「世代號」：每次 `render()` 加一，非同步回來時用 `ctx.active(n)` 檢查是否還是同一頁，避免舊請求覆蓋新畫面。
- 路由白名單在 `render()`：`sub` 參數不合法就 `go(3)` 回首頁；未登入只能進 `1`（登入）、`2`（註冊）、`forgot`、`reset`。
- `clearSession()` 呼叫每個 module 的 `reset()` 清記憶體狀態，所以登出後不殘留上一位使用者的資料。
- `admin.ts` 結構相同但獨立：自己的 `epoch`、`go`、`render()`，只用 `role='admin'`。

### 3.2 瀏覽器端儲存

| 位置 | Key | 內容 | 寫入者 |
|---|---|---|---|
| sessionStorage | `freshchef-modern.member.token` | 會員 JWT | `api.ts` `setToken('member', …)` |
| sessionStorage | `freshchef-modern.admin.token` | 管理者 JWT | `api.ts` `setToken('admin', …)` |
| sessionStorage | `freshchef.m6.week` | 週菜單目前選的週一日期 | `meal_plans.ts` |
| sessionStorage | `freshchef-modern.recipe-pending.<userId>.<recipeId>` | 「完成料理」尚未確認的請求（含 `request_id`），重送時沿用以達成冪等；記憶體 `pendingMemory` 為備援 | `recipes.ts` |
| localStorage | `freshchef-ui-theme` | 主題 `sand`、`sage`、`rose` | `common.ts` `initTheme()` |
| 記憶體 | 各 module 內變數 | 列表快取、卡片草稿、`recognizedPhotos`（照片 SHA-256 去重） | 各 module，登出時 `reset()` |

關分頁或關瀏覽器就登出（sessionStorage 的特性），這是刻意的。

### 3.3 前端模組表

| 模組（`frontend/src/`） | 一行職責 | 使用的端點（`/api/v1` 之後） |
|---|---|---|
| `member.ts` | 入口、hash 路由、登入註冊、個人資料、廚具頁 | `/auth/login` `/auth/register` `/auth/forgot-password` `/auth/reset-password` `/auth/logout` `/users/me` `/users/me/password` `/users/me/avatar` `/kitchenware` `/kitchenware/{id}/ownership` |
| `api.ts` | 唯一的 `fetch` 出口：加 token、解信封、統一錯誤、401 處理 | 無（泛用） |
| `common.ts` | `el`、`escape`、`toast`、`bindForm`、`initTheme`、`ViewContext` 型別 | 無 |
| `dashboard.ts` | 首頁總覽：庫存數、即將到期、待採買、本週差額 | `/dashboard` `/family/settings` `/ingredients` |
| `inventory.ts` | 冰箱列表、食材登記與編輯、詳細頁、用完或刪除 | `/ingredients` `/ingredients/{id}` `/ingredients/expiring` `/ingredients/categories` `/ingredients/catalog` `/ingredients/estimate-expiry` `/ingredients/{id}/consume` |
| `recognition.ts` | 拍照或收據上傳（驗大小、勾選傳送同意、SHA-256 去重）並產生候選卡片 | `/ingredients/recognize?mode=` |
| `photo-intake.ts` | 候選卡片確認頁：選分類、重算效期、整批入庫 | `/ingredients/categories?scope=recognition` `/ingredients/estimate-expiry` `/ingredients/photo-intake` |
| `intake-storage.ts` | 從包裝字串抽「常溫、冷藏、冷凍」，排除否定語 | 無 |
| `ingredient-art.ts`、`ingredient-art-map.ts` | 食材名稱對應圖示 | 無 |
| `recipes.ts` | 智慧推薦表單、對話找食譜、結果、食譜詳細、完成料理、料理日記、食譜目錄 | `/recipes/recommendations` `/recipes/chat` `/recipes/{id}` `/recipes/{id}/complete` `/recipes/history` `/recipe-catalog` `/shopping/from-recipe` `/family/members` `/family/settings` `/ingredients` `/kitchenware` |
| `ratings.ts` | 星等元件（事件委派），評分走各頁指定的 PUT 路徑 | `/recipes/{id}/rating` `/recipe-catalog/{id}/rating` `/meal-plans/{id}/days/{day}/rating` |
| `meal_plans.ts` | 一週菜單：預覽、換菜、確認、歷史、一週採買 | `/meal-plans/draft` `/meal-plans/swap` `/meal-plans/confirm` `/meal-plans/preference-preview` `/meal-plans` `/meal-plans/{id}` `/meal-plans/{id}/shopping` |
| `shopping.ts` | 採買清單：新增、勾選、刪除 | `/shopping/items` `/shopping/items/{id}` |
| `shopping_actions.ts` | 已勾選項目入庫（restock）與再次採買 | `/shopping/restock` `/shopping/repurchase` `/ingredients/estimate-expiry` |
| `market.ts`、`market_rules.ts` | 賣場比價頁、即時比價、價格合計（整數分計算） | `/shopping/items` `/shopping/live-prices` |
| `nutrition.ts` | 營養查詢 | `/nutrition` |
| `notifications.ts` | 效期通知中心、標記已讀 | `/notifications` `/notifications/{id}` `/notifications/read-all` |
| `household.ts` | 家庭成員、忌口與過敏、家庭設定 | `/family/members` `/family/members/{id}` `/family/settings` |
| `admin.ts` | 管理端入口：登入、會員、稽核、分類與廚具主檔 | `/admin/login` `/admin/logout` `/admin/members` `/admin/logs` `/admin/categories` `/admin/tools` |
| `admin_prices.ts` | 展示報價維護 | `/admin/price-offers` |
| `admin_status.ts` | 系統運行狀態 | `/admin/system-status` |

模組表的路徑以 `grep` 各檔的 `api(` 呼叫為準，個別頁面若有條件式端點請以程式碼為準。

---

## 4. 後端請求生命週期

### 4.1 Middleware 與 handler 順序

`backend/main.py` 的 `create_app()` 先加 `ResponseSafetyMiddleware`，再加 `ObservabilityMiddleware`，最後（若有設 `FRESHCHEF_PAGES_ORIGIN`）加 `CORSMiddleware`。Starlette 的規則是「後加的在外層」，所以請求依序經過：CORS、Observability、ResponseSafety、router。

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser api.ts
    participant N as nginx
    participant C as CORS 可選
    participant O as ObservabilityMiddleware
    participant S as ResponseSafetyMiddleware
    participant R as Router handler
    participant A as require 與 authorized
    participant D as PostgreSQL

    B->>N: POST /api/v1/... Bearer token
    N->>C: proxy_pass api:8000
    C->>O: 轉交
    O->>O: 產生 request_id 設 CURRENT contextvar
    O->>S: 轉交
    S->>S: 寫入類請求讀完 body 檢查 8 MiB 與 Content-Length
    S->>R: replay body
    R->>R: Pydantic 驗證 body 失敗則 400
    R->>A: Depends require role 解 JWT 驗 iss aud exp role
    A-->>R: Claims 只有 role ident token_hash
    R->>A: with authorized claims
    A->>D: BEGIN 然後 SELECT user FOR UPDATE
    A->>D: 查 user_sessions 未撤銷未過期
    A-->>R: session user active
    R->>R: 呼叫 rules 純函式 判斷與計算
    R->>D: 讀寫 業務表
    R->>D: COMMIT 離開 with 區塊
    R-->>S: ok data 信封
    S-->>O: 補 security headers 與 no-store
    O-->>B: 補 X-Request-ID 記錄 monitor
```

各層做什麼：

| 層 | 檔案 | 做什麼 |
|---|---|---|
| Observability | `backend/observability.py` | 產生 `request_id`、量時間、`Monitor` 計數（單程序）、結構化 JSON log；不記 URL query、body、IP、使用者。最外層 `try` 抓所有未處理例外，回 500 `INTERNAL_ERROR`。`/api/v1/health*` 與 `/admin/system-status` 不計入統計 |
| ResponseSafety | `backend/http_safety.py` | 寫入類 API（POST、PUT、PATCH、DELETE）先把 body 讀進記憶體並限制 8 MiB（與 nginx 一致），再重播給下游；所有回應加 `nosniff`、`X-Frame-Options`、`/api/` 與 `/media/` 加 `Cache-Control: no-store` |
| 驗證依賴 | `backend/security.py` `require(role)` | 只解 JWT（`HS256`，`iss=freshchef-api`，`aud=freshchef-<role>`），角色不符回 403；**不碰資料庫** |
| 授權交易 | `security.authorized(claims)` | 開 `db.transaction()`，`SELECT user … FOR UPDATE` 鎖住該會員那一列，再確認 `token_hash` 對應的 session 沒被撤銷、沒過期；任何一步失敗回 401 |
| Rules | `*_rules.py`、`meal_plan_rules.py`、`recipe_rules.py`… | 不碰 DB 的純函式（效期計算、候選過濾、價格計算），可離線測試 |
| Router | `ingredients.py`、`recipes.py`、`shopping.py`… | 組合：驗證、`authorized` 區塊內讀寫、回 `ok()` |
| Exception handlers | `main.py` | `APIError` → 對應狀態；`RequestValidationError` → 400；`HTTPException` → NOT_FOUND 等；`Exception` → 500 並保留 `X-Request-ID` |

必須知道的兩個設計：

1. `authorized()` 的 `FOR UPDATE` 把同一位會員的所有寫入請求序列化。這是故意的：庫存、採買、計畫都不必再自己處理同會員的競爭條件，代價是同一會員的請求在 DB 層排隊。
2. 外部 I/O（Gemini、賣場爬取）一律在 `authorized` 區塊之外進行。例如 `recognition.py` 先 `within_quota` 單獨提交配額，才呼叫 Gemini，最後 `save_food_evidence` 再開新的 `authorized`；`recipes.run()` 在等 LLM 前後各開一次，並在回來後重新篩候選。不然 90 秒的外部呼叫會一直握著會員鎖與連線。

---

## 5. 核心業務流程

### 5a. 註冊登入與 session

```mermaid
sequenceDiagram
    autonumber
    participant UI as member.ts authPage
    participant API as api.ts
    participant AU as backend/auth.py
    participant SE as backend/security.py
    participant DB as PostgreSQL

    UI->>API: api member /auth/register auth false
    API->>AU: POST /api/v1/auth/register
    AU->>DB: INSERT users 與 family_settings
    AU-->>UI: ok user_data 409 若 Email 已存在
    UI->>API: api member /auth/login
    API->>AU: POST /api/v1/auth/login
    AU->>AU: rate request login email 滑動視窗
    AU->>DB: SELECT users FOR UPDATE
    AU->>AU: check_hash 帳號不存在也比對 DUMMY_HASH
    AU->>SE: issue session user id
    SE->>DB: INSERT user_sessions 只存 sha256 token_hash
    AU-->>API: access_token 3600 秒
    API->>API: setToken sessionStorage
    UI->>API: GET /users/me 取得 user 後 go 3
```

- 密碼用 werkzeug 雜湊。登入不存在的 Email 也會算一次假雜湊，避免用時間差猜帳號。
- token 本身不入庫，只存 `sha256(token)`；登出（`/auth/logout`）把 session 的 `revoked_at` 填上。改密碼與重設密碼（`revoke_all`）撤銷該會員全部 session。
- 忘記密碼：`forgot-password` 先 `smtp_config()`（沒設 SMTP 會直接回錯誤），寫 `password_resets`（15 分鐘），再 `send_reset` 寄信；不論 Email 存不存在都回同一句訊息。
- 管理者走獨立的 `/admin/login`，用 `admins`、`admin_sessions`、`audit()` 寫 `admin_logs`，失敗與被限流都會稽核。限流器是 `app.state.limiter`（程序內滑動視窗，`core/ratelimit.py`），多副本部署時各自計數。
- 前端回應 401/403 時，`api.ts` 在 token 仍是同一個的前提下清除並呼叫 `onUnauthorized`，`member.ts` 的 `clearSession()` 導回登入頁。

### 5b. 拍照辨識入庫

流程分兩段：先辨識（只回候選，不入庫），使用者在確認頁調整後才入庫。

```mermaid
sequenceDiagram
    autonumber
    participant RC as recognition.ts
    participant PI as photo-intake.ts
    participant RE as backend/recognition.py
    participant QU as recognition_quota.py
    participant MH as m2_host.py
    participant GM as Gemini API
    participant RP as recognition_categories.py
    participant IG as backend/ingredients.py
    participant DB as PostgreSQL

    RC->>RC: validateImage 5 MiB 與 勾選 consent
    RC->>RE: POST /ingredients/recognize?mode=food multipart file consent
    RE->>RE: 串流限制 5 MiB 加 64 KiB 單一 file
    RE->>RE: process_food 驗影像格式
    RE->>QU: within_quota 先 commit 預扣
    QU->>DB: advisory lock 讀 gemini_usage 總量與個人量 upsert +1
    QU-->>RE: 超限則 429 M2_QUOTA_EXCEEDED
    RE->>MH: recognize_image 呼叫 service
    MH->>GM: infer prepare_mobile_image 後送圖片 逾時 90 秒
    GM-->>MH: 候選品名 分類 效期 包裝證據
    MH->>MH: TeamRecognition.adapt 比對 food_catalog
    RE->>DB: save_food_evidence 寫 ocr_records
    RE->>RP: project_recognition 投影成五大分類候選
    RE-->>RC: items category_suggestions purchase_date
    RC->>PI: openPhotoIntake 候選卡片
    PI->>IG: POST /ingredients/estimate-expiry 每張卡片重算
    PI->>IG: POST /ingredients/photo-intake 整批確認
    IG->>DB: 同一交易 create_batch 每項 review_pending 為 true
    IG-->>PI: 201 全部成功或全部回滾
```

重點：

- 辨識結果只是「候選」。`recognition.py` 檔頭寫明「外部 AI 僅回候選，絕不自動入庫」。
- 配額先預扣再呼叫，且失敗不退還（逾時的呼叫仍可能計費）。上限 `M2_DAILY_USER_LIMIT`（預設 20）與 `M2_DAILY_GLOBAL_LIMIT`（預設 500），以台北日期計；只有真的會打到 Gemini（有金鑰、有同意）才計數。
- 每張照片需勾選同意；`m2_host.recognize` 用圖片 SHA-256 綁定該次授權，沒同意回 400 `M2_CONSENT_REQUIRED`，沒設金鑰回 503。
- `recognition_categories.project_recognition` 把細分類壓成公開的五類，並產生 `category_suggestions` 給前端的下拉選單。
- `photo_intake` 對每一項呼叫 `create_batch`（與手動新增同一條路），別名食材若庫存已有同名且沒指定效期，會回傳既有批次而不是新增一筆。`review_pending=True` 代表使用者尚未人工複核。
- 前端重複工作：`photoKey()` 對檔案算 SHA-256，同一張照片不重複送。

### 5c. 庫存與效期

```mermaid
flowchart TB
    subgraph Create["新增一批庫存"]
        A1["POST /ingredients<br/>ingredients.py create"] --> A2["create_batch()"]
        A3["POST /ingredients/photo-intake"] --> A2
        A4["POST /shopping/restock"] --> A2
        A2 --> A5["storage_rule(name)<br/>storage_rules.json"]
        A5 --> A6["estimate_values()<br/>suggest_expiry()"]
        A6 --> A7[("ingredients<br/>expiry_source")]
    end
    subgraph Read["讀取與狀態"]
        B1["GET /ingredients<br/>GET /dashboard<br/>GET /ingredients/expiring"] --> B2["expiry_status(stock_status,<br/>expiry_date, today_tw, days)"]
        B2 --> B3["expired expiring ok unknown"]
    end
    subgraph Consume["用完"]
        C1["POST /ingredients/{id}/consume"] --> C2["transition()<br/>depleted 不可回 remaining"]
        C2 --> C3["change_stock_status()"]
        C3 --> C4[("ingredient_usage_logs")]
        C3 --> A7
    end
    A7 --> B1
```

- 手動登記時前端可先呼叫 `POST /ingredients/estimate-expiry` 預覽（`inventory.ts`、`photo-intake.ts`、`shopping_actions.ts` 都會用），這個端點只計算、不寫庫。
- 後端 `create_batch` 的規則：未給購買日用 `today_tw()`；未給保存方式用 `storage_rule(name)` 的預設；未給效期用 `estimate_values` 推算並標 `expiry_source="estimated"`，使用者自己填的標 `label`，推算不出來標 `unknown`。
- `days_value` 依賴把「即將到期」的天數限制為 1、3、5。
- 「用完」只改 `stock_status`（`remaining` → `depleted`）並寫 `ingredient_usage_logs`；刪除是軟刪除（`deleted_at`）。已用完不能再改回有剩餘。
- 庫存「數量」沒有獨立欄位。後端用 `stock_status` 表示有沒有剩；一週菜單需要的數量來自備註裡的「庫存：N 單位」文字（見 5e）。

### 5d. 今日推薦與對話找食譜

```mermaid
flowchart TB
    IN["POST /recipes/recommendations<br/>或 /recipes/chat"] --> SN["snapshot()<br/>庫存 廚具 家人忌口"]
    SN --> EX{"庫存可做的菜夠嗎"}
    EX -->|"不夠且無忌口"| MD["TheMealDB<br/>recipe_sources.py"]
    EX -->|"仍不夠"| WB["Tavily 加 LLM 整理<br/>web_recipes.py"]
    EX -->|"夠"| CF
    MD --> CF["candidates_for()<br/>食譜庫加外部食譜"]
    WB --> CF
    CF --> FL["catalog_recipes()<br/>忌口 過敏 廚具 難度 diet 檢查"]
    FL --> PR["preferences 評價加權<br/>finish() 排序取前 12 或 count 加 5"]
    PR --> LL{"get_llm_client()"}
    LL -->|"Gemini 再 Ollama"| RK["llm_rerank.choose()<br/>LLM 只回 index"]
    LL -->|"未設定 逾時 格式錯"| RU["規則分數排序"]
    RK --> RF["refresh()<br/>重新取憑證與庫存 再篩一次"]
    RU --> RF
    RF --> SV["store_rows()<br/>recommendation 與 recipes"]
    SV --> OUT["回應 reason 由 rule_reason 產生"]
```

關鍵順序（`backend/recipes.py` 與 `llm_rerank.py`）：

1. 程式先挑：`candidates_for` 先用 `catalog_recipes` 過濾（過敏與忌口、廚具、難度、庫存是否足夠、飲食限制如清真或吃素 `diets.py`），再依「偏好、食材、廚具、即期」分組排序（`finish`、`rank_group`）。**過敏與忌口永遠由程式檢查，不交給 LLM。**
2. LLM 只排序：`llm_rerank.choose` 把候選的品名、庫存剩餘天數、偏好送給 LLM，要求只回 `{"picks":[{"index":N}]}`，用 Pydantic 驗證，無效編號丟掉。排序鍵是 `(組別, 偏好分數, LLM 名次, 規則名次)`，所以 LLM 只能影響同組內順序。
3. 理由由程式產生：`rule_reason` 用真實效期、缺料、缺廚具組句，LLM 回的理由一律不用。
4. 失敗退回規則：沒設 LLM、逾時、`LLMError`、格式錯誤都走規則分數。回應的 `ranked_by` 告訴前端這次是 AI 還是規則。
5. 等待 LLM 前後各開一次 `authorized`：回來後用 `fresh` 候選重篩，只保留仍然合格的菜，避免等待期間庫存或忌口被改。
6. `/recipes/chat`：先用 LLM 把話解析成 `Wish`（關鍵字、菜系、飲食限制），LLM 不可用時用 `rule_wish` 關鍵字比對。問「我現在勾了什麼」由 `chat_settings.py` 直接回答，不呼叫 LLM。回覆文字全由程式組成。
7. 外部食譜只送食材名稱或查詢詞，不送任何會員資料。TheMealDB 在有任何忌口時完全不查；網路食譜是繁體中文，與食譜庫走同一套忌口檢查，所以有忌口也能查。網路找到的食譜會 `save_web_recipes` 存進 `recipe_catalog`，下次直接用。
8. 完成料理：`POST /recipes/{id}/complete` 在同一交易內檢查食材（屬於食譜、仍有剩、未過期、無過敏衝突），更新 `stock_status` 並寫 `ingredient_usage_logs` 與 `cooking_history`；以 `request_id` 與內容雜湊做冪等，重送回同一結果，內容不同回 409。

### 5e. 一週菜單

草稿是簽章快照，確認前不寫資料庫。

```mermaid
sequenceDiagram
    autonumber
    participant MP as meal_plans.ts
    participant WK as backend/weekly.py
    participant WS as weekly_stock.py
    participant WP as weekly_prices.py
    participant PR as prices.py
    participant MR as meal_plan_rules.py
    participant LC as llm_client.py
    participant DB as PostgreSQL

    MP->>WK: POST /meal-plans/draft week_start budget people
    WK->>DB: authorized 讀 廚具 忌口 評價 即期食材
    WK->>WS: fridge 讀庫存備註 庫存 N 單位 唯讀
    WK->>WP: price_inputs 若設 M6_MARKET_CACHE 讀磁碟快取
    WP-->>WK: offers 空則 503 PRICE_PENDING
    WK->>PR: 未設快取時 get_offers 讀 price_comparisons
    WK->>MR: build_plan budget people tools restrictions offers
    MR-->>WK: total days purchases 預算不足 422 LOW_BUDGET
    WK->>LC: arrange 請 LLM 排七天順序 失敗用規則
    WK->>WK: preview 以 JWT 金鑰 HMAC 簽名 30 分鐘有效
    WK-->>MP: plan snapshot signature
    MP->>WK: POST /meal-plans/swap snapshot signature day
    WK->>WK: verified 驗簽 驗使用者 驗未過期
    WK->>MR: build_plan swap_day fixed skip 重算該天與採買
    WK-->>MP: 新 snapshot signature
    MP->>WK: POST /meal-plans/confirm snapshot signature
    WK->>WK: verified 並重檢忌口 評價是否變更
    WK->>DB: INSERT weekly_meal_plans 與 weekly_meal_plan_days
    WK->>DB: trim_plan_history 只留最近 30 份
    WK-->>MP: 201 id
```

- 簽章：`weekly.signature()` 用 `JWT_SECRET_KEY` 做 HMAC-SHA256。快照整份回給前端，由前端原樣帶回；後端不存草稿，所以多副本也沒有共享狀態問題。簽章防止前端改價錢或菜色。
- 冪等：`confirm` 以 `draft_signature`（唯一欄位）判斷，重複送出回同一個 `id`。
- 食材「扣庫存」要精確說明：週菜單**不會修改庫存**。`weekly_stock.fridge()` 只讀庫存裡 `expiry_source="label"` 且備註含單獨一行「庫存：500 克」的批次，在 `build_plan` 與 `reprice` 時把這些量先分配給最早到期的菜（`allocate`），減少要採買的量。模組檔頭明寫「Read explicit fridge quantities without changing inventory or shopping records」。真正把食材減掉要靠使用者之後做「完成料理」或手動標記用完。
- 價格快取：設了 `M6_MARKET_CACHE`（compose.full 預設）時，價格來自磁碟快取 `weekly_prices.live_prices()`，這時**不會**讀 `price_comparisons`。快取每個品項一個 `<名稱>.json`，1 小時內視為新鮮，24 小時內仍可用但會觸發背景重抓，超過就不用；背景執行緒最多每 10 分鐘啟動一次，不阻塞請求。啟動時 `M6_WARM_CACHE=1` 會預熱。沒設快取則讀 `price_comparisons`（管理者維護的展示報價）。
- 換菜 `swap` 只換指定那天，已排的其他天用 `fixed` 保持不變，換不出來回 422 `NO_SWAP` 並保留原草稿。
- 菜色來源是 `weekly_catalog.load_catalog`（共用食譜庫），沒有任何一週的菜會呼叫網路搜尋。
- 前端把選的週暫存在 sessionStorage，草稿（含 `snapshot`、`signature`）只存在 `meal_plans.ts` 記憶體的 `plans`。

### 5f. 採買清單與即時比價

```mermaid
flowchart TB
    subgraph List["採買清單"]
        L1["來源 食譜缺料<br/>POST /shopping/from-recipe"] --> M["merge_pending()<br/>同名同單位取最大需求 不累加"]
        L2["來源 週菜單<br/>POST /meal-plans/{id}/shopping"] --> M
        L3["手動 POST /shopping/items<br/>或 /shopping/repurchase"] --> M
        M --> SI[("shopping_items")]
    end
    subgraph Live["即時比價"]
        P1["GET /shopping/live-prices<br/>GET /shopping/items/{id}/live-prices"] --> P2["shopping_actions.limited_compare()"]
        P2 --> P3{"shopping_live.compare_cached()<br/>進程內快取 15 分鐘"}
        P3 -->|"命中"| P6["回傳深拷貝"]
        P3 -->|"未命中"| P4["rate() 每會員每分鐘 20 次"]
        P4 --> P5["compare() 並行爬 5 家<br/>總等待 20 秒"]
        P5 --> P6
    end
    subgraph Stock["買完入庫"]
        R1["POST /shopping/restock"] --> R2["驗證已勾選 名稱未變"]
        R2 --> R3["create_batch(source=shopping_restock)"]
        R3 --> ING[("ingredients")]
        R2 --> R4["刪除該 shopping_items"]
    end
    SI --> R1
    SI --> P1
```

- 清單合併規則（`shopping.merge_pending`）：以 `canonical()` 同義詞正規化名稱，同名同單位的待買項目取「最大需求」，不累加也不改已買項目。這樣重複點「加入採買」不會越加越多。
- 清單**不影響庫存**（`shopping.py` 檔頭）。要入庫必須走 `/shopping/restock`：前端 `shopping_actions.ts` 對已勾選項目先 `estimate-expiry` 取預設效期，使用者確認後送出；後端檢查項目仍為已勾選且名稱沒被改，建立庫存批次並刪掉清單列，同一交易完成。
- 即時比價（`shopping_live.py`）：對全聯、聖德科斯、萬家福、好市多、愛買同時取價（`ThreadPoolExecutor`，整體 `wait` 20 秒；好市多需 Playwright 的 Chromium，搶不到瀏覽器槽位 8 秒就放棄）。結果以 `compare_cached` 在程序內快取 15 分鐘、最多 200 筆。只有真的要爬時才扣限流額度，快取命中不扣，所以重複查詢不會被擋。
- 執行時不持有會員鎖：`live_prices` 先 `authorized` 查出名稱和 `user_id`，離開區塊後才爬網。
- 後端另有公開的 `GET /shopping/prices`，讀的是 `price_comparisons`（管理者維護的展示報價）而不是即時爬取，兩者是不同資料源；目前前端 `market.ts` 走的是 `/shopping/live-prices`。

### 5g. 管理後台報價維護

```mermaid
flowchart LR
    A["admin.html<br/>admin_prices.ts"] -->|"GET /admin/price-offers"| B["prices.py admin_list"]
    A -->|"PUT /admin/price-offers<br/>整批 demo 報價"| C["prices.py admin_replace"]
    C --> D["Pydantic PriceOffersInput<br/>price_schemas.py 驗證全部"]
    D --> E["LOCK TABLE price_comparisons<br/>SHARE ROW EXCLUSIVE"]
    E --> F["讀舊 demo 資料"]
    F --> G["DELETE source_type=demo<br/>INSERT 新資料"]
    G --> H["audit() 寫 admin_logs<br/>replacement_detail 差異"]
    H --> I[("PostgreSQL 單一交易 commit")]
    J["scripts/import_verified_prices.py"] -.->|"verified 來源 離線匯入"| I
    B --> K["會員端 GET /shopping/prices<br/>公開 讀同一張表"]
```

- 管理者只能整批取代 `source_type="demo"` 的列；`verified` 來源由 `scripts/import_verified_prices.py` 離線匯入，後台唯讀。
- `LOCK TABLE ... SHARE ROW EXCLUSIVE` 讓一般 SELECT 照常、寫入互斥；驗證在取鎖前做完。唯一鍵衝突回 400 `報價重複`，交易整個回滾，連稽核都不會部分寫入。
- 管理端其他頁：會員（唯讀）、稽核紀錄（最近 500 筆，查詢本身也會被稽核）、食材分類與廚具主檔（新增、改名、停用，不物理刪除）、系統狀態（`ops.py`，讀 `Monitor.snapshot()`、資料庫探測、外部服務最近結果）。

### 5h. 通知產生

通知不是背景推播，而是「讀取時產生」。

```mermaid
flowchart TB
    A["notifications.ts<br/>GET /notifications?days=3"] --> B["authorized 鎖會員"]
    B --> C["查 ingredients<br/>remaining 且有 expiry 且 <= 今天加 days"]
    C --> D["notification_type()<br/>expired 或 expiring"]
    D --> E["INSERT notifications<br/>ON CONFLICT DO NOTHING"]
    E --> F["JOIN ingredients<br/>只留 expiry_date 與 type 仍吻合者"]
    F --> G["回傳列表"]
    G --> H["PATCH /notifications/{id}<br/>POST /notifications/read-all"]
    H --> I[("notifications.read")]
    E --> I
```

- 唯一鍵 `(user_id, ingredient_id, type, expiry_date)` 去重，所以重複查詢不會增加通知，也不會重置已讀。
- 舊通知留在資料庫，但顯示時要求通知的效期與類型仍等於食材目前的狀態，改了效期的舊提醒自然不再出現。
- 沒有排程器或推播服務；使用者不開通知頁（或首頁沒觸發）就不會產生新通知。想做推播要新增背景工作，現有架構沒有。

---

## 6. 資料落地

### 6.1 流程對資料表（R 讀，W 寫）

所有需要登入的流程都會經過 `authorized()`，因此都隱含讀寫 `users`、`user_sessions`（管理端是 `admins`、`admin_sessions`），下表只列該流程自己的資料。

| 資料表 | a 註冊登入 | b 辨識入庫 | c 庫存效期 | d 推薦 | e 一週菜單 | f 採買比價 | g 後台報價 | h 通知 |
|---|---|---|---|---|---|---|---|---|
| `users`、`user_sessions`、`password_resets` | W | | | | | | | |
| `admins`、`admin_sessions` | | | | | | | W（登入） | |
| `admin_logs` | W（管理者登入） | | | | | | W | |
| `family_settings` | W | | | | | | | |
| `family_members`、`member_food_restrictions` | | | | R | R | | | |
| `kitchenware_catalog`、`user_kitchenware` | | | | R | R | | | |
| `food_categories`、`food_catalog`、`food_catalog_categories` | | R | R | | | | | |
| `ingredients`、`ingredient_categories` | | W | W | R、W（完成料理） | R | W（restock） | | R |
| `ingredient_usage_logs` | | | W（consume） | W（完成料理） | | | | |
| `gemini_usage` | | W | | | | | | |
| `ocr_records` | | W | | | | | | |
| `recipe_catalog` | | | | R、W（網路食譜） | R | | | |
| `recipe_recommendations`、`recipes`、`recipe_ingredients`、`recipe_steps`、`recipe_kitchenware` | | | | W | | | | |
| `recipe_ratings` | | | | R、W | R | | | |
| `cooking_history` | | | | W | | | | |
| `weekly_meal_plans`、`weekly_meal_plan_days` | | | | | W | | | |
| `shopping_items` | | | | W（from-recipe） | W（plan 轉採買） | W | | R（首頁待買數） |
| `price_comparisons` | | | | | R（未設快取時） | R（`/shopping/prices`，前端目前未呼叫） | W | |
| `notifications` | | | | | | | | R、W |
| `food_nutrition` | | | | | | | | 只讀，`/nutrition` |

補充：

- 「一週菜單」的 `days`、`purchases` 是 JSONB，每個價格都完整複製進去（`meal_plans.py` 註解：不透過外鍵重新計價），所以事後報價變動不會改到已確認的計畫。
- 資料庫 schema 的建立由 `alembic/versions/` 的遷移負責（`migrate` 容器），`database/001_schema.sql` 是基準 schema，`database/seed.sql` 與 `scripts/import_*.py` 匯入主檔與食譜。

### 6.2 非資料庫狀態

| 狀態 | 位置 | 生命週期 | 注意 |
|---|---|---|---|
| 會員頭像檔 | `AVATAR_DIRECTORY`（compose 為 `/app/instance/avatars`，bind mount） | 永久；檔名是 48 位 hex 加 `.jpg`，上傳時重新編碼並移除 metadata | 由 `GET /media/avatars/{filename}` 提供；`users.avatar_url` 只存 URL |
| 賣場價格快取 | `M6_MARKET_CACHE`（預設 `/app/instance/markets/cache`，named volume `m6_markets`） | `<品名>.json` 與 `amis.json`，1 小時新鮮、24 小時內可用 | 寫入用 tmp 再 `replace`，避免讀到半份檔 |
| 即時比價快取 | 進程記憶體 `shopping_live._cache` | 15 分鐘 TTL、最多 200 筆 | 重啟或多副本都不共享 |
| 限流器 | 進程記憶體 `app.state.limiter`（`core/ratelimit.py`） | 滑動視窗，最多 10000 個 bucket | 登入、忘記密碼、即時比價用；多副本時各算各的 |
| 監控統計 | 進程記憶體 `app.state.monitor`（`observability.Monitor`） | 最近 20 筆與 256 筆延遲樣本 | `/admin/system-status` 顯示 `scope: single_process` |
| DB 探測 | `app.state.database_probe` | 5 秒快取，同時只一個探測 | 供 `/health/ready` |
| 儲存規則 JSON | `backend/data/storage_rules.json`，載入後記憶體 | 程序生命週期 | 改檔要重啟才生效 |
| 週菜單草稿 | 不在伺服器；整份在前端記憶體與簽章中 | 30 分鐘 | 見 5e |
| Gemini 呼叫冷卻 | `llm_client` 內的 `cool()` 表 | 程序記憶體 | 某模型失敗後暫時跳過，改用下一個 |

因為這些程序內狀態，目前 API 設計成單一程序、單一副本。要水平擴充時，限流、比價快取與監控要先外部化。

---

## 7. 外部服務邊界

所有外部呼叫都不帶會員姓名、Email、帳號 ID（見各模組檔頭與 `llm_rerank.build_context` 註解）。

| 服務 | 呼叫模組 | 用在 | 送出什麼 | 逾時 | 開關與設定（環境變數） |
|---|---|---|---|---|---|
| Gemini 視覺（M2 辨識） | `m2_host.build_service` → `m2/gemini_e_core.infer` | 5b 拍照辨識 | 前處理後的 JPEG 與固定 prompt；每張需使用者勾選同意 | 90 秒（`TIMEOUT_SECONDS`）；nginx 另給 150 秒 | `GEMINI_API_KEY`、`M2_GEMINI_MODEL` 任一空白即關閉（回 503）；配額 `M2_DAILY_USER_LIMIT`、`M2_DAILY_GLOBAL_LIMIT` |
| Gemini 文字（推薦排序、對話解析、翻譯、週菜單排程） | `llm_client.GeminiLLMClient`，由 `get_llm_client()` 組裝 | 5d、5e | 候選品名、庫存名稱與剩餘天數、偏好條件；對話原文只給解析用；不送會員資料與評價歷史 | `GEMINI_LLM_TIMEOUT_SECONDS`，預設 15，限 1 到 120 | `GEMINI_LLM_ENABLED=1`、`GEMINI_API_KEY`、`GEMINI_LLM_MODEL`（最多 3 個，逗號分隔） |
| Ollama 本機模型 | `llm_client.OllamaLLMClient` | 同上，排在 Gemini 後面當備援 | 同上 | `OLLAMA_TIMEOUT_SECONDS`，預設 20 | `OLLAMA_BASE_URL`、`OLLAMA_MODEL` 任一空白即關閉 |
| TheMealDB | `recipe_sources.py` | 5d 補外部食譜 | 食材名稱與英文菜名關鍵字（最多 3 種食材、6 道菜） | `MEALDB_TIMEOUT_SECONDS`，預設 4 | `MEALDB_ENABLED=1`；`MEALDB_API_KEY`（預設 `1` 公用金鑰）；家中有任何忌口時程式也不會查 |
| Tavily 搜尋加 LLM 整理 | `web_recipes.py` | 5d 網路食譜 | 食材名稱或菜名、「食譜 做法」查詢詞 | `WEB_RECIPES_TIMEOUT_SECONDS`，預設 25，夾在 5 到 60 | `WEB_RECIPES_ENABLED=1`、`TAVILY_API_KEY`，且要有 Gemini 金鑰或 Ollama；缺任一回 `None`（功能關閉） |
| 五家賣場網站 | `shopping_live.compare` | 5f 即時比價；5e 的價格快取背景重抓 | 只有品名關鍵字（URL 或 query） | 整體 20 秒；單站連線 10 秒；Chromium 啟動 6 秒、頁面 9.5 秒 | 沒有總開關；`M6_SKIP_BROWSER_REFRESH=1` 在背景重抓時不跑 Chromium；限流每會員每分鐘 20 次真實爬取 |
| 農糧署 AMIS | `weekly_amis.refresh_report` | 5e 的蔬菜批發價參考 | 無使用者資料，抓公開報表 | 10 秒 | 隨 `M6_MARKET_CACHE` 啟用；只收近 3 天的行情 |
| SMTP | `mail_provider.send_reset` | 5a 重設密碼信 | 收件 Email 與一次性重設憑證 | 見 `mail_provider.py` | `SMTP_HOST`、`SMTP_FROM`（必填），`SMTP_PORT`、`SMTP_SECURITY`、`SMTP_USER`、`SMTP_PASSWORD`；沒設時 `forgot-password` 直接回錯誤 |
| 通用 AI provider 設定 | `ai_provider.py` | 目前程式只在 `ops.py` 的系統狀態檢查引用其設定，推薦與辨識主流程不走這條 | 無 | `AI_TIMEOUT_SECONDS` | `AI_ENABLED`、`AI_BASE_URL`、`AI_API_KEY`、`AI_TEXT_MODEL`、`AI_VISION_MODEL` |

可觀測性：`ai_text`、`ai_vision`、`smtp` 三種服務的成功、不可用、失敗次數由 `observe_service()` 記錄，顯示在管理端「系統運行狀態」。其餘外部服務（Gemini 文字、爬蟲）失敗時只在 log 留下類別，不進這個面板。

資料庫連線設定：`POSTGRES_USER`、`POSTGRES_PASSWORD`、`POSTGRES_HOST`、`POSTGRES_PORT`、`POSTGRES_DB`（`db.py`）；JWT 簽章金鑰 `JWT_SECRET_KEY`（至少 32 bytes，同時用於週菜單草稿簽章）。

---

## 8. 30 秒導讀

照這個順序讀，十個檔案可以串起全貌。

| # | 檔案 | 為什麼先讀它 |
|---|---|---|
| 1 | `frontend/vite.config.ts` 與 `deploy/nginx.conf` | 兩個入口與代理規則，十行內搞懂前後端怎麼接 |
| 2 | `frontend/src/api.ts` | 前端唯一的 `fetch` 出口，token、信封、錯誤、角色隔離全在這 45 行 |
| 3 | `frontend/src/member.ts` | hash 路由、登入、`epoch` 防舊請求覆蓋、各 module 怎麼接上 |
| 4 | `backend/main.py` | middleware 順序、router 清單、exception handlers、OpenAPI 合併 |
| 5 | `backend/security.py` | JWT 加 DB session 雙重驗證與 `authorized()`，後面每一個 handler 都靠它 |
| 6 | `backend/ingredients.py`（先看 `create_batch`）與 `inventory_rules.py` | 最核心的資料：庫存批次與效期，其他流程都在讀或寫它 |
| 7 | `backend/recipes.py` 的 `recommend`、`run`、`candidates_for` 與 `llm_rerank.py` | 「程式先挑、LLM 再排、失敗退規則」的設計樣板 |
| 8 | `backend/weekly.py` 與 `meal_plan_rules.py` | 簽章草稿、換菜、確認，以及價格與庫存怎麼影響採買 |
| 9 | `backend/shopping.py`、`shopping_actions.py`、`shopping_live.py` | 清單合併規則、restock 入庫、即時比價的快取與限流 |
| 10 | `backend/recognition.py`、`m2_host.py`、`recognition_quota.py` | 唯一花錢的外部呼叫怎麼被授權、配額與隔離 |

讀完再看：[API 位置對照](api-map.md) 找端點對應的檔案，[類別圖](class-diagrams.md) 看 ORM 與規則類別，[系統設計](system-design.md) 看部署、安全與營運面。
