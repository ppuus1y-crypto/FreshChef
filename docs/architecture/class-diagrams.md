# FreshChef 類別與結構圖

> 對象：要讀懂程式碼模型的全端工程師。範圍：`backend/`（FastAPI + SQLAlchemy）與 `frontend/src/`（Vite + TypeScript）。
> 資料以 branch `refactor/architecture-restructure` 的程式碼為準，Alembic head 為 `0013_gemini_usage`。
> 相關文件：[api-map.md](./api-map.md)（端點對照）、[data-flow.md](./data-flow.md)（資料流）、[codebase-map.md](./codebase-map.md)（目錄地圖與建議）、[system-design.md](./system-design.md)（系統設計）。

## 目錄

1. [圖例與讀法](#1-圖例與讀法)
2. [ORM 領域模型](#2-orm-領域模型)
3. [Pydantic 請求與驗證模型](#3-pydantic-請求與驗證模型)
4. [後端執行期物件](#4-後端執行期物件)
5. [後端模組依賴圖](#5-後端模組依賴圖)
6. [前端 TypeScript 型別與模組](#6-前端-typescript-型別與模組)
7. [命名與分層觀察](#7-命名與分層觀察)

---

## 1. 圖例與讀法

### 1.1 這個後端大部分不是 class

後端約 70 個 `.py` 檔，真正的 `class` 只有四類：

| 類別種類 | 位置 | 說明 |
|---|---|---|
| SQLAlchemy ORM | `backend/models.py` | 32 個映射類別，第 2 節 |
| Pydantic model | `backend/*_schemas.py`、`schemas.py`、`weekly.py`、`llm_rerank.py`、`recipe_chat.py`、`recipe_translate.py` | 請求驗證與 LLM 輸出驗證，第 3 節 |
| 執行期物件 | `Limiter`、`Monitor`、`DatabaseProbe`、`Claims`、`TeamRecognition`、LLM client 等 | 第 4 節 |
| Protocol / dataclass | `LLMClient`、`Clock`、`PreferenceReader`、`RecipeSource`、`WebSource`、`Ledger`、`Transport` 等 | 依賴注入的接縫，第 4.3 節 |

其餘邏輯（推薦規則、週菜單演算法、報價抓取、庫存效期計算）都是模組層級的函式。這類模組在圖中用「模組當命名空間」的方式表示：

- 在 classDiagram 中以 `<<module>>` 標記的方塊代表一個 `.py` 檔，方塊內的項目是該檔的公開函式，不是方法。
- 在 flowchart 中，節點就是檔名（去掉 `.py`），箭頭 `A --> B` 代表「A 在原始碼中 `from .B import ...`（含函式內延遲 import）」。

### 1.2 符號

| 符號 | 意義 |
|---|---|
| `PK` / `FK` / `UQ` | 主鍵 / 外鍵 / 唯一鍵 |
| `NULL` | 欄位可為 NULL（ORM 以 `X \| None` 宣告） |
| `A "1" --> "0..*" B` | A 一筆對應 B 零到多筆（外鍵在 B） |
| `<<module>>` | 純函式模組，非 class |
| `<<table, no ORM>>` | 資料表存在於 DB，但 `models.py` 沒有對應類別 |
| `<<Protocol>>` | `typing.Protocol`，用 `Depends(get_xxx)` 注入 |
| 實線箭頭 | 繼承或組合 |
| 虛線箭頭 `..>` | 使用（import 或呼叫） |

### 1.3 型別縮寫

為了避免 Mermaid 把括號當成方法，圖中型別使用縮寫：`BigInt`、`Int`、`SmallInt`、`Str`（VARCHAR / CHAR）、`Text`、`Bool`、`Date`、`Ts`（TIMESTAMPTZ）、`JSONB`、`Num`（NUMERIC）、`Citext`。長度限制請看 `backend/models.py`。

### 1.4 ORM 的重要事實

- 29 張表的基線在 `database/001_schema.sql`，由 `alembic/versions/0001_baseline.py` 以原始 SQL 執行。`models.py` 開頭註解寫「29 表」，是 ORM 對基線的映射，不是建表來源。
- 之後的 migration 新增：`recipe_catalog`（0003）、`recipe_ratings`（0008）、`weekly_meal_plan_days`（0011）、`gemini_usage`（0013）。`0005` 建立的 `shelf_life_rules` 已在 `0006` 移除。
- 結果：DB 目前 33 張表，ORM 映射 32 張；唯一沒有 ORM 的是 `ingredient_usage_logs`（`backend/ingredients.py:146` 用 raw SQL 寫入）。
- 多數子表以 `(user_id, id)` 做複合外鍵，確保資料屬於同一位會員；ORM 只宣告單欄 `ForeignKey`，複合外鍵只在 SQL（與 `RecipeRating` 的 `ForeignKeyConstraint`）中存在。圖上以註記標示。

---

## 2. ORM 領域模型

### 2.1 身分與會話

`User` 與 `Admin` 是兩個完全分離的主體；三張會話型表（`UserSession`、`AdminSession`、`PasswordReset`）共用 mixin `SessionFields`，只存 token 的 SHA-256 雜湊，不存明文。`security.authorized()` 在每次請求以 `token_hash + revoked_at + expires_at` 回查資料庫（JWT 與 DB 雙重驗證）。家庭成員與飲食限制也掛在 `User` 之下，放在這張圖。

```mermaid
classDiagram
    class User {
        +BigInt id PK
        +Citext email UQ
        +Str password_hash
        +Str display_name
        +Str avatar_url NULL
        +Ts last_login NULL
        +Ts created_at
        +Ts updated_at
    }
    class Admin {
        +BigInt id PK
        +Citext username UQ
        +Str password_hash
        +Ts created_at
    }
    class SessionFields {
        <<mixin>>
        +BigInt id PK
        +Str token_hash UQ
        +Ts expires_at
        +Ts revoked_at NULL
        +Ts created_at
    }
    class UserSession {
        user_sessions
        +BigInt user_id FK
    }
    class AdminSession {
        admin_sessions
        +BigInt admin_id FK
    }
    class PasswordReset {
        password_resets
        +BigInt user_id FK
    }
    class FamilySettings {
        family_settings
        +BigInt user_id PK_FK
        +SmallInt servings
        +Ts updated_at
    }
    class FamilyMember {
        family_members
        +BigInt id PK
        +BigInt user_id FK
        +Str name
        +Text notes NULL
    }
    class MemberFoodRestriction {
        member_food_restrictions
        +BigInt id PK
        +BigInt member_id FK
        +Str kind
        +Str name
    }
    class AdminLog {
        admin_logs
        +BigInt id PK
        +BigInt admin_id FK_NULL
        +Str actor
        +Str action
        +Str result
        +Text detail NULL
    }
    SessionFields <|-- UserSession
    SessionFields <|-- AdminSession
    SessionFields <|-- PasswordReset
    User "1" --> "0..*" UserSession : user_id
    User "1" --> "0..*" PasswordReset : user_id
    User "1" --> "0..1" FamilySettings : user_id
    User "1" --> "0..*" FamilyMember : user_id
    FamilyMember "1" --> "0..*" MemberFoodRestriction : member_id
    Admin "1" --> "0..*" AdminSession : admin_id
    Admin "1" --> "0..*" AdminLog : admin_id
```

- `MemberFoodRestriction.kind` 的值對應 `household_schemas.KINDS`：`allergen`、`avoid`、`dislike`。
- 所有 FK 在這一組皆為 `ON DELETE RESTRICT`；`FamilySettings` 在註冊時與 `User` 同交易建立（`backend/auth.py` `register`）。
- `AdminLog` 由 `core/audit.py` 的 `audit()` 在呼叫者的交易內寫入。

### 2.2 食材主檔與庫存

兩層結構：共用主檔（`FoodCatalog`、`FoodCategory`、以 `MasterFields` 為基底）與會員私有庫存（`Ingredient`）。`Ingredient.catalog_id` 可為 NULL（使用者手動輸入、主檔查不到）。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class MasterFields {
        <<mixin>>
        +BigInt id PK
        +Citext name UQ
        +Bool active
        +Ts created_at
        +Ts updated_at
    }
    class FoodCategory {
        food_categories
    }
    class FoodCatalog {
        food_catalog
        +BigInt id PK
        +Str name
        +Str default_unit NULL
        +Ts created_at
    }
    class FoodCatalogCategory {
        food_catalog_categories
        +BigInt catalog_id PK_FK
        +BigInt category_id PK_FK
    }
    class Ingredient {
        ingredients
        +BigInt id PK
        +BigInt user_id FK
        +BigInt catalog_id FK_NULL
        +Str name
        +Str storage NULL
        +Str stock_status
        +Date purchase_date NULL
        +Date expiry_date NULL
        +Date opened_date NULL
        +Str expiry_source
        +Str batch_source NULL
        +Bool review_pending
        +Str shelf_life NULL
        +Ts deleted_at NULL
    }
    class IngredientCategory {
        ingredient_categories
        +BigInt ingredient_id PK_FK
        +BigInt category_id PK_FK
    }
    class IngredientUsageLogs {
        <<table, no ORM>>
        ingredient_usage_logs
        +BigInt id PK
        +BigInt user_id
        +BigInt ingredient_id
        +BigInt cooking_id NULL
        +Str before_status
        +Str after_status
    }
    class OCRRecord {
        ocr_records
        +BigInt id PK
        +BigInt user_id FK
        +JSONB result_json
        +Str status
        +Ts created_at
    }
    class GeminiUsage {
        gemini_usage
        +BigInt user_id PK_FK
        +Date usage_date PK
        +Int calls
    }
    MasterFields <|-- FoodCategory
    FoodCatalog "1" --> "0..*" FoodCatalogCategory : catalog_id
    FoodCategory "1" --> "0..*" FoodCatalogCategory : category_id
    FoodCatalog "1" --> "0..*" Ingredient : catalog_id
    User "1" --> "0..*" Ingredient : user_id
    Ingredient "1" --> "0..*" IngredientCategory : ingredient_id
    FoodCategory "1" --> "0..*" IngredientCategory : category_id
    Ingredient "1" ..> "0..*" IngredientUsageLogs : raw SQL
    User "1" --> "0..*" OCRRecord : user_id
    User "1" --> "0..*" GeminiUsage : user_id
```

- `Ingredient.stock_status` 值：`remaining`、`depleted`；`storage` 值：`refrigerated`、`frozen`、`room_temperature`（見 `inventory_schemas.Storage`）；`expiry_source` 值：`label`、`estimated`、`unknown`。
- 對外回傳的 `status`（`expired`、`expiring`、`fresh`、`unknown`、`depleted`）不是欄位，由 `inventory_rules.py` 依日期計算。
- `OCRRecord` 在實際使用上存放 M2 照片辨識的證據（`recognition.save_food_evidence` 寫入 `result_json`），名稱仍是 OCR。
- `GeminiUsage` 是每位會員每個台北日一列的計數器；全站上限由 `recognition_quota.reserve()` 以 advisory lock（`LOCK_KEY`）保護，預設會員 20 次／日、全站 500 次／日。
- `Kitchenware` 見 2.3 與 2.6。

### 2.3 食譜

`Recipe` 是「某位會員的一次推薦或收藏結果」，`RecipeCatalog` 是共用的食譜資料庫（來源與授權資訊跟著資料）。評分以「菜名正規化後的 `preference_key`」為鍵，而不是 recipe id，所以同一道菜在不同次推薦共用一筆星等。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class Ingredient {
        +BigInt id PK
    }
    class Kitchenware {
        kitchenware_catalog
        +BigInt id PK
        +Citext name UQ
        +Bool active
    }
    class Recommendation {
        recipe_recommendations
        +BigInt id PK
        +BigInt user_id FK
        +JSONB request_json
        +Str model NULL
        +Str prompt_version NULL
        +Str status
    }
    class Recipe {
        recipes
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recommendation_id FK_NULL
        +Str title
        +Int servings
        +Int base_servings NULL
        +Str preference_key NULL
        +JSONB preference_features NULL
        +Int minutes NULL
        +Str difficulty
        +JSONB warnings NULL
    }
    class RecipeIngredient {
        recipe_ingredients
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recipe_id FK
        +BigInt ingredient_id FK_NULL
        +Str name
        +Num quantity
        +Str unit
        +Bool available
    }
    class RecipeStep {
        recipe_steps
        +BigInt recipe_id PK_FK
        +Int step_no PK
        +Text instruction
    }
    class RecipeKitchenware {
        recipe_kitchenware
        +BigInt recipe_id PK_FK
        +BigInt kitchenware_id PK_FK
    }
    class CookingHistory {
        cooking_history
        +BigInt id PK
        +BigInt user_id FK
        +BigInt recipe_id FK
        +Str request_id UQ_with_user
        +Str request_hash
        +JSONB result_json
    }
    class RecipeRating {
        recipe_ratings
        +BigInt user_id PK_FK
        +Str preference_key PK
        +BigInt recipe_id FK
        +SmallInt stars
        +JSONB features
    }
    class RecipeCatalog {
        recipe_catalog
        +BigInt id PK
        +Str source
        +Str external_id
        +Str source_url
        +Str source_license
        +Str title
        +Str cuisine_tag
        +JSONB tags
        +JSONB ingredients
        +JSONB steps
        +JSONB required_kitchenware
    }
    User "1" --> "0..*" Recommendation : user_id
    Recommendation "1" --> "0..*" Recipe : recommendation_id
    User "1" --> "0..*" Recipe : user_id
    Recipe "1" --> "0..*" RecipeIngredient : recipe_id
    Ingredient "0..1" --> "0..*" RecipeIngredient : ingredient_id
    Recipe "1" --> "0..*" RecipeStep : recipe_id
    Recipe "1" --> "0..*" RecipeKitchenware : recipe_id
    Kitchenware "1" --> "0..*" RecipeKitchenware : kitchenware_id
    Recipe "1" --> "0..*" CookingHistory : composite user_id, recipe_id
    Recipe "1" --> "0..*" RecipeRating : composite user_id, recipe_id
```

- `RecipeCatalog` 沒有任何 FK；它與 `Recipe` 的關聯是「推薦時把 catalog 列複製成 `Recipe` 列」，由 `recipes.py` 的 `save_recipe` / `catalog_rows` 完成。`(source, external_id)` 有唯一索引 `uq_recipe_catalog_source_external`。
- `CookingHistory` 以 `(user_id, request_id)` 唯一，達成「完成料理」的冪等；`request_hash` 用來偵測相同 `request_id` 卻不同內容。
- `RecipeRating` 的 `stars` 有 CHECK 1 到 5；`features` 存菜系與食材特徵，供偏好排序用（`preferences.py`）。
- `Recipe.base_servings` 為食譜資料庫的原始份量，外部（TheMealDB、網路搜尋）與 AI 生成食譜為 NULL，代表不換算份量（migration 0007）。

### 2.4 週菜單

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class WeeklyMealPlan {
        weekly_meal_plans
        +BigInt id PK
        +BigInt user_id FK
        +Str draft_signature UQ_NULL
        +Date week_start NULL
        +Num budget
        +SmallInt people
        +Str scope
        +Num estimated_total
        +JSONB days
        +JSONB purchases
        +Ts created_at
    }
    class WeeklyMealDay {
        weekly_meal_plan_days
        +BigInt plan_id PK_FK
        +SmallInt day PK
        +JSONB meal
    }
    User "1" --> "0..*" WeeklyMealPlan : user_id
    WeeklyMealPlan "1" --> "0..*" WeeklyMealDay : plan_id ON DELETE CASCADE
```

- 菜單內容同時存在兩處：`WeeklyMealPlan.days`（整週 JSONB）與 `WeeklyMealDay.meal`（逐日 JSONB，migration 0011 起用於單日換菜 `swap`）。見第 7 節。
- `draft_signature` 是草稿確認用的 HMAC（`weekly.signature()`，`m6-draft:` 前綴 + `JWT_SECRET_KEY`），唯一鍵讓同一份草稿不能重複確認。
- 週菜單內的每餐沒有獨立資料表；餐點內容（`title`、`ingredients`、`steps`、`tool`）全在 JSONB 中，前端型別見 6.2 的 `PlanDay`。

### 2.5 採買與報價

`ShoppingItem` 是會員私有的待買清單；`PriceComparison` 是所有會員共用的報價表，沒有任何 FK，管理者只能維護 `source_type = demo` 的合成報價。即時賣場價格（全聯、好市多等）不入庫，由純函式模組抓取並以檔案或記憶體快取。

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class ShoppingItem {
        shopping_items
        +BigInt id PK
        +BigInt user_id FK
        +Str name
        +Num quantity
        +Str unit
        +Bool checked
        +Ts created_at
        +Ts updated_at
    }
    class PriceComparison {
        price_comparisons
        +BigInt id PK
        +Str store
        +Str product_name
        +Num price
        +Str currency
        +Num package_quantity
        +Str unit
        +Str source_type
        +Str source_url NULL
        +Ts observed_at NULL
        +Str availability
    }
    class shopping_live {
        <<module>>
        compare_cached name
        compare name
        fetch store name
        Cards HTMLParser
    }
    class weekly_prices {
        <<module>>
        live_prices
        refresh folder names
        read_cache folder
    }
    class weekly_amis {
        <<module>>
        refresh_report folder
        parse_report page today
    }
    User "1" --> "0..*" ShoppingItem : user_id
    PriceComparison <.. weekly_prices : 週菜單報價來源之一
    weekly_prices ..> shopping_live : compare
    weekly_prices ..> weekly_amis : 批發行情
```

- `PriceComparison.source_type` 在資料庫是自由字串（預設 `demo`），驗證只在 `price_schemas.DemoOffer`（`Literal["demo"]`）。
- `shopping_live.compare_cached` 有 900 秒 TTL、最多 200 筆的程序內快取；`weekly_prices` 以 `M6_MARKET_CACHE` 指定的資料夾做檔案快取。
- `shopping_live.Cards` 是 `HTMLParser` 子類別，是這組模組中唯一的 class。

### 2.6 其他：通知、廚具、營養

```mermaid
classDiagram
    class User {
        +BigInt id PK
    }
    class Ingredient {
        +BigInt id PK
    }
    class Notification {
        notifications
        +BigInt id PK
        +BigInt user_id FK
        +BigInt ingredient_id FK
        +Str type
        +Str message
        +Bool read
        +Date expiry_date
        +Ts created_at
    }
    class Kitchenware {
        kitchenware_catalog
        +BigInt id PK
        +Citext name UQ
        +Bool active
    }
    class UserKitchenware {
        user_kitchenware
        +BigInt user_id PK_FK
        +BigInt kitchenware_id PK_FK
        +Ts created_at
    }
    class FoodNutrition {
        food_nutrition
        +Str id PK
        +Str name
        +Text aliases
        +Num energy NULL
        +Num protein NULL
        +Num carbs NULL
        +Num fat NULL
        +Num sugar NULL
        +Num sodium NULL
        +Num fiber NULL
        +Str source_url
        +Str source_version
    }
    User "1" --> "0..*" Notification : user_id
    Ingredient "1" --> "0..*" Notification : ingredient_id
    User "1" --> "0..*" UserKitchenware : user_id
    Kitchenware "1" --> "0..*" UserKitchenware : kitchenware_id
```

- `FoodNutrition` 是獨立的唯讀參考資料（衛福部食藥署資料集匯入），與其他表沒有任何外鍵，主鍵是字串，不是 BigInt。
- `Notification.type` 值：`expired`、`expiring`；通知由 `notification_rules.py` 依庫存效期計算後寫入。
- `UserKitchenware` 的 owned 切換由 `masters.py` 的 `Ownership` 請求處理。

### 2.7 ER 總覽（僅表名與關係）

這張圖包含全部 33 張表，不含欄位。`||--o{` 為「一對多」，`|o--o{` 為「零或一對多」。

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ password_resets : has
    users ||--o| family_settings : has
    users ||--o{ family_members : has
    family_members ||--o{ member_food_restrictions : has
    admins ||--o{ admin_sessions : has
    admins |o--o{ admin_logs : writes
    users ||--o{ ingredients : owns
    food_catalog |o--o{ ingredients : classifies
    food_catalog ||--o{ food_catalog_categories : has
    food_categories ||--o{ food_catalog_categories : has
    ingredients ||--o{ ingredient_categories : has
    food_categories ||--o{ ingredient_categories : has
    ingredients ||--o{ ingredient_usage_logs : logs
    cooking_history |o--o{ ingredient_usage_logs : caused_by
    users ||--o{ ocr_records : has
    users ||--o{ gemini_usage : counts
    users ||--o{ recipe_recommendations : requests
    recipe_recommendations |o--o{ recipes : yields
    users ||--o{ recipes : owns
    recipes ||--o{ recipe_ingredients : has
    ingredients |o--o{ recipe_ingredients : matches
    recipes ||--o{ recipe_steps : has
    recipes ||--o{ recipe_kitchenware : needs
    kitchenware_catalog ||--o{ recipe_kitchenware : used_by
    recipes ||--o{ cooking_history : completed_as
    recipes ||--o{ recipe_ratings : rated_as
    users ||--o{ recipe_ratings : gives
    users ||--o{ user_kitchenware : owns
    kitchenware_catalog ||--o{ user_kitchenware : owned_by
    users ||--o{ notifications : receives
    ingredients ||--o{ notifications : triggers
    users ||--o{ shopping_items : owns
    users ||--o{ weekly_meal_plans : owns
    weekly_meal_plans ||--o{ weekly_meal_plan_days : has
    recipe_catalog
    price_comparisons
    food_nutrition
```

沒有任何 FK 的獨立表：`recipe_catalog`、`price_comparisons`、`food_nutrition`（共用參考資料），以及兩個主檔 `food_categories`、`kitchenware_catalog` 只被子表參照。

---

## 3. Pydantic 請求與驗證模型

整個後端沒有使用 `response_model`；回應都是手工組成的 `dict`，由 `api/envelope.py` 的 `ok()` 包成 `{"success": true, "data": ...}`。因此 Pydantic 只出現在「請求輸入」與「不可信的 LLM 輸出」。

基底類別有兩個，行為不同：

| 基底 | 位置 | 設定 | 使用者 |
|---|---|---|---|
| `APIModel` | `backend/schemas.py` | `extra="ignore"`、`strict=True` | 登入、註冊、密碼等身分請求 |
| `StrictBody` | `backend/inventory_schemas.py` | `extra="forbid"`、`strict=True`，並在 `mode="before"` 拒絕含 NUL 的字串 | 其他所有領域 |

PATCH 的共同慣例：以 `model_fields_set` 判斷「有傳哪些欄位」，已傳欄位不得為 `null`，且 PATCH 不可為空（`nonempty` validator）。

### 3.1 身分、家庭與通知

```mermaid
classDiagram
    class APIModel {
        <<base, extra ignore>>
    }
    class StrictBody {
        <<base, extra forbid>>
    }
    class ForgotPassword {
        +Email email
        valid_email lowercases
    }
    class Login {
        +Password password
    }
    class Register {
        +Name display_name
    }
    class ResetPassword {
        +Str reset_token
        +Password new_password
    }
    class UserUpdate {
        +Name display_name
    }
    class ChangePassword {
        +Password current_password
        +Password new_password
    }
    class AdminLogin {
        +Name username
        +Str password
    }
    class FamilySettingsInput {
        +Int servings 1 to 12
    }
    class FamilyFields {
        +Name name
        +Str notes
        +list allergens
        +list avoid_foods
        +list dislikes
        normalize_restrictions dedupe
        reject_nulls
    }
    class MemberCreate {
        +Name name required
    }
    class MemberPatch {
        nonempty
    }
    class NotificationUpdate {
        +Bool read
    }
    APIModel <|-- ForgotPassword
    ForgotPassword <|-- Login
    Login <|-- Register
    APIModel <|-- ResetPassword
    APIModel <|-- UserUpdate
    APIModel <|-- ChangePassword
    APIModel <|-- AdminLogin
    StrictBody <|-- FamilySettingsInput
    StrictBody <|-- FamilyFields
    FamilyFields <|-- MemberCreate
    FamilyFields <|-- MemberPatch
    StrictBody <|-- NotificationUpdate
```

| 模型 | 使用的 router | 端點（前綴 `/api/v1`） |
|---|---|---|
| `Register` | `auth.py` | `POST /auth/register` |
| `Login` | `auth.py` | `POST /auth/login` |
| `ForgotPassword`、`ResetPassword` | `auth.py` | `POST /auth/forgot-password`、`/auth/reset-password` |
| `UserUpdate`、`ChangePassword` | `auth.py` | `PATCH /users/me`、`/users/me/password` |
| `AdminLogin` | `auth.py` | `POST /admin/login` |
| `FamilySettingsInput` | `family.py` | `PUT` 家庭設定 |
| `MemberCreate`、`MemberPatch` | `family.py` | 家庭成員新增與修改 |
| `NotificationUpdate` | `notifications.py` | 通知已讀切換 |

實際路徑與 HTTP 方法請以 [api-map.md](./api-map.md) 為準。

### 3.2 食材、主檔與照片入庫

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class IngredientFields {
        +FoodName name
        +Storage storage
        +ID catalog_id
        +list category_ids
        +date purchase_date
        +date expiry_date
        +date opened_date
        +ExpirySource expiry_source
        +Stock stock_status
        +Str notes
        +Str shelf_life
        parse_date YYYY-MM-DD
        unique_categories
    }
    class IngredientCreate {
        +FoodName name required
        +Storage storage required
    }
    class IngredientPatch {
        +False review_pending
        nonempty
    }
    class PhotoIntakeItem {
        +FoodName name
        +Storage storage NULL
        +list category_ids
        +date purchase_date required
        +Bool estimate_expiry
    }
    class PhotoIntakeBatch {
        +list items 1 to 6
    }
    class Consume {
        +Stock stock_status
    }
    class Estimate {
        +FoodName name
        +date purchase_date
        +date opened_date
    }
    class MasterCreate {
        +MasterName name
    }
    class MasterPatch {
        +MasterName name
        +Bool active
    }
    class Ownership {
        +Bool owned
    }
    StrictBody <|-- IngredientFields
    IngredientFields <|-- IngredientCreate
    IngredientFields <|-- IngredientPatch
    StrictBody <|-- PhotoIntakeItem
    StrictBody <|-- PhotoIntakeBatch
    StrictBody <|-- Consume
    StrictBody <|-- Estimate
    StrictBody <|-- MasterCreate
    StrictBody <|-- MasterPatch
    StrictBody <|-- Ownership
    PhotoIntakeBatch o-- PhotoIntakeItem : items
```

| 模型 | 使用的 router |
|---|---|
| `IngredientCreate`、`IngredientPatch`、`Consume`、`Estimate`、`PhotoIntakeBatch` | `ingredients.py` |
| `MasterCreate`、`MasterPatch`、`Ownership` | `masters.py` |

- `inventory_schemas.py` 同時是「共用型別庫」：`ID`、`FoodName`、`Storage`、`Stock`、`ExpirySource`、`Status`、`StrictBody` 都從這裡被其他 `*_schemas.py` 匯入。
- `IngredientPatch.review_pending` 只接受 `False`：照片入庫產生的待確認旗標，只能由使用者明確清除。
- 辨識端點 `POST /ingredients/recognize` 的請求是 multipart 檔案，沒有 Pydantic 模型；驗證在 `m2/team_recognition.py` 的 `_validate_image` 與 `recognition_rules.clean_image`。

### 3.3 食譜推薦、對話與 LLM 輸出

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class RecipeRequest {
        +list ingredient_ids
        +ID primary_ingredient_id
        +list kitchenware_ids
        +list member_ids
        +Int servings 1 to 12
        +Bool exclude_dislikes
        +Bool allow_missing
        +Bool prioritize_expiring
        +Bool low_oil_low_salt
        +Int count 1 to 10
        +Bool apply_preferences
        +Str difficulty
        +list exclude_titles
        unique ids
    }
    class ChatRequest {
        +Str message
        +list history max 5
        +list diets
        known_diets
    }
    class Consumption {
        +ID ingredient_id
        +Stock stock_status
    }
    class CompleteRecipe {
        +list consumptions
        +Str request_id UUID
        unique ingredient ids
    }
    class RecipeRatingInput {
        +Int stars 1 to 5
    }
    class Candidate {
        +Str title
        +Difficulty difficulty
        +Int minutes
        +list ingredients
        +list steps
        +list kitchenware_ids
        +list warnings
    }
    class CandidateIngredient {
        +FoodName name
        +Decimal quantity
        +Str unit
    }
    class LLMPicks {
        +list picks 1 to 30
    }
    class Pick {
        +Int index
        +Any reason
    }
    class Wish {
        +Literal intent
        +list keywords_zh
        +list styles
        +list keywords_en
        +Int max_minutes
        +list avoid
        +list diets
    }
    class Translation {
        +Str title
        +list steps
    }
    StrictBody <|-- RecipeRequest
    RecipeRequest <|-- ChatRequest
    StrictBody <|-- Consumption
    StrictBody <|-- CompleteRecipe
    StrictBody <|-- RecipeRatingInput
    StrictBody <|-- Candidate
    StrictBody <|-- CandidateIngredient
    CompleteRecipe o-- Consumption : consumptions
    Candidate o-- CandidateIngredient : ingredients
    LLMPicks o-- Pick : picks
```

| 模型 | 位置 | 角色 | 使用者 |
|---|---|---|---|
| `RecipeRequest` | `recipe_schemas.py` | 請求 | `recipes.py` 推薦端點 |
| `ChatRequest` | `recipe_schemas.py` | 請求（繼承 `RecipeRequest`） | `recipes.py` 對話端點 |
| `CompleteRecipe`、`Consumption` | `recipe_schemas.py` | 請求 | `recipes.py` 完成料理 |
| `RecipeRatingInput` | `recipe_schemas.py` | 請求 | `recipes.py`、`meal_plans.py`（兩處共用） |
| `Candidate`、`CandidateIngredient` | `recipe_schemas.py` | 驗證 LLM 或外部來源的食譜 | `recipe_rules.py` 內部呼叫 `Candidate.model_validate` |
| `LLMPicks`、`Pick` | `llm_rerank.py` | 驗證 LLM 重排結果（`extra="forbid"`） | `llm_rerank.py` |
| `Wish` | `recipe_chat.py` | 驗證 LLM 解析對話的結果；同時以 `model_json_schema()` 當 Ollama 的輸出格式 | `recipe_chat.py` |
| `Translation` | `recipe_translate.py` | 驗證 LLM 翻譯結果 | `recipe_translate.py` |

注意：後三者（`LLMPicks`、`Wish`、`Translation`）直接繼承 `pydantic.BaseModel`，不是 `StrictBody`；這是「不可信模型輸出」專用的驗證，不是 HTTP 請求。

### 3.4 採買、報價與週菜單

```mermaid
classDiagram
    class StrictBody {
        <<base, extra forbid>>
    }
    class ShoppingFields {
        +FoodName name
        +Decimal quantity
        +Unit unit
        +Bool checked
        reject_nulls
    }
    class ShoppingInput {
        +name quantity unit required
        +Bool checked default false
    }
    class ShoppingPatch {
        nonempty
    }
    class ConfirmedItems {
        +list items 1 to 100
        pending_only
    }
    class ShoppingFromRecipe {
        +ID recipe_id
    }
    class RestockLine {
        +ID item_id
        +FoodName name
        +Storage storage
        +date purchase_date
        +date expiry_date
        +ExpirySource expiry_source
    }
    class RestockInput {
        +list items 1 to 100
        +list remove_pending
        distinct ids
    }
    class DemoOffer {
        +Literal store 5 stores
        +FoodName product_name
        +Decimal price
        +Decimal package_quantity
        +Unit unit
        +Literal source_type demo
    }
    class PriceOffersInput {
        +list offers max 500
        unique key
    }
    class MealPlanInput {
        +Decimal budget 1 to 1000000
        +Int people 1 to 12
    }
    class PreferencePreviewInput {
        +Int people
    }
    class Draft {
        +Str week_start Monday
        +Bool exclude
        +Bool preferences
    }
    class Confirmation {
        +Str snapshot
        +Str signature hex64
    }
    class Swap {
        +Int day 1 to 7
    }
    StrictBody <|-- ShoppingFields
    ShoppingFields <|-- ShoppingInput
    ShoppingFields <|-- ShoppingPatch
    StrictBody <|-- ConfirmedItems
    ConfirmedItems <|-- ShoppingFromRecipe
    StrictBody <|-- RestockLine
    StrictBody <|-- RestockInput
    StrictBody <|-- DemoOffer
    StrictBody <|-- PriceOffersInput
    StrictBody <|-- MealPlanInput
    StrictBody <|-- PreferencePreviewInput
    MealPlanInput <|-- Draft
    StrictBody <|-- Confirmation
    Confirmation <|-- Swap
    ConfirmedItems o-- ShoppingInput : items
    RestockInput o-- RestockLine : items
    PriceOffersInput o-- DemoOffer : offers
```

| 模型 | 位置 | 使用的 router |
|---|---|---|
| `ShoppingInput`、`ShoppingPatch`、`ShoppingFromRecipe` | `shopping_schemas.py` | `shopping.py` |
| `RestockInput`、`RestockLine`、`ShoppingInput` | `shopping_schemas.py` | `shopping_actions.py`（補貨入庫） |
| `ConfirmedItems` | `shopping_schemas.py` | `meal_plans.py`（菜單轉採買） |
| `PriceOffersInput`、`DemoOffer` | `price_schemas.py` | `prices.py`（管理者維護） |
| `MealPlanInput`、`PreferencePreviewInput` | `meal_plan_schemas.py` | `meal_plans.py` |
| `Draft`、`Confirmation`、`Swap` | `weekly.py`（定義在 router 同檔） | `weekly.py`，再由 `meal_plans.py` 以 `router.include_router(weekly_router)` 掛入 |

- `Draft`、`Confirmation`、`Swap` 與其餘請求模型不同：它們定義在 router 檔案內，而非 `*_schemas.py`。
- `decimal_number()`（`shopping_schemas.py`）是數量驗證的共用函式：拒絕自動四捨五入，數值需為正且精度符合欄位（數量 3 位、價格 2 位）。

---

## 4. 後端執行期物件

### 4.1 App factory 與 `app.state`

`main.create_app()` 建立 FastAPI 並把四個長壽命物件掛在 `app.state`。這些物件都是「單一程序」的記憶體狀態，多 worker 時各自獨立（`Monitor.snapshot()` 的 `scope` 固定回報 `single_process`）。

```mermaid
classDiagram
    class FastAPI {
        +state monitor
        +state database_probe
        +state limiter
        +state m2_food
        +include_router
        +add_middleware
        +exception_handler
    }
    class Monitor {
        -Lock _lock
        -deque _recent maxlen 20
        -deque _sample maxlen 256
        -dict _classes
        -dict _services
        +request event
        +service name outcome duration_ms request_id
        +snapshot
    }
    class DatabaseProbe {
        -Lock _lock
        -str _state
        -float _checked
        +check
    }
    class Limiter {
        +OrderedDict buckets
        +Lock lock
        +consume bucket limit window
    }
    class M2FoodService {
        <<callable from build_service>>
        +bool billable
        +call source consent mode
    }
    class ObservabilityMiddleware {
        <<ASGI>>
        +app
        +monitor
        +call scope receive send
    }
    class ResponseSafetyMiddleware {
        <<ASGI>>
        +app
        +call scope receive send
    }
    class CORSMiddleware {
        <<only if FRESHCHEF_PAGES_ORIGIN>>
    }
    class observe_service {
        <<contextmanager>>
        name ai_text ai_vision smtp
    }
    class CURRENT {
        <<ContextVar>>
        monitor and request_id
    }
    class ops_router {
        <<module>>
        health live ready
        system_status
    }
    class rate {
        <<function in core.ratelimit>>
        request action identity limit status
    }
    FastAPI "1" *-- "1" Monitor : state.monitor
    FastAPI "1" *-- "1" DatabaseProbe : state.database_probe
    FastAPI "1" *-- "1" Limiter : state.limiter
    FastAPI "1" *-- "1" M2FoodService : state.m2_food
    FastAPI "1" o-- "1" ObservabilityMiddleware : add_middleware
    FastAPI "1" o-- "1" ResponseSafetyMiddleware : add_middleware
    FastAPI "1" o-- "0..1" CORSMiddleware : add_middleware
    ObservabilityMiddleware --> Monitor : monitor.request
    ObservabilityMiddleware ..> CURRENT : set and reset
    observe_service ..> CURRENT : get
    observe_service ..> Monitor : monitor.service
    ops_router ..> Monitor : snapshot
    ops_router ..> DatabaseProbe : check
    rate ..> Limiter : request.app.state.limiter
```

建構順序（`backend/main.py`）：

1. `ResponseSafetyMiddleware` 先加入（最內層）。
2. 建立 `Monitor`、`DatabaseProbe`，再加入 `ObservabilityMiddleware(monitor=...)`（在 Safety 外層）。
3. 建立 `Limiter`、`m2_food`（`m2_host.build_service()`，測試可用 `create_app(m2_service=...)` 注入假服務）。
4. 依序 `include_router`：`ops`、`auth`、`avatar`、`recognition`、`ingredients`、`masters`、`family`、`notifications`、`recipes`、`shopping`、`shopping_actions`、`prices`、`nutrition`、`meal_plan`（內含 weekly）。
5. 註冊四個 exception handler：`APIError`、`RequestValidationError`（改回 400，不是 FastAPI 預設的 422）、`HTTPException`、`Exception`。
6. 模組載入時，若 `FRESHCHEF_PAGES_ORIGIN` 有設，最後才加入 `CORSMiddleware`（最外層）。

### 4.2 Middleware 順序與一個請求經過的物件

```mermaid
flowchart LR
    client([Client]) --> cors["CORSMiddleware<br/>(optional, outermost)"]
    cors --> obs["ObservabilityMiddleware<br/>request_id, CURRENT, Monitor.request"]
    obs --> safe["ResponseSafetyMiddleware<br/>8 MiB body cap, security headers"]
    safe --> exc["Exception handlers<br/>APIError, validation 400, 500"]
    exc --> route["Router function"]
    route --> dep["Depends: require role<br/>-> Claims"]
    dep --> auth["authorized claims<br/>transaction + DB session check"]
    auth --> db[("PostgreSQL")]
```

- `ObservabilityMiddleware` 的 `try/except` 在最外層補一個 500 回應，並確保回應一定帶 `X-Request-ID`；已送出 response start 後才失敗的請求記為 `stream_failed`。
- `ResponseSafetyMiddleware` 只攔截 `/api/` 的寫入方法（POST、PUT、PATCH、DELETE），把 body 讀完並檢查 `Content-Length` 與實際長度，再以 `replay()` 把 body 還給下游。
- `Monitor` 只記固定欄位（路由範本、狀態類別、耗時），不記 URL、query、header、body、IP、例外文字或使用者身分；`/api/v1/health*` 與 `/api/v1/admin/system-status` 不列入統計。

### 4.3 驗證與錯誤：`Claims`、`APIError`、`authorized`

```mermaid
classDiagram
    class Claims {
        <<dataclass, frozen>>
        +str role
        +int ident
        +str token_hash
    }
    class APIError {
        <<Exception, errors.py>>
        +int status
        +str code
        +str message
    }
    class security {
        <<module>>
        TTL 3600
        issue session role principal_id
        require role -> dependency
        authorized claims -> context manager
        digest value
        fail status code message
        invalid message
        unauthorized
    }
    class deps {
        <<module api.deps>>
        Member = Claims via require user
        Admin = Claims via require admin
        Ident Path 1..2^63
        days_value
    }
    class envelope {
        <<module api.envelope>>
        ok data
        message text
        utc value
    }
    class audit {
        <<module core.audit>>
        audit session ident actor action result detail
    }
    class User
    class Admin
    class UserSession
    class AdminSession
    security ..> Claims : creates
    security ..> APIError : fail raises
    security ..> User : ROLES user
    security ..> Admin : ROLES admin
    security ..> UserSession : token_hash check
    security ..> AdminSession : token_hash check
    deps ..> security : require
    deps ..> Claims : Annotated type
    audit ..> AdminLog : session.add
```

- `APIError` 定義在 `errors.py`（不依賴資料庫），`security.py` 重新匯出 `APIError` 與 `fail`，所以 `from .security import APIError, fail` 與 `from .errors import ...` 兩種寫法都存在於程式中。
- 一般 router 的寫法：`claims: Member`（`api/deps.py`）取得 `Claims`，再 `with authorized(claims) as (session, row, active):` 在單一交易內鎖定主體列（`FOR UPDATE`）並驗證會話仍有效。
- JWT 內含 `sub`、`role`、`jti`、`iat`、`exp`、`iss=freshchef-api`、`aud=freshchef-user|admin`；`require(role)` 驗完簽章後，角色與 `role` 不符回 403。
- 資料庫交易由 `db.transaction()` 提供：每個請求獨立 `Session`，`engine()` 以 `lru_cache` 懶建立。

### 4.4 M2 照片辨識

`recognition.py`（router）→ `app.state.m2_food`（`m2_host.build_service()` 回傳的閉包）→ `m2.team_recognition.TeamRecognition`。`m2/` 套件是「凍結」的團隊程式碼（見 `backend/m2/README.md` 與 `MANIFEST.sha256`），宿主 `m2_host.py` 負責注入金鑰、模型、傳輸與主檔查詢。

```mermaid
classDiagram
    class recognition_router {
        <<module recognition.py>>
        recognize POST ingredients/recognize
        process
        within_quota
        save_food_evidence
    }
    class m2_host {
        <<module>>
        build_service api_key model transport
        lookup_catalog name
    }
    class TeamRecognition {
        +IntakeAdapter adapter
        +adapt report lookup_catalog
        +recognize_food source authorize ledger transport api_key
    }
    class IntakeAdapter {
        +adapt_record record variant
        +add_display_names recognition
    }
    class TeamRecognitionResult {
        <<dataclass, frozen>>
        +int status_code
        +dict body
        +dict evidence
    }
    class CatalogMatch {
        <<dataclass, frozen>>
        +int catalog_id
        +tuple category_ids
    }
    class FoodRecognitionService {
        <<dataclass, frozen, tests only>>
        +bool enabled
        +authorize
        +ledger
        +transport
        +lookup_catalog
    }
    class Ledger {
        <<Protocol>>
        reserve request_id fingerprint channel retry
        settle request_id report
    }
    class Transport {
        <<Protocol>>
        call url payload headers timings
    }
    class gemini_e_core {
        <<module>>
        infer source authorize transport api_key model
        post_gemini_json
        gemini_endpoint model
        UNIFIED_INTAKE_PROMPT
    }
    class recognition_quota {
        <<module>>
        reserve session user_id day
    }
    class GeminiUsage
    class OCRRecord
    recognition_router ..> m2_host : app.state.m2_food
    recognition_router ..> recognition_quota : within_quota
    recognition_router ..> OCRRecord : evidence
    recognition_quota ..> GeminiUsage : increments
    m2_host ..> TeamRecognition : adapt
    m2_host ..> gemini_e_core : infer
    m2_host ..> CatalogMatch : lookup_catalog
    TeamRecognition *-- IntakeAdapter
    TeamRecognition ..> TeamRecognitionResult : returns
    TeamRecognition ..> gemini_e_core : recognize_food
    FoodRecognitionService ..> TeamRecognition
    FoodRecognitionService o-- Ledger
    FoodRecognitionService o-- Transport
    gemini_e_core ..> Transport
    gemini_e_core ..> Ledger
```

- 正式路徑只用 `m2_host.build_service()`；`FoodRecognitionService` 與 `team_recognition.create_router()` 只在 `backend/m2/tests/` 內使用（團隊交付時的獨立測試宿主），正式 `recognition.py` 不經過它們。
- 收據（`mode="receipt"`）與食物照片共用 `infer`，差別在 `prepare_image`：收據走 `_prepare_receipt`（長邊 2400、JPEG 92），食物走 `camera_image.prepare_mobile_image`。
- 配額只在「這次呼叫確實會打到 Gemini」（`recognize.billable` 為真且使用者已同意）時才預留，並且在外部呼叫之前就提交，避免持鎖等待 Gemini（`recognition.py:within_quota`）。

### 4.5 可注入的 Protocol 與實作

服務層只依賴 Protocol；組裝層（`get_llm_client` 等 `get_*` 工廠）才讀環境變數，並以 `Depends` 注入。測試用 `app.dependency_overrides` 換成假物件。`recipes.py` 的推薦與對話端點一次注入五個。

```mermaid
classDiagram
    class LLMClient {
        <<Protocol>>
        +str name
        +chat_json system user
    }
    class OllamaLLMClient {
        +str base_url
        +str model
        +float timeout
        +chat_json system user
    }
    class GeminiLLMClient {
        +str api_key
        +str model
        +float timeout
        +chat_json system user
    }
    class FallbackLLMClient {
        +list clients
        +float cooldown
        +str name
        +chat_json system user
    }
    class LLMError {
        <<Exception>>
        +bool busy
    }
    class RecipeSource {
        <<Protocol>>
        search ingredient_names
        search_names words
    }
    class MealDbRecipeSource {
        TheMealDB
    }
    class WebSource {
        <<Protocol>>
        search ingredient_names
        search_dishes words
    }
    class WebRecipeSource {
        Tavily plus Gemini or Ollama
        +search ingredient_names
        +search_dishes words
    }
    class Clock {
        <<Protocol>>
        today
    }
    class TaiwanClock
    class FixedClock {
        +date day
    }
    class PreferenceReader {
        <<Protocol>>
        load session user_id
    }
    class StoredPreferences
    class NoPreferences
    class Preferences {
        <<dataclass, frozen>>
        +frozenset cuisines
        +dict stars
        star hidden rank reason
    }
    class RatingPreferences
    class PreferenceProfile {
        +score key features
    }
    class WeeklyProfile {
        +set blocked_titles
        +bool enabled
    }
    LLMClient <|.. OllamaLLMClient
    LLMClient <|.. GeminiLLMClient
    LLMClient <|.. FallbackLLMClient
    FallbackLLMClient o-- LLMClient : clients
    LLMClient ..> LLMError : raises
    RecipeSource <|.. MealDbRecipeSource
    WebSource <|.. WebRecipeSource
    WebRecipeSource o-- LLMClient : local fallback
    Clock <|.. TaiwanClock
    Clock <|.. FixedClock
    PreferenceReader <|.. StoredPreferences
    PreferenceReader <|.. NoPreferences
    Preferences <|-- RatingPreferences
    RatingPreferences o-- PreferenceProfile
    PreferenceProfile <|-- WeeklyProfile
    StoredPreferences ..> RatingPreferences : creates
```

| Protocol | 工廠（讀環境變數） | 位置 | 備註 |
|---|---|---|---|
| `LLMClient` | `get_llm_client()` | `llm_client.py` | Gemini（可多個型號）在前、Ollama 在後；都沒設定回 `None`，推薦改走規則排序 |
| `RecipeSource` | `get_recipe_source()` | `recipe_sources.py` | TheMealDB；未啟用回 `None` |
| `WebSource` | `get_web_recipe_source()` | `web_recipes.py` | 需 Tavily 與 Gemini 或本機 LLM |
| `Clock` | `get_clock()` | `clock.py` | 台灣時間（UTC+8） |
| `PreferenceReader` | `get_preference_reader()` | `preferences.py` | 讀會員星等，產生排序與隱藏規則 |

- `FallbackLLMClient` 的 `name` 會在成功後改成「實際回答的模型名稱」，推薦記錄（`Recommendation.model`）存的是這個名稱。
- LLM 回 429、503 或逾時時（`LLMError.busy=True`），該模型冷卻 300 秒；冷卻狀態是模組層級的 `_cooling` 字典（跨請求共用、程序內）。
- `ai_provider.py` 是另一套較舊的 Gemini 單次呼叫工具（`generate`、`strict_json`、`model_config`），目前由 `ops.py`（設定狀態檢查）、`recipe_sources.py`、`web_recipes.py`、`llm_client.py`（借用 `NoRedirect` 與 `strict_json`）使用。

---

## 5. 後端模組依賴圖

以下全部由 `ast` 掃描 `backend/**/*.py`（不含 `tests/`、`m2/tests/`）的相對 import 得到，包含函式內延遲 import。分組是為了閱讀而人工指定，不是目錄結構；後端的 router 與規則模組都平放在 `backend/`，目前只有 `api/`、`core/`、`m2/` 三個子套件。

### 5.1 領域層級總覽

箭頭表示「該領域至少有一個模組 import 了另一領域的模組」。`shared` 包含 `security`、`errors`、`db`、`models`、`observability`、`http_safety`、`api/*`、`core/*`、`cloud`、`ops`。

```mermaid
flowchart TB
    main["main.py<br/>app factory"]
    subgraph shared["共用層 shared"]
        direction LR
        api["api/<br/>deps, envelope"]
        core["core/<br/>audit, paths, ratelimit"]
        sec["security, errors"]
        dbm["db, models"]
        obs["observability, http_safety, ops"]
    end
    identity["身分<br/>auth, avatar, mail_provider, schemas"]
    inventory["庫存與主檔<br/>ingredients, masters, inventory_*"]
    recog["辨識<br/>recognition, m2_host, recognition_*"]
    m2["m2/ 套件<br/>team_recognition, gemini_e_core ..."]
    household["家庭與通知<br/>family, notifications"]
    recipe["食譜<br/>recipes, recipe_*, preferences, diets"]
    llm["LLM 與外部食譜<br/>llm_client, llm_rerank, ai_provider, web_recipes"]
    shop["採買與報價<br/>shopping, shopping_actions, prices, shopping_live"]
    weekly["週菜單<br/>meal_plans, weekly, weekly_*, meal_plan_rules"]
    nutrition["營養<br/>nutrition"]
    util["詞彙工具<br/>synonyms, master_lists, ingredient_master, food_match"]

    main --> identity
    main --> inventory
    main --> recog
    main --> household
    main --> recipe
    main --> shop
    main --> weekly
    main --> nutrition
    main --> shared

    identity --> shared
    inventory --> shared
    recog --> shared
    household --> shared
    recipe --> shared
    shop --> shared
    weekly --> shared
    nutrition --> shared
    llm --> shared

    inventory --> recog
    recog --> m2
    recipe --> inventory
    recipe --> llm
    llm --> recipe
    weekly --> recipe
    weekly --> shop
    weekly --> llm
    shop --> inventory
    household --> inventory
    shared --> llm
    shared --> identity

    recipe --> util
    llm --> util
    weekly --> util
    shop --> util
    recog --> util
    inventory --> util
```

讀圖重點：

- 共用層（`shared`）確實被每個領域依賴，這是預期的方向。反方向有兩條：`ops.py` 匯入 `ai_provider`（`llm`）與 `mail_provider`（`identity`）來回報服務設定狀態。
- `recipe` 與 `llm` 互相依賴：`recipe_chat`、`recipe_translate`、`recipe_library` 用 `llm_client`、`web_recipes`；`llm_rerank` 與 `web_recipes` 反過來用 `recipe_rules`、`recipe_schemas`、`allergen_tags`。
- `inventory -> recog`：`ingredients.py` 匯入 `recognition_categories`（辨識入庫的分類詞表），而 `recognition_categories` 又依賴 `m2/`。
- `weekly` 是依賴最廣的領域：同時依賴 `recipe`、`shop`、`llm`、`inventory`。

### 5.2 跨領域 import 明細

只列出「跨領域」的模組級 import（共用層與 `util` 詞彙工具的邊省略，避免圖過密）。粗線標示 router 之間直接匯入對方函式的邊。

```mermaid
flowchart LR
    subgraph rt["Router 層"]
        direction TB
        auth_r["auth"]
        avatar_r["avatar"]
        ingredients_r["ingredients"]
        recipes_r["recipes"]
        shopping_r["shopping"]
        shopping_actions_r["shopping_actions"]
        prices_r["prices"]
        meal_plans_r["meal_plans"]
        weekly_r["weekly"]
        recognition_r["recognition"]
    end
    subgraph rules["規則與演算法"]
        direction TB
        recipe_rules_m["recipe_rules"]
        recipe_schemas_m["recipe_schemas"]
        recipe_chat_m["recipe_chat"]
        recipe_library_m["recipe_library"]
        preferences_m["preferences"]
        rating_store_m["rating_store"]
        meal_plan_rules_m["meal_plan_rules"]
        weekly_catalog_m["weekly_catalog"]
        weekly_pref_m["weekly_preferences"]
        weekly_prices_m["weekly_prices"]
        shopping_live_m["shopping_live"]
        shopping_rules_m["shopping_rules"]
        rec_cat_m["recognition_categories"]
    end
    subgraph ext["LLM 與外部資料"]
        direction TB
        llm_client_m["llm_client"]
        llm_rerank_m["llm_rerank"]
        web_recipes_m["web_recipes"]
        ai_provider_m["ai_provider"]
        recipe_sources_m["recipe_sources"]
    end
    m2pkg["m2/ 套件"]

    avatar_r ==> auth_r
    recipes_r ==> ingredients_r
    shopping_actions_r ==> ingredients_r
    shopping_actions_r ==> shopping_r
    shopping_actions_r --> shopping_live_m
    meal_plans_r ==> recipes_r
    meal_plans_r ==> prices_r
    meal_plans_r ==> shopping_r
    meal_plans_r ==> weekly_r
    weekly_r ==> recipes_r
    weekly_r ==> prices_r
    weekly_r --> llm_client_m
    weekly_r --> meal_plan_rules_m
    weekly_r --> weekly_catalog_m
    weekly_r --> weekly_pref_m
    weekly_r --> weekly_prices_m
    meal_plans_r --> meal_plan_rules_m
    meal_plans_r --> preferences_m
    meal_plans_r --> rating_store_m
    meal_plans_r --> recipe_rules_m
    meal_plans_r --> recipe_schemas_m
    meal_plan_rules_m --> preferences_m
    meal_plan_rules_m --> recipe_rules_m
    meal_plan_rules_m --> shopping_rules_m
    weekly_catalog_m --> recipe_rules_m
    weekly_pref_m --> preferences_m
    weekly_prices_m --> shopping_live_m
    recipes_r --> llm_client_m
    recipes_r --> llm_rerank_m
    recipes_r --> web_recipes_m
    recipes_r --> recipe_chat_m
    recipes_r --> recipe_library_m
    recipes_r --> recipe_sources_m
    recipe_chat_m --> llm_client_m
    recipe_library_m --> web_recipes_m
    llm_rerank_m --> recipe_rules_m
    llm_rerank_m --> recipe_schemas_m
    llm_client_m --> ai_provider_m
    web_recipes_m --> ai_provider_m
    web_recipes_m --> llm_client_m
    recipe_sources_m --> ai_provider_m
    ingredients_r --> rec_cat_m
    recognition_r --> rec_cat_m
    recognition_r --> m2pkg
    rec_cat_m --> m2pkg
```

跨領域 import 的清單（粗線與重點邊）：

| 來源 | 目標 | 內容 |
|---|---|---|
| `avatar.py` | `auth.py` | `user_data` |
| `recipes.py` | `ingredients.py` | `owned`、`cat_map`、`serialize`、`remaining_batches`、`change_stock_status` |
| `shopping_actions.py` | `ingredients.py`、`shopping.py`、`shopping_live.py` | `create_batch`；`merge_pending`、`owned`、`shopping_list` |
| `meal_plans.py` | `recipes.py` | `restrictions_for`、`catalog_rows`、`snapshot`、`save_recipe`、`owned_recipe` |
| `meal_plans.py` | `prices.py`、`shopping.py` | `get_offers`；`merge_pending`、`shopping_list` |
| `meal_plans.py` | `weekly.py` | `router as weekly_router`、`trim_plan_history` |
| `weekly.py` | `recipes.py`、`prices.py` | `restrictions_for`；`get_offers` |
| `weekly_prices.py` | `shopping_live.py` | 即時比價抓取 |
| `ingredients.py` | `recognition_categories.py` | 辨識入庫的分類詞表 |

### 5.3 `m2/` 套件內部

`m2/` 內只有相對 import，且不 import `backend/` 其他模組，宿主（`m2_host.py`、`recognition.py`、`recognition_categories.py`）單向依賴它。

```mermaid
flowchart LR
    host["m2_host.py<br/>(backend)"] --> tr["team_recognition"]
    host --> core["gemini_e_core"]
    host --> cam["camera_image"]
    rec["recognition.py<br/>(backend)"] --> tr
    cat["recognition_categories.py<br/>(backend)"] --> cls["ingredient_classification"]
    cat --> proj["intake_projection"]
    tr --> core
    tr --> adp["intake_adapter"]
    tr --> names["intake_names"]
    tr --> proj
    core --> cam
    adp --> names
    proj --> names
    names --> cls
    names --> spec["name_specs"]
```

### 5.4 「平放」造成的小圈圈

下列循環以函式內延遲 import 避開載入期失敗，是刻意為之（程式碼內有註解）：

| 循環 | 延遲 import 位置 |
|---|---|
| `diets` -> `recipe_chat` -> `diets` | `diets.py:135` |
| `recipe_rules` -> `recipe_chat` -> `recipe_rules` | `recipe_rules.py:103` |
| `recipe_rules` -> `preferences` -> `recipe_rules` | `recipe_rules.py:303` |
| `preferences` -> `rating_store` -> `preferences` | `preferences.py:134` |

---

## 6. 前端 TypeScript 型別與模組

前端是 Vite 多頁應用，沒有框架：每個頁面模組匯出 `createXxx(ctx: ViewContext)` 工廠，用字串模板產生 HTML、事件綁定寫在工廠內。兩個入口：

| 入口 HTML | 入口腳本 | 範圍 |
|---|---|---|
| `frontend/index.html` | `src/member.ts` | 會員單頁（導覽、登入、所有會員功能頁） |
| `frontend/admin.html` | `src/admin.ts` | 管理者後台（會員列表、稽核紀錄、報價維護、系統狀態） |

### 6.1 基礎層：`api.ts` 與 `common.ts`

```mermaid
classDiagram
    class api_ts {
        <<module>>
        apiOrigin
        token role
        setToken role value
        onUnauthorized role fn
        api T role path options
    }
    class ApiError {
        <<class extends Error>>
        +int status
        +str requestId
    }
    class Role {
        <<type>>
        member or admin
    }
    class Token {
        +str access_token
        +str token_type
        +int expires_in
    }
    class User {
        +int id
        +str email
        +str display_name
        +str avatar_url
    }
    class Member {
        +int id
        +str name
        +str email
        +str created_at
        +str last_login
    }
    class Audit {
        +int id
        +str actor
        +str action
        +str result
        +str detail
        +str created_at
    }
    class Options {
        <<internal>>
        +method
        +data
        +auth
    }
    class ViewContext {
        +HTMLElement root
        +heading page sub
        +go page
        +toast message
        +active epoch
        +bindForm id handler
    }
    class common_ts {
        <<module>>
        el id
        escape value
        errorBlock
        errorText e
        value form name
        toast message
        bindForm id active handler
        initTheme
    }
    api_ts --> ApiError : throws
    api_ts --> Role
    api_ts --> Options
    api_ts ..> Token : returns T
    api_ts ..> User : returns T
    api_ts ..> Member : returns T
    api_ts ..> Audit : returns T
    common_ts ..> ApiError : errorText
    common_ts --> ViewContext : exports
```

- `api()` 強制「角色與路徑一致」：`role === 'admin'` 若且唯若路徑以 `/admin/` 開頭，否則直接 `throw`。
- 回應信封 `{success, data | error}` 在 `api()` 內解開，呼叫端拿到的是 `data`；401 或 403 時若 token 仍是當時送出的那個，會清除 token 並觸發 `onUnauthorized` 註冊的登出處理。
- `ApiError.requestId` 來自回應標頭 `x-request-id`（32 位十六進位），`errorText()` 會把它附在錯誤訊息後面，對應後端 `ObservabilityMiddleware` 產生的 ID。
- `ViewContext` 由 `member.ts` 組裝後傳給每個 `createXxx`；`active(epoch)` 用來丟棄「頁面已切換後才回來的非同步結果」。

### 6.2 領域型別

```mermaid
classDiagram
    class Rated {
        +str preference_key
        +int rating
    }
    class RatingResult {
        +str preference_key
        +int rating
        +int recipe_id
    }
    class Recipe {
        +int id
        +str title
        +int servings
        +int base_servings
        +str difficulty
        +list ingredients
        +list steps
        +list missing_kitchenware
        +str reason
        +str source
        +str ranked_by
        +str preferences
    }
    class RecipeIngredient {
        +int ingredient_id
        +str name
        +num quantity
        +str unit
        +bool available
    }
    class ChatReply {
        +list recipes
        +str understood
        +str note
        +str ranked_by
        +list diets
    }
    class PlanDay {
        +int day
        +str title
        +str tool
        +list ingredients
        +list steps
        +int recipe_id
        +int catalog_id
    }
    class PlanPurchase {
        +str name
        +num quantity
        +str unit
        +WeeklyOffer offer
        +int packs
        +num total
    }
    class MealPlan {
        +int id
        +num budget
        +int people
        +str scope
        +num estimated_total
        +list days
        +list purchases
        +str created_at
    }
    class PlanCalendar {
        +getPlan week
        +selectWeek week
        +getWeek
    }
    class PriceOffer {
        +str store
        +str product_name
        +num price
        +num package_quantity
        +str unit
        +str source_type
        +str source_url
        +str availability
    }
    class Ingredient {
        +int id
        +str name
        +str storage
        +int catalog_id
        +str expiry_date
        +str stock_status
        +str status
        +bool review_pending
    }
    class Category {
        +int id
        +str name
        +bool active
    }
    class Catalog {
        +int id
        +str name
        +list category_ids
        +str default_unit
    }
    class ShoppingDraft {
        +str name
        +num quantity
        +str unit
        +bool checked
    }
    class ShoppingItem {
        +int id
    }
    class FamilySettings {
        +int servings
    }
    class MemberDraft {
        +str name
        +str notes
        +list allergens
        +list avoid_foods
        +list dislikes
    }
    class FamilyMember {
        +int id
    }
    class Notification {
        +int id
        +int ingredient_id
        +str type
        +str message
        +bool read
    }
    class FoodCandidate {
        +str name
        +list alternatives
        +str category
        +str expiry_date
        +str storage_method
        +str shelf_life
    }
    class IntakePrefill {
        <<type alias>>
        +str name
        +str purchaseDate
        +list choices
        +list suggestions
    }
    class CategorySuggestion {
        +str name
        +list categories
    }
    Rated <|-- RatingResult
    Rated <|-- Recipe
    Rated <|-- PlanDay
    Recipe "1" *-- "0..*" RecipeIngredient
    ChatReply "1" o-- "0..*" Recipe
    MealPlan "1" *-- "0..*" PlanDay
    MealPlan "1" *-- "0..*" PlanPurchase
    PlanPurchase ..> PriceOffer : offer
    PlanDay ..> ShoppingDraft : ingredients
    ShoppingDraft <|-- ShoppingItem
    MemberDraft <|-- FamilyMember
    FoodCandidate <.. IntakePrefill : Pick
    IntakePrefill o-- CategorySuggestion
    Ingredient ..> Category : category_ids
    Ingredient ..> Catalog : catalog_id
    PlanCalendar ..> MealPlan
```

- 前端型別是手寫的，與後端沒有共用產生機制：`Ingredient` 對應後端 `ingredients.serialize()` 的輸出，不是 `models.Ingredient`。
- 另外有模組內私有型別（未 `export`）：`market.ts` 的 `Offer`、`Live`；`nutrition.ts` 的 `Sample`、`Result`；`admin_status.ts` 的 `Event`、`Status`；`photo-intake.ts` 的 `ReviewItem`、`Estimate`；`recipes.ts` 的 `Complete`、`Completed`、`ChatRequest`；`inventory.ts` 的 `Estimate`。`Estimate` 在 `inventory.ts` 與 `photo-intake.ts` 各有一份不同形狀的定義（見第 7 節）。

### 6.3 模組依賴圖

實線為值 import，虛線為 `import type`（編譯後消失）。除下列「不依賴 `api.ts`」的模組外，所有功能模組都 import `api.ts` 與 `common.ts`，為了避免整張圖變成蜘蛛網，那兩個基礎層節點只畫在分組層級。

```mermaid
flowchart TB
    member["member.ts<br/>會員入口"]
    admin["admin.ts<br/>管理者入口"]
    subgraph base["基礎層"]
        api["api.ts"]
        common["common.ts"]
    end
    subgraph pure["純函式與資料"]
        market_rules["market_rules.ts"]
        ratings["ratings.ts"]
        intake_storage["intake-storage.ts"]
        art["ingredient-art.ts"]
        art_map["ingredient-art-map.ts"]
    end
    subgraph feat["會員功能頁"]
        inventory["inventory.ts"]
        recognition["recognition.ts"]
        photo["photo-intake.ts"]
        household["household.ts"]
        dashboard["dashboard.ts"]
        notifications["notifications.ts"]
        recipes["recipes.ts"]
        shopping["shopping.ts"]
        shopping_actions["shopping_actions.ts"]
        market["market.ts"]
        nutrition["nutrition.ts"]
        meal_plans["meal_plans.ts"]
    end
    subgraph adm["管理者功能頁"]
        admin_prices["admin_prices.ts"]
        admin_status["admin_status.ts"]
    end

    member --> feat
    member --> ratings
    member --> base
    admin --> adm
    admin --> base
    feat --> base
    adm --> base
    common --> api

    inventory --> recognition
    inventory --> art
    inventory --> intake_storage
    recognition --> photo
    photo --> art
    photo --> intake_storage
    photo -.-> recognition
    art --> art_map
    recipes --> ratings
    meal_plans --> ratings
    recipes --> market_rules
    meal_plans --> market_rules
    market --> market_rules
    nutrition --> market_rules
    shopping --> market_rules
    admin_prices --> market_rules
    recipes -.-> inventory
    recipes -.-> household
    dashboard --> inventory
    dashboard -.-> meal_plans
    dashboard -.-> household
    meal_plans --> dashboard
    meal_plans -.-> shopping
    shopping --> shopping_actions
    shopping_actions -.-> shopping
    ratings --> api
```

- 值 import 的循環：`dashboard.ts` 匯入 `meal_plans.ts` 的型別（`PlanCalendar`，虛線），而 `meal_plans.ts` 匯入 `dashboard.ts` 的 `weekDates`（實線）；`photo-intake.ts` 與 `recognition.ts`、`shopping_actions.ts` 與 `shopping.ts` 也互相引用，但回頭的那一邊都是 `import type`，執行期沒有循環。
- 不 import `api.ts` 的模組：`market_rules.ts`、`intake-storage.ts`、`ingredient-art.ts`、`ingredient-art-map.ts`（純函式或靜態資料）。
- `common.ts` 還負責載入全域樣式：`import './style.css'` 與 `./integration.css`；`meal_plans.ts` 另外載入 `weekly_history.css`。
- `meal_plans.ts` 與 `inventory.ts`、`recipes.ts` 各自在檔內重新包裝 `api`：`inventory.ts` 把 `api` 固定成 `member` 角色；`meal_plans.ts` 另包一層，把 `ApiError` 轉成不帶請求編號的普通 `Error`。

### 6.4 模組匯出一覽

| 模組 | 匯出的函式與常數 | 匯出的型別 |
|---|---|---|
| `api.ts` | `apiOrigin`、`token`、`setToken`、`onUnauthorized`、`api`、`ApiError`（class） | `Role`、`Token`、`User`、`Member`、`Audit` |
| `common.ts` | `el`、`escape`、`errorBlock`、`errorText`、`value`、`toast`、`bindForm`、`initTheme` | `Page`、`ViewContext` |
| `member.ts` | 無（入口，組裝 `ViewContext` 並呼叫各 `createXxx`） | |
| `admin.ts` | 無（入口） | |
| `admin_prices.ts` | `toDraft`、`emptyDraft`、`demoPayload`、`demoSignature`、`createAdminPrices` | `OfferDraft` |
| `admin_status.ts` | `createAdminStatus` | |
| `dashboard.ts` | `taipeiDate`、`weekDates`、`createDashboard` | |
| `household.ts` | `servingsPayload`、`memberPayload`、`changedFields`、`createHousehold` | `FamilySettings`、`MemberDraft`、`FamilyMember` |
| `ingredient-art.ts` | `ingredientArtSources`、`setIngredientArt` | |
| `ingredient-art-map.ts` | `ingredientArtMap`（約 730 行靜態對照） | |
| `intake-storage.ts` | `storageLabels`、`recognizedStorage` | `Storage` |
| `inventory.ts` | `stores`、`statuses`、`listQuery`、`formPayload`、`createInventory` | `Storage`、`Status`、`Category`、`Catalog`、`Ingredient` |
| `market.ts` | `createMarket` | |
| `market_rules.ts` | `marketStores`、`scaled`、`quantity`、`cleanText`、`priceQuery`、`quoteMath`、`quotesFor`、`totalText`、`safeSource`、`productPage` | `PriceOffer` |
| `meal_plans.ts` | `planPayload`、`displayWeek`、`planID`、`planShoppingPayload`、`money`、`difference`、`hasDemo`、`createMealPlans` | `PlanDay`、`PlanPurchase`、`MealPlan`、`PlanCalendar` |
| `notifications.ts` | `notificationQuery`、`createNotifications` | `Notification`、`Days` |
| `nutrition.ts` | `nutritionQuery`、`NUTRITION_ATTRIBUTION`、`attributionHtml`、`nutrientText`、`createNutrition` | |
| `photo-intake.ts` | `reviewItem`、`photoPayload`、`openPhotoIntake` | |
| `ratings.ts` | `ratingWidget`、`updateRating`、`installRatingControls` | `Rated`、`RatingResult` |
| `recipes.ts` | `recipeAmount`、`ingredientLine`、`servingsText`、`kitchenwareLine`、`completenessBadge`、`rankedBanner`、`preferenceBanner`、`reasonLine`、`externalTag`、`sourceLink`、`normalized`、`usable`、`MAX_COUNT`、`recipePayload`、`CHAT_MAX`、`CHAT_HISTORY`、`chatPayload`、`morePayload`、`pushHistory`、`SHOWN_MAX`、`nextShown`、`asksMore`、`fewerNote`、`restoreForm`、`applyAmounts`、`SETTINGS_SAID`、`chatBubble`、`completionPayload`、`recipeShoppingPayload`、`createRecipes` | `RecipeIngredient`、`Recipe`、`ChatReply`、`ChatEntry` |
| `recognition.ts` | `suggestedCategoryNames`、`recognitionForm`、`createRecognition` | `FoodCandidate`、`CategorySuggestion`、`IntakePrefill` |
| `shopping.ts` | `shoppingPayload`、`shoppingChanges`、`createShopping` | `ShoppingDraft`、`ShoppingItem` |
| `shopping_actions.ts` | `createShoppingActions` | |

命名慣例：`createXxx` 是頁面工廠（有 DOM 與事件）；`xxxPayload`、`xxxQuery`、`xxxChanges` 是把表單轉成請求內容的純函式，這一類是前端單元測試的主要對象。

---

## 7. 命名與分層觀察

只列事實與檔案位置，不下建議（建議見 [codebase-map.md](./codebase-map.md)）。

### 7.1 資料模型

- `backend/models.py` 開頭 docstring 寫「身分驗證相關 ORM；完整 29 表結構由 Alembic baseline 管理」，但檔案已映射 32 張表，並含 migration 0003、0008、0011、0013 才建立的四張表。
- `ingredient_usage_logs` 沒有 ORM 類別，由 `backend/ingredients.py:146` 以 `text("INSERT ...")` 寫入。
- ORM 類別名與資料表名不一致：`Recommendation` ↔ `recipe_recommendations`、`Kitchenware` ↔ `kitchenware_catalog`、`WeeklyMealDay` ↔ `weekly_meal_plan_days`、`OCRRecord` ↔ `ocr_records`（實際存的是 M2 辨識證據，不是 OCR 結果）。
- 複合外鍵只在 SQL 中：`cooking_history`、`recipe_ratings` 等以 `(user_id, recipe_id)` 約束；`CookingHistory` 的 ORM 只宣告單欄 `recipe_id`，`RecipeRating` 用 `ForeignKeyConstraint`。
- 週菜單內容有兩份：`weekly_meal_plans.days`（JSONB）與 `weekly_meal_plan_days.meal`（JSONB），後者由 migration 0011 加入。
- `FoodCategory` 與 `Kitchenware` 使用 `MasterFields`（`name` 為 `CITEXT` 唯一），`FoodCatalog` 的 `name` 卻是普通 `String(100)` 且不唯一。
- `FoodNutrition.id` 是字串主鍵，其餘表全是 `BigInt` identity。
- `price_comparisons.source_type` 在 DB 是自由字串，驗證只在 Pydantic（`price_schemas.DemoOffer`）。

### 7.2 Schema 與驗證

- 驗證檔命名不一：`schemas.py`（只含身分）與 `*_schemas.py`（其餘領域）；`weekly.py` 把 `Draft`、`Confirmation`、`Swap` 定義在 router 檔內，不在 `meal_plan_schemas.py`。
- 兩個基底類別設定相反：`APIModel`（`extra="ignore"`）與 `StrictBody`（`extra="forbid"`）；LLM 輸出模型（`LLMPicks`、`Wish`、`Translation`）又直接用 `BaseModel`。
- 重複定義：`Name` 在 `schemas.py` 與 `household_schemas.py` 各一份；`Unit` 在 `recipe_schemas.py`（非 strict）與 `shopping_schemas.py`（strict）各一份，約束不同；`Stock` 同時被 `recipe_schemas.py` 與 `inventory_schemas.py` 使用。
- `inventory_schemas.py` 同時是食材 schema 與全後端共用的型別庫（`StrictBody`、`ID`、`FoodName`、`Storage`），`household_schemas`、`meal_plan_schemas`、`price_schemas`、`recipe_schemas`、`shopping_schemas`、`weekly.py` 都 import 它。
- 沒有 `response_model`；回應形狀只由各 router 內的 dict 組裝與 `docs/FreshChef_API_V1.3.5.yaml` 約定，`main.py` 另在執行期合併 OpenAPI。

### 7.3 分層與依賴

- 沒有獨立的 service 層：router 檔（`ingredients.py`、`recipes.py`、`shopping.py` 等）同時含 HTTP 處理、SQLAlchemy 查詢與商業邏輯；`*_rules.py` 是較純的函式，但命名不統一（`meal_plan_rules`、`weekly_*`、`recipe_rules`、`inventory_rules`、`recognition_rules`）。
- router 直接匯入另一個 router 的函式：`avatar -> auth`、`recipes -> ingredients`、`shopping_actions -> ingredients, shopping`、`meal_plans -> recipes, prices, shopping, weekly`、`weekly -> recipes, prices`。
- `weekly.py` 是 router（`APIRouter()` 無 prefix，`weekly.py:30`），卻以工作名稱命名；實際掛載點是 `meal_plans.py:139` 的 `router.include_router(weekly_router)`。
- `core/ratelimit.py` 匯入 `security.fail`，`core/audit.py` 匯入 `models.AdminLog`：被稱為「無 HTTP 與功能知識」的 `core/` 反向依賴上層模組。
- `auth.py` 以 `# noqa: F401` 重新匯出 `Limiter, rate`（註解寫明是給 `main.py` 與測試用），而 `main.py` 已直接從 `core.ratelimit` 匯入。
- `security.py` 重新匯出 `errors.APIError` 與 `fail`；`main.py` 與多個 router 從 `.security` 匯入 `APIError`，其他地方從 `.errors` 匯入。
- `ok()` 在 `api/envelope.py` 與 `ops.py:72` 各定義一份。
- 循環 import 以函式內延遲 import 處理（`diets.py:135`、`recipe_rules.py:103`、`recipe_rules.py:303`、`preferences.py:134`），分組見 5.4。
- `main.py` 在 `lifespan` 內直接匯入 `weekly_prices.live_prices`（`M6_WARM_CACHE` 時），是 `main` 匯入規則模組的唯一一處。
- `api/deps.py` 只被 router 使用；`ingredients.py`、`recipes.py`、`weekly.py` 等也用 `from .security import authorized`，沒有統一的「取得 session」入口。

### 7.4 LLM 與外部服務

- 兩套 LLM 呼叫：`ai_provider.py`（較舊的單次 `generate`）與 `llm_client.py`（Protocol + Ollama/Gemini/Fallback）。`llm_client.py` 只借用 `ai_provider.NoRedirect` 與 `strict_json`。
- `GEMINI_URL` 常數在 `llm_client.py`、`web_recipes.py` 各一份；`m2/gemini_e_core.py` 另有 `gemini_endpoint()`；`NoRedirect` 在 `ai_provider.py`，`m2/gemini_e_core.py` 另有 `_NoRedirect`。
- `m2/` 是凍結的團隊套件（有 `MANIFEST.sha256`），它的 `FoodRecognitionService`、`create_router`、`Ledger` 在正式程式路徑沒有使用者，只被 `m2/tests/` 使用；正式宿主是 `m2_host.build_service()` 的閉包。
- `Monitor` 的服務名稱固定為 `ai_text`、`ai_vision`、`smtp`；`observe_service` 只在 `ai_provider.py:67`（`ai_text`、`ai_vision`）與 `mail_provider.py:51`（`smtp`）使用；M2 辨識與 `llm_client.py` 不經過它（`llm_client` 改發 `llm` 事件，`m2_host.py` 沒有 import `observability`）。

### 7.5 前端

- 型別手寫，與後端回應沒有產生器或共用定義；`Estimate` 在 `inventory.ts` 與 `photo-intake.ts` 各有一份不同形狀（前者含 `basis`、`warning`，後者只有日期與建議保存方式），`Category` 在 `inventory.ts`（有 export）與 `photo-intake.ts`（私有）各一份，`Storage` 在 `inventory.ts` 與 `intake-storage.ts` 各一份。
- 檔名風格混用底線與連字號：`market_rules.ts`、`shopping_actions.ts`、`admin_prices.ts` 對 `photo-intake.ts`、`intake-storage.ts`、`ingredient-art.ts`。
- 模組之間有 `dashboard.ts` <-> `meal_plans.ts` 的雙向引用（一側為 type-only）；`dashboard.ts` 匯出的 `weekDates` 被 `meal_plans.ts` 使用，工具函式放在頁面模組內。
- `inventory.ts` 的 `api` 是為 `member` 角色預先綁定的版本；`meal_plans.ts` 與 `recipes.ts` 各自在檔內再包一層 `api`，包裝方式不同。
- `recipes.ts` 有 439 行，同時含請求組裝、對話狀態、HTML 字串與事件綁定，是最大的功能模組；`ingredient-art-map.ts` 737 行但全是靜態資料。
