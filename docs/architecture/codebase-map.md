# FreshChef 程式碼地圖與重整提案

> 狀態：**提案，尚未執行**。本文不搬、不改任何檔案；所有 `->` 都是建議。
> 基準：分支 `refactor/architecture-restructure`，`git ls-files` 共 904 個追蹤檔（2026-12-24）。
> 舊版目標結構在 [review-2026-12-24.md](review-2026-12-24.md) §5。該節寫成時 `backend/api/`、`backend/core/`、`backend/recognition_quota.py`、`core/ratelimit.py`、`tests/test_layering.py`、alembic `0013` 都還不存在，本文已對照現況調整（見 §3.1）。
> 相關文件：[api-map.md](api-map.md)、[data-flow.md](data-flow.md)、[class-diagrams.md](class-diagrams.md)、[system-design.md](system-design.md)。

---

## 1. 專案一覽

### 1.1 頂層樹（depth 2）

圖例：`[R]` 執行期（會進 Docker 映像或被 app 讀取）、`[B]` 建置 / CI / 本機工具、`[D]` 文件、`[DATA]` 資料。

```
FreshChef/
├─ backend/            [R]    FastAPI 後端（75 個 .py + 資料檔，104 個追蹤檔）
│  ├─ api/ core/              共用層：依賴注入、回應 envelope、稽核、路徑、限流
│  ├─ m2/                     vendored 的拍照辨識引擎（有 MANIFEST.sha256，不改）
│  ├─ data/                   storage_rules.json、200 樣食材 csv/json
│  └─ *.py                    其餘 66 個平鋪模組（見 §2）
├─ frontend/           [R]    Vite + TypeScript 前端（337 檔，其中 304 張食材圖）
│  ├─ src/ (33 檔)            member.ts / admin.ts 兩個入口
│  └─ public/assets/          ingredients/*.webp x304、cat.svg
├─ alembic/            [R]    DB migration，0001-0013
├─ database/           [DATA] 001_schema.sql、seed.sql、mysql_*_reference.sql、recipes/ 原始食譜資料（163 檔）
├─ data/recipes/       [R]    4 份食譜 JSON（兩份被 Docker 映像 COPY）
├─ templates/          [DATA] verified_prices.csv（採買價格匯入範本）
├─ deploy/             [R]    api / cloud / web 三個 Dockerfile、nginx.conf、logging.json、啟動腳本
├─ scripts/            [B]    33 支維運 / 匯入 / gate 腳本（api 映像會整包 COPY）
├─ tests/              [B]    97 檔：79 個 test_*.py（含 26 個 test_pg_*，需要 PostgreSQL）+ fixtures
├─ e2e/                [B]    Playwright 瀏覽器 E2E 的 fixture 與流程
├─ postman/            [B]    Postman collection（check_structure 寫死）
├─ docs/               [D]    112 檔（其中 archive 67 檔）
├─ .github/            [B]    ci.yml、deploy-pages.yml、issue / PR 範本
├─ compose.yaml                 [B] 基底：PostgreSQL
├─ compose.full.yaml            [B] 疊在基底上：api + web
├─ compose.test.yaml            [B] pytest 用的 PG（5434）
├─ compose.e2e.yaml             [B] 瀏覽器 E2E 獨立環境
├─ compose.restore.yaml         [B] 備份還原演練（獨立、無網路）
├─ compose.demo.yaml            [B] 期末展示（獨立 standalone）
├─ compose.w2.yaml              [B] W2 本機環境的映像名 override
├─ compose.w2.mock.yaml         [B] W2 用 mock M2 取代 api command
├─ pyproject.toml uv.lock       [B] Python 依賴與鎖檔
├─ requirements-e2e.txt         [B] 瀏覽器 E2E 的 pip 依賴（CI 與 check_repository 引用）
├─ alembic.ini .python-version .nvmrc .env.example .dockerignore .gitattributes .gitignore
├─ Start-M6.cmd                 [B] 某位成員本機啟動 M6 的 Windows 批次檔（無人引用）
└─ README.md CHANGELOG.md       [D]
```

### 1.2 backend/（現況，depth 3）

```
backend/
├─ __init__.py
├─ main.py                          app 工廠 + 掛 14 個 router + CORS + OpenAPI 合併
├─ api/    deps.py envelope.py
├─ core/   audit.py paths.py ratelimit.py
├─ m2/     camera_image.py gemini_e_core.py ingredient_classification.py intake_adapter.py
│          intake_names.py intake_projection.py name_specs.py team_recognition.py
│          data/ (3 json)  gemini_e_assets/ (3 檔)  tests/ (4 檔)
│          MANIFEST.sha256 README.md requirements*.txt settings.example.toml
├─ data/   storage_rules.json ingredient_names_200.json ingredients-200.csv
└─ 66 個平鋪 .py                    見 §2
```

### 1.3 其他資料夾（depth 3，大目錄以數量代替）

```
frontend/
├─ index.html admin.html vite.config.ts tsconfig.json package.json package-lock.json
├─ public/assets/ingredients/        304 張 .webp（abalone.webp ...）
├─ public/assets/cat.svg
└─ src/                              33 檔
   ├─ 入口      member.ts admin.ts
   ├─ 共用      api.ts common.ts
   ├─ 功能      dashboard inventory recipes shopping shopping_actions market market_rules
   │            meal_plans nutrition notifications household ratings recognition
   │            photo-intake intake-storage ingredient-art ingredient-art-map
   │            admin_prices admin_status
   └─ 樣式      style.css integration.css weekly_history.css

tests/
├─ conftest.py w2_m2_mock.py w2_m2_smoke.py
├─ fixtures/photo_intake/samples/     README.md + 14 張 Screenshot*.png
└─ test_*.py                          79 檔（其中 test_pg_*.py 26 檔）

scripts/                              33 檔
├─ gate / CI   check_structure check_repository check_frontend check_junit check_docker check_db
│              check_services check_observability_runtime release_acceptance release_pg_preflight
├─ 資料匯入    import_official_recipes import_recipe_library import_freshchef_catalog
│              import_curated_recipes import_wikibooks_recipes import_nutrition
│              import_verified_prices enrich_recipe_catalog normalize_catalog_traditional
│              restore_wikibooks_content build_w2_category_lexicon seed
├─ 維運        backup_restore backup_ci_fixture schema_state create_admin demo_init
│              demo_environment setup_dependencies run_browser_e2e
└─ 個人 / 本機  m6_local.py start_w2.ps1 acceptance.ps1

deploy/   api.Dockerfile cloud.Dockerfile web.Dockerfile nginx.conf logging.json
          docker_runtime.py cloud_start.py

docs/
├─ 根目錄    README.md api_extensions.md FreshChef_API_V1.3.5.yaml W2_M2_API.yaml W2_PHOTO_INTAKE_API.yaml
├─ api/ (1) architecture/ (3，不含同批新增文件) database/ (2) features/ (m2..m7，共 11)
├─ guides/ (3) operations/ (10) product/ (PRD.md + original-spec-v1.3.5/ 9 檔)
└─ archive/ 67 檔
   ├─ evidence/              37 檔（測試證據，以數量代替）
   ├─ handover-2026-12-12/   18 檔（交接包）
   └─ migration-history/     11 檔（BATCH*/MIGRATION 紀錄）

database/
├─ 001_schema.sql seed.sql mysql_schema_reference.sql mysql_seed_reference.sql
└─ recipes/ (163 檔)
   ├─ gov_*/ 38 個來源資料夾（各 csv + json + 來源與授權說明.txt = 115 檔，json 合計 5.0 MB）
   ├─ 手工整理的 7 個蔬菜資料夾 bamboo_shoot cabbage edamame scallion sweet_potato_leaves tomato water_spinach xiao_bai_cai
   ├─ catalog/freshchef_catalog.json   (3.8 MB，與 data/recipes/freshchef_catalog.json 逐位元相同)
   ├─ db/        build_sql.py data.sql(8.5 MB) export_catalog.py import_catalog.py schema.sql w2_rules.py
   │             master_200.txt gov_images_來源.py 說明.md
   ├─ w2_audit/  audit_163.csv ingredient-names-200.txt per_ingredient.json ri.tsv
   ├─ common_ingredients/ freshchef_recipes_100.{csv,json} README.md 來源與授權說明.txt 待確認.md

data/recipes/   freshchef_catalog.json official_recipes.json recipe_library_w2.json wikibooks_curated.json
alembic/        env.py script.py.mako versions/0001_baseline ... 0013_gemini_usage
.github/        workflows/{ci.yml,deploy-pages.yml} ISSUE_TEMPLATE/ PULL_REQUEST_TEMPLATE.md
```

說明：`docs/architecture/` 內同批平行撰寫的文件數量以最終樹為準。

---

## 2. backend/ 現況

### 2.1 全部 .py 檔分組

Role 欄：router = 含 `APIRouter` 且直接碰 DB；rules = 純函式（不 import fastapi / sqlalchemy）；schemas = pydantic 輸入輸出；integration = 對外 HTTP / 外部服務；platform = 橫切基礎。coupling 欄只列最值得注意的 import。

**平台 / 共用**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `main.py` | 144 | platform | app 工廠 | 直接 import 14 個 router + `m2_host` + `cloud` + `weekly_prices`（lazy） |
| `db.py` | 29 | platform | DB | `core.paths`；被 50 個檔（含 alembic、deploy、scripts、tests）引用 |
| `models.py` | 331 | platform | ORM | 無 import；被 34 個檔引用，所有領域共用一個檔 |
| `errors.py` | 8 | platform | 錯誤 | `APIError` |
| `clock.py` | 25 | platform | 時間 | 與 `inventory_rules.today_tw` 並存兩套「今天」 |
| `security.py` | 82 | platform | 認證 / 會員鎖 | `db`、`models`；deploy 腳本直接 import `key` |
| `cloud.py` | 13 | platform | 設定 | `pages_origin`；deploy 引用 |
| `http_safety.py` | 77 | platform | HTTP | 無 import；`observability` 用它遮罩 |
| `observability.py` | 188 | platform | 日誌 | `deploy/logging.json:6` 以字串引用 `backend.observability.SafeRuntimeFormatter` |
| `ops.py` | 130 | router | 健康檢查 / 狀態 | lazy 看 `ai_provider`、`mail_provider`；`include_in_schema=False` |
| `api/deps.py` | 19 | platform | 依賴注入 | `security`（Member / Admin / Ident） |
| `api/envelope.py` | 13 | platform | 回應格式 | `ok` / `message` |
| `core/audit.py` | 6 | platform | 稽核 | 反向 import `models`（core 依賴 ORM，方向不對） |
| `core/paths.py` | 4 | platform | 路徑 | `REPO_ROOT`；已被 db / main / ops / avatar 使用 |
| `core/ratelimit.py` | 31 | platform | 限流 | `security`；`auth` 與 `shopping_actions` 使用 |

**帳號 / 家庭 / 通知 / 主檔**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `auth.py` | 168 | router | 帳號 | `mail_provider`、`schemas`、`core.*`；`avatar` 反向 import `auth.user_data` |
| `schemas.py` | 47 | schemas | 帳號 | 檔名太泛，實際只管 auth 輸入 |
| `mail_provider.py` | 52 | integration | 寄信 | `errors`、`observability` |
| `avatar.py` | 94 | router | 頭像 | `auth`（router -> router）；deploy 引用 `directory`、`image_url` |
| `family.py` | 93 | router | 家庭 | `household_schemas` |
| `household_schemas.py` | 54 | schemas | 家庭 + 通知（兩個領域混一檔） | `inventory_schemas.StrictBody` |
| `notifications.py` | 63 | router | 通知 | `inventory_rules`、`notification_rules` |
| `notification_rules.py` | 13 | rules | 通知 | |
| `masters.py` | 93 | router | 主檔（管理員） | 型別 `Admin` 與 ORM `models.Admin` 同名 |
| `master_lists.py` | 58 | rules | 團隊固定清單 v2 | 被 10 個檔引用，含 `W1_ITEMS` 等歷史資料 |

**庫存 / 辨識**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `ingredients.py` | 282 | router | 庫存 | 路由順序敏感；`recipes`、`shopping_actions` 反向 import 它的 helper |
| `inventory_rules.py` | 145 | rules | 庫存 | `synonyms`；`today_tw` 被 16 處測試 / e2e 使用 |
| `inventory_schemas.py` | 139 | schemas | 庫存 + 全站基底 | `StrictBody` 被 5 個 `*_schemas` 繼承，名不符實 |
| `recognition.py` | 82 | router | 拍照辨識 | `m2.team_recognition`、`recognition_quota` |
| `recognition_rules.py` | 57 | rules | 辨識 | 影像清理；`validate_result` / `name_ok` 可能是死碼（見 review Q5） |
| `recognition_categories.py` | 87 | rules | 辨識分類投影 | `m2.ingredient_classification`、`m2.intake_projection` |
| `recognition_quota.py` | 40 | rules + DB | Gemini 每日額度（新） | `models`（alembic 0013 `gemini_usage`） |
| `m2_host.py` | 103 | integration | 辨識主機端接線 | `m2.*`、`db`、`models`、`recognition_rules`、`synonyms`；main 與 e2e 引用 |

**食譜 / 推薦 / LLM**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `recipes.py` | 621 | router | 食譜 / 推薦 / 對話 | import 17 個本地模組，含 `ingredients` router；全站最大檔 |
| `recipe_rules.py` | 443 | rules | 食譜 | 與 `recipe_chat` 互相 lazy import（`food_names`） |
| `recipe_schemas.py` | 102 | schemas | 食譜 | |
| `recipe_chat.py` | 405 | rules + LLM | 對話找食譜 | `llm_client`、`recipe_sources`、`diets`、`food_match` |
| `chat_settings.py` | 41 | rules | 對話設定問答 | 無 import |
| `preferences.py` | 139 | rules | 偏好 / 評價特徵 | 與 `rating_store` 互相 lazy import |
| `rating_store.py` | 36 | repository | 評價持久化 | `models`、`preferences` |
| `recipe_library.py` | 68 | rules + DB | 食譜庫挑選 | `web_recipes`（食譜庫依賴網路來源） |
| `recipe_sources.py` | 243 | integration | TheMealDB | `ai_provider.NoRedirect`；`e2e/postgres_server.py` 與 9 個測試引用 `get_recipe_source` |
| `web_recipes.py` | 343 | integration | Tavily + LLM 結構化 | `ai_provider`、`llm_client`、`allergen_tags` |
| `recipe_translate.py` | 34 | integration | LLM 翻譯 | `llm_client` |
| `llm_rerank.py` | 116 | integration | LLM 重排 | `llm_client`、`recipe_rules` |
| `llm_client.py` | 194 | integration | LLM 入口 A：Gemini / Ollama + fallback | 從 `ai_provider` 借 `NoRedirect`、`strict_json` |
| `ai_provider.py` | 96 | integration | LLM 入口 B：OpenAI-compatible | 同時是 HTTP helper 的家（`NoRedirect`、`strict_json`）；測試與 e2e 直接 monkeypatch |
| `diets.py` | 253 | rules | 飲食限制 | lazy import `recipe_chat.food_names`（循環） |
| `health_rules.py` | 76 | rules | 健康規則 | `synonyms` |
| `allergen_tags.py` | 18 | rules | 過敏原 | |
| `allergen_supplement.py` | 56 | rules | 過敏原補充 | `ingredient_master`、`master_lists` |
| `food_match.py` | 55 | rules | 食材比對 | `synonyms` |
| `synonyms.py` | 134 | rules | 同義詞（唯一一份） | 被 8 處引用 |
| `ingredient_master.py` | 20 | rules | 200 樣主檔名單 | 讀 `data/ingredient_names_200.json` |
| `nutrition.py` | 27 | router | 營養 | `nutrition_rules` |
| `nutrition_rules.py` | 85 | rules | 營養 | `scripts/import_nutrition.py` 引用 |

**一週菜單（M6）**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `meal_plans.py` | 139 | router | 一週菜單（已確認方案） | import `recipes`、`prices`、`shopping`、`weekly` 四個 router |
| `weekly.py` | 272 | router | 一週菜單（草稿 / 簽章快照） | 被 `meal_plans` 以 `include_router` 掛入；`main.py` 沒有它 |
| `meal_plan_rules.py` | 319 | rules | 規劃演算法 | `weekly_*` 四檔、`shopping_rules`、`recipe_rules` |
| `meal_plan_schemas.py` | 23 | schemas | 一週菜單 | |
| `weekly_catalog.py` | 143 | rules + DB | 候選食譜 | `models` |
| `weekly_preferences.py` | 27 | rules + DB | 偏好 | `models`、`preferences` |
| `weekly_search.py` | 112 | rules | 搜尋 | `weekly_stock` |
| `weekly_stock.py` | 54 | rules + DB | 庫存比對 | `models`、`weekly_catalog` |
| `weekly_prices.py` | 187 | integration | 價格快取（給 M7） | `weekly_amis`、`shopping_live`；`m6_local.py` 引用 |
| `weekly_amis.py` | 65 | integration | 農產品批發價 | 無 import |

**採買 / 比價（M7）**

| 檔案 | 行數 | Role | 領域 | 關鍵耦合 |
|---|---:|---|---|---|
| `shopping.py` | 78 | router | 採買清單 | `merge_pending`、`shopping_list`、`owned` 被 `meal_plans`、`shopping_actions` 反向 import |
| `shopping_actions.py` | 77 | router | 採買操作（restock 等） | `ingredients`、`shopping`（兩個 router）、`shopping_live` |
| `shopping_rules.py` | 38 | rules | 採買 | `meal_plan_rules`、`prices` 引用 |
| `shopping_schemas.py` | 85 | schemas | 採買 + 價格共用 | `price_schemas`、`verified_price_rules` 都依賴它 |
| `shopping_live.py` | 430 | integration | 五家量販 / 超市即時價 | 無本地 import；4 個測試 patch；有快取與限流（最近的 commit fb6d88b） |
| `prices.py` | 64 | router | 價格（公開 / 管理） | `price_admin_rules`；`meal_plans`、`weekly` 引用 `get_offers` |
| `price_schemas.py` | 35 | schemas | 價格 | |
| `price_admin_rules.py` | 12 | rules | 價格管理 | |
| `verified_price_rules.py` | 83 | rules | verified 價格匯入 | `scripts/import_verified_prices.py` 引用 |

### 2.2 令人困惑的模式

1. **後綴當分層**：`*_rules.py`、`*_schemas.py` 平鋪在同一層，領域資訊在檔名前綴。找「食譜」要看 `recipe_*` 7 個檔，沒有資料夾告訴你它們是一組。
2. **`weekly_*` 對 `meal_plan_*`**：同一個功能（一週菜單 / M6）有兩套命名。`weekly.py` 是草稿，`meal_plans.py` 是確認；`weekly_catalog/stock/search/preferences` 實際是 `meal_plan_rules` 的零件；`weekly_prices` / `weekly_amis` 其實是 M7 的價格來源，不是菜單。
3. **`m2_host.py` 對 `m2/`**：`m2/` 是 vendored 引擎（不能改），`m2_host.py` 是主站接線，名字像同一包的兩半。`m2` 本身是衝刺代號，看不出是「拍照辨識」。
4. **三個（加半個）LLM 入口**：`llm_client.py`（Gemini / Ollama）、`ai_provider.py`（OpenAI-compatible）、`m2/gemini_e_core.py`（視覺，經 `m2_host`）。再加 `web_recipes`（自己組 prompt）。`ai_provider` 還兼任 HTTP helper 的家，`llm_client` 與 `recipe_sources` 為了 `NoRedirect` 反向依賴它。
5. **router 互相 import**：`avatar -> auth`、`recipes -> ingredients`、`meal_plans -> recipes/prices/shopping/weekly`、`weekly -> prices/recipes`、`shopping_actions -> ingredients/shopping`。`tests/test_layering.py` 只擋住 `auth`、`ingredients`、`masters` 三個名單內的共用 helper，其餘仍在。
6. **循環 import 用 lazy import 掩蓋**：`diets <-> recipe_chat`、`recipe_rules <-> recipe_chat`、`preferences <-> rating_store`。三處都靠函式內 import 才跑得起來。
7. **`inventory_schemas.StrictBody` 是全站基底**，卻放在庫存檔；`household_schemas` 混了家庭與通知兩個領域；`schemas.py` 名字泛指但只管 auth。
8. **`clock.py` 與 `inventory_rules.today_tw` 兩套時間來源**（測試大量 patch `today_tw`，16 處）。
9. **`core/audit.py` 反向依賴 `models`**：`core/` 應該是葉子層，現在它 import ORM。
10. **所有 ORM 在一個 `models.py`（331 行、全站共用）**，每個領域改表都碰同一檔。
11. **檔名無領域資訊的兩組**：`ops.py`（健康檢查與狀態）、`cloud.py`（Pages CORS 來源，13 行）。
12. **`weekly.py` 的 router 沒有 `/api/v1` prefix**（`meal_plans` 掛它時才加），與其他 14 個不一致。

---

## 3. backend/ 提案目標結構

> **已被取代**：本節的後端目標結構（feature-sliced）由 [backend-ddd-plan.md](backend-ddd-plan.md) 取代；§3.3 的逐檔風險備註與 §3.4 的 shim 規則仍可參考，但目標路徑以新文件為準。

### 3.1 與 review §5 的差異

| 項目 | review §5（舊） | 本文（對照現況） |
|---|---|---|
| `api/`、`core/` | 規劃要新建 | 已存在，`deps` / `envelope` / `audit` / `paths` / `ratelimit` 已搬好；改成「補齊」而非「新建」 |
| `core/audit.py` | 目標在 `modules/audit/` | 同意移到 `modules/audit/service.py`，原因是它 import `models`，違反 core 為葉子層（§2.2-9） |
| `recognition_quota.py` | 沒有 | 新增 -> `modules/recognition/quota.py`；alembic 0013 的 `gemini_usage` 表放 `db/models` 的 recognition 區 |
| `core/ratelimit.py` | 沒有 | 留在 `core/`；`security` 搬進 core 後，它的 `..security` import 變同層，更乾淨 |
| `tests/test_layering.py` | 沒有 | 新護欄，必須隨搬移更新（它用模組名 `auth/ingredients/masters` 做 key，搬完後失效），見 §3.4 |
| `modules/<m>/` 內部 | 一次拆 router/service/repository | 分兩階段：先「整檔搬進去」（Phase A），再逐模組「抽 service / repository」（Phase B）；Phase A 不改任何邏輯 |
| `weekly_amis` / `weekly_prices` | `integrations/markets/amis.py`、`modules/pricing/cache.py` | 同意；兩者是 M7 的價格來源，不屬於 meal_plan |
| `scripts/check_structure.py` | 受 12 個固定路徑限制（C1） | 現已改成 `rglob("backend")` 掃描（第 70-72 行），router 可以搬，C1 已解除 |

### 3.2 目標樹

```
backend/
├─ __init__.py
├─ main.py                     只留 app = create_app()；保留（deploy / CI / tests 都引用 backend.main:app）
├─ core/                       葉子層：不 import models / modules
│  ├─ paths.py  clock.py  errors.py  security.py  cloud.py(之後併 settings)
│  ├─ http_safety.py  observability.py  ratelimit.py
├─ api/                        FastAPI 共用層（可 import core，不 import modules）
│  ├─ deps.py  envelope.py  base_schemas.py(StrictBody)
├─ db/
│  ├─ session.py               原 db.py
│  └─ models.py                原 models.py（Phase B 才拆成 models/<領域>.py）
├─ domain/                     shared kernel：純函式，不 import fastapi / sqlalchemy / models
│  ├─ foods/   synonyms.py  names.py(ingredient_master + food_names)  matching.py(food_match)
│  ├─ diet/    allergen_tags.py  allergen_supplement.py  diets.py  health.py
│  └─ reference_data.py        原 master_lists
├─ integrations/               對外世界；只被 modules 呼叫，不 import modules
│  ├─ http.py                  NoRedirect / strict_json（從 ai_provider 抽出）
│  ├─ llm/     client.py(Gemini+Ollama+fallback)  openai_compat.py(原 ai_provider)
│  ├─ recipes/ mealdb.py  web.py(Tavily)  translate.py  rerank.py
│  ├─ markets/ live.py(原 shopping_live)  amis.py  price_cache.py(原 weekly_prices)
│  ├─ recognition/ host.py(原 m2_host)
│  └─ mail/    smtp.py
├─ modules/                    垂直切片；每個含 router.py，必要時 service / rules / schemas / repository
│  ├─ auth/          router.py  schemas.py
│  ├─ audit/         service.py
│  ├─ avatar/        router.py
│  ├─ household/     router.py  schemas.py
│  ├─ notifications/ router.py  rules.py  schemas.py
│  ├─ masters/       router.py
│  ├─ ops/           router.py
│  ├─ inventory/     router.py  rules.py  schemas.py
│  ├─ recognition/   router.py  rules.py  categories.py  quota.py
│  ├─ nutrition/     router.py  rules.py
│  ├─ recipes/       router.py  rules.py  schemas.py  chat.py  chat_settings.py
│  │                 preferences.py  rating_store.py  library.py
│  ├─ meal_plan/     router.py(meal_plans)  draft.py(weekly)  rules.py  schemas.py
│  │                 catalog.py  stock.py  search.py  preferences.py
│  ├─ shopping/      router.py  actions.py  rules.py  schemas.py
│  └─ pricing/       router.py  schemas.py  admin_rules.py  verified_import.py
├─ m2/                         不動（MANIFEST.sha256、.gitattributes、scripts/build_w2_category_lexicon 依賴）
├─ data/                       不動（ingredient_master、seed、test 依賴；程式改走 core.paths）
└─ <舊檔名>.py                 sys.modules 別名 shim，見 §3.4
```

規則：依賴只能往下指。`modules -> integrations / domain / db / api / core`；`integrations -> domain / core`；`domain -> 無`；`api -> core`；`db -> core`；`core -> 無`。`modules` 之間不得 import 對方的 `router.py`；跨模組共用的東西（例如 `shopping.merge_pending`）移到被依賴模組的 `service.py` 或 `domain/`。

### 3.3 old -> new 對照表（全部 backend 檔案）

風險定義：**Low** = 純 `git mv` + shim，沒有被 monkeypatch、沒有字串路徑引用；**Med** = 有 monkeypatch、deploy / alembic / logging.json 字串引用，或需先拆循環依賴；**High** = 會改變行為或同時動多個耦合點。Phase A 的所有項目都不改行為，所以沒有 High；High 只出現在 Phase B 的單一 normalize（§3.5 步驟 11）。

| 現檔 | 新位置 | 風險 | 備註 / 觸及的外部路徑 |
|---|---|---|---|
| `__init__.py` | `__init__.py` | - | 不動 |
| `main.py` | `main.py` | - | 保留；只改 import。`deploy/cloud_start.py:22`、`docker_runtime.py:64`、`check_observability_runtime.py:45` 都是字串 `backend.main:app` |
| `api/deps.py` | `api/deps.py` | - | 不動 |
| `api/envelope.py` | `api/envelope.py` | - | 不動 |
| (`inventory_schemas.StrictBody`) | `api/base_schemas.py` | Low | 5 個 `*_schemas` 改 import 這裡 |
| `core/paths.py` | `core/paths.py` | - | 不動 |
| `core/ratelimit.py` | `core/ratelimit.py` | - | 不動；`test_layering` 護欄對象 |
| `core/audit.py` | `modules/audit/service.py` | Low | 使用者：`auth`、`masters`、`prices`；core 不再依賴 models |
| `errors.py` | `core/errors.py` | Low | `scripts/check_services.py` import `backend.errors`，留 shim |
| `clock.py` | `core/clock.py` | Low | 10 個引用；之後把 `today_tw` 委派到這裡 |
| `security.py` | `core/security.py` | Med | `deploy/cloud_start.py:7`、`docker_runtime.py:22` import `key`；留 shim。它 import `db`、`models`，所以要在 `db/` 之後搬，且 core 的「葉子」要求在 Phase B 才完全成立 |
| `cloud.py` | `core/cloud.py` | Low | `deploy/cloud_start.py:6` import `pages_origin`；留 shim |
| `http_safety.py` | `core/http_safety.py` | Med | 4 處測試 `monkeypatch` 字串 `'backend.http_safety....'`；shim 必須是 `sys.modules` 別名 |
| `observability.py` | `core/observability.py` | Med | `deploy/logging.json:6` 字串；`scripts/check_repository.py` REQUIRED 含 `backend/observability.py`；測試 `from backend import observability as ob`。同一個 commit 改 logging.json 並保留 shim |
| `ops.py` | `modules/ops/router.py` | Med | `check_repository.py` REQUIRED 含 `backend/ops.py`；6 處 `monkeypatch` 對 `ops`；lazy import `ai_provider`、`mail_provider` 要同步改 |
| `db.py` | `db/session.py` | Med | 50 個引用；`alembic/env.py:3`、`deploy/docker_runtime.py:17`、scripts x12、tests x21 都 `from backend.db import ...`；**shim 永久保留**（review C7） |
| `models.py` | `db/models.py` | Med | 34 個引用，`from backend.models import X` 遍布 scripts / tests / e2e；**shim 永久保留**。Phase B 才依領域拆檔，舊檔 re-export |
| `schemas.py` | `modules/auth/schemas.py` | Low | 只有 `auth` 用 |
| `auth.py` | `modules/auth/router.py` | Med | `avatar` 反向 import `user_data`；`test_layering` 的 `SHARED["auth"]` 要更新；測試 patch `backend.auth.send_reset` 字串 |
| `mail_provider.py` | `integrations/mail/smtp.py` | Med | 測試 `from backend import mail_provider` 且 patch；`ops` 引用 |
| `avatar.py` | `modules/avatar/router.py` | Med | `deploy/cloud_start.py:8`、`docker_runtime.py:23` import `directory`、`image_url`；留 shim |
| `family.py` | `modules/household/router.py` | Low | 無外部引用（grep 0 筆） |
| `household_schemas.py` | `modules/household/schemas.py` + `modules/notifications/schemas.py` | Low | 拆兩半；`tests/test_household_schemas.py` 要改 import |
| `notifications.py` | `modules/notifications/router.py` | Low | 測試 patch `backend.notifications.today_tw` 字串，要同步 |
| `notification_rules.py` | `modules/notifications/rules.py` | Low | |
| `masters.py` | `modules/masters/router.py` | Low | 無外部引用；型別 `Admin` 改名 `AdminClaims` 避免與 ORM 撞名 |
| `master_lists.py` | `domain/reference_data.py` | Med | 10 個引用，含 `scripts/seed.py`、`import_official_recipes.py`、`import_curated_recipes.py`、`test_master_lists.py` |
| `ingredient_master.py` | `domain/foods/names.py` | Med | 引用 4 處，e2e 無；讀 `backend/data/ingredient_names_200.json`，經 `core.paths` |
| `synonyms.py` | `domain/foods/synonyms.py` | Med | 8 個引用（含 scripts/import_official_recipes）；測試 `test_synonyms` x2 |
| `food_match.py` | `domain/foods/matching.py` | Low | |
| `allergen_tags.py` | `domain/diet/allergen_tags.py` | Low | `scripts/import_official_recipes.py` 引用 |
| `allergen_supplement.py` | `domain/diet/allergen_supplement.py` | Low | |
| `diets.py` | `domain/diet/diets.py` | Med | 先把 `food_names` 抽到 `domain/foods/names.py` 才能拆掉 `diets <-> recipe_chat` 循環 |
| `health_rules.py` | `domain/diet/health.py` | Low | |
| `ingredients.py` | `modules/inventory/router.py` | Med | **路由順序不可變**（`/expiring`、`/categories`、`/catalog` 要在 `/{id}` 前）；`recipes`、`shopping_actions` 引用它的 helper，要先抽到 `modules/inventory/service.py` |
| `inventory_rules.py` | `modules/inventory/rules.py` | Med | 19 個引用；`today_tw` 被 16 處 patch / import（tests、`e2e/browser_fixture.py:123,142`）；shim 必須別名 |
| `inventory_schemas.py` | `modules/inventory/schemas.py` | Low | `StrictBody` 先抽走 |
| `recognition.py` | `modules/recognition/router.py` | Low | 測試 `from backend import recognition` 並 patch |
| `recognition_rules.py` | `modules/recognition/rules.py` | Low | 死碼清理另議（review Q5） |
| `recognition_categories.py` | `modules/recognition/categories.py` | Low | 讀 `m2/data/w2_recognition_categories.json`（路徑不變） |
| `recognition_quota.py` | `modules/recognition/quota.py` | Low | 測試 `from backend import recognition, recognition_quota`；`test_pg_recognition_quota.py`、`test_recognition_quota.py` |
| `m2_host.py` | `integrations/recognition/host.py` | Med | `tests/test_recognition_quota.py:11`、`test_w2_intake_workflow.py:18`、`tests/w2_m2_mock.py:11`、`e2e/postgres_server.py:65` import `build_service`；留 shim |
| `m2/` | `m2/`（不動） | - | MANIFEST、`.gitattributes:30`、`scripts/build_w2_category_lexicon.py:7`、`pyproject.toml:26`（testpaths） |
| `data/` | `data/`（不動） | - | `scripts/seed.py:65` 讀 `backend/data/ingredients-200.csv` |
| `ai_provider.py` | `integrations/llm/openai_compat.py` + `integrations/http.py` | Med | 6 個引用；測試 `from backend import ai_provider`、`ai_provider._generate`、`backend.ai_provider.generate` 皆會 patch；**必須是 sys.modules 別名**，且 `NoRedirect`、`strict_json` 要同時能從舊路徑拿到 |
| `llm_client.py` | `integrations/llm/client.py` | Med | 16 個引用，測試 patch 其冷卻字典與 `is_cooling`；`e2e/postgres_server.py:61` import `get_llm_client` |
| `llm_rerank.py` | `integrations/recipes/rerank.py` | Low | 10 個測試引用 |
| `recipe_translate.py` | `integrations/recipes/translate.py` | Low | |
| `recipe_sources.py` | `integrations/recipes/mealdb.py` | Med | 15 個引用（9 個 `get_recipe_source`）；`e2e/postgres_server.py:62` |
| `web_recipes.py` | `integrations/recipes/web.py` | Med | 6 個引用；與 `recipe_library` 成對 |
| `recipes.py` | `modules/recipes/router.py` | Med | 621 行，17 個本地依賴；`/recipes/history` 要在 `/{id}` 前；Phase B 再拆 service |
| `recipe_rules.py` | `modules/recipes/rules.py` | Med | 22 個引用；`scripts/import_official_recipes.py:25`、`import_recipe_library.py:19`；先拆 `recipe_chat` 循環 |
| `recipe_schemas.py` | `modules/recipes/schemas.py` | Low | |
| `recipe_chat.py` | `modules/recipes/chat.py` | Med | 8 個引用；測試 patch；`food_names` 先抽出 |
| `chat_settings.py` | `modules/recipes/chat_settings.py` | Low | |
| `preferences.py` | `modules/recipes/preferences.py` | Med | 與 `rating_store` 互 lazy import；`meal_plan` 也用，之後可能升到 `domain/` |
| `rating_store.py` | `modules/recipes/rating_store.py` | Low | 測試 `from backend import rating_store` |
| `recipe_library.py` | `modules/recipes/library.py` | Low | `scripts/import_recipe_library.py:18` |
| `nutrition.py` | `modules/nutrition/router.py` | Low | 測試 patch `backend.nutrition.*` 字串 |
| `nutrition_rules.py` | `modules/nutrition/rules.py` | Low | `scripts/import_nutrition.py:5`；4 個引用 |
| `meal_plans.py` | `modules/meal_plan/router.py` | Med | 引用 4 個 router（recipes / prices / shopping / weekly）；先抽 helper |
| `weekly.py` | `modules/meal_plan/draft.py` | Med | 掛在 `meal_plans` 底下；**維持沒有 operation_id**（review §5.3）；測試 `from backend import weekly` |
| `meal_plan_rules.py` | `modules/meal_plan/rules.py` | Low | |
| `meal_plan_schemas.py` | `modules/meal_plan/schemas.py` | Low | |
| `weekly_catalog.py` | `modules/meal_plan/catalog.py` | Low | |
| `weekly_stock.py` | `modules/meal_plan/stock.py` | Low | |
| `weekly_search.py` | `modules/meal_plan/search.py` | Low | |
| `weekly_preferences.py` | `modules/meal_plan/preferences.py` | Low | |
| `weekly_prices.py` | `integrations/markets/price_cache.py` | Med | `main.py:41` lazy import、`scripts/m6_local.py:122`；測試 `from backend import weekly_prices as prices`；快取檔格式不變 |
| `weekly_amis.py` | `integrations/markets/amis.py` | Low | |
| `shopping_live.py` | `integrations/markets/live.py` | Med | 4 個測試 patch；`shopping_actions` 用；最近剛加快取 / 限流（fb6d88b） |
| `shopping.py` | `modules/shopping/router.py` | Low | `merge_pending`、`shopping_list`、`owned` 先抽到 service |
| `shopping_actions.py` | `modules/shopping/actions.py` | Low | 兩支 live-prices 端點路徑不變 |
| `shopping_rules.py` | `modules/shopping/rules.py` | Low | `select_quotes` 之後可移 pricing |
| `shopping_schemas.py` | `modules/shopping/schemas.py` | Low | |
| `prices.py` | `modules/pricing/router.py` | Med | 測試 patch `prices`（2 筆）與 `prices.shopping_live` |
| `price_schemas.py` | `modules/pricing/schemas.py` | Low | |
| `price_admin_rules.py` | `modules/pricing/admin_rules.py` | Low | |
| `verified_price_rules.py` | `modules/pricing/verified_import.py` | Low | `scripts/import_verified_prices.py:5` |

### 3.4 shim 與護欄規則

1. **shim 一律是別名**，不是 `import *`：

   ```python
   # backend/ai_provider.py  (compat alias; remove after one release cycle)
   import sys
   from backend.integrations.llm import openai_compat as _m
   sys.modules[__name__] = _m
   ```

   這樣 `monkeypatch.setattr(ai_provider, "_generate", ...)` 與 `monkeypatch.setattr("backend.ai_provider.generate", ...)` 打到的是同一個物件。`import *` 會讓兩邊各持一份，patch 無效，測試會「綠但沒測到」。
2. **永久保留 shim**（外部以字串或 deploy 引用）：`backend.main`（本來就不搬）、`backend.db`、`backend.models`、`backend.security`、`backend.avatar`、`backend.cloud`、`backend.observability`。其餘一個版本週期後刪除，同時把測試改成新路徑。
3. **`tests/test_layering.py` 要隨每次搬移更新**：
   - `SHARED` 的 key（`auth` / `ingredients` / `masters`）是相對模組名；搬完後改為檢查 `modules/*/router.py` 不得被其他 `modules/*` import。
   - 第二個測試掃 `api/`、`core/` 不得 import router，不用改，但應新增「`domain/` 不得 import fastapi / sqlalchemy / models」「`core/` 不得 import `modules`」兩條。
4. **`scripts/check_repository.py` REQUIRED** 含 `backend/main.py`、`backend/observability.py`、`backend/ops.py`；有 shim 時仍會通過，但應在搬移同一個 commit 改成新路徑。
5. **Docker**：`deploy/api.Dockerfile:21`、`cloud.Dockerfile:20` 是 `COPY backend/ backend/` 整包複製，子套件不用改；`.dockerignore` 有 `!backend/**`，不用改。
6. **alembic**：`alembic/env.py:3` import `backend.db`；`db.py` shim 保留即可；0013 migration 不 import backend。
7. **不可變**：API path、operation_id、路由註冊順序、env 名稱、DB 欄位值、`/openapi.yaml` 輸出。每個步驟都要 diff 一次 `/openapi.yaml`。

### 3.5 遷移順序

通用驗證 **V**（每一步結束都要全綠）：

```
uv run pytest -q
uv run python scripts/check_structure.py
uv run python scripts/check_repository.py --require-locks --require-git
FRESHCHEF_PG_TEST=1 uv run pytest -q          # compose.test.yaml 的 PG（5434）
curl /openapi.yaml 與搬移前 diff 必須為空
```

| 步 | 內容 | 風險 | 備註 |
|---|---|---|---|
| 0 | 記錄基線：pytest 通過數、PG 通過數、`/openapi.yaml` 快照 | Low | 後續每步與它比 |
| 1 | 抽共用基底：`StrictBody -> api/base_schemas.py`、`NoRedirect/strict_json -> integrations/http.py`（`ai_provider` 內 re-export）、`food_names -> domain/foods/names.py`（`recipe_chat` 內 re-export） | Low | 先把「被依賴的小東西」抽出，後面才不會卡循環 |
| 2 | 消除 router -> router import：把 `ingredients` / `shopping` / `recipes` / `prices` / `auth` 被借用的 helper 搬到各自的 `service.py`（先放在原檔旁邊），引用端改 import service | Med | 做完 `test_layering` 可擴大名單；這步是後面所有搬移的前提 |
| 3 | `core/`：errors、clock、http_safety、cloud、observability（**同 commit 改 `deploy/logging.json:6`**）、security | Med | shim：observability / security / cloud 永久，其餘一版 |
| 4 | `db/`：`db.py -> db/session.py`、`models.py -> db/models.py`；`core/audit -> modules/audit` | Med | 50 / 34 個引用靠 shim，**不批次改引用端**；alembic、deploy、scripts 全不用動 |
| 5 | `domain/`：synonyms、master_lists、ingredient_master、food_match、allergen_*、diets、health_rules | Med | 全是純函式，改 `from backend.synonyms import` 為 shim 即可；import-linter（或擴充 test_layering）加「domain 不得 import fastapi / sqlalchemy」 |
| 6 | `integrations/`：mail、llm（client + openai_compat）、recipes（mealdb / web / translate / rerank）、markets（live / amis / price_cache）、recognition/host | Med | 逐個 `git mv` + 別名 shim；`ai_provider`、`llm_client` 測試 patch 最多，單獨一個 PR |
| 7 | `modules/` 小模組：notifications -> household -> masters -> avatar -> ops -> auth | Low-Med | 每個一個 PR；同步更新 `test_layering.SHARED` |
| 8 | `modules/` 中模組：nutrition -> inventory -> recognition（含 quota） | Med | inventory 要保路由順序 |
| 9 | `modules/shopping` + `modules/pricing` | Med | `shopping_actions` 的兩支 live-prices 路徑不變 |
| 10 | `modules/meal_plan`（`weekly` + `meal_plans` 一起） | Med | operation_id 與 path 不變；`weekly` 維持無 operation_id |
| 11 | `modules/recipes`（最大、最後） | Med | `/recipes/history` 在 `/{id}` 前；`recipe_rules <-> recipe_chat`、`preferences <-> rating_store` 此時已被步驟 1 / 2 解開 |
| 12 | **Phase B**（可選、各自獨立）：每個模組內抽 `service.py` / `repository.py`；`models.py` 依領域拆；`domain/foods` 單一 normalize | **High**（僅 normalize） | normalize 會改配對結果，需要先把 200 樣食材與全部食譜的配對結果做成 golden snapshot 再改 |
| 13 | 移除一版前建立的 shim（保留 deploy / alembic / logging.json 用到的那 7 個） | Low | 同時把測試引用改為新路徑 |

---

## 4. 檔名檢視（整個 repo）

建議欄：**now** = 現在就改（與 backend 搬移無關、風險低）、**with backend** = 跟 backend 搬移一起改、**leave** = 保持原樣。

### 4.1 中文 / 空白 / 代號進檔名

| 目前名稱 | 問題 | 建議名稱 | 被誰引用（grep） | 風險 | 建議 |
|---|---|---|---|---|---|
| `tests/test_pg_m7採買與比價.py` | 中文檔名；`m7` 是代號；與 `test_pg_shopping.py`、`test_pg_prices.py` 並存，看不出差別 | `tests/test_pg_shopping_pricing_flow.py` | `docs/features/m7-shopping-pricing/integration.md:38`、`docs/product/PRD.md:489,490`；CI 靠 `check_junit --require-pg 10` 計數，不點名 | Low | now（同步改 2 份文件） |
| `e2e/m7採買與比價_browser.py` | 同上；內部 DOM id 用 `#m7-*`（那是前端 id，不改） | `e2e/shopping_pricing_browser.py` | `docs/features/m7-shopping-pricing/integration.md:39`；`scripts/run_browser_e2e.py` 不引用此檔（只引用 `e2e.browser_workflow` / `browser_fixture`） | Low | now |
| `Start-M6.cmd`（根目錄） | 個人機器專用：硬編碼 `..\.runtime\m6py\Scripts\python.exe` 與 codex runtime 路徑；`M6` 是代號；沒有任何檔案引用 | 移到 `tools/local/start-weekly-menu.cmd`，或直接刪除 | 只引用 `scripts/m6_local.py` | Low | now（需決策 D6） |
| `scripts/m6_local.py` | 代號；做的事是「本機用 fixture 啟動一週菜單頁」 | `scripts/local_weekly_menu.py` | `Start-M6.cmd`；import `backend.weekly_prices.live_prices` | Low | with backend（因為 import 的模組會搬） |
| `scripts/start_w2.ps1` | `w2` 是衝刺週次；腳本在準備 W2 專用 Docker 環境 | `scripts/start_local_stack.ps1`（或隨 compose.w2 一併處理，見下） | `compose.w2.yaml`（同組）；無其他引用 | Low | now，與 D5 一起決定 |
| `scripts/acceptance.ps1` | 註解寫 `Batch 10`，名稱太泛，與 `release_acceptance.py` 容易混淆 | `scripts/check_locked_deps.ps1` 或刪除（`release_acceptance.py` 已涵蓋） | grep 無引用 | Low | leave（先問 D6） |
| `compose.w2.yaml` / `compose.w2.mock.yaml` | `w2` 衝刺代號；`compose.w2.yaml` 只有 7 行（改映像名），`.mock` 只有 5 行，且引用 `tests/w2_m2_mock.py`；兩者都不是 CI 或 `check_repository` 必要項 | 合併進 `compose.full.yaml` 的 profile，或移到 `deploy/compose/local-w2*.yaml` | `scripts/start_w2.ps1`；`compose.w2.mock.yaml:5`（引用 `tests/w2_m2_mock.py`） | Low | now（D5） |
| `tests/w2_m2_mock.py`、`tests/w2_m2_smoke.py` | `w2_m2` 代號；不是 `test_*`（pytest 不收），放在 tests 根目錄易誤認為測試 | `e2e/photo_intake_mock.py`、`e2e/photo_intake_smoke.py` | `compose.w2.mock.yaml:5`、`docs/product/PRD.md`；兩檔都 import `backend.m2_host` | Med | with backend（隨 compose.w2 搬動同步） |
| `tests/test_w2_intake_workflow.py`、`test_w2_category_lexicon.py`、`test_m3_w2_storage.py`、`test_m4_w2.py`、`test_pg_m4_w2.py` | 名稱含 `w2` / `m3` / `m4`；半年後沒人記得 W2 是什麼 | `test_photo_intake_workflow.py`、`test_category_lexicon.py`、`test_inventory_storage_rules.py`、`test_today_recommendation.py`、`test_pg_today_recommendation.py` | CI 不點名；`docs/` 提到的路徑要 grep 同步 | Low | with backend（與 §3 同期，避免兩次大改） |
| `backend/m2/` | `m2` 是模組代號；vendored、有 MANIFEST | 不改；在 `backend/m2/README.md` 首行說明「M2 = 拍照辨識」 | `.gitattributes:30`、`pyproject.toml:26`、`scripts/build_w2_category_lexicon.py:7`、`backend/m2/MANIFEST.sha256` | High（連動 MANIFEST） | leave |
| `backend/m2_host.py` | 見 §2.2-3 | `integrations/recognition/host.py` | 見 §3.3 | Med | with backend |
| `backend/m2/data/w2_recognition_categories.json` | 檔名含 `w2`；位於 vendored 目錄內，MANIFEST 有它 | 不改 | `backend/recognition_categories.py`、`backend/m2/MANIFEST.sha256`、`scripts/build_w2_category_lexicon.py`、`tests/test_w2_category_lexicon.py` | High（動 MANIFEST） | leave |
| `database/recipes/db/gov_images_來源.py`、`db/說明.md`、各資料夾 `來源與授權說明.txt`、`待確認.md`、`common_ingredients/台灣常見食材_政府資料.csv` | 中文檔名；**授權聲明檔**用中文是合理的，但 `.py` 檔含中文不合理 | `.py` -> `gov_images_source.py`；授權 / 說明檔保留中文 | 無程式引用（grep 僅 database/recipes 內部文件） | Low | `.py` now，其餘 leave |
| `tests/fixtures/photo_intake/samples/Screenshot 2026-12-19 at 18.13.12.png`（x14） | 檔名含空白與冒號類時間戳，Windows 與 shell 都不友善；內容不明 | `sample_01.png` ... `sample_14.png`，內容說明寫進該目錄 README | `tests/test_photo_intake.py` 等是否引用要先 grep；README.md 在同目錄 | Low-Med | now（需先確認測試是否點名檔案） |

### 4.2 frontend/src 命名混用

目前 33 檔中：連字號 4 個（`ingredient-art-map.ts`、`ingredient-art.ts`、`intake-storage.ts`、`photo-intake.ts`），底線 9 個（`admin_prices`、`admin_status`、`market_rules`、`meal_plans`、`shopping_actions` ...），單字其餘。`weekly_history.css` 的名字也沿用舊代號 `weekly`，而對應的 `meal_plans.ts` 已改名。

| 目前名稱 | 問題 | 建議名稱 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| `ingredient-art-map.ts` | hyphen；其他功能檔用 underscore | `ingredient_art_map.ts` | `src/ingredient-art.ts`；`scripts/check_frontend.py`（按檔名清單載入）；`docs/features/m2-photo-intake/overview.md`、`docs/product/PRD.md` | Low | now |
| `ingredient-art.ts` | 同上 | `ingredient_art.ts` | `src/inventory.ts`、`src/photo-intake.ts`、`src/integration.css`（註解）；`scripts/check_frontend.py` | Low | now |
| `intake-storage.ts` | 同上 | `intake_storage.ts` | `src/inventory.ts`、`src/photo-intake.ts`；`scripts/check_frontend.py` | Low | now |
| `photo-intake.ts` | 同上 | `photo_intake.ts` | `src/inventory.ts`（import）；`scripts/check_frontend.py`；`docs/features/m2-photo-intake/*`、`docs/product/PRD.md` | Low | now |
| `weekly_history.css` | `weekly` 是舊代號；`meal_plans.ts` 已用 meal plan | `meal_plans.css` | `src/meal_plans.ts:1` | Low | now |
| `integration.css` | 名稱沒有說明內容（實際是圖鑑 / 採買 / 通知等整合樣式的集合） | 拆分留待前端重整；先改名為 `features.css` | `src/common.ts:2` | Low | leave（review F4 一併處理） |
| `shopping.ts` / `shopping_actions.ts` / `market.ts` / `market_rules.ts` | 同一功能三種名詞：shopping、market、m7；後端也是 shopping + pricing | 前端沿用 `shopping*`，`market*` 改為 `pricing*`（與後端 `modules/pricing` 對齊） | `scripts/check_frontend.py` | Low | with backend（命名先對齊再動） |
| `member.ts` / `admin.ts` | 入口檔名清楚，但 `common.ts`、`api.ts` 位置與入口平行，易誤認 | 不改；等前端 `features/` 重整時一起處理 | `frontend/index.html:32`、`admin.html:16`、`vite.config.ts`、`scripts/check_structure.py` | Med | leave |

注意：`scripts/check_frontend.py` 只認 `src/<name>.ts` 單層路徑並用檔名清單載入，改名時必須同一個 commit 改清單，這是前端改名唯一的真正耦合。

### 4.3 資料資料夾與重複檔（已用 sha256 驗證）

| 檔案 | sha256（前 16 碼） | 結論 |
|---|---|---|
| `data/recipes/freshchef_catalog.json` | `af8d8f44...` | 基準 |
| `database/recipes/catalog/freshchef_catalog.json` | `af8d8f44...` | **與 `data/recipes/freshchef_catalog.json` 逐位元相同**（3,794,608 bytes） |
| `data/recipes/official_recipes.json` | `be8d0cab...` | 與上兩者大小相同（3,794,608 bytes）、**24 個位元組不同**（推定是簡轉繁的修正版），不是重複；兩份都被 Docker 映像 COPY |
| `database/recipes/db/master_200.txt` | `55018298...` | **與 `database/recipes/w2_audit/ingredient-names-200.txt` 逐位元相同** |
| `backend/data/ingredient_names_200.json` | `ff8ee5fa...` | 與上面兩份是不同格式（json dict），內容來源相同但不能互換 |

| 目前名稱 | 問題 | 建議 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| `database/recipes/catalog/freshchef_catalog.json` | 與 `data/recipes/freshchef_catalog.json` 相同的 3.8 MB 副本 | 刪除這份，保留 `data/recipes/` 那份 | 只有 `database/recipes/db/export_catalog.py:9,192`（預設輸出路徑）、`db/import_catalog.py:17`（預設輸入路徑）、`database/recipes/README.md:19,25` 與兩份 docs；runtime / Docker / CI 都不讀它 | Low-Med | now，但要同步把兩支 db/ 腳本的預設路徑指到 `data/recipes/`（D4） |
| `database/recipes/w2_audit/ingredient-names-200.txt` | 與 `db/master_200.txt` 相同；hyphen 與 underscore 混用 | 刪除，保留 `db/master_200.txt`（被 `w2_rules.py:7` 讀取） | grep 無引用 | Low | now |
| `data/recipes/freshchef_catalog.json` vs `official_recipes.json` | 同大小、24 位元組差；名字看不出誰是正本。`scripts/import_freshchef_catalog.py` 讀前者，`import_official_recipes.py` 讀後者 | 先決策哪一份是正本（D4）；之後 `data/processed/recipes/` 只留一份 | `deploy/api.Dockerfile:25`、`cloud.Dockerfile:24`（COPY 兩個檔名）、`.dockerignore`（白名單）、`scripts/import_*`、`tests/test_recipe_preferences.py:12` | Med | leave 至 D4 決定 |
| `data/recipes/recipe_library_w2.json` | `w2` 代號 | `recipe_library_extended.json` | `scripts/import_recipe_library.py:21`、`import_official_recipes.py:30`；`tests/` 無直接引用 | Low | with backend（改名時同步 scripts） |
| `data/recipes/wikibooks_curated.json` | 名稱清楚；與 `source = 'wikibooks_curated'` 的 DB 值對應 | 不改 | `tests/test_master_lists.py:11`、`scripts/import_curated_recipes.py` | - | leave |
| `database/recipes/gov_*`（38 個資料夾） | 38 個同層資料夾，用縮寫（`ntpcdm`、`hpaplant`、`kcg2019`）命名，看不出來源機關；每個三個檔 | 移到 `database/recipes/raw/gov/<agency>/`，或整批移到 `data/raw/recipes/gov/`（review D1）；保留各自的 `來源與授權說明.txt` | 只被 `database/recipes/README.md`、`db/build_sql.py` 與 `db/說明.md` 描述；runtime 不讀 | Low | leave，與 D4 一起 |
| `database/recipes/db/data.sql`（8.5 MB） | 由 `build_sql.py` 產生，不應追蹤；與其他 recipes 資料重複 | 移出版控（`.gitignore`），留 `build_sql.py` 可重產 | `database/recipes/README.md`、`db/說明.md` | Low | now（D4） |
| `database/recipes/w2_audit/` | 審計暫存（csv / tsv / json） | 移到 `docs/archive/` 或刪除 | grep 無引用 | Low | now（D4） |
| `database/recipes/freshchef_recipes_100.*`、7 個蔬菜資料夾 | 第一批手整理資料；已被 `catalog` 吸收 | 同 `gov_*`：歸入 `raw/` | 無程式引用 | Low | leave，與 D4 一起 |
| `backend/data/ingredients-200.csv` vs `ingredient_names_200.json` | 同一資料兩種格式、hyphen / underscore 混用 | 統一 `ingredients_200.csv` | `scripts/seed.py:65` | Low | with backend |
| 資料夾 `data/`、`database/`、`backend/data/`、`templates/` | 四個「資料」位置，新人分不清 | `data/` 放執行期資料與原始食譜；`database/` 只留 SQL schema / seed；`templates/` 改 `data/templates/` | `.dockerignore`、`deploy/*.Dockerfile`、`scripts/*` | Med | leave 至 D4 |

### 4.4 根目錄雜物

| 目前名稱 | 問題 | 建議 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| `compose.yaml` ... `compose.e2e.yaml`（8 個） | 根目錄 8 個 compose；3 個 overlay、5 個獨立；新人不知道用哪個 | 主線 `compose.yaml` + `compose.full.yaml` 留根目錄；其餘 `compose.{test,e2e,restore,demo}.yaml` 移到 `deploy/compose/`；`w2` 兩個處理見 D5 | `compose.test`：`README.md`、`docs/operations/*`、`scripts/release_acceptance.py`、`check_repository.py`；`compose.demo`：`ci.yml`、`tests/test_release.py`；`compose.restore`：`ci.yml`、`scripts/backup_restore.py`、`tests/test_backup_restore.py`；`compose.e2e`：`check_repository.py`、`docs/operations/e2e.md` | Med（引用多） | leave，或 D5 |
| `requirements-e2e.txt` | 與 `pyproject.toml` / `uv.lock` 並存第二套依賴宣告；`playwright==1.62.0` 在兩處 | 併入 `pyproject.toml` 的 `[dependency-groups] e2e`；或移到 `e2e/requirements.txt` | `.github/workflows/ci.yml`、`scripts/check_repository.py`、`docs/operations/e2e.md`、`docs/features/m7-shopping-pricing/integration.md` | Med | leave（D7） |
| `uv.lock` | 檔名是工具規定，不能改 | - | `.dockerignore`、`.gitattributes`、`ci.yml`、兩個 Dockerfile | - | leave |
| `Start-M6.cmd` | 見 §4.1 | 見 §4.1 | 見 §4.1 | Low | 見 §4.1 |
| `postman/FreshChef_Modern_Batch07.postman_collection.json` | 名稱帶 `Batch07`（遷移批次） | `FreshChef.postman_collection.json` | `scripts/check_structure.py`、`README.md`、`docs/api/endpoint-catalog.md`、`docs/guides/github-workflow.md`、`CHANGELOG.md` | Low-Med（gate 寫死） | leave（C2：gate 鎖定） |
| `templates/` | 只有 1 個 csv，名稱太泛 | `data/templates/verified_prices.csv` | grep：`scripts/import_verified_prices.py` 相關說明 | Low | leave |

### 4.5 docs/ 檔名

| 目前名稱 | 問題 | 建議 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| `docs/FreshChef_API_V1.3.5.yaml` | 版本號進檔名；但被 runtime 與 gate 讀取 | 不改 | `backend/main.py`、`scripts/check_structure.py`（SHA256 鎖）、兩個 Dockerfile、`.dockerignore`、`.gitattributes` | High | leave |
| `docs/W2_M2_API.yaml`、`docs/W2_PHOTO_INTAKE_API.yaml` | 衝刺代號；兩份 spec 同屬拍照辨識 | `photo_intake_api.yaml`、`photo_intake_extra_api.yaml` | `backend/main.py`（合併進 OpenAPI）、兩個 Dockerfile、`.dockerignore`、`docs/README.md`、`docs/features/m2-photo-intake/*`、`docs/product/PRD.md` | Med | with backend（動到 main.py 與 Dockerfile，一起做） |
| `docs/api_extensions.md` | 底線命名；其他 docs 用連字號 | 不改 | `scripts/check_structure.py`、`tests/test_llm_realrun_fixes.py`、`tests/test_llm_review_fixes.py`（gate 與測試讀它） | Med | leave |
| `docs/features/m2-photo-intake/` ... `m7-shopping-pricing/` | 以代號開頭，但這是產品文件對外口徑（PRD 附錄 A 定義），有一致性 | 不改 | `docs/README.md` 對照表 | - | leave |
| `docs/features/m3-inventory/w1-api-draft.md`、`m4-recommendation/w1-expiry-mvp.md`、`w2-today-recommendation.md` | 衝刺週次進檔名 | `api-draft.md`、`expiry-mvp.md`、`today-recommendation.md` | `docs/README.md`、PRD 內連結 | Low | now |
| `docs/archive/handover-2026-12-12/01_專案交接總覽.md` ... | 中文檔名；已封存 | 不改（封存內容不動） | `docs/archive/README.md` | - | leave |
| `docs/product/original-spec-v1.3.5/FreshChef_*_V1.3.5_*.{xlsx,docx,pdf}`（9 檔） | 中文檔名；原始規格，不可改 | 不改 | `docs/README.md` | - | leave |
| `docs/architecture/review-2026-12-24.md` | 日期進檔名；是一次性審查 | 不改 | 本文與其他文件連結 | - | leave |

### 4.6 scripts/ 命名

| 目前名稱 | 問題 | 建議 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| 33 支平鋪 | `check_*`（9）、`import_*`（9）、維運（8）、本機（3）混在同層 | `scripts/{ci,data,ops}/` 三層 | `deploy/*.Dockerfile`（`COPY scripts/ scripts/`）、`.dockerignore`（`!scripts/*.py`，只匹配一層）、CI（約 12 處 `python scripts/...`）、`tests/test_repository_policy.py` import `scripts.check_repository`、docs 多處 | High（影響面大） | leave（D8，收益不足） |
| `scripts/m6_local.py`、`start_w2.ps1`、`acceptance.ps1` | 見 §4.1 | 見 §4.1 | | | |
| `scripts/import_freshchef_catalog.py` / `import_official_recipes.py` / `import_recipe_library.py` / `import_curated_recipes.py` / `import_wikibooks_recipes.py` | 五支匯入食譜腳本，名稱無法分辨差異；`wikibooks` 與 `curated` 重疊 | 在 `scripts/README.md`（目前不存在）表列用途；之後合併為一支 `import_recipes.py --source` | `tests/test_recipe_preferences.py:12`、`tests/test_official_recipes.py` | Med | leave（D8） |
| `scripts/restore_wikibooks_content.py`、`normalize_catalog_traditional.py`、`enrich_recipe_catalog.py` | 一次性資料修補腳本 | 確認已無需要後移到 `docs/archive/` 或刪除 | 無引用 | Low | leave（先確認） |

### 4.7 tests/ 命名

| 目前名稱 | 問題 | 建議 | 被誰引用 | 風險 | 建議 |
|---|---|---|---|---|---|
| `test_pg_*.py`（26）與非 pg 檔混在同一層 | 靠檔名前綴區分「需要 PostgreSQL」；`ci.yml` 與 `check_junit.py --require-pg 10` 用結果判斷 | 加 pytest marker `pg`；或 `tests/pg/` | `ci.yml:82`、`scripts/check_junit.py` | Med | leave（review T1） |
| `test_llm_realrun_fixes.py`、`test_llm_review_fixes.py` | 以「修的是什麼流程」命名，看不出測什麼 | 依實際內容合併進 `test_llm_*` 的對應檔 | 兩者都讀 `docs/api_extensions.md` | Low | leave |
| `test_api.py`、`test_schemas.py` | 太泛 | 依內容更名（auth？）；實際讀完後再決定 | 無 | Low | leave |

---

## 5. 建議執行順序與待決策清單

### 5.1 執行順序

1. **先做低風險、不碰 backend 的改名**（一個 PR）：`tests/test_pg_m7...` 與 `e2e/m7..._browser.py` 改英文、4 個前端 hyphen 檔改 underscore（同步 `check_frontend.py` 清單）、`weekly_history.css -> meal_plans.css`、`docs/features/*/w1-*.md`、`w2-*.md` 去週次、刪除兩份已證實相同的重複檔（`database/recipes/w2_audit/ingredient-names-200.txt`；`catalog/freshchef_catalog.json` 視 D4）、Screenshot 樣本檔重新命名。
2. **backend §3.5 步驟 0-2**（基線、抽共用基底、消除 router -> router）。這是最有價值且風險最低的部分：它把循環依賴拆開，之後的搬移才是純 `git mv`。
3. **backend §3.5 步驟 3-6**（core、db、domain、integrations）：全部靠 `sys.modules` 別名，引用端不用批次改。
4. **backend §3.5 步驟 7-11**（modules）：小的先，recipes 最後。每步更新 `test_layering`。
5. **跟 backend 一起改的命名**（步驟 7-11 同期）：`w2` 測試檔改名、`tests/w2_m2_*` 移到 `e2e/`、`docs/W2_*.yaml`、`m6_local.py`、`recipe_library_w2.json`。
6. **資料整理（D4）**：決定 catalog 正本、`database/recipes` 的去留，之後才碰 Dockerfile / `.dockerignore`。
7. **可選**：compose 搬移（D5）、scripts 分層（D8）、前端 `features/` 重整（review F1-F5）、Phase B 拆 service / repository。

### 5.2 需要 owner 決定的事項

| # | 決策 | 選項 | 建議 |
|---|---|---|---|
| D1 | backend 採用 `modules/<feature>/` 垂直切片 + `domain/` + `integrations/`，還是維持平鋪、只加子資料夾 | A 切片（本文）；B 只把 66 個檔分到 `recipes/ shopping/ ...` 資料夾，不做 domain / integrations 分離 | **A**。B 只是換檔名位置，`ai_provider` / `llm_client` 的雙入口與循環依賴都還在；A 能讓 import 方向可被 test_layering 檢查 |
| D2 | 是否接受 Phase A（只搬、不改邏輯）與 Phase B（抽 service / repository、拆 models）分開做 | 是 / 否 | **是**。Phase A 可以在 shim 保護下逐步完成，Phase B 每個模組一個獨立 PR，且可無限期延後 |
| D3 | shim 的存留期：永久保留 `db`、`models`、`security`、`avatar`、`cloud`、`observability` 七個舊路徑，其餘一個版本後刪 | 全部永久 / 部分永久 / 全部一個版本後刪 | **部分永久**（deploy / alembic / logging.json 以字串引用，刪了會在 runtime 才爆）。其餘刪除並把測試改新路徑 |
| D4 | 資料夾整理：`database/recipes/catalog/freshchef_catalog.json` 刪除；`official_recipes.json` 與 `freshchef_catalog.json`（24 位元組差）哪份是正本；`gov_*` 38 個資料夾與 `data.sql`、`w2_audit` 的去留 | 刪重複 + 保留 raw / 全部搬 `data/raw/` / 不動 | 先**刪已證實重複的兩份**；正本以 `official_recipes.json` 為準（較新）並改名為 `freshchef_catalog.json`；`gov_*` 搬 `data/raw/recipes/gov/`；`data.sql` 移出版控。Docker 映像與兩個匯入腳本同一 PR 一起改 |
| D5 | `compose.w2.yaml`、`compose.w2.mock.yaml` 與 `start_w2.ps1` 是否還需要 | 保留並改名 / 併入 compose.full profile / 刪除 | **刪除或併入**：W2 衝刺已結束，兩個檔合計 12 行，不在 CI 與 `check_repository`；若 `compose.w2.mock.yaml` 仍用於展示 mock，改名為 `compose.mock-intake.yaml` 並移到 `deploy/compose/` |
| D6 | `Start-M6.cmd`、`scripts/m6_local.py`、`scripts/acceptance.ps1` 這類個人 / 一次性腳本 | 移到 `tools/local/` / 刪除 / 保留 | **`Start-M6.cmd` 刪除**（硬編碼個人路徑，無人引用）；`m6_local.py` 移到 `tools/local/`；`acceptance.ps1` 確認 `release_acceptance.py` 涵蓋後刪除 |
| D7 | `requirements-e2e.txt` 是否併入 `pyproject.toml` 的 dependency-group | 併入 / 保留 | **併入**，消除第二套依賴宣告與 `playwright==1.62.0` 重複；要同步改 `ci.yml`、`check_repository.py`、2 份 docs |
| D8 | scripts/ 是否分 `ci/ data/ ops/` 三層 | 分 / 不分 | **不分**。影響 Dockerfile `COPY scripts/`、`.dockerignore` 的 `!scripts/*.py`、CI 12 處、`tests/test_repository_policy.py`，收益只是目錄整齊；改為補一份 `scripts/README.md` 表列用途 |
| D9 | `tests/` 是否加 `pg` marker 並分資料夾 | marker / 資料夾 / 不動 | **marker**（成本最低，不動路徑，`check_junit` 邏輯不變）；資料夾分層延後 |
| D10 | 前端檔名統一用 underscore，並把 `market*` 對齊成 `pricing*` | 是 / 只統一連字號 | **只統一連字號 -> underscore**（4 檔，現在做）；`market*` 改 `pricing*` 等到 backend `modules/pricing` 落地後再改 |
| D11 | `m2/` 與 `data/` 兩個目錄名稱是否改 | 改 / 不改 | **不改**。有 MANIFEST、`.gitattributes`、`build_w2_category_lexicon.py`、`seed.py` 綁住，收益遠低於風險；在 `backend/m2/README.md` 首行補一句說明即可 |
| D12 | `core/audit.py` 是否搬到 `modules/audit/`，`core/` 是否正式規定為葉子層（不得 import models / modules） | 搬 / 不搬 | **搬**，並在 `test_layering` 加 core 不得 import `models` 的檢查；現況 `audit` 是唯一違反者 |

---

附註（驗證方式）：模組引用數來自 `grep` 對 `tests/ e2e/ scripts/ deploy/ .github/ alembic/ compose*.yaml pyproject.toml` 的檔案層級計數；重複檔以 `sha256sum` 與 `cmp` 驗證；`database/recipes` 與 `data/recipes` 的 runtime 引用只在 `deploy/*.Dockerfile`、`.dockerignore`、`scripts/import_*`、`tests/test_master_lists.py`、`tests/test_recipe_preferences.py`。本文未執行任何搬移，也沒有改動任何其他檔案。
