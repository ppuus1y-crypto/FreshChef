# FreshChef API 對照圖（端點 -> 後端函式 -> 前端呼叫者）

> 本文件由 `@router.*` decorator、`backend/main.py`、`frontend/src/*.ts` 實際讀碼整理，分支為 `refactor/architecture-restructure`。行號為函式 `def` 所在行，程式碼異動後可能位移，以函式名為準。

## 1. 怎麼讀這份文件

- 第 1 節講請求如何穿過各層；第 2 節按 router 逐端點列「誰處理、誰呼叫、碰哪些表」；第 3 節是前端頁面反查；第 4 節是改功能要動的檔案；第 5 節是端點總數核對。
- 「Handler」欄寫 `檔案:行號 函式`，路徑相對 `backend/`。「前端」欄寫 `檔案:行號 函式`，路徑相對 `frontend/src/`。
- 「DB 表」只列業務表。所有 user/admin 端點另外隱含讀 `users`（或 `admins`）與 `user_sessions`（或 `admin_sessions`），由 `security.authorized()` 完成，下表不重複寫。
- 其他文件：[codebase-map.md](codebase-map.md)、[data-flow.md](data-flow.md)、[class-diagrams.md](class-diagrams.md)、[system-design.md](system-design.md)。

### 1.1 請求路徑

```text
瀏覽器 (frontend/src/api.ts: api())
  -> fetch(apiOrigin + '/api/v1' + path)            頭像圖片另走 /media/avatars/<48hex>.jpg
  -> 開發: Vite proxy (frontend/vite.config.ts: /api, /media -> 127.0.0.1:8000)
     部署: nginx (deploy/nginx.conf: ^/(api/|media/|docs|redoc|openapi.(json|yaml)) -> api:8000，body 上限 8m，read timeout 150s)
  -> FastAPI app (backend/main.py: create_app())，middleware 由外到內:
       1. CORSMiddleware            僅在環境變數 FRESHCHEF_PAGES_ORIGIN 設定時，於模組層級 app 後加 (main.py:144)；create_app() 工廠不含
       2. ObservabilityMiddleware   產生 X-Request-ID、記錄 Monitor 統計 (observability.py:135)
       3. ResponseSafetyMiddleware  8 MiB 請求上限、安全 headers (http_safety.py:16)
       4. 例外處理器 (main.py:72-90) 與 router
  -> router 函式 (backend/<module>.py)
  -> 依賴 Member / Admin (api/deps.py) = Depends(security.require("user" | "admin"))
       驗 JWT (HS256, iss=freshchef-api, aud=freshchef-<role>)，role 不符回 403 FORBIDDEN，缺憑證回 401
  -> with authorized(claims) as (session, row, active):   (security.py:72)
       開 transaction()，SELECT ... FOR UPDATE 鎖定本人 users/admins 列，再核對 *_sessions.token_hash 未撤銷且未過期
  -> rules / service 函式 (*_rules.py, shopping_live.py, llm_*.py, m2_host.py ...)
  -> models.py (SQLAlchemy ORM；少數 raw SQL) -> PostgreSQL
```

Router 註冊順序（`main.py:56-69`）：`ops` -> `auth` -> `avatar` -> `recognition` -> `ingredients` -> `masters` -> `family` -> `notifications` -> `recipes` -> `shopping` -> `shopping_actions` -> `prices` -> `nutrition` -> `meal_plans`（內部再 `include_router(weekly_router)`，`meal_plans.py:139`）。固定字串路由必須先於 `/{id}` 註冊（`/ingredients/expiring|categories|catalog|estimate-expiry|photo-intake`、`/ingredients/recognize`、`/recipes/history`、`/meal-plans/preference-preview` 皆已遵守）。

### 1.2 約定

| 項目 | 內容 | 來源 |
|---|---|---|
| Base path | `/api/v1`；各 router 以 `APIRouter(prefix="/api/v1")` 宣告（`avatar.py`、`weekly.py` 例外，見各節） | 各 router 檔頭 |
| 成功信封 | `{"success":true,"data":...}`；刪除/標記類回 `{"data":{"message":"操作成功"}}` | `api/envelope.py: ok(), message()` |
| 錯誤信封 | `{"success":false,"error":{"code":"...","message":"..."}}`，不含堆疊或原始輸入 | `main.py: failure()` |
| 常見狀態碼 | 400 `VALIDATION_ERROR`（含 Pydantic 驗證，不用 422）、401 `UNAUTHORIZED`、403 `FORBIDDEN`、404 `NOT_FOUND`、409 `CONFLICT`、413 `FILE_TOO_LARGE`、415、422（`NO_FEASIBLE_PLAN`、`LOW_BUDGET`、`PLAN_CHANGED`、`NO_SWAP`）、429 `RATE_LIMITED`/`M2_QUOTA_EXCEEDED`、500 `INTERNAL_ERROR`、503 | `errors.py`、`main.py:72-90` |
| 認證 header | `Authorization: Bearer <JWT>`；TTL 3600 秒；會員與管理者 token 以 `aud` 分離，且每次請求都查 `user_sessions`/`admin_sessions` 是否撤銷 | `security.py` |
| 查詢參數慣例 | `days` 只接受 1/3/5；布林查詢只接受字串 `true`/`false`；路徑 `id` 為 1 至 2^63-1 | `api/deps.py` |
| Request ID | 回應 header `X-Request-ID`（32 hex），前端錯誤物件 `ApiError.requestId` 會帶上 | `observability.py`、`api.ts` |
| 契約檔 | `docs/FreshChef_API_V1.3.5.yaml`（SHA256 鎖定，不可改），`/openapi.json` 由 `main.py: openapi()` 以此檔為底再合併 W2 YAML | `main.py:99-139` |

### 1.3 前端 `api()` 怎麼組請求（`frontend/src/api.ts`）

| 行為 | 實作 |
|---|---|
| 簽名 | `api<T>(role: 'member'\|'admin', path, {method, data, auth})` |
| URL | `apiOrigin + '/api/v1' + path`。`apiOrigin` 預設空字串（走同源 proxy），只有 `VITE_API_ORIGIN` 設為 HTTPS origin 才啟用跨站 |
| 路徑檢查 | path 必須以 `/` 開頭、不可 `//`；`role==='admin'` 若且唯若 path 以 `/admin/` 開頭，否則直接 throw `API 路徑與身分不相符`。所以會員前台無法誤呼叫 admin 端點 |
| Token | `sessionStorage['freshchef-modern.<role>.token']`；`auth:false` 時不帶 Authorization（登入、註冊、忘記/重設密碼、公開報價 `/shopping/prices`） |
| Body | `FormData` 原樣送出（頭像、辨識影像）；其他物件 `JSON.stringify` 並加 `Content-Type: application/json`；`cache:'no-store'` |
| 回應 | 解析信封，`success:true` 回 `data`；否則 throw `ApiError(message, status, requestId?)`；網路失敗 `status=0` |
| 401/403 | 若送出的 token 仍是目前 token：清除 token 並呼叫 `onUnauthorized(role)` 註冊的 handler（member.ts / admin.ts 回登入頁） |
| 包裝 | `inventory.ts:21` 以 `api = (path, opts) => request('member', path, opts)` 省略 role；`meal_plans.ts:11` 包一層把 `ApiError` 轉成純 `Error`（不顯示 request id） |

---

## 2. 各 router 端點表

欄位：Method | Path（不含 `/api/v1`）| operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端呼叫者。權限 `公開`=無 token、`會員`=`Member`、`管理者`=`Admin`。

### 2.1 帳號與管理員（`backend/auth.py`，12 支，皆原契約）

共用：`schemas.py`（Register/Login/...）、`core/ratelimit.py: rate()`（每 IP 5 倍額度、每身分 10 次/60 秒，admin 登入超限回 403）、`core/audit.py: audit()`、`security.issue()`（簽 JWT 並寫 session）、`mail_provider.py`（重設密碼寄信）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /auth/register | post_auth_register | auth.py:31 register | `generate_password_hash`；建立後同交易建 `FamilySettings` | users, family_settings | 公開 | member.ts:118 authPage（#2） |
| POST | /auth/login | post_auth_login | auth.py:46 login | `rate()`、`check_hash()`（含 DUMMY_HASH 防時序）、`issue()` | users, user_sessions | 公開 | member.ts:112 authPage（#1） |
| POST | /auth/logout | post_auth_logout | auth.py:57 logout | 設 `active.revoked_at` | user_sessions | 會員 | member.ts:136 logout.onclick |
| POST | /auth/forgot-password | post_auth_forgot_password | auth.py:63 forgot_password | `rate(...,5)`、`mail_provider.smtp_config/send_reset`；回應文字固定，不洩漏信箱是否存在 | users, password_resets | 公開 | member.ts:121 authPage（#forgot） |
| POST | /auth/reset-password | post_auth_reset_password | auth.py:86 reset_password | `digest(token)` 比對；成功後撤銷該會員所有 session 與重設 token | users, password_resets, user_sessions | 公開 | member.ts:123 authPage（#reset） |
| GET | /users/me | get_users_me | auth.py:103 me | `user_data()` | users | 會員 | member.ts:49 bootstrap、member.ts:114 登入後 |
| PATCH | /users/me | patch_users_me | auth.py:109 update_me | 僅改 `display_name` | users | 會員 | member.ts:133 profile |
| PATCH | /users/me/password | patch_users_me_password | auth.py:117 change_password | `check_hash()`，成功後撤銷全部 session | users, user_sessions | 會員 | member.ts:135 profile |
| POST | /admin/login | post_admin_login | auth.py:126 admin_login | `rate(...,status=403)`、`audit()` 記成功/失敗 | admins, admin_sessions, admin_logs | 公開 | admin.ts:27 login |
| POST | /admin/logout | post_admin_logout | auth.py:145 admin_logout | `audit()` | admin_sessions, admin_logs | 管理者 | admin.ts:71 logout.onclick |
| GET | /admin/members | get_admin_members | auth.py:152 admin_members | `audit("members.list")` | users, admin_logs | 管理者 | admin.ts:33 readOnly（#members） |
| GET | /admin/logs | get_admin_logs | auth.py:161 admin_logs | 最近 500 筆；查詢本身也寫稽核 | admin_logs | 管理者 | admin.ts:34 readOnly（#logs） |

### 2.2 頭像（`backend/avatar.py`）

此 router 沒有 prefix，路徑完整寫在 decorator。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /users/me/avatar | post_users_me_avatar | avatar.py:62 upload | `encode_image()`（Pillow 重新編碼為 JPEG、最長邊 512、去 metadata、5 MiB、2000 萬像素上限）、`image_url()`（`AVATAR_PUBLIC_BASE_URL`）；檔案寫入 `AVATAR_DIRECTORY`（預設 `instance/avatars`） | users（avatar_url）+ 磁碟 | 會員 | member.ts:134 profile（FormData） |
| GET | /media/avatars/{filename} | （不在 schema） | avatar.py:80 media | 檔名須符合 `[0-9a-f]{48}\.jpg`，且 DB 中必須有使用者指向該 URL；拒絕 symlink/reparse point；`no-store` | users | 公開 | 無 fetch；member.ts:128 以 `<img src>` 載入 |

### 2.3 庫存（`backend/ingredients.py`，12 支）

共用 helper（同檔）：`owned()`（會員隔離＋軟刪除過濾）、`cat_map()`、`serialize()`、`list_rows()`、`sort_rows()`、`create_batch()`（唯一建立庫存批次路徑，`recipes.py`/`shopping_actions.py` 也呼叫）、`change_stock_status()`（寫 `ingredient_usage_logs`）；規則在 `inventory_rules.py`（`estimate_expiry`、`storage_rule`、`expiry_status`、`today_tw`）；同義詞 `synonyms.canonical`；schema 在 `inventory_schemas.py`。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /dashboard | get_dashboard | ingredients.py:152 dashboard | `list_rows`、`expiry_status`、`cat_map`；另以 raw SQL 數待買項目 | ingredients, ingredient_categories, food_categories, shopping_items | 會員 | dashboard.ts:37 show |
| GET | /ingredients | get_ingredients | ingredients.py:163 ingredients | `list_rows`、`serialize`、`sort_rows`；query: days/status/category_id/keyword/storage/sort_by/order/include_depleted | ingredients, ingredient_categories, food_categories | 會員 | inventory.ts:67 list（`listQuery`）、dashboard.ts:44、recipes.ts:226/378/420 |
| POST | /ingredients | post_ingredients | ingredients.py:173 create | `create_batch`（同義詞去重、估效期、`checked_refs`） | ingredients, ingredient_categories, food_catalog | 會員 | inventory.ts:260 editor 表單送出 |
| POST | /ingredients/photo-intake | post_ingredients_photo_intake | ingredients.py:181 photo_intake | 逐筆 `create_batch(review_pending=True)`，整頁同一交易 | ingredients, ingredient_categories | 會員 | photo-intake.ts:157 render |
| GET | /ingredients/expiring | get_ingredients_expiring | ingredients.py:198 expiring | `expiry_status` 過濾 | ingredients, ingredient_categories | 會員 | inventory.ts:67 list（`expiring` 模式，#4/expiring） |
| GET | /ingredients/categories | get_ingredients_categories | ingredients.py:206 categories | `scope=recognition` 時只回 `recognition_categories.OFFICIAL_CATEGORIES` 五類 | food_categories | 會員 | inventory.ts:53 `categoriesFor`、photo-intake.ts:119 openPhotoIntake |
| GET | /ingredients/catalog | get_ingredients_catalog | ingredients.py:216 catalog | `synonyms.canonical` 正規化關鍵字 | food_catalog, food_catalog_categories, food_categories | 會員 | inventory.ts:163 editor 名稱搜尋 |
| POST | /ingredients/estimate-expiry | post_ingredients_estimate_expiry | ingredients.py:238 estimate | `estimate_values` -> `inventory_rules.estimate_expiry`（規則資料不查 DB） | 無 | 會員 | inventory.ts:194、photo-intake.ts:76 fetchEstimate、shopping_actions.ts:54 |
| GET | /ingredients/{id} | get_ingredients_id | ingredients.py:246 detail | `owned`、`single` | ingredients, ingredient_categories | 會員 | inventory.ts:85 editor、inventory.ts:270 detail |
| PATCH | /ingredients/{id} | patch_ingredients_id | ingredients.py:255 patch | `owned(lock)`、`checked_refs`、`replace_cats`、`transition`（已用完不可復原） | ingredients, ingredient_categories, ingredient_usage_logs | 會員 | inventory.ts:260 editor |
| DELETE | /ingredients/{id} | delete_ingredients_id | ingredients.py:272 remove | 軟刪除（`deleted_at`） | ingredients | 會員 | inventory.ts:281 detail |
| POST | /ingredients/{id}/consume | post_ingredients_id_consume | ingredients.py:277 consume | `transition`、`change_stock_status` | ingredients, ingredient_usage_logs | 會員 | inventory.ts:276 detail |

### 2.4 照片辨識（`backend/recognition.py`，1 支）

`POST /ingredients/recognize` 的 operation_id 與原契約相同，但 OpenAPI 描述由 `W2_M2_API.yaml` 在 `main.py: openapi()` 覆寫。`backend/m2/team_recognition.py: create_router()` 是 M2 團隊獨立宿主的 router 工廠，**主程式不使用**（只有 `m2/tests/mock_host.py:43` 引用），不計入本文端點。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /ingredients/recognize?mode=food\|receipt | post_ingredients_recognize | recognition.py:56 recognize（async） -> `process()` :39 | 先限制 multipart 大小 (`recognition_rules.MAX_FILE`)；`m2/team_recognition.process_food()` 驗影像；服務為 `app.state.m2_food`（`m2_host.build_service()` 組出，呼叫 `m2/gemini_e_core.infer()` 打 Gemini）；只有 `consent=1` 且服務可計費時才經 `recognition_quota.reserve()` 扣每日額度（每會員 20、全站 500，可由 `M2_DAILY_*_LIMIT` 改）；`recognition_categories.project_recognition()` 投影成五類；結果只是候選，不自動入庫 | gemini_usage, ocr_records, food_catalog*, food_categories | 會員 | recognition.ts:239 results（`#5/recognize`） |

### 2.5 家庭與廚具

#### 家庭（`backend/family.py`，6 支）

共用：`household_schemas.py`（`KINDS`：allergens/avoid_foods/dislikes -> `member_food_restrictions.kind`）、`owned_member()`、`member_rows()`、`replace_lists()`。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /family/members | get_family_members | family.py:48 list_members | `member_rows` | family_members, member_food_restrictions | 會員 | household.ts:47 show、recipes.ts:227 setup |
| POST | /family/members | post_family_members | family.py:53 create_member | `replace_lists` | family_members, member_food_restrictions | 會員 | household.ts:66 |
| PATCH | /family/members/{id} | patch_family_members_id | family.py:62 patch_member | `owned_member`、`replace_lists`（未提供欄位不動，`[]` 清空） | 同上 | 會員 | household.ts:66 |
| DELETE | /family/members/{id} | delete_family_members_id | family.py:73 delete_member | `owned_member` | 同上 | 會員 | household.ts:77 |
| GET | /family/settings | get_family_settings | family.py:82 get_settings | 預設 servings=2 | family_settings | 會員 | household.ts:46 show、dashboard.ts:38、recipes.ts:227 |
| PUT | /family/settings | put_family_settings | family.py:88 put_settings | | family_settings | 會員 | household.ts:57 show |

#### 廚具（`backend/masters.py`，會員 2 支，管理者見 2.7）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /kitchenware | operation_API_022 | masters.py:27 tools | outer join 標出 `owned`；query: q/owned | kitchenware_catalog, user_kitchenware | 會員 | member.ts:143 toolsPage、recipes.ts:226 setup |
| PUT | /kitchenware/{id}/ownership | operation_API_054 | masters.py:37 ownership | `find(active=True)`；`ON CONFLICT DO NOTHING` / delete | user_kitchenware, kitchenware_catalog | 會員 | member.ts:147 toolsPage |

### 2.6 通知（`backend/notifications.py`，3 支）

通知在讀取時生成：`GET /notifications` 依庫存效期以 `ON CONFLICT DO NOTHING` 寫入 `notifications`，再查出仍有效者。規則在 `notification_rules.py`。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /notifications | get_notifications | notifications.py:22 list_notifications | `notification_type/notification_message`、`inventory_rules.today_tw`；query: days/unread_only | ingredients, notifications | 會員 | notifications.ts:16 show（`notificationQuery`） |
| PATCH | /notifications/{id} | patch_notifications_id | notifications.py:52 mark_read | | notifications | 會員 | notifications.ts:42 show |
| POST | /notifications/read-all | post_notifications_read_all | notifications.py:60 read_all | | notifications | 會員 | notifications.ts:41 show |

### 2.7 主檔（後台維護；`backend/masters.py` 8 支 + `backend/prices.py` 見 2.10）

`list_master()`/`mutate()` 皆寫 `admin_logs`（含 before/after JSON）；停用是 `active=false`，不刪列；名稱唯一衝突回 409。前端 `admin.ts` 用 `'/admin/'+page` 動態組路徑（page 為 `categories` 或 `tools`），故同一行對應 admin.ts:43/51/60。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /admin/categories | get_admin_categories | masters.py:70 list_categories | `list_master` | food_categories, admin_logs | 管理者 | admin.ts:43 master（#categories） |
| POST | /admin/categories | post_admin_categories | masters.py:73 create_category | `mutate` | food_categories, admin_logs | 管理者 | admin.ts:60 master |
| PATCH | /admin/categories/{id} | patch_admin_categories_id | masters.py:76 patch_category | `mutate` | 同上 | 管理者 | admin.ts:60 master、admin.ts:51（重新啟用） |
| DELETE | /admin/categories/{id} | delete_admin_categories_id | masters.py:79 disable_category | `mutate(active=False)` | 同上 | 管理者 | admin.ts:51 master |
| GET | /admin/tools | operation_API_055 | masters.py:84 list_tools | `list_master` | kitchenware_catalog, admin_logs | 管理者 | admin.ts:43 master（#tools） |
| POST | /admin/tools | operation_API_056 | masters.py:87 create_tool | `mutate` | 同上 | 管理者 | admin.ts:60 master |
| PATCH | /admin/tools/{id} | operation_API_057 | masters.py:90 patch_tool | `mutate` | 同上 | 管理者 | admin.ts:60、admin.ts:51 |
| DELETE | /admin/tools/{id} | operation_API_058 | masters.py:93 disable_tool | `mutate(active=False)`；回完整主檔而非 message | 同上 | 管理者 | admin.ts:51 master |

### 2.8 食譜（`backend/recipes.py`，8 支）

核心 helper（同檔）：`snapshot()`（讀庫存/廚具/限制）、`candidates_for()`（`recipe_rules.catalog_recipes` 篩候選 + `rank_recipes` 排序）、`run()`（候選 -> `llm_rerank.choose` -> 翻譯 -> 重新驗證 -> `store_rows`）、`save_recipe()`、`details()`、`owned_recipe()`；評價在 `rating_store.py`；LLM 由 `llm_client.get_llm_client()`（先 Gemini 再本機 Ollama/Qwen）注入；外部食譜來源 `recipe_sources.py`（TheMealDB）、`web_recipes.py`（AI 上網找）、`recipe_library.save_web_recipes()`（寫回 `recipe_catalog`）。外部查詢與 LLM 呼叫都不佔住 DB 交易（`run()` 內分兩段 `authorized`）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /recipes/recommendations | post_recipes_recommendations | recipes.py:235 recommend | `request_data`、`general_external`、`run`、`llm_rerank.choose`、`recipe_rules.rank_recipes`、`diets`、`save_web_recipes` | ingredients, kitchenware_catalog, user_kitchenware, family_members, member_food_restrictions, recipe_catalog, recipe_ratings；寫 recipe_recommendations, recipes, recipe_ingredients, recipe_steps, recipe_kitchenware | 會員 | recipes.ts:295 setup 表單、recipes.ts:365 more（「換一批」，用 `last.path`） |
| POST | /recipes/chat | post_recipes_chat | recipes.py:308 chat | `recipe_chat.parse/rule_wish/chooser`、`chat_settings`、`diets.resolve`、`run`；解析失敗退回規則 | 同上 | 會員 | recipes.ts:263 send |
| GET | /recipe-catalog | get_recipe_catalog | recipes.py:498 catalog | `rating_store.profile_for`、`preferences.catalog_key`；query: cuisine/limit/offset/q | recipe_catalog, recipe_ratings | 會員 | recipes.ts:332 catalog（#8/catalog） |
| PUT | /recipe-catalog/{id}/rating | put_recipe_catalog_rating | recipes.py:520 rate_catalog | 首次評價先 `save_recipe` 建快照，再 `rating_store.save_rating` | recipe_catalog, recipes*, recipe_ratings | 會員 | ratings.ts:34（`ratingWidget`，recipes.ts:328、meal_plans.ts:116） |
| GET | /recipes/history | get_recipes_history | recipes.py:563 history | `details`；評價與已完成紀錄合併為料理日記 | recipe_ratings, recipes*, cooking_history | 會員 | recipes.ts:435 history（#21） |
| PUT | /recipes/{id}/rating | put_recipe_rating | recipes.py:580 rate_recipe | `save_rating` | recipes*, recipe_ratings | 會員 | ratings.ts:34（recipes.ts:357、383） |
| GET | /recipes/{id} | get_recipes_id | recipes.py:586 detail | `details`（含 `missing_kitchenware`、`preference_key`） | recipes, recipe_ingredients, recipe_steps, recipe_kitchenware, recipe_recommendations | 會員 | recipes.ts:376 detail、recipes.ts:396 finish |
| POST | /recipes/{id}/complete | post_recipes_id_complete | recipes.py:590 complete | `completion_hash`（`request_id` 冪等，內容不同回 409）、`conflict`（過敏檢查）、`change_stock_status` | cooking_history, ingredients, ingredient_usage_logs | 會員 | recipes.ts:407 finish |

### 2.9 週菜單（`backend/meal_plans.py` 5 支 + `backend/weekly.py` 5 支）

兩個檔案掛在同一個 router：`meal_plans.py` 為舊式「預算計畫」與評價；`weekly.py`（`router = APIRouter()`，路徑經 `meal_plans` router 繼承 `/api/v1`）為 W2「草稿 -> 簽章 -> 確認」流程，**沒有 operation_id**，也不在 `check_structure.py` 與 `api_extensions.md` 登記。

草稿流程：`/meal-plans/draft` 不寫 DB，回 `snapshot`（JSON，30 分鐘有效）+ `signature`（`HMAC-SHA256(JWT_SECRET_KEY, "m6-draft:"+snapshot)`）；`swap`/`confirm` 以 `verified()` 驗章、驗 `user_id` 與過期。規則在 `meal_plan_rules.py: build_plan()`（預算、庫存抵扣、報價）、`weekly_catalog.py`（食譜庫與份量換算）、`weekly_stock.py: fridge()`、`weekly_preferences.py`、`weekly_prices.py`（`M6_MARKET_CACHE` 啟用時改讀賣場快取）。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| POST | /meal-plans | post_meal_plans | meal_plans.py:53 create | `build_plan(舊流程)`、`prices.get_offers`、`recipes.catalog_rows`、`weekly.trim_plan_history`；報價完整複製進 JSONB | weekly_meal_plans；讀 price_comparisons, recipe_catalog, user_kitchenware, recipe_ratings | 會員 | 無（前端已改走 draft/confirm；僅 tests、e2e、Postman 使用） |
| POST | /meal-plans/preference-preview | post_meal_plan_preference_preview | meal_plans.py:92 preference_preview | `build_preference_preview`（純規則，不估價、不建立計畫） | recipe_catalog, ingredients, user_kitchenware, family_members, member_food_restrictions, recipe_ratings | 會員 | meal_plans.ts:167 planning |
| GET | /meal-plans/{id} | get_meal_plans_id_ | meal_plans.py:103 get | `owned`、`serialize`、`rated_day`（補 `preference_key`） | weekly_meal_plans, recipe_ratings | 會員 | meal_plans.ts:153/180 planning、meal_plans.ts:243 weeklyShopping |
| POST | /meal-plans/{id}/shopping | post_meal_plans_id_shopping | meal_plans.py:107 to_shopping | 只接受計畫內 `purchases` 的 (name, unit)；`shopping.merge_pending` | weekly_meal_plans, shopping_items | 會員 | meal_plans.ts:250 weeklyShopping（#17/&lt;id&gt;） |
| PUT | /meal-plans/{id}/days/{day}/rating | put_meal_plan_day_rating | meal_plans.py:117 rate_day | `rated_day`、`save_recipe`、`save_rating` | weekly_meal_plans, recipes*, recipe_ratings | 會員 | ratings.ts:34（meal_plans.ts:128 `ratingWidget`） |
| POST | /meal-plans/draft | （無） | weekly.py:111 draft | `price_inputs`、`fridge`、`weekly_profile`、`build_plan`、`arrange`（可選 LLM 排順序，`llm_client.get_llm_client`）、`preview()` 簽章；預算不足回 422 `LOW_BUDGET` | 只讀 user_kitchenware, ingredients, price_comparisons, recipe_catalog, recipe_ratings | 會員 | meal_plans.ts:200 planning |
| POST | /meal-plans/swap | （無） | weekly.py:188 swap | `verified`、`build_plan(swap_day=...)`；失敗保留原草稿（422 `NO_SWAP`） | 只讀，同 draft | 會員 | meal_plans.ts:215 |
| POST | /meal-plans/confirm | （無） | weekly.py:232 confirm | `verified`；以 `draft_signature` 冪等；`blocked()`/`saved_day_conflicts()` 再驗；`trim_plan_history`（每人最多 30 筆） | weekly_meal_plans, weekly_meal_plan_days | 會員 | meal_plans.ts:227 |
| GET | /meal-plans/week/{start} | （無） | weekly.py:256 by_week | 回該週最新計畫 id | weekly_meal_plans | 會員 | 無 |
| GET | /meal-plans | （無） | weekly.py:264 history | 最近 30 筆摘要 | weekly_meal_plans | 會員 | meal_plans.ts:149 planning |

### 2.10 採買（`shopping.py` 5 支 + `shopping_actions.py` 4 支）與報價比價（`prices.py` 3 支）

`shopping.merge_pending()`：以 `synonyms.canonical` 名稱 + 單位為 key，取最大需求，不累加、不動已勾選項目（被 `from-recipe`、`meal-plans/{id}/shopping`、`repurchase` 共用）。`shopping_live.compare_cached()` 為 15 分鐘行程內快取（上限 200 筆），只有 cache miss 才經 `before_fetch` 呼叫 `rate()`（每會員 20 次/分），並實際爬五家賣場（含 Playwright/Chromium 渲染 Costco）；此端點不寫 DB。

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /shopping/items | get_shopping_items | shopping.py:25 list_items | `shopping_list` | shopping_items | 會員 | shopping.ts:48 show、market.ts:146 loadItems |
| POST | /shopping/items | post_shopping_items | shopping.py:29 create_item | `shopping_schemas.ShoppingInput` | shopping_items | 會員 | shopping.ts:62 show |
| PATCH | /shopping/items/{id} | patch_shopping_items_id | shopping.py:35 patch_item | `owned`（鎖列） | shopping_items | 會員 | shopping.ts:61、shopping.ts:95（勾選） |
| DELETE | /shopping/items/{id} | delete_shopping_items_id | shopping.py:44 delete_item | `owned` | shopping_items | 會員 | shopping.ts:101 |
| POST | /shopping/from-recipe | post_shopping_from_recipe | shopping.py:68 from_recipe | 只接受該食譜 `available=false` 的 (name, unit)；`merge_pending` | recipes, recipe_ingredients, shopping_items | 會員 | recipes.ts:387 detail |
| POST | /shopping/repurchase | m7_repurchase | shopping_actions.py:26 repurchase | `merge_pending`（`checked` 必須 false） | shopping_items | 會員 | shopping_actions.ts:21 |
| GET | /shopping/live-prices?keyword= | m7_price_search | shopping_actions.py:35 search_prices | `limited_compare` -> `shopping_live.compare_cached`；`Cache-Control: no-store` | 無（只驗 session） | 會員 | market.ts:109 show |
| GET | /shopping/items/{id}/live-prices | m7_live_prices | shopping_actions.py:43 live_prices | 同上，關鍵字取自採買項目名稱；外部 I/O 前先釋放 DB 交易 | shopping_items | 會員 | 無 |
| POST | /shopping/restock | m7_restock | shopping_actions.py:53 restock | 驗項目全為本人且已勾選；`ingredients.create_batch(source="shopping_restock")`；刪除已入庫的採買列 | shopping_items, ingredients, ingredient_categories | 會員 | shopping_actions.ts:85 |
| GET | /shopping/prices | get_shopping_prices | prices.py:32 public_prices | `shopping_rules.filter_values`、`get_offers`；**公開無需 token**；DB 連線失敗回 503 | price_comparisons | 公開 | market.ts:171 product（`priceQuery()`，`auth:false`） |
| GET | /admin/price-offers | get_admin_price_offers | prices.py:40 admin_list | `get_offers`、`audit` | price_comparisons, admin_logs | 管理者 | admin_prices.ts:95、:121 |
| PUT | /admin/price-offers | put_admin_price_offers | prices.py:47 admin_replace | `LOCK TABLE price_comparisons`（SHARE ROW EXCLUSIVE）、只整批覆蓋 `source_type='demo'`、`price_admin_rules.replacement_detail` 寫稽核 | price_comparisons, admin_logs | 管理者 | admin_prices.ts:99 |

### 2.11 營養（`backend/nutrition.py`，1 支）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /nutrition?q= | operation_API_053 | nutrition.py:14 lookup | `nutrition_rules.query_text/result_rows`；未匯入官方資料回 503 | food_nutrition | 會員 | nutrition.ts:21 show（`nutritionQuery()`，#15） |

### 2.12 營運端點（`backend/ops.py`，4 支，`include_in_schema=False`，不在 OpenAPI）

| Method | Path | operation_id | Handler | 主要 helper | DB 表 | 權限 | 前端 |
|---|---|---|---|---|---|---|---|
| GET | /health | （無） | ops.py:85 health | `ready_response` -> `DatabaseProbe.check()`（獨立連線、5 秒快取、只讀；確認 `alembic_version` 等於 `alembic/versions` head） | alembic_version | 公開 | 無（nginx/compose healthcheck、`deploy/docker_runtime.py health`） |
| GET | /health/live | （無） | ops.py:91 live | 只代表程序存活 | 無 | 公開 | 無 |
| GET | /health/ready | （無） | ops.py:97 ready | 同 /health | alembic_version | 公開 | 無 |
| GET | /admin/system-status | （無） | ops.py:123 system_status | `app.state.monitor.snapshot()`、`DatabaseProbe`、`service_config()`（只檢查設定，不寄信、不呼叫 AI） | alembic_version | 管理者 | admin_status.ts:32 show（#status） |

### 2.13 非 API 路由（`backend/main.py` 與框架預設）

| Method | Path | Handler | 說明 | 前端 |
|---|---|---|---|---|
| GET | /openapi.yaml | main.py:94 original_contract | 回傳原始 `docs/FreshChef_API_V1.3.5.yaml`（`FileResponse`） | 無 |
| GET | /openapi.json | `app.openapi` 被 `main.py:99 openapi()` 取代 | 以原 YAML 為底，只保留「程式已實作」的 path/method，並合併 `W2_M2_API.yaml`、`W2_PHOTO_INTAKE_API.yaml` | 無 |
| GET | /docs、/docs/oauth2-redirect、/redoc | FastAPI 預設 | Swagger UI / ReDoc | 無 |
| GET | /media/avatars/{filename} | avatar.py:80 | 見 2.2 | `<img>` |

---

## 3. 前端頁面 -> 後端 反查表

會員前台入口 `frontend/index.html` -> `src/member.ts`，路由為 `location.hash`（`#<頁碼>[/<子路徑>]`，`member.ts:62-89` 分派；`titles` 定義於 `member.ts:17`）。管理後台入口 `admin.html` -> `src/admin.ts`，hash 為 `members|categories|tools|prices|logs|status|login`。

### 3.1 會員前台

| Hash | 頁面 | 前端模組 | 呼叫的端點 |
|---|---|---|---|
| #1 | 登入 | member.ts authPage | POST /auth/login、GET /users/me |
| #2 | 註冊 | member.ts authPage | POST /auth/register |
| #forgot / #reset | 忘記/重設密碼 | member.ts authPage | POST /auth/forgot-password、POST /auth/reset-password |
| #3 | 首頁總覽 | dashboard.ts show | GET /dashboard、GET /family/settings、GET /ingredients |
| #4、#4/expiring | 我的冰箱 | inventory.ts list | GET /ingredients/categories、GET /ingredients（篩選）、GET /ingredients/expiring |
| #5、#5/&lt;id&gt; | 食材登記/編輯 | inventory.ts editor | GET /ingredients/categories、GET /ingredients/{id}、GET /ingredients/catalog、POST /ingredients/estimate-expiry、POST /ingredients、PATCH /ingredients/{id} |
| #5/recognize | 照片辨識 | recognition.ts + photo-intake.ts | POST /ingredients/recognize、GET /ingredients/categories?scope=recognition、POST /ingredients/estimate-expiry、POST /ingredients/photo-intake |
| #6/&lt;id&gt; | 食材詳細 | inventory.ts detail | GET /ingredients/categories、GET /ingredients/{id}、POST /ingredients/{id}/consume、DELETE /ingredients/{id} |
| #7 | 我的廚具 | member.ts toolsPage | GET /kitchenware、PUT /kitchenware/{id}/ownership |
| #8 | 智慧料理推薦 | recipes.ts setup | GET /ingredients、GET /kitchenware、GET /family/members、GET /family/settings、POST /recipes/chat、POST /recipes/recommendations |
| #8/catalog | 食譜資料庫 | recipes.ts catalog | GET /recipe-catalog、PUT /recipe-catalog/{id}/rating |
| #9 | 推薦結果 | recipes.ts setup(toResults) / more | POST /recipes/recommendations（`last.path` 可為 /recipes/chat）、PUT /recipes/{id}/rating |
| #10/&lt;id&gt; | 料理詳細 | recipes.ts detail | GET /recipes/{id}、GET /ingredients、POST /shopping/from-recipe、PUT /recipes/{id}/rating |
| #11/&lt;id&gt; | 料理完成確認 | recipes.ts finish | GET /recipes/{id}、GET /ingredients、POST /recipes/{id}/complete |
| #12 | 採買清單 | shopping.ts show + shopping_actions.ts | GET/POST /shopping/items、PATCH/DELETE /shopping/items/{id}、POST /shopping/repurchase、POST /shopping/restock、POST /ingredients/estimate-expiry |
| #13 | 賣場比價 | market.ts show | GET /shopping/live-prices、GET /shopping/items |
| #14/&lt;name&gt; | 商品詳細 | market.ts product | GET /shopping/prices（無 token） |
| #15 | 健康專區 | nutrition.ts show | GET /nutrition |
| #16、#16/&lt;id&gt; | 一週食譜規劃 | meal_plans.ts planning | GET /meal-plans、GET /meal-plans/{id}、POST /meal-plans/preference-preview、POST /meal-plans/draft、POST /meal-plans/swap、POST /meal-plans/confirm、PUT /meal-plans/{id}/days/{day}/rating、PUT /recipe-catalog/{id}/rating |
| #17/&lt;id&gt; | 一週食材採買 | meal_plans.ts weeklyShopping | GET /meal-plans/{id}、POST /meal-plans/{id}/shopping |
| #18 | 效期通知 | notifications.ts show | GET /notifications、PATCH /notifications/{id}、POST /notifications/read-all |
| #19 | 家庭成員 | household.ts show | GET/PUT /family/settings、GET/POST /family/members、PATCH/DELETE /family/members/{id} |
| #20 | 個人資料 | member.ts profile | PATCH /users/me、POST /users/me/avatar、PATCH /users/me/password、POST /auth/logout |
| #21 | 料理日記 | recipes.ts history | GET /recipes/history、PUT /recipes/{id}/rating |
| #22、#23 | 尚未遷移 | member.ts（顯示「此模組尚未遷移」） | 無 |

### 3.2 管理後台

| Hash | 頁面 | 前端模組 | 呼叫的端點 |
|---|---|---|---|
| #login | 管理者登入 | admin.ts login | POST /admin/login |
| #members | 註冊會員 | admin.ts readOnly | GET /admin/members |
| #logs | 操作稽核 | admin.ts readOnly | GET /admin/logs |
| #categories | 食材分類 | admin.ts master | GET/POST /admin/categories、PATCH/DELETE /admin/categories/{id} |
| #tools | 廚具主檔 | admin.ts master | GET/POST /admin/tools、PATCH/DELETE /admin/tools/{id} |
| #prices | 展示報價 | admin_prices.ts | GET /admin/price-offers、PUT /admin/price-offers |
| #status | 系統運行狀態 | admin_status.ts | GET /admin/system-status |
| 登出鈕 | | admin.ts:71 | POST /admin/logout |

---

## 4. 改一個功能要動哪些檔（依序）

固定規則：`docs/FreshChef_API_V1.3.5.yaml` 與 `database/mysql_*_reference.sql` 的 SHA256 被 `scripts/check_structure.py` 鎖定，**不可修改**；契約之外的變更一律寫進 `docs/api_extensions.md`。

### 4.1 食材（ingredient）新增一個欄位

先例：`0010_inventory_review.py`（`review_pending`）。

1. `alembic/versions/00NN_<name>.py`：新 migration，`down_revision` 指向目前 head（現為 `0013`）；手寫 SQL，不要 autogenerate（`alembic/env.py` 註明 ORM 只涵蓋部分表）。
2. `backend/models.py: Ingredient`（約 :93）加欄位。
3. `backend/inventory_schemas.py`：`IngredientCreate` / `IngredientPatch`（必要時 `PhotoIntakeBatch` 的 item）加欄位與驗證。
4. `backend/ingredients.py`：`COLUMNS`（:17）加欄位名，`serialize()` 才會輸出；若需特殊處理，改 `create_batch()` / `patch()`。
5. `backend/main.py: openapi()`：契約 YAML 不能改，所以新欄位要像 `shelf_life`、`review_pending` 一樣在這裡補進 `Ingredient`/`IngredientCreate`/`IngredientUpdate` schema。
6. `scripts/check_structure.py: FIELD_EXTENSIONS` 已涵蓋 `/ingredients` 系列；`docs/api_extensions.md` 補欄位說明。
7. 前端：`frontend/src/inventory.ts`（`Ingredient` 型別、editor 表單、detail 顯示）；若照片入庫也要填，再改 `photo-intake.ts`。
8. 測試：`tests/test_inventory_schemas.py`、`tests/test_pg_inventory.py`；不要改 `database/001_schema.sql`：`check_structure.py` 斷言它的 29 張表欄位與 `mysql_schema_reference.sql` 完全一致，欄位變更只走 alembic migration。

### 4.2 新增一個端點

1. 決定歸屬 router（`backend/<domain>.py`）；新檔則在 `backend/main.py` import 並 `app.include_router(...)`（`:56-69`）。固定字串路徑須在 `/{id}` 之前註冊。
2. Pydantic schema：`backend/<domain>_schemas.py`（會員查詢參數用 `api/deps.py` 的 `Member`/`Ident`/`days_value`）。
3. 業務規則放 `backend/<domain>_rules.py`（純函式、可離線測試），handler 只做 `authorized()` + 呼叫 + `ok()`。
4. 若動 DB：`models.py` + 新 migration（見 4.6）。
5. 加 `operation_id`；不是原 60 項，必須登記進 `scripts/check_structure.py: EXTENSION_ROUTES`（含 operation_id，且不可與原契約重名），並在 `docs/api_extensions.md` 寫 `METHOD /api/v1/<path>`；否則 `check_structure.py` 會報「未登記的擴充端點」。營運端點（`include_in_schema=False`、無 operation_id）不需登記。
6. 前端：在對應 `frontend/src/<page>.ts` 呼叫 `api('member', '/path')`（admin 路徑須以 `/admin/` 開頭並用 `'admin'` role，`api.ts` 會檢查）。
7. 測試：`tests/test_api.py`（端點清單與 openapi）、對應 `tests/test_pg_*.py`；Postman 集合只涵蓋原 60 項。

### 4.3 改推薦排序

1. 規則排序：`backend/recipe_rules.py`（`rank_recipes` :410、`rank_group` :400、`spread` :429、`catalog_recipes` :297 的候選過濾）。
2. 偏好加權：`backend/preferences.py`（`PreferenceProfile`、`annotate`）與 `backend/rating_store.py`（評價讀寫）。
3. LLM 重排與理由：`backend/llm_rerank.py`（`choose` :95、`build_context`、`rule_reason`）；提示詞版本 `PROMPT_VERSION` 要一併更新；模型選擇在 `backend/llm_client.py`。
4. 候選池與外部補食譜：`backend/recipes.py: candidates_for`（:102）、`CANDIDATE_LIMIT`；對話式推薦另看 `backend/recipe_chat.py`、`chat_settings.py`。
5. 週菜單的排序獨立：`backend/meal_plan_rules.py: build_plan`、`weekly.py: arrange`。
6. 測試：`tests/test_catalog_recommend.py`、`test_llm_recommend.py`、`test_recipe_preferences.py`、`test_pg_recipes.py`。前端通常不用動（回傳欄位不變時）。

### 4.4 換報價來源

三條互相獨立的路徑，先確認要改哪一條：

| 路徑 | 資料從哪來 | 要動的檔 |
|---|---|---|
| 資料庫報價（`/shopping/prices`、週菜單預設） | `price_comparisons` 表 | `backend/prices.py: get_offers`、`backend/verified_price_rules.py` + `scripts/import_verified_prices.py`（匯入）、`backend/shopping_rules.py`（欄位 `FIELDS`/篩選）、`models.py: PriceComparison`；前端 `frontend/src/market_rules.ts`（`PriceOffer` 型別、`marketStores`）、`market.ts` |
| 即時比價（`/shopping/live-prices`） | `shopping_live.py` 爬五家賣場 | `backend/shopping_live.py`（`fetch`、`parse`、`listing_url`、`compare`、快取常數）、`shopping_actions.py`（限流常數 `LIVE_FETCHES_PER_MINUTE`）；前端 `market.ts` |
| 週菜單賣場快取（`M6_MARKET_CACHE`） | `weekly_prices.live_prices()` 背景刷新 | `backend/weekly_prices.py`、`weekly.py: price_inputs`；`weekly_catalog.py`（品項與包裝對照） |

後台維護展示報價：`backend/prices.py: admin_replace`、`price_schemas.py`、`price_admin_rules.py`、前端 `admin_prices.ts`。測試：`test_pg_prices.py`、`test_verified_price_rules.py`、`test_shopping_live.py`、`test_live_price_guard.py`、`test_m6_cache.py`。

### 4.5 新增一個後台頁面

1. 後端端點：依 4.2，路徑必須是 `/admin/...`，依賴用 `Admin`，並以 `core/audit.audit()` 寫稽核（參考 `masters.py: list_master/mutate`）。若端點不屬原契約，登記 `EXTENSION_ROUTES`（營運類可用 `ops.py` 的 `include_in_schema=False` 模式）。
2. 前端新模組 `frontend/src/admin_<name>.ts`（參考 `admin_status.ts`：`createAdminX({root, active, go})` 回傳 `show(n)`）。
3. `frontend/src/admin.ts`：`names`（:9）加 `<hash>: 標題`（左側導覽由它產生），並在 `render()`（:69 附近的分派鏈）加一個分支呼叫新模組；`api()` 的 role 必須是 `'admin'`。
4. `frontend/admin.html` 通常不用改（導覽由 JS 產生）；`frontend/vite.config.ts` 的 `/api` proxy 已涵蓋。
5. 測試：`tests/test_api.py` 權限（會員 token 呼叫 admin 端點應 403）、`scripts/check_frontend.py` 靜態檢查。

### 4.6 新增一個 migration

1. 新增 `alembic/versions/00NN_<name>.py`：`revision = "00NN"`、`down_revision = "<目前 head>"`（現為 `"0013"`），`upgrade()`/`downgrade()` 用 `op.execute("...SQL...")` 手寫（參考 `0013_gemini_usage.py`）。
2. `backend/models.py` 同步 ORM 類別（`alembic/env.py` 不做 autogenerate）。
3. `backend/ops.py` 不用改：`expected_revisions()` 自動讀 head，`/health/ready` 會在 DB 版本落後時回 503。
4. 部署：`deploy/docker_runtime.py migrate` 執行 `alembic upgrade head`；`scripts/schema_state.py`、`scripts/check_db.py` 驗證結構。
5. 若新表要匯出入或還原：`scripts/backup_restore.py`、`tests/test_backup_restore.py`；若有種子資料：`database/seed.sql` / `scripts/seed.py`。
6. 測試用 PostgreSQL：`tests/test_pg_*.py` 與 `compose.test.yaml`。

---

## 5. 端點數量核對

### 5.1 以 router 統計（由 AST 讀 decorator 得出，與 `check_structure.py` 的掃描方式一致）

| Router 檔 | API 端點 | 原 60 項 | 已登記擴充 | 其他（未計入原 60 與擴充登記） |
|---|---|---|---|---|
| auth.py | 12 | 12 | 0 | 0 |
| avatar.py | 1（另有非 API 的 /media/avatars） | 1 | 0 | 0 |
| ingredients.py | 12 | 11 | 1（photo-intake） | 0 |
| recognition.py | 1 | 1 | 0 | 0 |
| family.py | 6 | 6 | 0 | 0 |
| notifications.py | 3 | 3 | 0 | 0 |
| masters.py | 10 | 10 | 0 | 0 |
| recipes.py | 8 | 4 | 4（chat、GET /recipe-catalog、PUT /recipe-catalog/{id}/rating、PUT /recipes/{id}/rating） | 0 |
| meal_plans.py | 5 | 3 | 2（preference-preview、day rating） | 0 |
| weekly.py（掛在 meal_plans router） | 5 | 0 | 0 | 5（無 operation_id） |
| shopping.py | 5 | 5 | 0 | 0 |
| shopping_actions.py | 4 | 0 | 4（repurchase、live-prices、items/{id}/live-prices、restock） | 0 |
| prices.py | 3 | 3 | 0 | 0 |
| nutrition.py | 1 | 1 | 0 | 0 |
| ops.py | 4 | 0 | 0 | 4（營運，不入契約） |
| **合計** | **80** | **60** | **11** | **9** |

非 API 路由另有 6 條：`/media/avatars/{filename}`、`/openapi.yaml`、`/openapi.json`、`/docs`、`/docs/oauth2-redirect`、`/redoc`（`tests/test_docker_deployment.py:69-70` 亦以此清單驗 nginx 代理）。

### 5.2 與 `scripts/check_structure.py` 對帳

- 原契約 `FreshChef_API_V1.3.5.yaml` 共 60 個 operationId，程式中 60/60 皆有對應的 `(path, method, operation_id)`，缺漏集合為空。
- `EXTENSION_ROUTES` 共 11 項，逐一對應：`/recipe-catalog` GET、`/recipes/chat` POST、`/ingredients/photo-intake` POST、`/recipes/{id}/rating` PUT、`/recipe-catalog/{id}/rating` PUT、`/meal-plans/{id}/days/{day}/rating` PUT、`/meal-plans/preference-preview` POST、`/shopping/repurchase` POST、`/shopping/live-prices` GET、`/shopping/items/{id}/live-prices` GET、`/shopping/restock` POST。依 router 為 ingredients 1、recipes 4、meal_plans 2、shopping_actions 4，共 11。
- `FIELD_EXTENSIONS`（9 項）都是原 60 項端點增加選填欄位，不增加端點數。
- 營運端點 4 條（`/health`、`/health/live`、`/health/ready`、`/admin/system-status`）無 operation_id，被 `check_structure.py` 略過（該腳本只收有 `operation_id` 的 `router.*` decorator）。
- 發現：`weekly.py` 的 5 條端點（`/meal-plans/draft|swap|confirm`、`/meal-plans/week/{start}`、`GET /meal-plans`）同樣無 operation_id，所以**既不在 60 項、不在 `EXTENSION_ROUTES`，`docs/api_extensions.md` 也沒有記載**（grep 無命中），且不會出現在 `/openapi.json`（`main.py: openapi()` 只輸出原 YAML 中已實作的 path）。目前前端的週菜單主流程就依賴其中 4 條，建議補登記或補 operation_id。

### 5.3 沒有前端呼叫者的端點

| 端點 | 狀況 |
|---|---|
| POST /meal-plans | 前端週菜單已改走 draft/confirm，僅 `tests/`、`e2e/`、Postman 使用 |
| GET /meal-plans/week/{start} | 只有 `e2e/browser_fixture.py` 模擬，前端 `meal_plans.ts` 無呼叫 |
| GET /shopping/items/{id}/live-prices | 前端只用 `/shopping/live-prices?keyword=` |
| GET /health、/health/live、/health/ready | 由 nginx/compose/`deploy/docker_runtime.py health` 使用，非前端 |
| GET /openapi.yaml、/openapi.json、/docs、/redoc | 文件用途 |
| GET /media/avatars/{filename} | 以 `<img src>` 載入，不經 `api()` |

上表 API 端點只有 6 條（POST /meal-plans、GET /meal-plans/week/{start}、GET /shopping/items/{id}/live-prices、3 條 /health*）；其餘 74 條 API 端點（含 `/admin/*`、`/admin/system-status`）皆有至少一個前端呼叫點，見第 2、3 節。

### 5.4 權限分布

公開（無 token）：`/auth/register|login|forgot-password|reset-password`、`/admin/login`、`GET /shopping/prices`、`/health*`、`/media/avatars/*`。管理者：`/admin/logout|members|logs`、`/admin/categories*`（4）、`/admin/tools*`（4）、`/admin/price-offers`（2）、`/admin/system-status`，共 14 條（不含 `/admin/login`）。其餘皆為會員。
