# 02 容器與元件

> 範圍：§3–§4

本篇說明執行時有哪些容器（C4 Level 2），以及後端程式內部怎麼分組（C4 Level 3），包含現況與提案的目標分層。各模組的類別與函式細節見 [class-diagrams.md](../class-diagrams.md)，檔案與目錄導覽見 [codebase-map.md](../codebase-map.md)，前端見 [frontend.md](../frontend.md)。

上一份：[01 概述與系統脈絡](01-overview-and-context.md)　｜　[回索引](../system-design.md)　｜　下一份：[03 資料流與時序](03-flows-and-sequences.md)

---

## 3. C4 Level 2：Container

這張圖回答：執行時有哪些容器與儲存體，瀏覽器的請求怎麼到達 API 與資料庫。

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

**表：容器清單**

| Container | 技術與設定 | 責任 | 證據 |
|---|---|---|---|
| web | nginx 1.28-alpine，非 root，`read_only`，`client_max_body_size 8m`，靜態頁 CSP，隱私 log format（不記 URL/IP） | 提供 member/admin 兩個入口；把 `/api/`、`/media/`、Swagger 代理到 api | `deploy/web.Dockerfile`、`deploy/nginx.conf:8-10,25-60` |
| api | Uvicorn 單一程序（沒有 `--workers`），`--no-proxy-headers --no-access-log`，JSON 日誌設定 | 全部 HTTP API、外部整合、背景價格刷新執行緒 | `deploy/docker_runtime.py:49-67`、`deploy/api.Dockerfile` |
| Chromium | Playwright 安裝在映像 `/opt/ms-playwright`，build 時實測可啟動 | 只用於好市多的動態列表渲染 | `deploy/api.Dockerfile:17-20,31`、`backend/shopping_live.py:221-247` |
| migrate | 與 api 同映像，`restart: "no"`，api 依賴它 `service_completed_successfully` | 套用 Alembic 到 head，再驗證 schema | `compose.full.yaml:26-33,72-76`、`deploy/docker_runtime.py:58-61` |
| postgres | `postgres:16`，只綁 `127.0.0.1:5433`，`TZ=UTC`，pg_isready healthcheck | 唯一的持久化資料庫 | `compose.yaml:3-18` |
| m6_markets volume | 每個食材一個 JSON（153 個）加 `amis.json` | 一週菜單的報價快取，讓爬蟲離開請求路徑 | `compose.full.yaml:59-61,64`、`backend/weekly_prices.py:16,100-135` |
| avatars | bind mount，`create_host_path: false` | 頭像檔案 | `compose.full.yaml:65-69` |

前端是兩個入口的 MPA：`frontend/vite.config.ts` 的 `rollupOptions.input` 定義 `member`（`index.html`）與 `admin`（`admin.html`）。會員端在 `frontend/src/member.ts:25,62,153` 以 hash 路由切頁，token 存在 `sessionStorage`（`frontend/src/api.ts:12-16`）。`api()` 會拒絕角色與路徑不一致的呼叫（`frontend/src/api.ts:24-27`）。細節見 [frontend.md](../frontend.md)。

---

## 4. C4 Level 3：Component

### 4.1 現況：後端模組依領域分組

`backend/` 根層有 71 個 `.py`（`d7d56db` 時為 70 個，之後新增 `recognition_quota.py`），另有 `d7d56db` 新增的 `backend/api/`（`deps.py`、`envelope.py`）與 `backend/core/`（`audit.py`、`paths.py`，之後加入 `ratelimit.py`）兩個共用子套件。根層有 15 個檔案定義 `APIRouter`（`auth`、`avatar`、`family`、`ingredients`、`masters`、`meal_plans`、`notifications`、`nutrition`、`ops`、`prices`、`recipes`、`recognition`、`shopping`、`shopping_actions`、`weekly`）。分層只靠檔名後綴（`*_rules.py`、`*_schemas.py`），沒有 service 與 repository 層，router 直接寫 SQL。

這張圖回答：現況後端模組怎麼依領域分組，彼此怎麼互相 import。

```mermaid
flowchart LR
  main["main.py<br/>create_app, 例外處理, OpenAPI 合併"]

  subgraph platform ["平台"]
    auth["auth.py<br/>router"]
    apishared["api/deps.py, api/envelope.py<br/>Member Ident ok message"]
    coreshared["core/audit.py, core/paths.py<br/>core/ratelimit.py Limiter, rate"]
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
    quota["recognition_quota.py<br/>每日 Gemini 額度"]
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
  recognition --> quota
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
  shopping --> coreshared
  recipes -->|"owned, cat_map, change_stock_status"| ingredients
  mealplans -->|"restrictions_for, snapshot"| recipes
```

**表：現況的結構問題**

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

**表：現況中值得保留的設計**

| 設計 | 證據 |
|---|---|
| LLM 只能回候選 index，理由由程式依真實效期產生；任何失敗退回規則排序 | `backend/llm_rerank.py:1-8,95-114` |
| 所有對外 HTTP：不走環境代理（`ProxyHandler({})`）、不跟隨轉址（`NoRedirect`）、回應大小上限、`strict_json` 拒絕重複 key 與 NaN | `backend/ai_provider.py:9-11,56-64`、`backend/llm_client.py:15,74-76` |
| 外部 I/O 不在 DB 交易或會員列鎖內等待 | `backend/shopping_actions.py:34-40`、`backend/recipes.py:255-270,272-291` |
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

這張圖回答：目標架構的依賴方向應該長什麼樣子（提案）。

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

上一份：[01 概述與系統脈絡](01-overview-and-context.md)　｜　[回索引](../system-design.md)　｜　下一份：[03 資料流與時序](03-flows-and-sequences.md)
