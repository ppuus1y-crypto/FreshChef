# FreshChef AI

AI 冰箱管家：拍照把食材登記進冰箱、追蹤效期，依現有食材推薦料理，另可按家庭條件規劃一週晚餐，並產生採買清單、比較五家賣場的價格。

版本 V1.3.5 Modern（FastAPI + PostgreSQL + TypeScript）。各批次與功能分支的交付紀錄見 [CHANGELOG.md](CHANGELOG.md)。

## 功能

| 模組 | 功能 |
|---|---|
| M1 | 會員註冊登入、家庭成員、廚具、通知 |
| M2 | 拍照辨識食材（Gemini），確認後一次入庫 |
| M3 | 庫存、效期估算、即期提醒 |
| M4 | 今日推薦、用說的找食譜、飲食限制與過敏原過濾 |
| M5 | 五星評價與個人偏好記憶 |
| M6 | [一週食譜規劃](#m6-一週食譜規劃)，每日 1～5 道菜與 1 道主食、選擇性估價、換菜、保存與跨週套用 |
| M7 | 採買清單、全聯／聖德科斯／萬家福／好市多／愛買即時比價 |
| — | 營養查詢、管理後台（主檔、報價、系統狀態） |

需求與範圍見 [PRD](docs/product/PRD.md)，架構見 [系統設計](docs/architecture/system-design.md)。

## 技術

- 後端：Python 3.12、FastAPI、SQLAlchemy 2、Alembic、PostgreSQL 16、Playwright（比價）
- 前端：原生 TypeScript + Vite 多頁（會員 `index.html`、後台 `admin.html`）
- 部署：Docker Compose（nginx + api + postgres），容器以非 root、唯讀檔案系統執行
- AI（皆可關閉，關閉時改用規則）：Gemini（辨識、結構化）、Ollama／Qwen（排序）、Tavily、TheMealDB

## 快速開始

### Docker（建議）

```sh
cp .env.example .env    # 至少填 POSTGRES_USER、POSTGRES_PASSWORD、JWT_SECRET_KEY
mkdir -p instance/avatars
docker compose -f compose.yaml -f compose.full.yaml up -d --build --wait
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/seed.py
docker compose -f compose.yaml -f compose.full.yaml exec -T api python scripts/import_official_recipes.py --apply --all
```

後兩行只用於全新的資料庫。開啟：

- 會員前台 http://127.0.0.1:5173/
- 管理後台 http://127.0.0.1:5173/admin.html（管理者用 `scripts/create_admin.py` 建立）
- Swagger http://127.0.0.1:5173/docs

不要執行 `docker compose down -v`，它會刪掉資料庫與行情快取的 volume。只想展示、不碰既有資料，請用獨立的 DEMO 環境：[docs/guides/demo.md](docs/guides/demo.md)。

### 本機開發

```sh
docker compose up -d                       # 只啟動 PostgreSQL（5433）
uv sync --locked --python 3.12
uv run --locked python -m playwright install --no-shell chromium
uv run alembic upgrade head
uv run python scripts/seed.py
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

```sh
cd frontend && npm ci && npm run dev       # http://127.0.0.1:5173/，自動 proxy 到 8000
```

Windows 的完整步驟見 [docs/operations/setup-local.md](docs/operations/setup-local.md)。

## M6 一週食譜規劃

會員登入後，在「一週食譜規劃」選取一週，安排週一至週日共七餐晚餐。每晚固定一道主食，另選 1～5 道菜，七天共 14～42 道。這是晚餐安排與採買估算，不涵蓋早餐、午餐或醫療營養需求。

### 本次改動與使用流程

1. **選週**。月曆整合原本的顯示週欄位，點選日期會切換到該週週一。可用上週、本週、下週快速切換。月曆固定預留六週高度，右欄顯示各週套用的計畫編號。「—」代表無計畫，「?」代表讀取異常或資料需更新。沒有計畫也顯示完整日期範圍。
2. **建立新計畫**。估價與不估價已合併到同一張表單。設定 1～12 人、每晚菜數、估價、冷凍與偏好。估價時必填七餐總預算，網頁接受整數 NT$1～1,000,000。不估價時免填預算，仍可換菜、保存、預覽和套用。
3. **檢查草稿**。產生與換菜都在獨立草稿區進行，正式計畫保持原樣。每次成功產生或換菜會取得有效 30 分鐘的簽章草稿。重新整理、修改表單或切換週次可能清除尚未保存的草稿。請在離開前確認保存。
4. **確認並儲存**。後端核對會員、簽章、期限、評分與飲食限制，通過後才新增一筆計畫和七筆晚餐，並套用至選取週。同一份有效簽章草稿重送時，若原記錄仍在，只回傳原 ID，不重新套用、不占名額，也不觸發淘汰。已安排的週次會先要求確認取代。
5. **管理計畫**。已保存清單按儲存時間由新到舊排列。「本週食譜計畫」只顯示選取週正式套用的內容。首頁也依選取週向後端查詢，重新整理後仍可取得設定。

桌面版左側為建立表單，右側為月曆，兩欄的操作分隔線對齊。排程說明固定顯示。手機版月曆在上方，可收合建立表單及保存清單。有正式計畫時預設收合，空白週自動展開建立表單。手機的正式計畫、草稿與全螢幕預覽各自切換星期，當週預設顯示台灣今天，其他週預設週一。

### 選菜、保存與排序

| 資料來源 | M6 如何使用 |
|---|---|
| M1 家庭與廚具 | 僅使用所需廚具齊全的食譜。排除家庭過敏原和忌口，可另勾選排除不喜歡的食材。 |
| M3 保存知識庫 | 查詢食材的保存方式與參考天數。新版排程不查會員冰箱、不按實際庫存效期排序，也不扣抵或改寫庫存。 |
| M4 共用食譜目錄 | 從 recipe_catalog 取用名稱、份量、食材、廚具及步驟，按用餐人數換算。剔除資料不完整、份量待確認或不符合分類的料理。可用食譜數隨目錄、報價與會員條件而變動。 |
| M5 料理日記與評分 | 一律排除 1～2 星料理。勾選「套用偏好」會優先考慮 4～5 星料理、相似食材及菜系。沒有評分仍能排程。 |
| M7 比價與採買 | 估價模式讀取可用報價，保存當下使用的商品、包裝、價格、來源與觀測時間。使用者確認後才將選取項目加入採買清單。 |

**初次產生的必要條件**

- 主食須有米類食材，名稱以「飯」或「粥」結尾，並排除含肉、魚、蛋、豆腐等關鍵字的混合餐點。高麗菜飯可入選，高麗菜蛋豆腐飯、螞蟻上樹等不進入主食或配菜候選。分類依名稱與食材判定。
- 一週至少需四種可用主食，同名主食最多兩次且不相鄰。具備電鍋、湯鍋或炒鍋，且飲食限制允許時，可加入內建白飯，每人白米 90 克。估價時另需白米報價。
- 同名配菜整週不重複，每晚最多一道湯或羹。主食、主菜、湯及其他配菜共同檢查蔬菜名稱和常見別名，例如絲瓜湯與炒絲瓜不能同餐。未辨識的別名仍可能漏判。
- 假設週一一次買齊，從週日往前挑選，先保留足以放到週末的食材。週一為第 0 天，週日需涵蓋 6 天。以一道菜所有已知食材的最短保存天數為限，換菜也要符合指定日。未建檔食材無法保證期限，請核對包裝、保存方式與實際狀態。
- 網頁預設允許冷凍。僅對有直接保存資料、冷凍可延長期限的肉類及魚蝦採用冷凍天數。若一般保存無法涵蓋用餐日，會標出週一需分裝冷凍的食材。取消勾選後按一般保存條件選菜。

**菜色怎麼選、星期怎麼排**

估價與不估價共用多道菜排程。估價時，待買食材必須能對應到可用報價與單位。不估價時不以報價篩選，也不計算採買金額。以每晚三道菜為例，整週至少需要 21 道不同名稱的配菜。即使數量足夠，仍可能因週末保存期限、同餐蔬菜重複或主食輪替而無法排滿。

系統先從週日往前選菜，再決定七餐的最終順序。排序從保存期限短的餐點開始嘗試，排除超出保存期限或違反主食限制的順序，再盡量減少相鄰兩天主菜的蛋白質類別重複。因此短效食材通常較早出現，但不保證每天嚴格按保存天數排列。

**搭配優先順序與低預算處理**

第一道菜優先安排蛋白質，初始輪替順序為雞肉、魚、豬肉、牛肉、雞肉、蝦、豬肉，也會嘗試從不同位置開始輪替。這是第一道菜的選菜目標，實際星期可調整，其他配菜也可能含肉。兩道起優先補蔬菜，三道起可配湯，四道優先加蛋豆，五道再考慮魚蝦或蛋豆及蔬菜。這些是搭配目標，會依預算、可用食譜、保存天數及家庭限制調整。

排程比較多組輪替與節省成本的方案。初次生成從可行方案中比較分數，不估價時預算項為 0。評分權重為蛋白質輪替 35、搭配多樣性 25、減少冷凍需求 20、偏好 10、預算餘裕 10。低預算時優先考慮新增採買成本，利用已計價包裝的剩餘容量，再嘗試改善主菜與蔬菜搭配。不會為了過關縮小指定份量。預算不足提示是本次搜尋找到的最低估價，未保證涵蓋所有可能組合。

估價模式可由已設定的 Ollama 模型協助排列已選出的七餐。模型未啟用或排序無效時使用規則。不估價模式直接使用規則。最後仍會依保存期限、主食限制與相鄰蛋白質重複情況檢查順序。

### 換菜、估價及轉採買

換菜只修改尚未儲存的草稿。兩種估價設定都會保留其他六天，檢查指定日的保存期限、廚具、家庭限制、低星評價、同餐蔬菜與湯品數量。手動換菜採用第一個可行方案，不重新排列整週。

| 操作 | 替換範圍與例外 |
|---|---|
| 換週三的菜 | 重新選週三的主食和全部配菜。主食仍須避開前後兩天，且加上這天最多兩次，因此可能沿用原主食。 |
| 換這道 | 保留同餐其他料理，只換指定配菜。換第一道菜時不綁定原本的肉類或輪替目標，例如炒雞肉可以換成另一道雞肉、牛肉、魚或蝦。 |
| 換主食 | 排除當天原主食，放寬每週兩次與不相鄰限制。在符合條件的選項中先避開近期換掉的主食，再優先選白飯。 |

新配菜會排除換菜前整週菜單上的所有配菜名稱，包含正要換掉的菜。草稿按天記錄最近換掉的 24 個料理名稱，優先避開，候選不足時仍可再出現。

估價換菜會用當下可用報價重新計算整週採買費用。原本保留的食材若已無報價，需重新排週。單換主食會比較所有可用主食的整週總價。若全數超出預算且白飯也在候選中，會列出換白飯後的總額與超支金額。換菜失敗保留原草稿。

**估價與轉採買**

- 估價先合併七餐相同食材與單位的總需求，排除缺貨與非台幣報價。零售商品以「需求量 ÷ 每包容量」向上取整，再乘每包價格。先比較所需總價，同價再比較單位價格與賣場名稱。例如需 650 克，400 克裝每包 60 元需兩包共 120 元，700 克裝每包 110 元只需一包，會選 110 元。
- 農糧署批發行情按克數乘公斤價再除以 1,000，批發價與零售價可能不同。各項金額向上取整至元後加總。預算差額為預算減估價，不包括運費與額外折扣，也不代表實際節省金額。
- 啟用 M6_MARKET_CACHE 時讀取背景更新的報價，使用 24 小時內的有效資料。首次啟動若尚無可用報價，請稍後重試或先用不估價模式。未設定快取時使用資料庫報價，展示報價只供測試。每次排程無法保證五家都有報價或商品仍有貨。
- 已保存的估價計畫可核對需求、調整數量並勾選 1～100 項轉入 M7。待買清單同名同單位取較大需求。修改採買數量不重算原始報價。不估價計畫沒有報價及轉採買明細。

### 計畫編號、週次與 30 筆上限

每位會員的顯示編號 plan_number 自 #1 起獨立遞增。內部 id 用於查詢、授權和關聯，不能用畫面編號代替。刪除、取消套用或自動淘汰都不會回收編號。例如已有 #1～#15，刪除 #5 後剩 14 筆，下次新增為 #16。即使再刪除 #16，下一筆仍為 #17。畫面的「15 / 30」表示目前保留的筆數，與最後發出的編號無關。

| 操作 | 對週次與已存資料的影響 |
|---|---|
| 預覽計畫 | 獨立視窗顯示原始週次與內容。關閉不變更正式安排。 |
| 套用計畫 | 同一份計畫可指派給多週。套用前重新檢查目前的低星評價、過敏原與忌口，不另套用建立表單的「另排除不喜歡的食材」，也不重新篩選廚具。已設定其他計畫時先確認，僅變更目標週，不另占名額、不重算報價。原始週起日不變。 |
| 取消套用 | 僅解除選取週，該週顯示無計畫，不自動恢復先前菜單。其他週與保存清單不變。 |
| 刪除計畫 | 確認視窗列出所有受影響週次。確認後永久移除計畫、七日明細和全部關聯週次，已轉入 M7 的採買項目保留。若週次在確認前變動，後端拒絕刪除，請重新核對。 |

**何時會自動淘汰**

估價與不估價計畫合計最多保留 30 筆。判斷依據是目前保存筆數，與編號大小無關。只有新增保存會檢查容量，預覽、換菜、套用及取消套用都不會觸發淘汰或改變原保存時間。

已有 30 筆時，系統在替換目標週的指派及發出新編號之前，先以台灣時間實際當週的週一為界，檢查每筆計畫目前套用的所有週次。畫面選取的週次和計畫原始週起日都不作為分界。

1. 先淘汰完全未套用的計畫中最早保存的一筆。
2. 若沒有未套用計畫，淘汰只套用於過去週次中最早保存的一筆。兩組均按保存時間排序，同時保存時內部 id 較小者優先。
3. 只要有一個套用週次屬於本週或未來，就不會自動淘汰。若 30 筆全部受保護，拒絕新增並保留原資料。請先取消相關週次的套用或手動刪除，再儲存草稿。

例如 #1 只套用在上週、#8 完全未套用，其餘 28 筆都用於本週或未來。此時新增會先刪除 #8，保留更早保存的 #1。若 30 筆全部受保護，即使要覆蓋本週也會拒絕保存，原計畫仍在，且不消耗新編號。取消套用後，若同一計畫仍指派給其他未來週次，它仍受保護。

### 升級、檔案位置與驗收

既有環境先備份 PostgreSQL，再依本頁 Docker 啟動指令重建服務並執行 migration。不要清空既有資料卷。新環境需依快速開始匯入食譜，只有基本展示資料可能不足以湊齊四種主食及七天配菜。

| 位置 | 變更內容 |
|---|---|
| alembic/versions/0014～0016 | 0014 依會員原始保存順序編號，支援不估價。0015 建立週次指派。0016 補齊舊資料的有效週次，保留明確指派，從各會員現存最大編號建立計數器。 |
| backend/meal_planning/ | domain 負責選菜與估價，application 串接共用資料，infrastructure 處理資料表與保留規則，interface 負責草稿、換菜、保存與週次 API。 |
| frontend/src/ | meal_plans.ts 管理操作與狀態，weekly_history.css 負責響應式版面，dashboard.ts 顯示所選週的正式計畫。 |
| docs/、scripts/check_structure.py | 更新需求、追溯表及擴充 API 登記，保留原 60 項 API 契約。 |
| tests/、e2e/、scripts/run_browser_e2e.py | 排程與 PostgreSQL 回歸測試、API 和資料模型快照、瀏覽器保存與轉採買流程。合成週菜單資料只在隔離驗收環境建立。 |

本機可執行 `uv run --locked python scripts/check_structure.py`、`python scripts/check_frontend.py` 和 `uv run --locked pytest -q tests/test_weekly.py tests/test_meal_plan_schemas.py`。資料庫與瀏覽器測試須使用下方測試章節指定的隔離環境。驗收時建議分別產生估價和不估價草稿，測試單道換菜、重新整理、跨週套用、取消及刪除，再核對首頁、月曆和採買清單。

詳細規格見 [M6 一週菜單](docs/features/04-system-features/06-weekly-menu.md) 和 [擴充 API](docs/api_extensions.md)。

## 測試

```sh
uv run pytest -q                                   # 單元與 API 測試；PG 測試預設略過
uv run python scripts/check_structure.py           # 60 項契約、operationId、Postman 對應
uv run python scripts/check_repository.py --require-locks --require-git
cd frontend && npm run build
```

PostgreSQL 整合測試：先 `docker compose -f compose.test.yaml up -d`，再用 `FRESHCHEF_PG_TEST=1 uv run pytest -q`。瀏覽器 E2E 見 [docs/operations/e2e.md](docs/operations/e2e.md)。在 Windows 上跑測試請設定 `PYTHONUTF8=1`（PowerShell：`$env:PYTHONUTF8=1`），否則讀取中文檔案時會發生 cp950 解碼錯誤。

重構護欄也在 pytest 裡：`tests/test_layering.py` 強制 context 之間只經 `api.py` 溝通；`tests/test_api_snapshot.py` 與 `tests/test_models_equivalence.py` 比對路由表、OpenAPI hash 與 ORM schema 的 snapshot（`tests/fixtures/`）。刻意變更契約時才用 `uv run python scripts/api_snapshot.py --write`、`uv run python scripts/models_snapshot.py --write` 重建。架構說明見 [docs/architecture/](docs/architecture/README.md)。

## 目錄

```
backend/      FastAPI 應用（backend.main:app），依 bounded context 分套件，根層只有 main.py 與 models.py
  kernel/         共用底層：db、security、deps、envelope、errors（APIError、DomainError）、ratelimit、observability
  integrations/   對外轉接：llm、mail、http
  identity/ household/ food_knowledge/ inventory/ intake/ recipes/
  meal_planning/ shopping/ pricing/ nutrition/ notifications/ ops/   各 context（對外只經 api.py）
  m2/             vendored 的照片辨識子專案；data/ 為執行期資料
frontend/     Vite + TypeScript 前端
alembic/      資料庫 migration（0001 為 database/001_schema.sql 基線）
database/     基線 schema、seed、食譜原始資料
data/         執行期載入的食譜 catalog
deploy/       Dockerfile、nginx、啟動腳本
scripts/      gate 檢查、匯入、備份還原、驗收工具
tests/        pytest（test_pg_* 需要 PostgreSQL）
e2e/          Playwright 瀏覽器驗收
postman/      原 60 項 API 的 Postman collection
docs/         文件，索引見 docs/README.md
```

## 契約與相容性

`docs/FreshChef_API_V1.3.5.yaml` 是凍結的原始 60 項 API 契約，由 `scripts/check_structure.py` 用 SHA256 鎖住；之後新增的端點與欄位都登記在 [docs/api_extensions.md](docs/api_extensions.md)，只能做向下相容的擴充。
