# 06 架構決策紀錄

> 範圍：§13

本篇記錄九項架構決策（ADR）：背景、決策與後果。[第 4.3 節](02-containers-and-components.md)的目標分層以 ADR-0007 為準。

上一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)　｜　[回索引](../system-design.md)　｜　下一份：（無）

---

## 13. ADR 清單

**表：ADR 一覽**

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
- **決策**：`database/001_schema.sql` 保存 PostgreSQL 基線，`0001_baseline` 在執行時讀檔執行（`alembic/versions/0001_baseline.py:9-13`）。之後每次變更手寫 migration，不用 autogenerate（`alembic/env.py:4`）；含會員資料的 downgrade 一律拒絕。
- **後果**：基線與原規格一對一，可審查；代價是 ORM 與 schema 可能漂移（`ingredient_usage_logs` 至今沒有 ORM），需要 CI 在 `upgrade head` 後比對 schema 快照。不做 squash migration。

### ADR-0002 LLM 只排序，不做決策

- **背景**：LLM 可能編造食譜、寫錯日期、忽略過敏原，而且會有額度與逾時問題。
- **決策**：程式先依忌口、過敏、廚具篩出候選；LLM 只能回候選的 index，用 Pydantic 驗證；理由由 `rule_reason` 依真實資料產生；任何失敗退回規則分數排序（`backend/llm_rerank.py:1-8,95-114`）。週菜單的 LLM 只能回 0 到 6 的排列，重排若破壞庫存扣抵或預算就還原（`backend/weekly.py:66-79,154-160`）。對話的回覆文字一律由程式組成（`backend/recipes.py:316`）。
- **後果**：沒有 LLM 時功能完整可用（Docker 預設就是如此），安全規則不依賴模型；代價是推薦的多樣性與自然語言能力受限。

### ADR-0003 報價快取放 Docker volume

- **背景**：一週菜單需要約 150 種食材的報價，逐一即時爬取要數分鐘，不可能放在請求內。
- **決策**：`m6_markets` named volume 存每個食材一個 JSON；請求只讀檔，過期時由背景 daemon thread 刷新，節流 600 秒，`tmp` 加 `replace` 原子寫入（`backend/weekly_prices.py:145-187`、`compose.full.yaml:59-61`）。lifespan 可以預熱（`backend/main.py:37-42`）。
- **後果**：不必新增表，容器重建後快取仍在；代價是只能單一程序、每次請求讀 154 個檔、雲端映像沒有這個路徑（退回 DB 報價）。長期改存 `price_comparisons`（`source_type=live`）加 advisory lock。

### ADR-0004 m2 vendored，經 facade 存取

- **背景**：M2 辨識引擎由另一組開發，有自己的測試、`MANIFEST.sha256` 與提交基準（`backend/m2/README.md`）。
- **決策**：程式原封放在 `backend/m2/`，宿主透過 `m2_host.build_service()` 注入金鑰、模型、傳輸與主檔查詢（`backend/m2_host.py:53-101`），app 只持有 `app.state.m2_food` 這個 callable（`backend/main.py:54`），測試可注入替身。
- **後果**：m2 可以獨立更新與驗證；目前宿主仍直接 import 5 個 m2 內部模組（[第 4.1 節](02-containers-and-components.md)），facade 尚未完成。修改 m2 要同步重算 MANIFEST。

### ADR-0005 週菜單草稿用 HMAC 無狀態快照

- **背景**：會員會反覆產生草稿與換菜，只有少數會確認；把每份草稿寫 DB 會累積垃圾資料，也需要清理 job。
- **決策**：draft 與 swap 回傳 JSON snapshot 加 `HMAC-SHA256(JWT_SECRET_KEY, "m6-draft:" + snapshot)`，30 分鐘到期，綁定 `user_id`（`backend/weekly.py:57-58,167-180`）。只有 confirm 寫 DB，以 `draft_signature` UNIQUE 做冪等（`alembic/versions/0012_draft_confirmation.py:13`、`backend/weekly.py:237-240`），並在確認時重新檢查評價與家庭限制。
- **後果**：草稿不占 DB，伺服器可水平擴展；代價是 snapshot 最大 100 KB 往返、與 JWT 共用金鑰（輪替 JWT 金鑰會讓所有草稿失效），payload 結構錯誤時會變成 500。建議新增 `DRAFT_SIGNING_KEY`，未設定時退回 JWT 金鑰以維持相容。

### ADR-0006 前端無框架 MPA

- **背景**：專題團隊以 HTML、CSS、TypeScript 為共同技能；原交付規格要求不用 React/Vue（`docs/archive/handover-2026-12-12/02_系統架構與目錄導覽.md` 技術棧表）。
- **決策**：Vite 打包兩個入口（`index.html` 會員、`admin.html` 管理者），會員端用 hash 路由；部署是 nginx 靜態檔加同源代理，或 GitHub Pages 加 `VITE_API_ORIGIN`（`frontend/vite.config.ts`、`frontend/src/api.ts:1-6`）。
- **後果**：沒有執行期依賴、打包小、CSP 可以很嚴格；代價是 `member.ts` 成為 god module、字串拼 HTML 加 `innerHTML` 的 XSS 風險、沒有元件測試。先以 tagged template 自動 escape 加事件委派改善，是否導入 lit-html 之後再評估。

### ADR-0007 後端 feature-sliced（Proposed）

- **背景**：`backend/` 根層 70 個以上的檔案平鋪，沒有 service 與 repository 層，router 互相 import（[第 4.1 節](02-containers-and-components.md)）。團隊是一人負責一個 M 模組。
- **決策**：採用[第 4.3 節](02-containers-and-components.md)的 `modules/<feature>/{router,service,repository,schemas,rules}.py`，加上 `core`、`api`、`db`、`domain`、`integrations` 共用層，以 import-linter 強制依賴方向。頂層 package 名稱維持 `backend`；舊路徑以 `sys.modules` 別名相容一個版本。
- **後果**：一個功能的程式集中在一個資料夾，與責任歸屬一致，可以用 fake repository 做單元測試；代價是遷移期間新舊路徑並存，`scripts/check_structure.py` 與部分測試的路徑寫死要先改。

### ADR-0008 v1.3.5 YAML 凍結加擴充 overlay

- **背景**：`docs/FreshChef_API_V1.3.5.yaml` 是原 60 支 API 的驗收契約，受 SHA256 鎖定；W2 之後新增的端點不能改這份檔案。
- **決策**：`/openapi.yaml` 原樣提供凍結檔；Swagger 用的 `/openapi.json` 只保留原 YAML 中且已實作的操作，再 overlay `W2_M2_API.yaml` 與 `W2_PHOTO_INTAKE_API.yaml`（`backend/main.py:92-138`）。其他擴充端點列在 `docs/api_extensions.md`。
- **後果**：原契約永遠可驗證；代價是擴充端點（例如 `/meal-plans/draft`、`/shopping/live-prices`）不在 Swagger 裡，前端型別只能手寫。建議 CI 另外產出 `openapi.generated.yaml` 作為現況契約。

### ADR-0009 過敏規則只會更嚴

- **背景**：過敏誤判會造成實際傷害，LLM 的理解不可靠。
- **決策**：飲食限制由程式先解析（`diets.resolve`）；LLM 聽出的限制只能合併進來，不能取消會員說過的（`backend/diets.py:184-195`）。過敏與忌口在產生候選時由程式檢查，不交給 LLM（`backend/llm_rerank.py:3-4`）。家中有任何限制時不查無法做中文忌口檢查的 TheMealDB（`backend/recipes.py:212`）；完成料理時含家庭過敏食材一律拒絕（`backend/recipes.py:601-609`）；週菜單 confirm 時重新檢查（`backend/weekly.py:243-245`）。
- **後果**：寧可少推薦也不誤推；代價是有限制的家庭可選菜色較少。規則目前是字串包含加 regex，下一步改成資料檔，加上 table-driven 與 property test，保證每個過敏原至少命中一次。

---

上一份：[05 外部整合、安全與營運](05-integrations-security-ops.md)　｜　[回索引](../system-design.md)　｜　下一份：（無）
