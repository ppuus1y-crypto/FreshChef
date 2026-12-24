# FreshChef System Design

## 文件資訊

| 欄位 | 值 |
|---|---|
| 文件 | FreshChef 系統設計文件（System Design） |
| 版本 | v1.0 draft |
| 日期 | 2026-12-24 |
| 狀態 | Draft |
| 對應程式版本 | `refactor/architecture-restructure` @ `d7d56db`（main 基線 `c9f569b`） |
| 對應產品文件 | [PRD](../product/PRD.md) |
| 相關文件 | [前端架構](frontend.md)、[ERD 與資料字典](../database/erd-and-dictionary.md)、[端點清單](../api/endpoint-catalog.md)、[外部服務](../operations/external-services.md)、[Docker](../operations/docker.md)、[雲端部署](../operations/cloud-deploy.md)、[可觀測性](../operations/observability.md)、[安全與備份](../operations/security-backup.md) |
| 取代 | `docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md`（Batch 09 基線，沒有 M2/M6/M7、部署拓樸與分層） |

**證據慣例**：每個描述現況的敘述都附 `path:line`，行號以上述 commit 為準。標「目標」或「提案」的段落是尚未實作的設計，以第 4.3 節與第 13 節 ADR-0007 為準。

---

## 1. 概述與範圍

### 1.1 系統定位

FreshChef 是家庭冰箱與備餐系統。它記錄家裡有哪些食材、什麼時候到期，接著依庫存、廚具、家人的過敏與忌口、評價偏好推薦料理，排出一週晚餐，再產生採買清單並比對賣場價格。買回來的東西會回到庫存，形成一個循環。功能需求、persona 與成功指標見 [PRD](../product/PRD.md)，本文件只談「系統怎麼做」。

| PRD 模組 | 系統能力 | 主要後端入口 |
|---|---|---|
| M1 帳號、家庭、通知 | JWT 加 DB session、家庭成員與飲食限制、即期通知 | `backend/auth.py`、`security.py`、`family.py`、`notifications.py` |
| M2 拍照辨識入庫 | Gemini 視覺候選，經使用者確認後批次入庫 | `backend/recognition.py`、`m2_host.py`、`backend/m2/` |
| M3 庫存與效期 | CRUD、效期估算、消耗、dashboard | `backend/ingredients.py`、`inventory_rules.py` |
| M4 今日推薦與對話 | 規則篩候選，LLM 只排序；對話解析需求 | `backend/recipes.py`、`llm_rerank.py`、`recipe_chat.py` |
| M5 評價與偏好 | 星等、偏好特徵 | `backend/preferences.py`、`rating_store.py` |
| M6 一週菜單 | HMAC 簽章草稿、換菜、確認、庫存扣抵、報價快取 | `backend/weekly.py`、`meal_plan_rules.py`、`weekly_prices.py` |
| M7 採買與比價 | 清單、從食譜/菜單加入、買完入庫、5 家賣場即時比價 | `backend/shopping.py`、`shopping_actions.py`、`shopping_live.py` |
| 營養、後台 | 營養查詢、主檔與報價維護、系統狀態 | `backend/nutrition.py`、`masters.py`、`prices.py`、`ops.py` |

### 1.2 讀者

後端與前端開發者、維運、審查架構重整 PR 的 reviewer。

### 1.3 範圍

- 在範圍內：單一家庭（一個 `users` 列代表一個家庭帳號）的 Web 應用、FastAPI 後端、PostgreSQL、Docker Compose 部署、雲端單實例部署、GitHub Pages 前端。
- 不在範圍內：電商下單與金流、多家庭即時共享、原生 App、醫療營養建議、多區域部署。

### 1.4 名詞

| 名詞 | 意義 |
|---|---|
| M1–M7 | 功能模組代號（見 1.1） |
| W1 / W2 | 衝刺代號，不是功能。W1：M3、M4 MVP；W2：M2、M4 食譜庫、M5、M6、M7 |
| Batch 02–16 | Flask 到 FastAPI 遷移的交付批次，歷史紀錄在 `docs/archive/` |
| 原 60 支 API | `docs/FreshChef_API_V1.3.5.yaml` 凍結契約中的操作 |
| 擴充 API | 不在原 YAML 中的端點，例如 `/meal-plans/draft`、`/shopping/live-prices`，索引在 `docs/api_extensions.md` |

---

## 2. C4 Level 1：System Context

```mermaid
flowchart LR
  member["會員<br/>家庭主要採買者"]
  admin["管理者<br/>主檔與報價維護"]
  subgraph boundary ["FreshChef"]
    sys["FreshChef 系統<br/>Web 前端 + FastAPI + PostgreSQL"]
  end
  gemini["Google Gemini API<br/>視覺辨識 / 文字 LLM / 網頁食譜整理"]
  ollama["Ollama 地端模型<br/>Qwen，LLM 備援"]
  tavily["Tavily Search API<br/>網路食譜搜尋"]
  mealdb["TheMealDB<br/>英文外部食譜"]
  markets["賣場網站 x5<br/>全聯 聖德科斯 萬家福 好市多 愛買"]
  amis["農業部 AMIS<br/>蔬菜批發行情"]
  smtp["SMTP 郵件服務<br/>密碼重設信"]
  compat["OpenAI-compatible 端點<br/>選配，僅設定檢查與探測"]

  member -->|"HTTPS 瀏覽器"| sys
  admin -->|"HTTPS 瀏覽器 admin.html"| sys
  sys -->|"影像候選、需求解析、排序、翻譯"| gemini
  sys -->|"Gemini 忙碌或未設定時"| ollama
  sys -->|"食譜庫不夠時搜尋"| tavily
  sys -->|"無飲食限制時查詢"| mealdb
  sys -->|"即時比價 HTML 與 Chromium"| markets
  sys -->|"週菜單報價補充"| amis
  sys -->|"TLS SMTP"| smtp
  sys -.->|"AI_ENABLED=1 才呼叫"| compat
```

| 外部系統 | 送出的資料 | 不送出的資料 | 證據 |
|---|---|---|---|
| Gemini 視覺 | 使用者勾選同意後的單張影像（重新編碼） | 會員身分 | `backend/m2_host.py:79-92`、`backend/recognition.py:65` |
| Gemini / Ollama 文字 | 候選食譜、庫存名稱與剩餘天數、使用者描述 | 評價歷史（週菜單只送排序後菜名） | `backend/llm_rerank.py:23-27`、`backend/weekly.py:147-153` |
| Tavily、TheMealDB | 食材或菜名關鍵字 | 任何使用者資料 | `backend/recipes.py:255-270` |
| 賣場、AMIS | 食材名稱 | 任何使用者資料 | `backend/shopping_live.py:13-19` |

---

## 3. C4 Level 2：Container

```mermaid
flowchart TB
  browser["瀏覽器<br/>index.html 會員 / admin.html 管理者"]
  pagesSite["GitHub Pages<br/>選配：靜態 dist + VITE_API_ORIGIN"]

  subgraph compose ["Docker Compose 專案 freshchef-modern"]
    web["web<br/>nginx 1.28-alpine :8080<br/>Vite 產出的靜態檔 + 同源反向代理"]
    api["api<br/>FastAPI on Uvicorn 單一程序 :8000<br/>python 3.12-slim, UID 10001"]
    chromium["Chromium headless<br/>Playwright 子程序，位於 api 容器內"]
    migrate["migrate 一次性 job<br/>alembic upgrade head + check_db"]
    pg[("postgres<br/>PostgreSQL 16")]
    pgvol[("pg_data volume")]
    mkvol[("m6_markets volume<br/>/app/instance/markets/cache")]
    avatar[("bind mount<br/>instance/avatars")]
  end

  ext["外部 HTTPS 服務<br/>Gemini Tavily TheMealDB 賣場 AMIS SMTP"]
  ollamaHost["Ollama<br/>主機或區網服務，選配"]

  browser -->|"127.0.0.1:5173"| web
  browser -.->|"Pages 模式：CORS 直連 API"| api
  pagesSite -.-> browser
  web -->|"/api /media /docs /openapi.*<br/>proxy_read_timeout 150s"| api
  api -->|"psycopg pool"| pg
  migrate --> pg
  pg --- pgvol
  api --- mkvol
  api --- avatar
  api -->|"好市多查價"| chromium
  chromium --> ext
  api --> ext
  api -.-> ollamaHost
```

| Container | 技術與設定 | 責任 | 證據 |
|---|---|---|---|
| web | nginx 1.28-alpine，非 root，`read_only`，`client_max_body_size 8m`，靜態頁 CSP，隱私 log format（不記 URL/IP） | 提供 member/admin 兩個入口；把 `/api/`、`/media/`、Swagger 代理到 api | `deploy/web.Dockerfile`、`deploy/nginx.conf:8-10,25-60` |
| api | Uvicorn 單程序（沒有 `--workers`），`--no-proxy-headers --no-access-log`，JSON 日誌設定 | 全部 HTTP API、外部整合、背景價格刷新執行緒 | `deploy/docker_runtime.py:49-67`、`deploy/api.Dockerfile` |
| Chromium | Playwright 安裝在映像 `/opt/ms-playwright`，build 時實測可啟動 | 只用於好市多的動態列表渲染 | `deploy/api.Dockerfile:17-20,31`、`backend/shopping_live.py:221-247` |
| migrate | 與 api 同映像，`restart: "no"`，api 依賴它 `service_completed_successfully` | 套用 Alembic 到 head，再驗證 schema | `compose.full.yaml:26-33,72-76`、`deploy/docker_runtime.py:58-61` |
| postgres | `postgres:16`，只綁 `127.0.0.1:5433`，`TZ=UTC`，pg_isready healthcheck | 唯一的持久化資料庫 | `compose.yaml:3-18` |
| m6_markets volume | 每個食材一個 JSON（153 個）加 `amis.json` | 一週菜單的報價快取，讓爬蟲離開請求路徑 | `compose.full.yaml:59-61,64`、`backend/weekly_prices.py:16,100-135` |
| avatars | bind mount，`create_host_path: false` | 頭像檔案 | `compose.full.yaml:65-69` |

前端是兩個入口的 MPA：`frontend/vite.config.ts` 的 `rollupOptions.input` 定義 `member`（`index.html`）與 `admin`（`admin.html`）。會員端在 `frontend/src/member.ts:25,62,153` 以 hash 路由切頁，token 存在 `sessionStorage`（`frontend/src/api.ts:12-16`）。`api()` 會拒絕角色與路徑不一致的呼叫（`frontend/src/api.ts:24-27`）。細節見 [frontend.md](frontend.md)。

---

## 4. C4 Level 3：Component

### 4.1 現況：後端模組依領域分組

`backend/` 根層有 70 個 `.py`，另有 `d7d56db` 新增的 `backend/api/`（`deps.py`、`envelope.py`）與 `backend/core/`（`audit.py`、`paths.py`）兩個共用子套件。根層有 15 個檔案定義 `APIRouter`（`auth`、`avatar`、`family`、`ingredients`、`masters`、`meal_plans`、`notifications`、`nutrition`、`ops`、`prices`、`recipes`、`recognition`、`shopping`、`shopping_actions`、`weekly`）。分層只靠檔名後綴（`*_rules.py`、`*_schemas.py`），沒有 service 與 repository 層，router 直接寫 SQL。

```mermaid
flowchart LR
  main["main.py<br/>create_app, 例外處理, OpenAPI 合併"]

  subgraph platform ["平台"]
    auth["auth.py<br/>router + Limiter"]
    apishared["api/deps.py, api/envelope.py<br/>Member Ident ok message"]
    coreshared["core/audit.py, core/paths.py"]
    security["security.py<br/>JWT, require, authorized"]
    db["db.py + models.py<br/>Engine, transaction, 單檔 ORM"]
    obs["observability.py, http_safety.py, ops.py"]
    mail["mail_provider.py"]
  end

  subgraph inventory ["M3 庫存"]
    ingredients["ingredients.py<br/>router + create_batch + raw SQL"]
    invrules["inventory_rules.py<br/>效期, today_tw"]
  end

  subgraph recog ["M2 辨識"]
    recognition["recognition.py"]
    m2host["m2_host.py<br/>Gemini 傳輸與失敗對照"]
    reccat["recognition_categories.py"]
    m2pkg[("backend/m2 vendored")]
  end

  subgraph foodk ["食物知識"]
    syn["synonyms.py canonical"]
    diet["diets.py, allergen_tags.py"]
  end

  subgraph recipeg ["M4 M5 食譜"]
    recipes["recipes.py 620 行"]
    rerank["llm_rerank.py"]
    rchat["recipe_chat.py"]
    srcs["recipe_sources.py, web_recipes.py"]
    prefs["preferences.py, rating_store.py"]
  end

  subgraph llmg ["LLM 通道"]
    llmc["llm_client.py<br/>Gemini, Ollama, Fallback"]
    aip["ai_provider.py<br/>OpenAI-compatible, NoRedirect, strict_json"]
  end

  subgraph planner ["M6 一週菜單"]
    mealplans["meal_plans.py"]
    weekly["weekly.py<br/>draft swap confirm"]
    mprules["meal_plan_rules.py build_plan"]
    wprices["weekly_prices.py 磁碟快取"]
    wamis["weekly_amis.py"]
  end

  subgraph shop ["M7 採買比價"]
    shopping["shopping.py, shopping_actions.py"]
    prices["prices.py"]
    live["shopping_live.py<br/>HTTP 解析 + Playwright"]
  end

  main --> auth
  main --> ingredients
  main --> recognition
  main --> recipes
  main --> mealplans
  main --> shopping
  main --> prices
  recognition --> reccat
  recognition --> m2pkg
  m2host --> m2pkg
  reccat --> m2pkg
  ingredients --> reccat
  ingredients --> invrules
  ingredients --> syn
  recipes --> rerank
  recipes --> rchat
  recipes --> srcs
  recipes --> prefs
  recipes --> llmc
  rerank --> llmc
  srcs --> aip
  llmc --> aip
  mealplans -->|"include_router"| weekly
  weekly --> mprules
  weekly --> llmc
  weekly --> prices
  weekly -->|"restrictions_for"| recipes
  weekly --> wprices
  wprices --> live
  wprices --> wamis
  shopping -->|"create_batch"| ingredients
  shopping --> live
  ingredients --> security
  recipes --> security
  weekly --> security
  security --> db
  ingredients --> apishared
  recipes --> apishared
  weekly --> apishared
  recognition --> apishared
  auth --> coreshared
  recipes -->|"owned, cat_map, change_stock_status"| ingredients
  mealplans -->|"restrictions_for, snapshot"| recipes
```

| 結構問題 | 證據 |
|---|---|
| `ok`、`Member` 等共用符號已移到 `api/`（`d7d56db`），但 router 模組之間仍互相 import 業務函式，因為沒有 service 層：`recipes` 用 `ingredients` 的 `owned/cat_map/change_stock_status`，`weekly` 用 `recipes.restrictions_for` 與 `prices.get_offers`，`shopping_actions` 用 `ingredients.create_batch`，`meal_plans` 掛載 `weekly` 的 router | `backend/api/deps.py:6-9`、`backend/api/envelope.py:4-9`、`backend/recipes.py:9`、`backend/weekly.py:26-27`、`backend/shopping_actions.py:8,11`、`backend/meal_plans.py:8,15,18,139` |
| router 內寫 raw SQL | `backend/ingredients.py:146`（`ingredient_usage_logs` 沒有 ORM）、`backend/ingredients.py:159`（dashboard 計數） |
| GET 有寫入副作用：`GET /notifications` 每次執行 `INSERT ... ON CONFLICT DO NOTHING` | `backend/notifications.py:21-45` |
| `main.py` 同時負責組裝、例外處理與 48 行 OpenAPI 合併；CORS 加在 factory 之外，`create_app()` 回傳的 app 沒有 CORS | `backend/main.py:45-139,141-143` |
| m2 vendored 子專案被宿主直接 import 5 個內部模組 | `backend/m2_host.py:11-14`、`backend/recognition.py:13`、`backend/recognition_categories.py:7-8` |
| LLM 有 4 條通道各自實作 HTTP opener 與 JSON 驗證：`llm_client`、`ai_provider`、`web_recipes`、`m2/gemini_e_core` | `backend/llm_client.py:74,110`、`backend/ai_provider.py:84`、`backend/web_recipes.py:250`、`backend/m2/gemini_e_core.py:94` |
| `ai_provider.generate()` 已沒有任何 API 路由呼叫，只剩 `/admin/system-status` 的設定檢查與 CLI 探測 | `backend/ops.py:109-110`、`scripts/check_services.py:41` |

### 4.2 現況中值得保留的設計

| 設計 | 證據 |
|---|---|
| LLM 只能回候選 index，理由由程式依真實效期產生；任何失敗退回規則排序 | `backend/llm_rerank.py:1-8,95-114` |
| 所有對外 HTTP：不走環境代理（`ProxyHandler({})`）、不跟隨轉址（`NoRedirect`）、回應大小上限、`strict_json` 拒絕重複 key 與 NaN | `backend/ai_provider.py:9-11,56-64`、`backend/llm_client.py:15,74-76` |
| 外部 I/O 不在 DB 交易或使用者列鎖內等待 | `backend/shopping_actions.py:34-40`、`backend/recipes.py:255-270,272-291` |
| 單一 `create_batch` 是所有入庫路徑的共同入口（手動、拍照確認、買完入庫） | `backend/ingredients.py:84-126`、`backend/shopping_actions.py:59-64` |

### 4.3 目標：feature-sliced 加 shared kernel（提案，ADR-0007）

`d7d56db` 已建立這個結構的第一塊：`backend/api/deps.py`（`Member`、`Admin`、`Ident`、`QueryID`、`days_value`、`bool_query`）、`backend/api/envelope.py`（`ok`、`message`、`utc`）、`backend/core/audit.py`、`backend/core/paths.py`（`REPO_ROOT`）。頂層 package 名稱維持 `backend`，因為 `backend.main:app`（`deploy/docker_runtime.py:64`、`deploy/cloud_start.py:22`）、`backend.observability.SafeRuntimeFormatter`（`deploy/logging.json:6`）與 `alembic/env.py:3` 都寫死了這個路徑。

```text
backend/
  main.py            # 只保留 app = create_app()
  app/               # factory.py openapi.py errors.py lifespan.py
  core/              # settings.py paths.py clock.py errors.py security.py ratelimit.py http_safety.py observability.py
  api/               # deps.py (CurrentUser/Member/Admin/get_db) envelope.py (ok/message/failure) base_schemas.py
  db/                # session.py base.py models/{identity,catalog,inventory,household,recipe,shopping,pricing,nutrition,meal_plan}.py
  domain/            # 純函式 shared kernel：foods/{normalize,synonyms,matching,categories} diet/{allergen_tags,diets,health}
  modules/<feature>/ # router.py service.py repository.py schemas.py rules.py
  integrations/      # http.py llm/ recipes/ markets/ recognition/ mail/ storage/
  m2/                # vendored，原位不動，只經 facade 暴露
  data/              # 原位不動
```

```mermaid
flowchart TB
  mainT["backend.main<br/>app = create_app"]
  appT["app<br/>factory openapi errors lifespan"]
  subgraph slice ["modules.feature 垂直切片"]
    routerT["router.py<br/>HTTP, 驗證, 序列化"]
    serviceT["service.py<br/>交易邊界, 編排"]
    repoT["repository.py<br/>SQLAlchemy 查詢"]
    rulesT["rules.py<br/>純函式領域規則"]
  end
  apiT["api<br/>deps envelope base_schemas"]
  dbT["db<br/>session models"]
  integT["integrations<br/>llm markets recipes recognition mail storage"]
  domainT["domain<br/>foods diet shared kernel"]
  coreT["core<br/>settings clock errors security observability"]

  mainT --> appT
  appT --> routerT
  routerT --> apiT
  routerT --> serviceT
  serviceT --> repoT
  serviceT --> rulesT
  serviceT --> integT
  repoT --> dbT
  rulesT --> domainT
  serviceT --> domainT
  integT --> coreT
  dbT --> coreT
  apiT --> coreT
  domainT -.->|"不得 import"| coreT
```

**依賴規則**（提案：在 CI 以 import-linter 強制）：

1. 方向固定為 `router → service → (repository | integrations) → domain`；`core` 可被所有層使用，`core` 本身不 import 任何上層。
2. `domain` 不得 import `fastapi`、`sqlalchemy`、`backend.db`、`backend.integrations`、`backend.modules`。
3. `modules.<a>` 不得 import `modules.<b>.router`；跨切片只能呼叫對方的 `service` 公開函式。
4. `integrations` 不得 import `modules`；只能用 `core` 與 `domain`。
5. `backend.m2` 只能被 `integrations.recognition` import。

```toml
[tool.importlinter]
root_package = "backend"

[[tool.importlinter.contracts]]
name = "layers"
type = "layers"
layers = ["backend.app", "backend.modules", "backend.integrations | backend.db", "backend.domain", "backend.core"]

[[tool.importlinter.contracts]]
name = "domain is pure"
type = "forbidden"
source_modules = ["backend.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "backend.db", "backend.integrations", "backend.modules"]

[[tool.importlinter.contracts]]
name = "m2 behind facade"
type = "forbidden"
source_modules = ["backend.modules", "backend.app", "backend.api"]
forbidden_modules = ["backend.m2"]
```

搬移時的硬約束：operation_id、API path、路由註冊順序（`/ingredients/expiring` 等固定字串路由必須在 `/ingredients/{id}` 之前，`backend/ingredients.py:196`）、env 名稱、DB 欄位值一律不變；舊模組路徑以 `sys.modules[__name__] = <新模組>` 別名保留一個版本週期，讓測試的 monkeypatch 仍然生效。

---

## 5. 資料流：食材生命週期

```mermaid
flowchart LR
  photo["拍照或收據"] -->|"POST /ingredients/recognize"| cand["候選清單<br/>不入庫, 只寫 ocr_records"]
  cand -->|"使用者修正並確認<br/>POST /ingredients/photo-intake 最多 6 筆"| pending["ingredients<br/>remaining, review_pending=true"]
  manual["手動新增<br/>POST /ingredients"] --> stock["ingredients<br/>remaining"]
  pending -->|"使用者複核 PATCH review_pending=false"| stock
  stock -->|"效期計算 today_tw"| status["衍生狀態<br/>fresh expiring expired unknown"]
  status -->|"GET /notifications 補寫"| notif["notifications"]
  status --> rec["今日推薦 / 對話<br/>優先即期食材"]
  status --> week["一週菜單<br/>label 效期批次扣抵"]
  rec -->|"POST /recipes/ID/complete"| used["depleted 或 remaining<br/>寫 ingredient_usage_logs"]
  stock -->|"POST /ingredients/ID/consume"| used
  rec -->|"缺料 POST /shopping/from-recipe"| list["shopping_items"]
  week -->|"POST /meal-plans/ID/shopping"| list
  used -->|"POST /shopping/repurchase"| list
  list -->|"live-prices 比價"| priced["選定賣場"]
  list -->|"勾選後 POST /shopping/restock"| restock["create_batch<br/>batch_source=shopping_restock"]
  restock --> stock
```

```mermaid
stateDiagram-v2
  [*] --> Candidate: recognize 回傳
  Candidate --> [*]: 使用者放棄
  Candidate --> ReviewPending: photo-intake 確認
  [*] --> Remaining: 手動新增或 restock
  ReviewPending --> Remaining: PATCH review_pending false
  Remaining --> Depleted: consume 或 complete
  Depleted --> Remaining: 禁止，回 409 或 400
  Remaining --> SoftDeleted: DELETE 設 deleted_at
  ReviewPending --> SoftDeleted: DELETE 設 deleted_at
  Depleted --> SoftDeleted: DELETE 設 deleted_at
```

| 規則 | 實作 | 證據 |
|---|---|---|
| 辨識結果絕不自動入庫 | recognize 只寫 `OCRRecord`；入庫要另外呼叫 photo-intake | `backend/recognition.py:1,22-25`、`backend/ingredients.py:179-194` |
| photo-intake 每頁一個交易，任一筆失敗整頁回滾；每批 1 到 6 筆 | `with authorized(...)` 包住整個迴圈；`Field(min_length=1,max_length=6)` | `backend/ingredients.py:179-194`、`backend/inventory_schemas.py:111-112` |
| 別名去重：同義詞指向已存在的 remaining 批次，而且沒有明確效期時，不建立第二筆 | `canonical()` 比對既有批次 | `backend/ingredients.py:88-99` |
| 效期來源：使用者給 → `label`；系統估算 → `estimated`；都沒有 → `unknown` | `create_batch` 的分支 | `backend/ingredients.py:100-117` |
| 衍生狀態：depleted 優先，沒有效期為 unknown，過期為 expired，`<= days` 為 expiring（days 只接受 1、3、5） | `expiry_status`、`days_value` | `backend/inventory_rules.py:138-145`、`backend/api/deps.py:12-14` |
| 已用完不能改回有剩餘 | `transition()` | `backend/ingredients.py:249-252` |
| 狀態變更寫稽核表 `ingredient_usage_logs`（raw SQL，ORM 未映射） | `change_stock_status` | `backend/ingredients.py:143-148` |
| 完成料理冪等：同 `request_id` 不同內容回 409，相同回原結果；含過敏食材拒絕 | `complete()` | `backend/recipes.py:589-621` |
| 一週菜單只扣抵 `expiry_source='label'` 的批次 | `fridge()` | `backend/weekly_stock.py:12-17` |
| 買完入庫：鎖定採買列、驗證已勾選且名稱未改，經 `create_batch` 入庫後刪除採買列 | `restock()` | `backend/shopping_actions.py:43-68` |

---

## 6. 時序圖

### 6.1 拍照辨識到確認入庫

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 recognition.ts 與 photo-intake.ts
  participant NG as nginx
  participant MW as ResponseSafety 與 Observability middleware
  participant RT as recognition.recognize
  participant SEC as security.authorized
  participant M2 as m2.team_recognition 與 m2_host
  participant GM as Gemini generateContent
  participant PG as PostgreSQL

  U->>FE: 選圖並勾選同意外送
  FE->>NG: POST /api/v1/ingredients/recognize multipart file consent=1
  NG->>MW: body 上限 8 MiB
  MW->>RT: 已緩衝的請求
  RT->>RT: 檢查 multipart, 串流讀取上限 5 MiB 加 64 KiB, 單一 file
  RT->>SEC: run_in_threadpool process
  SEC->>PG: SELECT users FOR UPDATE 與 session 有效性
  SEC-->>RT: 通過後立即釋放交易
  RT->>M2: process_food 驗證影像
  M2->>M2: 未設定金鑰回 503, 未同意回 400, 比對位元組 SHA-256
  M2->>GM: infer 統一 prompt, ledger=None, timeout 90s, NoRedirect
  GM-->>M2: JSON 候選
  alt 429 或 401 或逾時
    M2-->>FE: 429 M2_QUOTA_EXCEEDED 或 503 M2_PROVIDER_AUTH 或 504 M2_TIMEOUT
  else 成功
    loop 每個候選
      M2->>PG: lookup_catalog 獨立交易查 food_catalog
    end
    M2->>RT: project_recognition 投影成 5 類並加上 purchase_date
    RT->>SEC: save_food_evidence
    SEC->>PG: FOR UPDATE 後 INSERT ocr_records
    RT-->>FE: 200 items 與 category_suggestions
  end
  U->>FE: 修正名稱 分類 效期 保存方式
  FE->>NG: POST /api/v1/ingredients/photo-intake items 1 到 6 筆
  NG->>RT: 代理
  RT->>SEC: authorized 單一交易
  SEC->>PG: FOR UPDATE users
  loop 每筆
    RT->>PG: create_batch 別名去重, 效期估算, INSERT ingredients review_pending=true, ingredient_categories
  end
  PG-->>RT: COMMIT, 任一筆失敗整批 ROLLBACK
  RT-->>FE: 201 建立的庫存列
```

證據：`backend/recognition.py:28-68`、`backend/m2_host.py:53-101`、`backend/m2/gemini_e_core.py:22,245`、`backend/m2/team_recognition.py:189-197`、`backend/ingredients.py:84-126,179-194`。一次 recognize 會對 `users` 下 2 次 `FOR UPDATE`，加上每個候選 1 次主檔查詢交易。

### 6.2 一週菜單：草稿、換菜、確認

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 meal_plans.ts
  participant WK as weekly router
  participant SEC as security.authorized
  participant PG as PostgreSQL
  participant PR as weekly_prices.live_prices
  participant VOL as m6_markets volume
  participant BG as 背景刷新執行緒
  participant PL as meal_plan_rules.build_plan
  participant LLM as FallbackLLMClient

  U->>FE: 選週一, 預算, 人數, 排除不喜歡, 套用偏好
  FE->>WK: POST /api/v1/meal-plans/draft
  WK->>SEC: authorized
  SEC->>PG: FOR UPDATE users
  WK->>PG: 廚具, 家庭限制, 評價偏好, 本週即期食材, label 效期庫存
  WK->>PR: price_inputs, M6_MARKET_CACHE 已設定
  PR->>VOL: 讀 153 個食材 JSON 與 amis.json, 24 小時內有效
  opt 有超過 1 小時的檔案且距上次刷新超過 600 秒
    PR->>BG: 啟動 daemon thread
    BG->>BG: shopping_live.compare 逐項, 原子寫入 tmp 後 replace
  end
  PR-->>WK: offers, 空清單時回 503 PRICE_PENDING
  WK-->>SEC: 結束交易, 釋放鎖
  WK->>PL: build_plan 預算 人數 廚具 限制 報價 庫存 偏好
  alt BudgetShortfall
    PL-->>FE: 422 LOW_BUDGET 並告知可排天數
  else NoFeasiblePlan
    PL-->>FE: 422 NO_FEASIBLE_PLAN
  end
  PL-->>WK: total, 7 道, purchases
  WK->>LLM: chat_json 只送菜名, 即期食材, 偏好排序後菜名
  LLM-->>WK: order 為 0 到 6 的排列, 不合格或 LLMError 改用規則排程
  WK->>WK: 若重排改變庫存扣抵則 reprice, 超出預算則還原原順序
  WK->>WK: snapshot JSON expires=now+1800s, signature=HMAC-SHA256 JWT 金鑰 m6-draft 前綴
  WK-->>FE: 200 plan, mode, snapshot, signature, 不寫 DB
  U->>FE: 換掉第 N 天
  FE->>WK: POST /api/v1/meal-plans/swap snapshot signature day
  WK->>WK: compare_digest 簽章, 檢查 user_id 與 expires
  WK->>PG: 重新讀偏好 庫存 廚具 限制 報價
  WK->>PL: build_plan swap_day fixed skip previous
  WK-->>FE: 新 snapshot 與 signature
  U->>FE: 確認
  FE->>WK: POST /api/v1/meal-plans/confirm
  WK->>SEC: authorized, 鎖持有到 COMMIT
  WK->>PG: 依 draft_signature 查既有 plan
  alt 已存在
    WK-->>FE: 200 既有 id, 冪等
  else 新確認
    WK->>PG: 重新檢查低星與家庭限制, 有變更回 422 PLAN_CHANGED
    WK->>PG: INSERT weekly_meal_plans 與 7 筆 weekly_meal_plan_days
    WK->>PG: trim_plan_history 只保留 30 筆
    WK-->>FE: 201 id
  end
```

證據：`backend/weekly.py:57-58,66-107,110-164,167-214,231-252`、`backend/weekly_prices.py:100-135,145-187`、`alembic/versions/0012_draft_confirmation.py:13`。

### 6.3 今日推薦與食譜對話（含 LLM 退回）

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 recipes.ts
  participant RC as recipes router
  participant SEC as security.authorized
  participant PG as PostgreSQL
  participant CH as recipe_chat.parse
  participant SRC as TheMealDB 與 WebRecipeSource
  participant RR as llm_rerank.choose
  participant FB as FallbackLLMClient
  participant GM as Gemini 文字
  participant OL as Ollama Qwen

  U->>FE: 今日推薦 或 輸入想吃什麼
  FE->>RC: POST /api/v1/recipes/recommendations 或 /recipes/chat
  RC->>RC: Depends get_llm_client 每次請求讀 env 組裝 client
  opt 對話
    RC->>RC: diets.resolve 程式先解析飲食限制
    RC->>CH: parse message history settings
    CH->>FB: chat_json 需求解析 schema
    FB-->>CH: Wish 或 LLMError
    CH-->>RC: Wish, 失敗回 None 改用 rule_wish 關鍵字或一般推薦
    RC->>RC: diets.from_model 只加嚴不放寬
  end
  RC->>SEC: authorized 取庫存 廚具 限制, 立即結束交易
  opt 食譜庫候選不足
    RC->>SRC: 家中有過敏忌口時不查 TheMealDB, 只查中文網路食譜
    SRC-->>RC: 外部列, 失敗回空清單
  end
  RC->>SEC: authorized candidates_for 程式先篩忌口 過敏 廚具
  RC->>RR: choose candidates foods count
  RR->>FB: chat_json rerank-v3 只要 index
  FB->>GM: 若未冷卻, timeout 預設 15s, 最多 3 個型號
  alt Gemini 429 或 503 或逾時
    FB->>FB: cool 300 秒
    FB->>OL: /api/chat format=json, timeout 預設 20s
  end
  FB-->>RR: picks 或 LLMError
  RR-->>RC: 依 組別, 偏好, LLM 名次, 規則名次 排序, reason 由 rule_reason 產生
  Note over RR,RC: 任何 LLMError ValidationError 都退回規則分數排序, ranked_by 標記規則
  RC->>FB: translate 英文食譜, 失敗保留原文加警告
  RC->>SEC: authorized 重新計算候選, refresh 只保留仍合格的菜
  RC->>PG: INSERT recipe_recommendations recipes recipe_ingredients recipe_steps
  RC->>PG: save_web_recipes 寫入 recipe_catalog
  RC-->>FE: recipes, note, ranked_by, preferences
```

證據：`backend/recipes.py:234-291,307-456`、`backend/llm_rerank.py:95-114`、`backend/llm_client.py:136-194`、`backend/recipe_chat.py:61-69`、`backend/diets.py:184-195`、`backend/recipe_translate.py:22-32`。一次對話請求最多開 6 次以上 `authorized()` 交易，每次都對 `users` 下 `FOR UPDATE`。

### 6.4 即時比價

```mermaid
sequenceDiagram
  autonumber
  actor U as 會員
  participant FE as 前端 market.ts 或 shopping.ts
  participant SA as shopping_actions.live_prices
  participant SEC as security.authorized
  participant PG as PostgreSQL
  participant SL as shopping_live.compare
  participant POOL as ThreadPoolExecutor 10 執行緒
  participant HTML as 賣場 HTTPS
  participant PW as Playwright Chromium

  U->>FE: 對採買項目按查價
  FE->>SA: GET /api/v1/shopping/items/{id}/live-prices
  SA->>SEC: authorized
  SEC->>PG: FOR UPDATE users, 取項目名稱
  SEC-->>SA: 結束交易, 外部 I/O 前釋放鎖
  SA->>SL: compare name
  par 5 家賣場
    SL->>POOL: fetch 全聯
    POOL->>HTML: HTTPSConnection timeout 10s, 最多 3 次同主機 https 轉址, 回應上限 4 MB
  and
    SL->>POOL: fetch 好市多
    POOL->>PW: BoundedSemaphore 2, launch 6s, goto 9.5s, 等卡片 9.5s
    PW->>HTML: 渲染列表
  and
    SL->>POOL: fetch 聖德科斯 萬家福 愛買
  end
  SL->>SL: wait timeout 20s, 未完成的 cancel, 例外的賣場視為空
  SL->>SL: 正規化標題, 過濾調味與加工品, 換算每 100g, 選最低
  SL-->>SA: rows, selected, basis, observed_at
  SA-->>FE: 200 Cache-Control no-store
```

證據：`backend/shopping_actions.py:26-40`、`backend/shopping_live.py:218-265,282-319,342-385`。`cancel()` 只能取消尚未開始的 future，已在執行的 Chromium 會跑到自己的逾時為止；請求執行緒最多阻塞約 20 秒。

---

## 7. 部署

### 7.1 Compose 拓樸

| 檔案 | 角色 | 合併方式 | 證據 |
|---|---|---|---|
| `compose.yaml` | 開發 DB（`127.0.0.1:5433`），宣告 `pg_data`、`m6_markets` volume | 單獨使用或作為 base | `compose.yaml:1-21` |
| `compose.full.yaml` | overlay：`migrate`、`api`、`web` | `docker compose -f compose.yaml -f compose.full.yaml up -d --build` | `compose.full.yaml:1-105` |
| `compose.demo.yaml` | 期末展示，獨立 project `freshchef-modern-demo`，DB 不開主機 port，AI 與 SMTP 強制關閉，`avatar_init` 以 `network_mode: none` 只做 chown | **不可**與 base 合併 | `compose.demo.yaml:1-128` |
| `compose.e2e.yaml` | 瀏覽器 e2e 的隔離 PG（`15434`） | 獨立 | `compose.e2e.yaml:1-21` |
| `compose.restore.yaml` | 還原驗證，`network_mode: none`，無主機 port、無 bind | 獨立 | `compose.restore.yaml:1-21` |
| `compose.test.yaml` | pytest PG（`5434`） | 獨立 | `compose.test.yaml` |
| `compose.w2.yaml`、`compose.w2.mock.yaml` | W2 M2 本機驗證 | 獨立 | — |

啟動順序：`postgres` healthy → `migrate` 成功結束 → `api` healthy（`docker_runtime.py health` 打 `/api/v1/health`，同時驗證 DB 與 alembic head）→ `web` healthy（`compose.full.yaml:72-82,97-104`、`deploy/docker_runtime.py:43-46`、`backend/ops.py:26-49`）。

### 7.2 容器硬化

| 控制 | api / migrate | web | 證據 |
|---|---|---|---|
| 非 root | UID 10001 | `USER nginx` | `deploy/api.Dockerfile:13,30`、`deploy/web.Dockerfile:14` |
| 唯讀根檔案系統 + tmpfs `/tmp`（nosuid,nodev） | 有 | 有 | `compose.full.yaml:20-22,90-92` |
| `cap_drop: [ALL]`、`no-new-privileges` | 有 | 有 | `compose.full.yaml:23-24,93-94` |
| `init: true` | 有（回收 Chromium 子程序） | — | `compose.full.yaml:14` |
| 日誌輪替 10 MB x 3 | 有 | 有 | `compose.full.yaml:15-19,86` |
| 埠只綁 loopback | `127.0.0.1:8000` | `127.0.0.1:5173` | `compose.full.yaml:70-71,95-96` |
| 依賴鎖定 | `uv sync --locked --no-dev` | `npm ci` | `deploy/api.Dockerfile:8`、`deploy/web.Dockerfile:5` |
| 映像不含 `.env` | `.dockerignore` 白名單 | 同 | `.dockerignore` |

### 7.3 雲端與 GitHub Pages

```mermaid
flowchart LR
  dev["main 分支"] -->|"workflow_dispatch 手動"| ghpages["deploy-pages.yml<br/>VITE_API_ORIGIN 必須為 HTTPS origin"]
  ghpages --> pagesOut["GitHub Pages<br/>member 與 admin.html"]
  pagesOut -->|"CORS, Bearer token"| cloudApi["雲端 Docker 服務<br/>deploy/cloud.Dockerfile 單一實例"]
  cloudApi -->|"POSTGRES_SSLMODE verify-full 或 require"| cloudPg[("託管 PostgreSQL 16")]
  cloudApi --> disk[("持久磁碟<br/>AVATAR_DIRECTORY")]
```

`deploy/cloud_start.py` 在啟動前 fail-fast 檢查：`FRESHCHEF_PAGES_ORIGIN` 必須是精確的 HTTPS origin（`backend/cloud.py:6-13`）、DB TLS 模式、JWT 金鑰長度、頭像 URL 必須是 HTTPS；接著執行 `alembic upgrade head`、`scripts/check_db.py`，再以 `$PORT` 啟動 Uvicorn（`deploy/cloud_start.py:10-22`）。CORS 只允許該 origin 與固定的方法與 header（`backend/main.py:142-143`）。Pages workflow 只能手動觸發、只允許 `main`（`.github/workflows/deploy-pages.yml:2-3,13,30`）。雲端映像沒有建立 `/app/instance/markets/cache`，也沒有設定 `M6_MARKET_CACHE`，所以雲端的一週菜單會改用 DB 的 `price_comparisons`（`deploy/cloud.Dockerfile:13-14`、`backend/weekly.py:100-107`）。實機部署尚未驗收（`docs/operations/cloud-deploy.md`）。

### 7.4 CI

`.github/workflows/ci.yml` 有 7 個 job：`repository-policy`、`backend`（structure、observability runtime、migration、pytest 含 PG、`check_junit --require-pg 10`）、`frontend`（`check_frontend`、`npm ci`、build）、`docker-smoke`（full stack 啟動、HTTP smoke、重啟後檢查 schema）、`browser-e2e`（fixture 與 postgres 兩種 profile）、`backup-restore`、`demo-smoke`。每個 job 結尾都檢查鎖檔沒有變動。pytest 收集範圍包含 `backend/m2/tests`（`pyproject.toml:26`）。

---

## 8. 資料模型

### 8.1 Migration 歷史

`database/001_schema.sql` 是 V1.3.5 的 29 表 PostgreSQL 基線快照。`0001_baseline` 不重寫 DDL，而是在執行時讀這個 SQL 檔、以 `-- statement break` 分段執行（`alembic/versions/0001_baseline.py:9-13`）。之後的 migration 全部手寫；`alembic/env.py` 沒有 `target_metadata`，刻意不用 autogenerate（`alembic/env.py:4`）。含使用者資料的 downgrade 一律 `raise RuntimeError`（`0001_baseline.py:15-16`、`0008_recipe_preferences.py:27-29`）。

| Rev | 變更 | 證據 |
|---|---|---|
| 0001 | 29 表基線，來源 `database/001_schema.sql` | `alembic/versions/0001_baseline.py` |
| 0002 | `ingredients.batch_source`，CHECK `confirmed_intake` 或 `shopping_restock` | `0002_m3_batch_source.py:12-20` |
| 0003 | 新表 `recipe_catalog`（共用食譜庫，來源與授權） | `0003_recipe_catalog.py:10` |
| 0004 | `recipe_catalog.source_text` | `0004_recipe_catalog_source_text.py:8` |
| 0005 | 新表 `shelf_life_rules` | `0005_shelf_life_rules.py:9-31` |
| 0006 | 刪除 `shelf_life_rules`（改回程式規則） | `0006_drop_shelf_life_rules.py:9` |
| 0007 | `recipes.base_servings` | `0007_recipe_base_servings.py:10` |
| 0008 | `recipes.preference_key`、`preference_features`；新表 `recipe_ratings` | `0008_recipe_preferences.py:11-24` |
| 0009 | 資料 migration：新增 `food_categories` 的「海鮮」 | `0009_m2_seafood_category.py:11` |
| 0010 | `ingredients.review_pending`、`shelf_life` | `0010_inventory_review.py:12-13` |
| 0011 | `weekly_meal_plans.week_start` 與索引 `weekly_lookup`；新表 `weekly_meal_plan_days`（ON DELETE CASCADE） | `0011_weekly_days.py:19-27` |
| 0012 | `weekly_meal_plans.draft_signature` UNIQUE（確認冪等） | `0012_draft_confirmation.py:13` |

alembic head 為 `0012`，業務表共 32 張（29 + `recipe_catalog`、`recipe_ratings`、`weekly_meal_plan_days`）。ORM 映射 31 張，`ingredient_usage_logs` 只以 raw SQL 存取（`backend/models.py`、`backend/ingredients.py:146`）。

### 8.2 ERD（alembic head 0012）

```mermaid
erDiagram
  users ||--o{ user_sessions : "登入"
  users ||--o{ password_resets : "重設"
  users ||--|| family_settings : "設定"
  users ||--o{ family_members : "家人"
  family_members ||--o{ member_food_restrictions : "過敏忌口"
  admins ||--o{ admin_sessions : "登入"
  admins ||--o{ admin_logs : "稽核"
  users ||--o{ ingredients : "庫存批次"
  food_catalog ||--o{ ingredients : "主檔對應"
  ingredients ||--o{ ingredient_categories : "分類"
  food_categories ||--o{ ingredient_categories : "分類"
  food_catalog ||--o{ food_catalog_categories : "分類"
  food_categories ||--o{ food_catalog_categories : "分類"
  users ||--o{ user_kitchenware : "擁有"
  kitchenware_catalog ||--o{ user_kitchenware : "擁有"
  ingredients ||--o{ ingredient_usage_logs : "狀態變更"
  cooking_history ||--o{ ingredient_usage_logs : "完成料理"
  ingredients ||--o{ notifications : "即期提醒"
  users ||--o{ ocr_records : "辨識存證"
  users ||--o{ recipe_recommendations : "推薦請求"
  recipe_recommendations ||--o{ recipes : "產出"
  users ||--o{ recipes : "會員食譜快照"
  recipes ||--o{ recipe_ingredients : "食材"
  ingredients ||--o{ recipe_ingredients : "對應庫存"
  recipes ||--o{ recipe_steps : "步驟"
  recipes ||--o{ recipe_kitchenware : "所需廚具"
  kitchenware_catalog ||--o{ recipe_kitchenware : "所需廚具"
  recipes ||--o{ cooking_history : "完成"
  recipes ||--o{ recipe_ratings : "最新星等"
  users ||--o{ shopping_items : "採買"
  users ||--o{ weekly_meal_plans : "週菜單"
  weekly_meal_plans ||--|{ weekly_meal_plan_days : "七天"

  users {
    bigint id PK
    citext email UK
    varchar password_hash
    varchar display_name
    varchar avatar_url
    timestamptz last_login
  }
  user_sessions {
    bigint id PK
    bigint user_id FK
    varchar token_hash UK "JWT 的 SHA-256"
    timestamptz expires_at
    timestamptz revoked_at
  }
  admin_sessions {
    bigint id PK
    bigint admin_id FK
    varchar token_hash UK
    timestamptz expires_at
    timestamptz revoked_at
  }
  password_resets {
    bigint id PK
    bigint user_id FK
    varchar token_hash UK
    timestamptz expires_at "15 分鐘"
    timestamptz revoked_at
  }
  admins {
    bigint id PK
    citext username UK
    varchar password_hash
  }
  admin_logs {
    bigint id PK
    bigint admin_id FK
    varchar actor
    varchar action
    varchar result
  }
  family_settings {
    bigint user_id PK
    smallint servings
  }
  family_members {
    bigint id PK
    bigint user_id FK
    varchar name
  }
  member_food_restrictions {
    bigint id PK
    bigint member_id FK
    varchar kind "allergen avoid dislike"
    varchar name
  }
  food_categories {
    bigint id PK
    varchar name UK
    boolean active
  }
  food_catalog {
    bigint id PK
    varchar name
    varchar default_unit
  }
  food_catalog_categories {
    bigint catalog_id PK
    bigint category_id PK
  }
  kitchenware_catalog {
    bigint id PK
    varchar name
    boolean active
  }
  user_kitchenware {
    bigint user_id PK
    bigint kitchenware_id PK
  }
  ingredients {
    bigint id PK
    bigint user_id FK
    bigint catalog_id FK
    varchar name
    varchar storage
    varchar batch_source "0002"
    boolean review_pending "0010"
    varchar shelf_life "0010"
    varchar stock_status "remaining depleted"
    date purchase_date
    date expiry_date
    varchar expiry_source "label estimated unknown"
    timestamptz deleted_at "軟刪除"
  }
  ingredient_categories {
    bigint ingredient_id PK
    bigint category_id PK
  }
  ingredient_usage_logs {
    bigint id PK
    bigint user_id FK
    bigint ingredient_id FK
    bigint cooking_id FK
    varchar before_status
    varchar after_status
  }
  notifications {
    bigint id PK
    bigint user_id FK
    bigint ingredient_id FK
    varchar type "expiring expired"
    boolean read
    date expiry_date
  }
  ocr_records {
    bigint id PK
    bigint user_id FK
    jsonb result_json
    varchar status
  }
  recipe_recommendations {
    bigint id PK
    bigint user_id FK
    jsonb request_json
    varchar model
    varchar prompt_version
    varchar status
  }
  recipes {
    bigint id PK
    bigint user_id FK
    bigint recommendation_id FK
    varchar title
    int servings
    int base_servings "0007"
    varchar preference_key "0008"
    jsonb preference_features "0008"
    jsonb warnings
  }
  recipe_ingredients {
    bigint id PK
    bigint recipe_id FK
    bigint ingredient_id FK
    varchar name
    numeric quantity
    varchar unit
    boolean available
  }
  recipe_steps {
    bigint recipe_id PK
    int step_no PK
    text instruction
  }
  recipe_kitchenware {
    bigint recipe_id PK
    bigint kitchenware_id PK
  }
  recipe_ratings {
    bigint user_id PK
    varchar preference_key PK
    bigint recipe_id FK
    smallint stars "1 到 5"
    jsonb features
  }
  cooking_history {
    bigint id PK
    bigint user_id FK
    bigint recipe_id FK
    char request_id UK "冪等鍵"
    char request_hash
    jsonb result_json
  }
  recipe_catalog {
    bigint id PK
    varchar source UK "與 external_id 組合唯一"
    varchar external_id UK
    varchar source_url
    varchar source_license
    varchar title
    jsonb ingredients
    jsonb steps
    jsonb required_kitchenware
  }
  shopping_items {
    bigint id PK
    bigint user_id FK
    varchar name
    numeric quantity
    varchar unit
    boolean checked
  }
  price_comparisons {
    bigint id PK
    varchar store
    varchar product_name
    numeric price
    numeric package_quantity
    varchar unit
    varchar source_type "demo verified"
    timestamptz observed_at
  }
  food_nutrition {
    varchar id PK
    varchar name
    numeric energy
    numeric protein
    varchar source_version
  }
  weekly_meal_plans {
    bigint id PK
    bigint user_id FK
    varchar draft_signature UK "0012"
    date week_start "0011"
    numeric budget
    smallint people
    numeric estimated_total
    jsonb days
    jsonb purchases
  }
  weekly_meal_plan_days {
    bigint plan_id PK
    smallint day PK
    jsonb meal
  }
```

資料模型重點：

- 會員隔離靠複合 FK：子表以 `(user_id, id)` 參照父表，例如 `ingredient_usage_logs` 對 `ingredients (user_id,id)`、`cooking_history` 對 `recipes (user_id,id)`、`recipe_ratings` 對 `recipes (user_id,id)`（`database/001_schema.sql:235-258`、`alembic/versions/0008_recipe_preferences.py:13-21`）。
- 時間一律以 UTC 儲存（連線參數 `-c timezone=UTC`，`backend/db.py:24`），效期以 `Asia/Taipei` 的日期判斷（`backend/recognition.py:16-20`、`backend/inventory_rules.py` 的 `today_tw`）。
- `weekly_meal_plans.days` 與 `weekly_meal_plan_days.meal` 是同一份資料的兩種形狀：前者是整週 JSONB 快照，後者在 confirm 時逐日寫入，供單日評價使用（`backend/weekly.py:246-250`）。legacy `POST /meal-plans` 不寫 `weekly_meal_plan_days`（`backend/meal_plans.py:52-68`）。
- `price_comparisons` 只存 `demo` 與 `verified`；即時查價結果是暫時資料，不寫 DB（`backend/shopping_live.py:1`）。

### 8.3 非 DB 的持久資料

| 資料 | 位置與格式 | 寫入者 | 證據 |
|---|---|---|---|
| 報價快取 | `$M6_MARKET_CACHE/<食材>.json`：`{observed_at, rows:[{store, products}]}`，與 `amis.json`；超過 24 小時視為無效，超過 1 小時列入刷新 | 背景執行緒，`tmp` 寫完再 `replace` 原子更新 | `backend/weekly_prices.py:100-135,155-171` |
| 頭像 | `AVATAR_DIRECTORY` 內的檔案，DB 只存 URL | `POST /users/me/avatar` | `backend/avatar.py:20-24,61-94` |
| 食譜種子 | `data/recipes/freshchef_catalog.json`、`official_recipes.json`，由 scripts 匯入 `recipe_catalog` | CLI | `deploy/api.Dockerfile:25` |

---

## 9. 外部依賴

| 依賴 | 用途 | 啟用條件 | Timeout | Fallback | 成本 | 失敗模式 | 證據 |
|---|---|---|---|---|---|---|---|
| Gemini 視覺（`M2_GEMINI_MODEL`） | 拍照或收據辨識候選 | `GEMINI_API_KEY` 與合法模型名稱 | socket 90s | 無；使用者可手動新增 | 依 Google 計費，**目前無額度帳本也無限流** | 429 `M2_QUOTA_EXCEEDED`、503 `M2_PROVIDER_AUTH` 或 `SERVICE_UNAVAILABLE`、504 `M2_TIMEOUT` | `backend/m2_host.py:17-24,53-101`、`backend/m2/gemini_e_core.py:22` |
| Gemini 文字 LLM（`GEMINI_LLM_MODEL`，最多 3 個） | 需求解析、推薦排序、翻譯、週菜單排程 | `GEMINI_LLM_ENABLED=1` 與金鑰 | 預設 15s（1–120） | 下一個型號，再到 Ollama，最後規則；429/503/逾時冷卻 300s | 依 Google 計費，無上限 | 使用者照樣拿到規則結果，`ranked_by` 標規則 | `backend/llm_client.py:85-128,136-194` |
| Ollama（`OLLAMA_BASE_URL`、`OLLAMA_MODEL`） | 地端 LLM 備援、網頁食譜整理備援 | 兩個 env 皆設定 | 預設 20s（1–120），首次載入可能超時 | 規則 | 本機 GPU | 同上 | `backend/llm_client.py:49-83,159-169` |
| Tavily + Gemini 整理 | 網路食譜搜尋與結構化 | `WEB_RECIPES_ENABLED=1`、`TAVILY_API_KEY`、Gemini 或 Ollama 至少一個 | 預設 25s（夾在 5–60） | 只用食譜庫；結果在程序內快取 600s、64 筆 | Tavily 與 Gemini 計費 | 回空清單，note 說明 | `backend/web_recipes.py:30,35-37,71-84,331-343` |
| TheMealDB | 英文外部食譜 | `MEALDB_ENABLED=1`，且家中**沒有任何**過敏或忌口 | 預設 4s（1–15） | 食譜庫 | 免費 key `1` | 回空清單 | `backend/recipe_sources.py:167-177,237-243`、`backend/recipes.py:212` |
| 5 家賣場網站 | 即時比價、週菜單報價快取 | 永遠可用（M7）；M6 需 `M6_MARKET_CACHE` | 每連線 10s，整體等 20s；好市多 Chromium launch 6s、頁面 9.5s | 賣場失敗視為無商品；M6 沿用 24 小時內快取 | 免費；有被封鎖或改版風險 | 結果少一家；例外被吞掉沒有 log（M7 路徑） | `backend/shopping_live.py:218-265,296-319,342-362` |
| AMIS 批發行情 | 週菜單蔬菜價補充 | M6 快取刷新 | httpx 10s，**follow_redirects=True** | 沿用舊 `amis.json` | 免費 | 刷新失敗記 `log.exception` | `backend/weekly_amis.py:9-10,50`、`backend/weekly_prices.py:168-169` |
| SMTP | 密碼重設信 | `SMTP_HOST`、`SMTP_FROM` 等 | 10s，同步在請求內 | 無 | 依供應商 | 未設定時 forgot-password 對所有帳號一律回 500；寄送失敗只記通用錯誤 | `backend/mail_provider.py:17-52`、`backend/auth.py:85-102` |
| OpenAI-compatible（`AI_*`） | 歷史通道，目前只剩設定檢查與 CLI 探測 | `AI_ENABLED=1` | 預設 30s（1–120） | 回 503，不造假 | 依供應商 | — | `backend/ai_provider.py:23-96`、`backend/ops.py:109-110` |

**組態落差**：`compose.full.yaml` 的 api 服務沒有傳入 `GEMINI_LLM_ENABLED`、`GEMINI_LLM_MODEL`、`OLLAMA_*`、`TAVILY_API_KEY`、`WEB_RECIPES_ENABLED`、`MEALDB_ENABLED`（`compose.full.yaml:37-62`），映像也不含 `.env`（`backend/db.py:11` 的 `load_dotenv` 在容器內讀不到檔案）。因此 Docker 模式下，今日推薦與對話的 LLM、網路食譜、TheMealDB 都是靜默關閉，只剩規則推薦；Gemini 視覺因為 `GEMINI_API_KEY` 有傳入而仍可運作。

---

## 10. 安全

### 10.1 認證模型

```mermaid
sequenceDiagram
  participant C as Client
  participant A as auth router
  participant S as security
  participant PG as PostgreSQL
  C->>A: POST /auth/login
  A->>A: Limiter 同 email 10 次每分鐘, 同 IP 50 次每分鐘
  A->>PG: SELECT users FOR UPDATE, 不存在時以 DUMMY_HASH 比對防計時
  A->>S: issue role=user
  S->>PG: INSERT user_sessions token_hash=SHA-256 JWT, expires_at=now+3600s
  S-->>C: access_token HS256, iss freshchef-api, aud freshchef-user, jti
  C->>S: 之後每個請求 Bearer token
  S->>S: require 驗簽, 必填 sub role jti iat exp iss aud, aud 必須等於 freshchef 加 role
  S->>PG: authorized FOR UPDATE principal, 查 session 未撤銷且未過期
  C->>A: POST /auth/logout
  A->>PG: user_sessions.revoked_at=now
```

| 控制 | 內容 | 證據 |
|---|---|---|
| Token | HS256，TTL 3600 秒，`JWT_SECRET_KEY` 至少 32 bytes，否則 500 | `backend/security.py:13,28-32,37-44` |
| 雙重驗證 | JWT 驗簽後，還要在 DB 找到未撤銷、未過期且 hash 相符的 session，所以登出與重設密碼能立即讓 token 失效 | `backend/security.py:52-82` |
| 角色分離 | `user` 與 `admin` 用不同的表、不同的 audience；角色不符回 403 | `backend/security.py:15,52-69` |
| 密碼 | Werkzeug `generate_password_hash`；帳號不存在時用 `DUMMY_HASH` 比對，避免從回應時間推測帳號 | `backend/auth.py:19,26-27` |
| 防帳號列舉 | forgot-password 不論帳號是否存在都回同一句話 | `backend/auth.py:20,85-102` |
| 重設密碼 | 一次性 token，15 分鐘；成功後撤銷所有 session 與其他重設 token | `backend/auth.py:96,104-124` |
| 前端 token | `sessionStorage`，401/403 時清除 | `frontend/src/api.ts:12-16,39` |

### 10.2 Rate limit

`Limiter` 是程序內的滑動視窗（最多 10000 個 bucket），只用在 `login`、`forgot`（5 次）與 `admin-login`（超過時回 403）（`backend/auth.py:29-51,70,87,151`）。

已知缺口：

- Uvicorn 以 `--no-proxy-headers` 啟動（`deploy/docker_runtime.py:66`、`deploy/cloud_start.py:22`），在 nginx 或雲端 ingress 後面，`request.client.host` 是代理的 IP。因此 IP bucket 實際上是「所有使用者共用一個 bucket」，同時有 50 次登入嘗試就會讓其他人也被擋。
- `POST /ingredients/recognize`（付費 Gemini）、`/recipes/chat`、`/shopping/live-prices` 都沒有限流。

### 10.3 上傳與請求大小

| 層 | 限制 | 證據 |
|---|---|---|
| nginx | `client_max_body_size 8m`，header 15s、body 30s 逾時，超過回 JSON 413 | `deploy/nginx.conf:28-39` |
| ASGI `ResponseSafetyMiddleware` | API 寫入請求在解析前緩衝並限制 8 MiB；Content-Length 重複、非數字或與實際長度不符回 400 | `backend/http_safety.py:4,35-75` |
| recognize 路由 | 再限制 5 MiB 加 64 KiB 的 multipart 總量，`max_files=1,max_fields=1`，只接受 `file` 與 `consent` | `backend/recognition.py:47-66` |
| 影像處理 | 只接受靜態 JPEG/PNG，2000 萬像素上限，攔截 decompression bomb，去 EXIF 後重新編碼為 JPEG | `backend/recognition_rules.py:12-34` |
| 頭像 | 5 MiB | `backend/avatar.py:18,37,64` |
| JSON 欄位 | Pydantic 嚴格模式；週菜單 snapshot 上限 100000 字元，signature 必須是 64 位 hex | `backend/inventory_schemas.py:8-9`、`backend/weekly.py:52-54` |

### 10.4 SSRF 與對外呼叫

- 對外 URL 不接受使用者輸入：賣場 URL 是固定模板（`backend/shopping_live.py:13-19`），Gemini、Tavily、TheMealDB 都是常數主機（`backend/llm_client.py:85`、`backend/web_recipes.py:30`、`backend/recipe_sources.py:168`）。
- 網路食譜的 `source_url` 只接受 https、沒有帳密、1000 字以內（`backend/web_recipes.py:86-91`）。
- 賣場轉址最多 3 次，而且只允許同主機的 https（`backend/shopping_live.py:282-293`）；商品連結若不同主機就改回賣場列表頁（`backend/shopping_live.py:368-371`）。
- LLM 與 MealDB 一律 `ProxyHandler({})` 加 `NoRedirect`；`OLLAMA_BASE_URL` 不得帶帳密、只允許 http(s)；`AI_BASE_URL` 外部必須 https，只有 loopback 可用 http（`backend/llm_client.py:52-55`、`backend/ai_provider.py:29-37`）。
- 例外：AMIS 用 `httpx` 且 `follow_redirects=True`（`backend/weekly_amis.py:50`），沒有限制轉址目標主機。

### 10.5 秘密與瀏覽器

| 項目 | 現況 | 證據 |
|---|---|---|
| 秘密來源 | 只從環境變數讀；compose 對 `JWT_SECRET_KEY`、DB 密碼使用 `:?` 強制要求 | `compose.full.yaml:3-4,39` |
| 週菜單草稿簽章 | 與 JWT 共用 `JWT_SECRET_KEY`，以 `m6-draft:` 前綴做 domain separation | `backend/weekly.py:57-58` |
| 日誌 | 不記 prompt、使用者原文、例外文字、URL、IP（見第 11 節） | `backend/observability.py:1-5`、`backend/llm_client.py:35-42` |
| 回應標頭 | `nosniff`、`DENY`、`no-referrer`、Permissions-Policy；API 加 `no-store` | `backend/http_safety.py:7-13` |
| CSP | 靜態頁 `default-src 'self'`、`script-src 'self'`、`frame-ancestors 'none'` | `deploy/nginx.conf:57` |
| XSS | 前端大量以字串組 HTML 寫入 `innerHTML`（例如 `frontend/src/member.ts:39,94`），防護依賴每處手動 escape；CSP 禁止 inline script 是第二道防線 | `frontend/src/member.ts:39` |
| 公開端點 | `GET /shopping/prices` 不需登入 | `backend/prices.py:31-32` |

---

## 11. 可觀測性

| 元件 | 行為 | 證據 |
|---|---|---|
| Request ID | 每個請求產生 32 位 hex，放進 `scope.state` 與 `X-Request-ID` 回應標頭；nginx log 記錄 `api_request_id` 以便串接 | `backend/observability.py:143-162`、`deploy/nginx.conf:9-10` |
| 事件日誌 | logger `freshchef.events` 輸出單行 JSON：`request`（method、路由範本、status、duration）、`service`（ai_text、ai_vision、smtp）、`llm`（model、task、outcome、duration） | `backend/observability.py:40-42,81-91,181-188`、`backend/llm_client.py:44-47` |
| 隱私規則 | 路由只取程式定義的範本（不取實際 path）；不記 query、header、body、IP、例外文字；第三方 log 由 `SafeRuntimeFormatter` 只輸出 component 與 level | `backend/observability.py:45-52,129-132`、`deploy/logging.json` |
| Monitor | 程序內統計：總數、狀態分類、平均與 P95（256 筆樣本）、最近 20 筆、外部服務結果；`scope` 明確標為 `single_process` | `backend/observability.py:55-105` |
| 健康檢查 | `/health/live` 只代表程序活著；`/health` 與 `/health/ready` 會用獨立短逾時連線（connect 2s、statement 1.5s）確認 DB 可連且 `alembic_version` 等於 head，結果快取 5 秒，同時只跑一個 probe | `backend/ops.py:26-99` |
| 後台狀態 | `GET /admin/system-status` 回 Monitor 快照與外部服務設定檢查（不外送） | `backend/ops.py:101-130` |
| 未涵蓋 | 沒有 metrics exporter、trace、告警；Gemini 視覺、Tavily、賣場、AMIS 沒有 `observe_service` 計數；M7 比價的賣場失敗被吞掉沒有 log | `backend/observability.py:27`、`backend/shopping_live.py:352-354` |

---

## 12. 擴展性與已知限制

目前的部署是單一 Uvicorn 程序（`deploy/docker_runtime.py:64-67`），雲端文件也要求單一實例（`docs/operations/cloud-deploy.md` 第 2 節）。下列限制在這個前提下可以接受，但會阻擋多 worker 或多副本。

### 12.1 程序內狀態

| 狀態 | 位置 | 多副本時的後果 | 建議 |
|---|---|---|---|
| 登入 `Limiter` | `backend/auth.py:29-45`、`backend/main.py:53` | 每個副本各算各的，防暴力破解失效 | 移到 PG 或 Redis；同時修正代理 IP 問題 |
| LLM 冷卻 `_cooling` | `backend/llm_client.py:126-134` | 每個副本各自撞 429 才冷卻 | 可接受；或移到共用儲存 |
| 網路食譜快取 `_cache` | `backend/web_recipes.py:71-84` | 命中率下降，Tavily 成本增加 | 改存 `recipe_catalog`（已有 `save_web_recipes`） |
| 價格刷新節流 `_next_refresh`、`_refresh_lock` | `backend/weekly_prices.py:28-29,138-152,183-186` | 多個副本同時爬同一批賣場；磁碟快取沒有跨程序鎖 | PG advisory lock，或改成獨立排程 job |
| Monitor | `backend/observability.py:55-105` | 統計只代表一個副本 | 改用 Prometheus 等外部 metrics |
| `DatabaseProbe` | `backend/ops.py:52-69` | 無害 | — |

### 12.2 每個請求都 `FOR UPDATE`

`authorized()` 每次都對 `users`（或 `admins`）列下 `SELECT ... FOR UPDATE`（`backend/security.py:71-82`），讀取請求也一樣。同一位會員的並行請求因此被序列化；一次對話推薦會進出這個鎖 6 次以上（第 6.3 節），一次 recognize 2 次（第 6.1 節）。部分寫入流程依賴這個隱含的序列化，例如 `trim_plan_history` 的註解（`backend/weekly.py:221`）與 `confirm` 的冪等檢查（`backend/weekly.py:236-240`）。

建議：拆成不加鎖的 `get_current_principal` 與只在寫入 service 內顯式 `with_for_update()`；拆之前先為 photo-intake、confirm、restock 補並發測試。

### 12.3 Playwright 與爬蟲在請求路徑

`/shopping/live-prices` 與 `/shopping/items/{id}/live-prices` 在請求執行緒同步呼叫 `compare()`：全域 10 執行緒池、Chromium 同時最多 2 個、整體等待 20 秒（`backend/shopping_live.py:218,342-350`）。FastAPI 的同步路由跑在 AnyIO 預設執行緒池，幾個並行查價就能占滿 API 的工作執行緒，影響其他所有端點。`fetch` 在 Playwright 不可用時靜默退回空結果（`backend/shopping_live.py:259-265`）。M6 已經示範正確做法：背景刷新加磁碟快取（`backend/weekly_prices.py:1,174-187`）。

建議：M7 改用同一個快取（15 分鐘 TTL），未命中時回 202 加輪詢，加每會員限流，並把每家賣場拆成 `PriceSource` adapter。

### 12.4 Gemini 呼叫沒有上限

`m2_host.recognize` 呼叫 `infer(...)` 時沒有傳 `ledger`（`backend/m2_host.py:89-92`），m2 核心的預留與結算機制因此不會啟用（`backend/m2/gemini_e_core.py:215-242`），recognize 路由也沒有限流。任何登入會員都能無上限觸發付費視覺呼叫。文字 LLM（`GEMINI_LLM_*`）同樣沒有每日上限。

建議：補完宿主端 Ledger（每會員與全站每日上限，以 DB 計數，超過回既有的 429 `M2_QUOTA_EXCEEDED`）之前，正式環境不要設定 `GEMINI_API_KEY`。

### 12.5 其他限制

| 限制 | 證據 |
|---|---|
| 週菜單草稿每次讀 154 個快取檔（153 個食材加 `amis.json`），沒有記憶體快取 | `backend/weekly_prices.py:16,100-135` |
| SMTP 在請求內同步寄送，最長阻塞 10 秒 | `backend/mail_provider.py:44-46`、`backend/auth.py:97-101` |
| `GET /notifications` 每次都寫入 | `backend/notifications.py:21-45` |
| 設定分散在多個檔案的 `os.getenv`，多數在請求時才讀，缺設定要等到請求時才 500 | `backend/security.py:29`、`backend/mail_provider.py:17-31`、`backend/llm_client.py:159-194` |
| `models.py` 單檔且中段 import，Alembic 沒有 schema 漂移檢查 | `backend/models.py:63-65,152-154`、`alembic/env.py:4` |
| 頭像存本機磁碟，雲端沒有持久磁碟時重新部署會遺失 | `docs/operations/cloud-deploy.md` 第 2 節 |
| DB 連線池使用 SQLAlchemy 預設大小，`pool_timeout=5` | `backend/db.py:22-24` |

### 12.6 多副本前的必要改動

1. Limiter 移出程序，並修正代理後的 client IP（設定 `--forwarded-allow-ips` 為已知代理）。
2. M6 價格刷新改成單一排程 job（或 PG advisory lock）；M7 比價離開請求路徑。
3. Gemini Ledger 與每會員限流。
4. `authorized()` 鎖拆分。
5. 頭像改成物件儲存。
6. Metrics 外部化。

---

## 13. ADR 清單

| ADR | 標題 | 狀態 |
|---|---|---|
| ADR-0001 | 基線 SQL 加手寫 Alembic | Accepted |
| ADR-0002 | LLM 只排序，不做決策 | Accepted |
| ADR-0003 | 報價快取放 Docker volume | Accepted（暫行） |
| ADR-0004 | m2 vendored，經 facade 存取 | Accepted（facade 待補） |
| ADR-0005 | 週菜單草稿用 HMAC 無狀態快照 | Accepted |
| ADR-0006 | 前端無框架 MPA | Accepted |
| ADR-0007 | 後端 feature-sliced | Proposed |
| ADR-0008 | v1.3.5 YAML 凍結加擴充 overlay | Accepted |
| ADR-0009 | 過敏規則只會更嚴 | Accepted |

### ADR-0001 基線 SQL 加手寫 Alembic

- **背景**：原系統是 MySQL 版 V1.3.5，29 張表與資料字典是交付契約，`scripts/check_structure.py` 會驗證表數。ORM 只覆蓋已遷移的模組。
- **決策**：`database/001_schema.sql` 保存 PostgreSQL 基線，`0001_baseline` 在執行時讀檔執行（`alembic/versions/0001_baseline.py:9-13`）。之後每次變更手寫 migration，不用 autogenerate（`alembic/env.py:4`）；含使用者資料的 downgrade 一律拒絕。
- **後果**：基線與原規格一對一，可審查；代價是 ORM 與 schema 可能漂移（`ingredient_usage_logs` 至今沒有 ORM），需要 CI 在 `upgrade head` 後比對 schema 快照。不做 squash migration。

### ADR-0002 LLM 只排序，不做決策

- **背景**：LLM 可能編造食譜、寫錯日期、忽略過敏原，而且會有額度與逾時問題。
- **決策**：程式先依忌口、過敏、廚具篩出候選；LLM 只能回候選的 index，用 Pydantic 驗證；理由由 `rule_reason` 依真實資料產生；任何失敗退回規則分數排序（`backend/llm_rerank.py:1-8,95-114`）。週菜單的 LLM 只能回 0 到 6 的排列，重排若破壞庫存扣抵或預算就還原（`backend/weekly.py:66-79,154-160`）。對話的回覆文字一律由程式組成（`backend/recipes.py:316`）。
- **後果**：沒有 LLM 時功能完整可用（Docker 預設就是如此），安全規則不依賴模型；代價是推薦的多樣性與自然語言能力受限。

### ADR-0003 報價快取放 Docker volume

- **背景**：一週菜單需要約 150 種食材的報價，逐一即時爬取要數分鐘，不可能放在請求內。
- **決策**：`m6_markets` named volume 存每個食材一個 JSON；請求只讀檔，過期時由背景 daemon thread 刷新，節流 600 秒，`tmp` 加 `replace` 原子寫入（`backend/weekly_prices.py:145-187`、`compose.full.yaml:59-61`）。lifespan 可以預熱（`backend/main.py:37-42`）。
- **後果**：不必新增表，容器重建後快取仍在；代價是只能單程序、每次請求讀 154 個檔、雲端映像沒有這個路徑（退回 DB 報價）。長期改存 `price_comparisons`（`source_type=live`）加 advisory lock。

### ADR-0004 m2 vendored，經 facade 存取

- **背景**：M2 辨識引擎由另一組開發，有自己的測試、`MANIFEST.sha256` 與提交基準（`backend/m2/README.md`）。
- **決策**：程式原封放在 `backend/m2/`，宿主透過 `m2_host.build_service()` 注入金鑰、模型、傳輸與主檔查詢（`backend/m2_host.py:53-101`），app 只持有 `app.state.m2_food` 這個 callable（`backend/main.py:54`），測試可注入替身。
- **後果**：m2 可以獨立更新與驗證；目前宿主仍直接 import 5 個 m2 內部模組（第 4.1 節），facade 尚未完成。修改 m2 要同步重算 MANIFEST。

### ADR-0005 週菜單草稿用 HMAC 無狀態快照

- **背景**：使用者會反覆產生草稿與換菜，只有少數會確認；把每份草稿寫 DB 會累積垃圾資料，也需要清理 job。
- **決策**：draft 與 swap 回傳 JSON snapshot 加 `HMAC-SHA256(JWT_SECRET_KEY, "m6-draft:" + snapshot)`，30 分鐘到期，綁定 `user_id`（`backend/weekly.py:57-58,167-180`）。只有 confirm 寫 DB，以 `draft_signature` UNIQUE 做冪等（`alembic/versions/0012_draft_confirmation.py:13`、`backend/weekly.py:237-240`），並在確認時重新檢查評價與家庭限制。
- **後果**：草稿不占 DB，伺服器可水平擴展；代價是 snapshot 最大 100 KB 往返、與 JWT 共用金鑰（輪替 JWT 金鑰會讓所有草稿失效），payload 結構錯誤時會變成 500。建議新增 `DRAFT_SIGNING_KEY`，未設定時退回 JWT 金鑰以維持相容。

### ADR-0006 前端無框架 MPA

- **背景**：專題團隊以 HTML、CSS、TypeScript 為共同技能；原交付規格要求不用 React/Vue（`docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md` 技術棧表）。
- **決策**：Vite 打包兩個入口（`index.html` 會員、`admin.html` 管理者），會員端用 hash 路由；部署是 nginx 靜態檔加同源代理，或 GitHub Pages 加 `VITE_API_ORIGIN`（`frontend/vite.config.ts`、`frontend/src/api.ts:1-6`）。
- **後果**：沒有執行期依賴、打包小、CSP 可以很嚴格；代價是 `member.ts` 成為 god module、字串拼 HTML 加 `innerHTML` 的 XSS 風險、沒有元件測試。先以 tagged template 自動 escape 加事件委派改善，是否導入 lit-html 之後再評估。

### ADR-0007 後端 feature-sliced（Proposed）

- **背景**：`backend/` 根層 70 個檔案平鋪，沒有 service 與 repository 層，router 互相 import（第 4.1 節）。團隊是一人負責一個 M 模組。
- **決策**：採用第 4.3 節的 `modules/<feature>/{router,service,repository,schemas,rules}.py`，加上 `core`、`api`、`db`、`domain`、`integrations` 共用層，以 import-linter 強制依賴方向。頂層 package 名稱維持 `backend`；舊路徑以 `sys.modules` 別名相容一個版本。
- **後果**：一個功能的程式集中在一個資料夾，與責任歸屬一致，可以用 fake repository 做單元測試；代價是遷移期間新舊路徑並存，`scripts/check_structure.py` 與部分測試的路徑寫死要先改。

### ADR-0008 v1.3.5 YAML 凍結加擴充 overlay

- **背景**：`docs/FreshChef_API_V1.3.5.yaml` 是原 60 支 API 的驗收契約，受 SHA256 鎖定；W2 之後新增的端點不能改這份檔案。
- **決策**：`/openapi.yaml` 原樣提供凍結檔；Swagger 用的 `/openapi.json` 只保留原 YAML 中且已實作的操作，再 overlay `W2_M2_API.yaml` 與 `W2_PHOTO_INTAKE_API.yaml`（`backend/main.py:92-138`）。其他擴充端點列在 `docs/api_extensions.md`。
- **後果**：原契約永遠可驗證；代價是擴充端點（例如 `/meal-plans/draft`、`/shopping/live-prices`）不在 Swagger 裡，前端型別只能手寫。建議 CI 另外產出 `openapi.generated.yaml` 作為現況契約。

### ADR-0009 過敏規則只會更嚴

- **背景**：過敏誤判會造成實際傷害，LLM 的理解不可靠。
- **決策**：飲食限制由程式先解析（`diets.resolve`）；LLM 聽出的限制只能合併進來，不能取消使用者說過的（`backend/diets.py:184-195`）。過敏與忌口在產生候選時由程式檢查，不交給 LLM（`backend/llm_rerank.py:3-4`）。家中有任何限制時不查無法做中文忌口檢查的 TheMealDB（`backend/recipes.py:212`）；完成料理時含家庭過敏食材一律拒絕（`backend/recipes.py:601-609`）；週菜單 confirm 時重新檢查（`backend/weekly.py:243-245`）。
- **後果**：寧可少推薦也不誤推；代價是有限制的家庭可選菜色較少。規則目前是字串包含加 regex，下一步改成資料檔，加上 table-driven 與 property test，保證每個過敏原至少命中一次。
