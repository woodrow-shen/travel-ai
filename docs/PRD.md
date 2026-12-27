# Travel-AI 產品需求文件（PRD）

| 項目 | 內容 |
|---|---|
| **產品名稱** | Travel-AI |
| **文件版本** | 2.0 |
| **最後更新** | 2026-12-27 |
| **負責人** | Woodrow Shen (woodrow.shen@gmail.com) |
| **授權** | MIT |
| **狀態** | 開發中 |

---

## 目錄

1. [產品願景與摘要](#1-產品願景與摘要)
2. [目標用戶與使用場景](#2-目標用戶與使用場景)
3. [產品功能](#3-產品功能)
4. [系統架構](#4-系統架構)
5. [技術規格](#5-技術規格)
6. [非功能需求](#6-非功能需求)
7. [實作路線圖](#7-實作路線圖)
8. [驗證與測試策略](#8-驗證與測試策略)
9. [部署策略](#9-部署策略)
10. [附錄：API 整合詳細規格](#10-附錄api-整合詳細規格)

---

## 1. 產品願景與摘要

Travel-AI 是一個智能旅遊聚合平台，透過多代理 AI 系統（基於 Anthropic Claude API）聚合、比較旅遊選項（機票、飯店、活動），並提供 AI 驅動的個人化推薦與行程規劃。

**核心價值主張**：

- **多來源聚合**：整合 Google Flights 與 Kiwi 兩個資料來源（皆經由 RapidAPI），並行查詢後合併比較
- **AI 智能推薦**：透過多代理協作系統，以自然語言對話方式協助用戶規劃旅程
- **價格監控**：24/7 背景監控機票價格，偵測 Bug Fare 與價格下跌，即時通知用戶
- **台灣旅客優先**：預設 TWD 幣別、亞太轉機樞紐、外國人票價優惠整合

**技術選型**：Python FastAPI + Next.js 15 + Multi-Agent (Claude API) + PostgreSQL 16 + Redis 7 + Docker Compose

---

## 2. 目標用戶與使用場景

### 2.1 目標用戶

| 用戶類型 | 描述 | 需求 |
|---|---|---|
| **一般旅客（Basic）** | 透過 Google 登入的使用者 | 搜尋、比價、AI 聊天、訂閱通知（基本額度） |
| **進階旅客（Premium）** | 升級用戶或測試帳號 | Basic 全部 + 直達模式、進階推薦、更高訂閱額度 |

### 2.2 核心使用場景

| 場景 | 描述 | 對應功能 |
|---|---|---|
| 機票搜尋比價 | 用戶搜尋特定航線，跨來源比較價格 | 多來源搜尋、比價表 |
| AI 對話式規劃 | 用自然語言描述旅遊需求，AI 協助搜尋與推薦 | SSE 串流聊天、多 Agent 協作 |
| 直飛推薦 | 指定日期與目的地，取得最推薦的直飛航班（非僅最低價） | 直達模式（Premium） |
| 目的地探索 | 只有日期沒有目的地，探索全球最便宜航班 | 冒險模式 |
| 行程規劃 | AI 生成日程行程表，包含路線優化 | 行程生成 |
| 價格追蹤 | 訂閱特定航線，價格下降或出現 Bug Fare 時收到通知 | 郵件訂閱系統 |
| 多段銜接 | 搜尋無直飛的二線城市，自動拆解國際線 + 國內線 | 多段銜接搜尋 |
| 飯店搜尋 | 搜尋飯店，跨來源比較價格 | 飯店搜尋（§3.13） |

---

## 3. 產品功能

### 3.1 AI 對話介面

透過 SSE 串流聊天，用戶以自然語言描述需求，系統透過多代理協作回應。

- **事件類型**：`text`（AI 回覆片段，逐字串流）、`status`（正在工作的專職代理，前端顯示進度，如「正在搜尋航班與飯店」）、`done`（結束，附 `session_id`）
- **對話記憶**：同一對話（帶 `session_id`）會記得前文，可接續提問（如「那改成大阪呢？」）；保留最近 20 則訊息
- **重新整理後接續**：重新整理頁面後顯示原本的對話並可繼續；「新對話」按鈕可開始新的對話
- **多代理協調**：Coordinator Agent 解析意圖後分派至專職代理，支援並行執行

### 3.2 機票搜尋

多來源聚合搜尋，整合 Google Flights（主要來源）+ Kiwi（第二來源）兩個資料源，並行查詢（`asyncio.gather(..., return_exceptions=True)`）後合併去重；任一來源失敗僅記錄並略過，不影響另一來源結果。

- 支援單程、來回搜尋
- 結果標記來源（`provider`），支援依價格、時間、轉機次數排序
- `max_stops` 轉機上限：於正規化後統一套用於所有來源（`stops <= max_stops`）
- 價格幣別：兩個來源皆直接回傳請求幣別（TWD），不需匯率轉換
- 來回票限制：Google Flights 與 Kiwi 正規化結果不含回程航段（`return_segments` 為空），來回搜尋僅顯示去程資訊
- Redis 快取搜尋結果（TTL 30 分鐘）

### 3.3 直達模式（Premium 限定）

用戶指定日期區間 + 目的地，系統列出最推薦的直飛航班。資料來源同機票搜尋（Google Flights + Kiwi，`max_stops=0`）。排序非以價格為主，而是綜合評分：

1. **航空公司評價**：Skytrax 評等、用戶偏好航空加分
2. **時段合理性**：避免紅眼、優先上午/下午出發
3. **飛行時間**：同航線選最短
4. **機型舒適度**：寬體機加分
5. **價格**：作為次要參考

### 3.4 冒險模式

用戶只提供日期區間，系統從出發地搜尋全球任意目的地，列出最便宜的前 10 個目的地航班。

- 搜尋策略：Kiwi Deals（`/deals/search`，`query=<出發地 IATA>`，幣別 TWD），按價格排序
- 限制：Kiwi 自行挑選出發日期，無法依日期查詢；出發日早於 `date_from` 的特惠會被過濾
- 來源標記 `provider = "kiwi"`
- 整合用戶偏好（偏好航空標註、排除航空過濾）

### 3.5 多段銜接搜尋

當目的地無直飛或國際航班時，Search Agent 自動拆解為「國際航班 + 國內線轉機」兩段式搜尋。

**Gateway Hub 對應表**（初期支援）：

| 國家 | Gateway Hubs | 國內線覆蓋 |
|---|---|---|
| 日本 | NRT, HND, KIX, NGO | ANA/JAL 國內線網絡（200+ 航點） |
| 韓國 | ICN, GMP | 大韓/韓亞國內線 |
| 泰國 | BKK, DMK | Thai Airways/Nok Air 國內線 |
| 印尼 | CGK | Garuda/Lion Air 國內線 |

**日本外國人優惠整合**：

| 航空 | 優惠名稱 | 單程價格 | 備註 |
|---|---|---|---|
| ANA | Experience JAPAN Fare | ~¥5,500 (~TWD 1,200) | 需持外國護照，國際線搭配 |
| JAL | Japan Explorer Pass | ~¥5,500 (~TWD 1,200) | 需持外國護照，國際線搭配 |

**銜接方案排序邏輯**：
1. 總價（國際段 + 國內段，國內段以優惠票價計）
2. 轉機時間合理性（最短 2 小時，最長 6 小時，避免過夜）
3. 同機場轉機優先（NRT→NRT 優於 NRT→HND）
4. 國內段時段（避免紅眼）

### 3.6 比價功能

跨來源價格比較，以表格形式呈現各來源對同一航班的報價。

- 統一比價端點：接收航班 ID 列表，回傳各來源價格
- 從 Redis 快取讀取搜尋結果組成比較表
- 標記最低價來源

### 3.7 行程管理

Trip CRUD 功能，支援儲存搜尋結果到行程、AI 生成日程行程表。

- 行程包含：機票、飯店、活動、行程表
- AI 行程生成：透過 ItineraryAgent 規劃日程，使用最近鄰 TSP 路線優化

### 3.8 郵件訂閱系統

#### 訂閱類型

| 類型 | 說明 | 觸發條件 |
|---|---|---|
| **Bug Fare Alert** | 異常低價機票通知（錯誤票價、閃促） | 價格低於歷史均價 50%+ |
| **Price Drop Alert** | 自訂路線的價格下降通知 | 價格低於用戶設定閾值 |
| **Deal Digest** | 每日/每週最划算的機票精選 | 定時排程（用戶選擇頻率） |

#### 訂閱設定欄位

訂閱 `config` (JSONB) 包含以下欄位：

| 欄位 | 類型 | 說明 | 預設值 |
|---|---|---|---|
| `origins` | string[] | 出發地 IATA 代碼 | — |
| `destinations` | string[] | 目的地 IATA 代碼 | — |
| `departure_date` | string (YYYY-MM-DD) | 固定出發日期 | — |
| `return_date` | string (YYYY-MM-DD) | 回程日期（roundtrip 時必填） | — |
| `trip_type` | string | `oneway` 或 `roundtrip` | Bug Fare/Deal Digest: `roundtrip`；Price Drop: `oneway` |
| `date_flexibility` | int | 日期彈性天數（±N 天） | 3 |
| `target_price` | number | 目標價格（Price Drop 用） | — |
| `frequency` | string | 通知頻率（Deal Digest 用） | — |
| `airline_override` | string[] | 覆蓋全域偏好的航空公司列表 | — |

**Trip Type 預設值**：Bug Fare Alert 與 Deal Digest 預設為 roundtrip（來回票更符合一般旅客需求）；Price Drop Alert 允許用戶自選 oneway 或 roundtrip。

#### 訂閱流程

1. 用戶設定訂閱，選擇使用登入 Gmail（預設）或自訂 Email（需驗證）
2. 選擇訂閱類型 + 偏好設定（出發地、目的地、出發/回程日期、行程類型、日期彈性、目標價格、頻率等）
3. 儲存至 DB，背景任務持續監控，條件觸發時寄送 Email
4. 過期訂閱（`departure_date` < 今天）由 cleanup 任務自動停用

#### Email 地址管理

- 登入 Gmail 直接可用，無需驗證
- 自訂 Email 發送驗證信，點擊確認後啟用
- 每位用戶最多 3 個接收 Email
- Email 底部附一鍵退訂連結

### 3.9 用戶偏好設定

用戶可設定個人化篩選條件，所有訂閱通知依偏好過濾：

| 偏好類型 | 說明 | 範例 |
|---|---|---|
| 偏好航空公司 | 只通知特定航空的機票 | NH (ANA), BR (EVA), JX (StarLux), CI (華航) |
| 排除航空公司 | 排除不想搭的航空 | 特定廉航 |
| 偏好聯盟 | 按航空聯盟篩選 | Star Alliance, SkyTeam, oneworld |
| 艙等偏好 | 只通知特定艙等 | 經濟艙、商務艙 |
| 轉機偏好 | 直飛 / 最多1轉 / 不限 | 直飛優先 |
| 出發地 | 預設出發機場 | TPE, TSA, KHH |

**偏好在各訂閱類型的作用**：
- Bug Fare Alert：只通知偏好航空公司的 Bug Fare
- Price Drop Alert：在自訂路線基礎上再用航空公司篩選
- Deal Digest：精選摘要依偏好排序，偏好航空置頂

### 3.10 價格監控儀表板

前端視覺化介面，讓用戶查看訂閱航線的價格趨勢與通知歷史。

- **價格趨勢圖表**：使用 Recharts 繪製價格歷史折線圖，支援航線選擇器切換
- **訂閱總覽**：顯示所有訂閱狀態，支援啟用/停用切換
- **通知歷史**：列出過往的價格通知紀錄（Bug Fare、Price Drop、Deal Digest）
- **新增端點**：
  - `GET /price-history`：取得訂閱航線的價格歷史資料（JWT 認證），支援 `departure_date` 與 `return_date` 查詢參數篩選
  - `GET /subscriptions/notifications`：取得通知紀錄（JWT 認證）
- **前端頁面**：`/monitor`，包含 4 個元件（PriceTrendChart、RouteSelector、SubscriptionOverview、NotificationHistory）
- **狀態管理**：新增 Zustand store（`monitor.ts`）+ hook（`useMonitor.ts`）

### 3.11 飯店搜尋

以 Kiwi 飯店 API 作為單一飯店來源，提供飯店搜尋、比較與前端介面。

- **地點解析（geocode）**：地名 → Kiwi `/flights/auto-complete` 取得城市座標（`gps` lat/lng），Redis 快取 7 天（key：`hotel_geo:kiwi:<location>`）。Kiwi `/stays/autocomplete` 實測對所有查詢皆回傳 HTTP 500，故不使用
- **座標搜尋**：Kiwi `/stays/search/by-coordinates`（`latitude`、`longitude`、`checkin_date`、`checkout_date`、`adults`、`currency_code`、`sort=popularity`）
- **價格**：取整段住宿總價（TWD）÷ 晚數 = 每晚價格
- **訂房連結**：`booking_url` 連到該飯店在 Booking.com 的頁面，並帶入入住、退房日期、人數和幣別
- **限制**：評分為 0 且評論數為 0 時視為無評分
- **飯店比價**：`POST /compare/hotels` 端點，跨來源比較
- **前端頁面**：飯店搜尋表單 + 結果列表（HotelCard 元件）

---

### 3.12 認證系統

Google OAuth 2.0 登入，JWT session 管理。

- Access token：30 分鐘 TTL
- Refresh token：7 天 TTL
- 用戶等級：Basic（預設）/ Premium
- 開發環境提供等級切換 API（`ALLOW_TIER_SWITCH=true` 時啟用）

### 3.13 幣別偵測與匯率

Google Flights 與 Kiwi 皆直接回傳請求幣別（TWD），機票與飯店搜尋流程不再呼叫匯率轉換。

- IP 偵測用戶幣別：ip-api.com + Redis 快取 24 小時（`GET /geo/currency`）
- 匯率模組保留：open.er-api.com（免費、無需 API key）+ Redis 快取 6 小時，供幣別相關功能使用
- 已知缺口：Kiwi 機票搜尋目前未帶入用戶幣別

---

## 4. 系統架構

### 4.1 服務架構

```
┌─────────────┐     rewrites /api/*     ┌──────────────┐
│  frontend   │ ──────────────────────► │   backend    │
│ Next.js 15  │                         │  FastAPI     │
│ :3000       │                         │  :8000       │
└─────────────┘                         └──┬───────┬───┘
                                           │       │
                                    ┌──────▼──┐ ┌──▼──────┐
                                    │   db    │ │  redis   │
                                    │ PG 16   │ │ Redis 7  │
                                    │ :5432   │ │ :6379    │
                                    └──▲──────┘ └──▲──────┘
                                       │          │
                                    ┌──┴──────────┴──┐
                                    │    monitor     │
                                    │  APScheduler   │
                                    │  (no port)     │
                                    └────────────────┘
```

5 個 Docker 服務：backend、frontend、monitor、db（PostgreSQL）、redis

### 4.2 多代理 AI 系統（Coordinator Pattern）

```
                    Coordinator Agent（協調者）
                           |
          +--------+-------+-------+--------+
          |        |       |       |        |
       Search   Price   Recommend  Itinerary  Budget
       Agent    Agent    Agent     Agent      Agent
```

| 代理 | 職責 | 工具 |
|---|---|---|
| **Coordinator** | 接收查詢、解析意圖、分派子代理（可並行）、合成結果 | — |
| **Search** | 機票/飯店/活動搜尋（Google Flights + Kiwi；飯店僅 Kiwi）、Gateway Hub 解析、多段銜接 | `search_flights`, `search_hotels`, `search_activities`, `search_domestic_flights`, `resolve_gateway_hubs`, `combine_segments` |
| **Price** | 多來源比價分析（Google Flights + Kiwi）、價格歷史 | `compare_prices`, `get_price_history` |
| **Recommendation** | 個人化推薦、航空公司評等、品質評分 | `get_user_preferences`, `analyze_reviews` |
| **Itinerary** | 日程行程規劃、最近鄰 TSP 路線優化 | `create_itinerary`, `optimize_route` |
| **Budget** | 每國每日預算估算（TWD）、替代方案 | `estimate_costs`, `find_alternatives` |

所有代理繼承 `BaseAgent` ABC，使用 Anthropic SDK tool_use 模式的代理迴圈：
1. 發送訊息 + 工具定義至 Claude API
2. 若 `stop_reason == "tool_use"` → 在地執行工具 → 將結果回饋
3. 重複直到 `stop_reason == "end_turn"` 或達到上限（10 輪）

### 4.3 價格監控 Daemon

獨立 Python 背景服務，24/7 執行機票價格監控，以用戶訂閱驅動——只監控有人訂閱的航線。

**核心設計：固定出發日期**

Monitor 使用訂閱 config 中的 `departure_date`（而非 `now + 14 天`）作為搜尋日期，確保追蹤的價格與用戶實際旅行日期一致。支援 `date_flexibility` 彈性天數參數。過期訂閱（`departure_date` < 今天）由 cleanup 任務自動停用。

**來回票支援**：所有監控客戶端（Kiwi、Google Flights）均支援 roundtrip 搜尋。Bug Fare Alert 與 Deal Digest 預設 roundtrip；Price Drop Alert 依用戶設定支援 oneway 或 roundtrip。

**架構組成**：

| 組件 | 說明 |
|---|---|
| **Scheduler** | APScheduler，3 個排程任務：price_scan（每 4 小時）、deal_digest（每日凌晨）、cleanup（每日） |
| **Price Fetcher** | Kiwi + Google Flights 客戶端（RapidAPI，均支援 oneway/roundtrip），token bucket 速率控制 |
| **Anomaly Detector** | Bug Fare 偵測：歷史均價 + 標準差 + 多來源交叉驗證 |
| **Preference Filter** | 載入全域偏好 + 訂閱級 airline_override，過濾結果 |
| **Notifier** | 比對訂閱條件，觸發寄信，記錄至 notification_log，含 cooldown 機制 |
| **Cleanup** | 清除過期資料（price_history 180 天、notification_log 90 天）+ 自動停用過期訂閱 |

**Bug Fare 偵測演算法**：

```
1. 計算航線 90 天移動平均價與標準差
2. 條件判斷：
   - 價格低於均價 50% → 高信心度
   - 價格低於 2 個標準差 → 中信心度
3. 交叉驗證：每個來源的低價皆與另一來源（Kiwi ↔ Google Flights）的最低價比對；只有單一來源出現低價 → 提升信心度（更可能是 Bug Fare）
4. 觸發即時通知（Bug Fare 存活時間短，需快速反應）
```

**Price Drop 偵測**：每條航線每次掃描呼叫一次 `check_and_notify_price_drops`，以兩來源中的最低價與「上一次儲存的價格」比較（於寫入新資料前讀取）。

**API 配額策略**：

RapidAPI 免費額度（每月，依回應 header 實測）：Google Flights 110 次、Kiwi 120 次，合計約 230 次/月，且由 backend 即時搜尋與 Monitor 共用。每條航線每次掃描會同時查詢兩個來源（各 1 次）。

因此 Monitor 必須極度節制：每天只能掃描少數幾條航線／幾次，無法支撐「多條航線每天多次」的掃描頻率。超額時自動跳過（429 backoff 1 小時）。若要擴大監控規模，需升級付費方案或新增資料來源。

自動調節：
- 訂閱航線 > 55 條 → 降頻為每 12 小時
- 訂閱航線 > 100 條 → 降頻為每日 + 升級提醒
- Bug Fare 候選 → 立即加密查詢（不受降頻影響）

---

## 5. 技術規格

### 5.1 API 端點

| 群組 | 端點 | 認證 | 說明 |
|---|---|---|---|
| Health | `GET /health` | 無 | 健康檢查 |
| Geo | `GET /geo/currency` | 無 | IP 偵測幣別 |
| Auth | `GET /auth/google` | 無 | 導向 Google OAuth |
| Auth | `GET /auth/google/callback` | 無 | OAuth 回呼，建立用戶、簽發 JWT |
| Auth | `POST /auth/refresh` | JWT | 刷新 token |
| Auth | `GET /auth/me` | JWT | 取得當前用戶 |
| Auth | `PATCH /auth/me/tier` | JWT | 切換等級（僅 dev/test） |
| Auth | `POST /auth/logout` | JWT | 登出 |
| Search | `POST /search/flights` | JWT | 多來源機票搜尋 |
| Search | `POST /search/hotels` | JWT | 飯店搜尋（Kiwi） |
| Search | `POST /search/direct` | JWT (Premium) | 直達模式 |
| Search | `POST /search/adventure` | JWT | 冒險模式 |
| Compare | `POST /compare` | JWT | 統一比價端點 |
| Compare | `POST /compare/flights` | JWT | 機票比價 |
| Compare | `POST /compare/hotels` | JWT | 飯店比價 |
| Trips | CRUD `/trips` | JWT | 行程管理 |
| Itineraries | `POST /itineraries` | JWT | 行程表生成 |
| Chat | `POST /chat` | JWT | SSE 串流聊天 |
| Chat | `GET /chat/{session_id}` | JWT | 讀回自己的對話訊息 |
| Subscriptions | CRUD `/subscriptions` | JWT | 訂閱管理 |
| Subscriptions | `POST /subscriptions/emails` | JWT | 新增接收 Email |
| Subscriptions | `GET /subscriptions/emails/verify` | Token | 驗證 Email |
| Subscriptions | `GET /subscriptions/unsubscribe` | Token | 一鍵退訂 |
| Users | `GET /users/preferences` | JWT | 取得偏好 |
| Users | `PATCH /users/preferences` | JWT | 更新偏好 |

所有端點前綴為 `/api/v1/`。

### 5.2 資料模型

**PostgreSQL 16** — 主要存儲，JSONB 欄位存放半結構化資料
**Redis 7** — 快取（搜尋結果 30min、價格 1hr、匯率 6hr、IP 幣別 24hr）+ 對話 session

#### 核心表（11 個）

**關聯結構**：
`User` → `UserPreference` (1:1), `Trip` (1:N), `ChatSession` (1:N), `Subscription` (1:N), `SubscriptionEmail` (1:N)
`Trip` → `Flight` (1:N), `Hotel` (1:N), `Activity` (1:N), `Itinerary` (1:N)
`Subscription` → `NotificationLog` (1:N)
`PriceHistory`（獨立表，無外鍵）

所有 ID 為 UUID。JSONB 欄位用於彈性資料（`raw_data`, `metadata`, `schedule`, `messages`, `config`）。PostgreSQL ARRAY 欄位用於偏好設定。

#### 關鍵表結構

**user_preferences**：
- `id`, `user_id` (FK), `preferred_airlines` (TEXT[]), `excluded_airlines` (TEXT[]), `preferred_alliances` (TEXT[]), `cabin_classes` (TEXT[]), `max_stops` (INT), `home_airports` (TEXT[])

**subscriptions**：
- `id`, `user_id` (FK), `email_id` (FK → subscription_emails), `type` (enum: bug_fare / price_drop / deal_digest), `config` (JSONB: origins, destinations, departure_date, return_date, trip_type, date_flexibility, target_price, frequency, airline_override), `is_active`, `last_sent_at`, `created_at`

**subscription_emails**：
- `id`, `user_id` (FK), `email`, `is_verified`, `verified_at`, `created_at`

**notification_log**：
- `id`, `subscription_id` (FK), `email`, `subject`, `sent_at`, `status` (sent/failed)

### 5.3 資料格式契約

#### 機票搜尋回應 (SearchResponse)

```json
{
  "search_id": "uuid",
  "type": "flight",
  "flights": [
    {
      "id": "stable-hash-id",
      "provider": "google_flights|kiwi",
      "price": 7121,
      "currency": "TWD",
      "airline": "CI",
      "airline_name": "China Airlines",
      "flight_number": "CI100",
      "origin": "TPE",
      "destination": "NRT",
      "outbound_segments": [
        {
          "airline": "CI",
          "flight_number": "CI100",
          "departure_airport": "TPE",
          "arrival_airport": "NRT",
          "departure_time": "2026-04-01T08:30:00",
          "arrival_time": "2026-04-01T12:30:00",
          "duration_minutes": 180,
          "cabin_class": "economy"
        }
      ],
      "return_segments": [],
      "total_duration_minutes": 180,
      "stops": 0,
      "booking_url": "https://...",
      "expires_at": "2026-04-01T23:59:59"
    }
  ],
  "total_results": 25,
  "search_params": { "..." },
  "created_at": "2026-03-13T10:00:00"
}
```

#### 直達模式回應

```json
{
  "recommendations": [
    {
      "rank": 1,
      "score": 92,
      "flight": { "airline": "NH", "flight_no": "NH852", "..." },
      "reasons": ["偏好航空 ANA", "上午出發", "787 寬體機", "飛行時間最短"],
      "price": { "amount": 15200, "currency": "TWD" }
    }
  ],
  "total_direct_flights": 8
}
```

#### 冒險模式回應

```json
{
  "adventures": [
    {
      "rank": 1,
      "destination": { "city": "Bangkok", "airport": "BKK", "country": "TH" },
      "best_flight": {
        "airline": "JX", "flight_no": "JX741",
        "departure": "2026-04-01T08:30", "arrival": "2026-04-01T11:45",
        "stops": 0, "duration_hours": 3.25
      },
      "price": { "amount": 4200, "currency": "TWD" },
      "tags": ["直飛", "最低價"]
    }
  ],
  "search_coverage": "搜尋了 150+ 目的地",
  "origin": "TPE"
}
```

#### 多段銜接回應

```json
{
  "type": "multi_segment",
  "segments": [
    {
      "leg": 1, "type": "international",
      "flight": { "airline": "BR", "flight_no": "BR198", "from": "TPE", "to": "NRT" },
      "price": { "amount": 8500, "currency": "TWD" }
    },
    {
      "leg": 2, "type": "domestic",
      "flight": { "airline": "NH", "flight_no": "NH1395", "from": "NRT", "to": "FKS" },
      "price": {
        "regular": { "amount": 5800, "currency": "TWD" },
        "foreigner_discount": { "amount": 1200, "currency": "TWD", "name": "Experience JAPAN Fare" }
      }
    }
  ],
  "total_price": { "amount": 9700, "currency": "TWD", "note": "含 ANA 外國人優惠" },
  "layover": { "airport": "NRT", "duration_minutes": 180 },
  "tags": ["兩段式", "外國人優惠適用"]
}
```

### 5.4 外部 API 整合

| API | 用途 | 額度 | 認證方式 |
|---|---|---|---|
| **Google Flights** (RapidAPI: google-flights-data) | 主要機票來源：航班搜尋 | 110 次/月（免費） | `x-rapidapi-key` + `x-rapidapi-host` |
| **Kiwi** (RapidAPI: flights-scraper) | 第二機票來源 + 唯一飯店來源（座標搜尋）+ 特惠搜尋（冒險模式、Deal Digest） | 120 次/月（免費） | `x-rapidapi-key` + `x-rapidapi-host` |
| **Anthropic Claude** | AI 多代理系統（預設模型 `claude-sonnet-5-5`） | 依方案 | API Key |
| **Google OAuth 2.0** | 用戶認證 | 無限 | Client ID + Secret |
| **open.er-api.com** | 匯率資料（機票流程不使用） | 無限（免費） | 無需 key |
| **ip-api.com** | IP 偵測幣別 | 45 次/分鐘（免費） | 無需 key |
| **SMTP** | 郵件發送 | 依 SMTP provider | SMTP credentials |

**已移除的來源（0.7.0）**：Amadeus Self-Service API 已於 2026-07-17 由 Amadeus 停止服務（`test.api.amadeus.com` DNS 已無法解析，金鑰無法續期，僅剩需商業合約的 Enterprise 方案）；Skyscanner（fly-scraper）飯店搜尋回傳 `410 NO DATA!`，且機票已由 Google Flights + Kiwi 涵蓋，故一併移除。歷史 `price_history` 中 source 為 `amadeus`／`skyscanner` 的資料保留，不做遷移。

### 5.5 前端頁面

| 頁面 | 路由 | 功能 |
|---|---|---|
| 首頁 | `/` | 搜尋表單 + 登入入口 |
| 搜尋結果 | `/search` | 機票／飯店搜尋結果展示、排序、來源標記 |
| 比價 | `/compare` | 多來源價格比較表，標記最低價 |
| 行程管理 | `/trip` | 行程 CRUD + 行程表瀏覽 |
| AI 聊天 | `/chat` | SSE 串流聊天（多 Agent 協作） |
| OAuth 回調 | `/auth/callback` | Google 登入 token 處理 |
| 訂閱管理 | `/settings` | 訂閱偏好設定頁 |

### 5.6 技術堆疊

#### 後端

| 技術 | 版本 | 用途 |
|---|---|---|
| Python | >=3.12 | 執行環境 |
| FastAPI | >=0.115.0 | Web 框架 |
| SQLAlchemy | >=2.0.0 (async) | ORM |
| asyncpg | >=0.30.0 | PostgreSQL 驅動 |
| Alembic | >=1.14.0 | 資料庫遷移 |
| Anthropic SDK | >=0.42.0 | Claude API |
| Authlib | >=1.4.0 | OAuth2 |
| python-jose | >=3.3.0 | JWT |
| FastAPI-Mail | >=1.4.0 | 郵件發送 |
| APScheduler | >=3.10.0 | 任務排程 |
| uv | latest | 套件管理 |
| Ruff | >=0.8.0 | Lint + 格式化 |
| mypy | >=1.13.0 | 型別檢查 |

#### 前端

| 技術 | 版本 | 用途 |
|---|---|---|
| Next.js | ^15.1.0 | React 框架 |
| React | ^19.0.0 | UI |
| Zustand | ^5.0.0 | 狀態管理 |
| Tailwind CSS | ^4.0.0 | 樣式 |
| TypeScript | ^5.7.0 | 型別系統 |
| Vitest | ^2.1.0 | 單元測試 |
| Playwright | ^1.49.0 | E2E 測試 |

#### 基礎設施

| 技術 | 版本 | 用途 |
|---|---|---|
| PostgreSQL | 16-alpine | 資料庫 |
| Redis | 7-alpine | 快取 / Session |
| Docker | multi-stage | 容器化 |

---

## 6. 非功能需求

### 6.1 效能

- 搜尋 API 回應時間 < 10 秒（含多來源並行查詢）
- 任一來源失敗不影響其他來源結果回傳（`return_exceptions=True`）
- Redis 快取策略：搜尋結果 30min、價格 1hr、匯率 6hr、IP 幣別 24hr、飯店地點座標 7 天

### 6.2 可靠性

- Monitor daemon 24/7 常駐運行，Docker `restart: always`
- RapidAPI 429 自動 backoff（1 小時）
- 額度用完時，搜尋與比價回傳 503 和在地化提示「資料來源查詢次數已用完，請稍後再試」，不可顯示成「找不到結果」；AI 對話也需告知使用者原因。仍有一個來源可用時，照常回傳該來源的結果
- Token bucket 速率控制，避免超出 API 配額
- Bug Fare 偵測即時觸發，不受排程降頻影響

### 6.3 安全

- Google OAuth 2.0 認證，無自建密碼系統
- JWT 簽名（HS256），Access token 30min + Refresh token 7d
- Premium 功能守衛（`require_premium` dependency）
- 退訂 token 簽名驗證，防止濫用
- 每用戶每日通知上限，防止濫發
- 等級切換 API 僅限 development/test 環境

### 6.4 可擴展性

- Coordinator Pattern 支援新增代理，無需修改現有代理
- RapidAPI 基礎 client 架構支援快速新增 API 來源
- JSONB 欄位支援不同資料源的彈性 schema
- Docker multi-stage builds 支援 dev/prod 環境切換

### 6.5 關鍵技術決策

| 決策 | 選擇 | 理由 |
|---|---|---|
| 代理模式 | Coordinator（非 Pipeline） | 旅遊查詢非線性，可並行多個代理 |
| 串流協議 | SSE（非 WebSocket） | AI 聊天只需 server→client 單向串流 |
| 彈性資料 | JSONB 欄位 | 不同資料源 schema 不同，核心欄位用 column，其餘 JSONB |
| 狀態管理 | Zustand（非 Redux） | 輕量、少 boilerplate |
| 套件管理 | uv | 速度快、現代 Python 生態 |

---

## 7. 實作路線圖

### Phase 1：基礎架構

| 里程碑 | 內容 |
|---|---|
| 專案骨架 | 目錄結構、pyproject.toml、package.json、Dockerfile（multi-stage）、docker-compose.yml、.env.example |
| 資料庫層 | SQLAlchemy models（12 tables）、Alembic migration、async session factory、Redis client |
| 認證系統 | Google OAuth 2.0（authlib）、JWT 簽發（access 30min + refresh 7d）、用戶等級（Basic/Premium）、tier switch API |
| Docker Compose | 5 services + dev override + prod compose |
| CI/CD | GitHub Actions test.yml + deploy.yml（Railway） |

### Phase 2：AI 代理系統

| 里程碑 | 內容 |
|---|---|
| BaseAgent ABC | Anthropic tool-use agentic loop（max 10 turns） |
| CoordinatorAgent | 意圖解析、代理分派（支援並行）、結果合成 |
| 5 個專職代理 | Search、Price、Recommendation、Itinerary、Budget Agent |
| Chat SSE | SSE 串流聊天端點，透過 CoordinatorAgent |

### Phase 3：外部 API 整合

| 里程碑 | 內容 |
|---|---|
| RapidAPI 基礎 Client | 共用 HTTP client + header 管理 + 429 自動 backoff |
| Google Flights Client | 主要航班搜尋來源（RapidAPI）；`bookingToken: null` 視為空字串 |
| Kiwi Client | 航班搜尋（oneway / return）、特惠搜尋（`/deals/search`）、地點座標（`geocode`）、飯店座標搜尋（`search_hotels_by_coordinates`） |
| Normalizer | 兩來源機票回應正規化為統一 FlightResult 格式 + Kiwi 飯店正規化（`normalize_kiwi_hotel`） |
| 匯率模組 | open.er-api.com + Redis 快取 6h（機票流程不使用） |
| IP 偵測幣別 | ip-api.com + Redis 快取 24h |

### Phase 4：多來源 Service 層 + 前後端對齊

| 里程碑 | 內容 |
|---|---|
| SearchService 多來源 | Google Flights + Kiwi 並行搜尋（共用 `_fetch_normalized_flights()`，供 `search_flights` 與 `search_direct` 使用）+ 合併去重 + Redis 快取 |
| PriceService 多來源 | Google Flights + Kiwi 並行比價 + 統一 Compare 端點 |
| Schema 對齊 | FlightResult、FlightSegment、SearchResponse、CompareResult 對齊前端 types |
| 訂閱系統 | CRUD + Email 驗證 + 退訂 + 通知寄信 |
| 前端頁面 | Landing、Search、Compare、Trip、Chat、Auth Callback、Settings |
| 前端狀態管理 | Zustand stores（search、trip、chat、auth、compare）+ hooks |
| UI/UX 優化 | Dark mode badges、Compare flow（浮動比較列）、Auth state sharing |

### Phase 5：價格監控 Daemon

| 里程碑 | 內容 |
|---|---|
| 專案結構 | 獨立 Python service、pyproject.toml、Dockerfile |
| Scheduler | APScheduler 3 個 job（price_scan、deal_digest、cleanup） |
| Anomaly Detector | Bug Fare 偵測演算法 |
| price_scan 任務 | Kiwi + Google Flights 並行搜尋 → 讀取前次價格 → price_history 寫入 → 異常偵測（雙來源交叉驗證）→ Bug Fare + Price Drop 通知 |
| deal_digest 任務 | price_history（近 24 小時）+ Kiwi `/deals/search`（DEFAULT_ORIGINS：TPE、KHH，各取前 10，tag `deal`）→ 用戶偏好過濾 → digest 寄信 |
| cleanup 任務 | price_history 180天 + notification_log 90天 清除 + 過期訂閱自動停用 |
| Notifier 寄信 | bug_fare + price_drop + deal_digest，含路線過濾、偏好過濾、cooldown |
| Monitor 多來源 | Kiwi + Google Flights 客戶端 + 雙來源交叉驗證 bug fare 偵測 |

### Phase 6：測試覆蓋與 CI

| 里程碑 | 內容 |
|---|---|
| Backend 測試 | models、agents、API、services、clients、normalizer、currency |
| Monitor 測試 | detector、clients、rate_limiter、RapidAPI clients、normalizer |
| Frontend 單元測試 | Vitest — stores、components、hooks |
| Frontend E2E 測試 | Playwright — auth、search、compare、trip、settings、chat |
| CI 自動化 | GitHub Actions：backend + monitor + frontend（lint + type-check + unit tests） |
| CI Redis | GitHub Actions Redis 7 service container（backend + monitor jobs） |

### Phase 7：國際化（i18n）

| 里程碑 | 內容 |
|---|---|
| 前端 i18n 基礎建設 | next-intl 整合、`[locale]` 路由、middleware、翻譯檔（zh-TW + en，~200 keys） |
| 前端字串抽取 | 所有頁面與元件的硬編碼字串替換為 `useTranslations()` 呼叫 |
| 語言切換器 | Header 內語言切換按鈕 + 偏好設定頁語言選項 |
| 後端 locale 中間件 | Accept-Language header 解析，`request.state.locale` 注入 |
| 後端錯誤訊息翻譯 | `t(key, locale)` 翻譯函式 + zh-TW/en 錯誤訊息（~30 keys） |
| AI Agent 語言感知 | BaseAgent 接受 locale 參數，系統提示詞附加語言指令 |
| Email 模板翻譯 | 4 個模板 × 2 語言 = 8 個語言版模板 |
| 使用者語言偏好 | `preferred_language` DB 欄位 + Alembic migration + API CRUD |

### Phase 8：待開發功能

| 里程碑 | 優先級 | 內容 |
|---|---|---|
| Production 部署驗證 | 低 | 暫緩：Railway 端到端驗證（env vars、health check、DB migration、域名設定） |
| Agent 層整合 Service | 低 | SearchAgent/PriceAgent 改用 SearchService/PriceService（僅影響 Chat 功能） |
| Caddyfile | 低 | docker-compose.prod.yml 參考的 TLS 設定（僅 VM 部署需要，Railway 不需要） |
| 部署 Runbook | 低 | 上線 SOP、環境設定、rollback 流程文件 |
| Incident Playbook | 低 | 常見問題排查指引（API 配額耗盡、DB 連線失敗、email 寄送失敗等） |

---

## 8. 驗證與測試策略

### 8.1 測試框架

| 層級 | 框架 | 範圍 |
|---|---|---|
| 後端單元 / 整合 | pytest + pytest-asyncio + httpx | Models、Agents、API、Services、Clients、Normalizer、Currency |
| 監控服務 | pytest | Detector、Clients、Rate Limiter、Tasks |
| 前端單元 | Vitest + @testing-library/react | Zustand stores、Hooks、Components |
| 前端 E2E | Playwright | 搜尋→結果→比價→聊天→行程完整流程 |

### 8.2 Mock 策略

模擬外部 API（Google Flights、Kiwi）和 Claude API 回應，使用 `respx` mock HTTP 請求。

### 8.3 測試驗證順序

| 步驟 | 測試範圍 | 對應完成項目 |
|---|---|---|
| 1 | models | 資料庫層 |
| 2 | api (auth + tier + preferences) | 認證系統 + 用戶等級 |
| 3 | agents | 代理框架 |
| 4 | services + clients + api (search + compare) | 搜尋功能 |
| 5 | api (chat) + services (chat) | Chat SSE |
| 6 | api (subscriptions) + services (subscription + notification + email) | 訂閱系統 |
| 7 | monitor | 價格監控 Daemon |
| 8 | frontend + e2e | 前端 |

### 8.4 整合驗證

1. `docker compose up` 可啟動所有 5 個服務
2. 所有自動化測試通過
3. 前端 `http://localhost:3000` 可正常操作
4. 搜尋結果包含多來源（google_flights、kiwi）

---

## 9. 部署策略

### 9.0 Tailscale 自架（目前採用）

用 `scripts/tailscale-up.sh` 在自己的機器上執行正式版，透過 Tailscale 以 HTTPS 提供給自己的裝置，不對外公開。各服務的 port 只開在本機。Google OAuth 需加入對應的重新導向 URI。資料庫每天自動備份，每份都要驗證可還原，保留最新 30 份。

### 9.1 Railway（暫緩，需要對外公開時採用）

每個服務有 `railway.toml`，使用 Dockerfile builder。CI/CD 透過 GitHub Actions：

- `test.yml`：所有 push/PR 觸發 — lint + type-check + pytest（含 PostgreSQL service container）
- `deploy.yml`：`main` 上的 Tests workflow 成功後觸發（也可手動觸發），並行部署 backend/frontend/monitor；未設定 `RAILWAY_TOKEN` 時跳過部署

所需 GitHub Secret：`RAILWAY_TOKEN`

### 9.2 VM + Caddy（替代方案）

使用 `docker-compose.prod.yml`，包含 Caddy 反向代理自動 HTTPS。適用於不使用 Railway 的 VM 部署。

### 9.3 環境變數策略

| 變數 | 開發環境（.env） | Railway（dashboard） |
|---|---|---|
| `ENV` | `development` | `production` |
| `DEBUG` | `true` | `false` |
| `DATABASE_URL` | `...@db:5432/travelai`（容器內；主機端經 `localhost:5433`） | Railway PostgreSQL URL |
| `REDIS_URL` | `redis://redis:6379/0` | Railway Redis URL |
| `FRONTEND_URL` | `http://localhost:3000` | `https://<frontend>.up.railway.app` |
| `BACKEND_URL` | `http://localhost:8000` | `https://<backend>.up.railway.app` |
| `GOOGLE_REDIRECT_URI` | `localhost:8000/...` | `<backend>.up.railway.app/...` |
| `SECRET_KEY`、`JWT_SECRET_KEY` | 任意值 | 必填，各用一個隨機值；空值或 repo 內的預設值會拒絕啟動。monitor 的 `SECRET_KEY` 要與 backend 相同 |
| `ADMIN_ENABLED` | `false` | `false`（要開啟須同時設定 `ADMIN_PASSWORD`） |
| `ALLOW_TIER_SWITCH` | `true` | `false` |
| `NEXT_PUBLIC_API_URL` | 未設定（Docker DNS fallback） | `https://<backend>.up.railway.app`（build 時寫入，修改後須重新部署） |

### 9.4 Docker Build Targets

| 服務 | Development | Production |
|---|---|---|
| backend | `uvicorn --reload` | `uvicorn --workers 4` |
| frontend | `npm run dev` | `npm start`（production build） |
| monitor | `python -m app.main` | `python -m app.main` |

---

## 10. 附錄：API 整合詳細規格

### A.1 Skyscanner（已於 0.7.0 移除）

Skyscanner（RapidAPI fly-scraper）已於 0.7.0 移除：飯店搜尋實測回傳 `{"status":false,"status_code":410,"message":"NO DATA!"}`，且機票搜尋已由 Google Flights + Kiwi 涵蓋。原 API 細節不再維護。

---

### A.2 Kiwi (Flights Scraper Real-Time) API

**Host**: `flights-scraper-real-time.p.rapidapi.com`

#### 航班搜尋端點

| Endpoint | Method | 說明 | 必要參數 |
|---|---|---|---|
| `/flights/auto-complete` | GET | 機場/城市自動完成 | `query` |
| `/airports` | GET | 機場查詢 | `name` |
| `/airlines` | GET | 航空公司查詢 | `name` |
| `/configs` | GET | locale/market/currency | `name` |
| `/flights/search-oneway` | GET | 單程搜尋 | `originSkyId`, `destinationSkyId` |
| `/flights/search-return` | GET | 來回搜尋 | `originSkyId`, `destinationSkyId` |
| `/flights/price-table` | GET | 價格表（日期矩陣） | `originSkyId`, `destinationSkyId` |
| `/flights/price-trends` | GET | 價格趨勢 | `originSkyId`, `destinationSkyId` |
| `/flights/seat-info` | GET | 座位資訊 | `originSkyId`, `destinationSkyId`, `carrier`, `code` |
| `/deals/auto-complete` | GET | 特惠自動完成 | `query` |
| `/deals/search` | GET | 特惠搜尋 | `query` |

#### 飯店搜尋端點

| Endpoint | Method | 說明 | 必要參數 |
|---|---|---|---|
| `/stays/autocomplete` | GET | 地點搜尋（實測一律 HTTP 500，不使用） | `location` |
| `/stays/search/by-dest` | GET | 依目的地 | `dest_id`, `dest_type` |
| `/stays/search/by-coordinates` | GET | 依座標（Travel-AI 使用） | `latitude`, `longitude`, `checkin_date`, `checkout_date` |
| `/stays/search/by-coordinates-bounding` | GET | 依邊界框 | `ne_lat`, `ne_lon`, `sw_lat`, `sw_lon` |
| `/stays/get-detail` | GET | 飯店詳情 | `hotel_id` |
| `/stays/detail/rooms` | GET | 房型 | `hotel_id` |
| `/stays/detail/description` | GET | 描述 | `hotel_id` |
| `/stays/detail/review` | GET | 評論 | `hotel_id` |
| `/stays/detail/photos` | GET | 照片 | `hotel_id` |
| `/stays/detail/facilities` | GET | 設施 | `hotel_id` |
| `/stays/detail/availability-calendar` | GET | 可用日曆 | `hotel_id` |

#### Kiwi 獨有進階參數

| 參數 | 說明 | 預設值 |
|---|---|---|
| `cabinClass` | `ECONOMY` / `PREMIUM_ECONOMY` / `BUSINESS` / `FIRST` | `ECONOMY` |
| `sort` | `QUALITY` / `PRICE` / `FASTEST` / `OUTBOUND_DEPARTURE_TIME` | `QUALITY` |
| `stops` | `0`=直飛 / `1`=最多1轉 / `2`=最多2轉 | `0` |
| `limit` | 回傳數量上限 | `20` |
| `departureDateEnd` | 最晚出發日（彈性日期範圍） | — |
| `hiddenCity` | 隱藏城市票 | `true` |
| `throwAwayTicketing` | 棄票優化 | `true` |
| `selfTransfer` | 自行轉機（虛擬聯程） | `true` |
| `allowOvernightStopovers` | 允許過夜轉機 | `true` |

#### 回應格式特殊說明

- **價格單位**：`price.amount` 為整數字串，單位即為指定 `currency`（例：`"6790"` = TWD 6,790）
- **獨有資料**：`bagsInfo`（行李）、`bookingOptions`（多訂票來源）、`travelHack` / `hiddenCity` / `throwAwayTicketing`（特殊票價策略）、`pnrCount`（>1 表示虛擬聯程）

#### 回應結構範例

**auto-complete**：
```json
{
  "data": {
    "metadata": {
      "firstResultStations": {
        "edges": [{
          "node": {
            "id": "Station:airport:TPE",
            "legacyId": "TPE",
            "name": "Taiwan Taoyuan International",
            "type": "AIRPORT",
            "code": "TPE",
            "gps": { "lat": 25.0777778, "lng": 121.232778 },
            "city": { "legacyId": "taipei_tw", "name": "Taipei",
              "country": { "legacyId": "TW", "name": "Taiwan" }
            }
          }
        }]
      }
    }
  }
}
```

**search-oneway / search-return**：
```json
{
  "status": true,
  "data": {
    "itineraries": [{
      "id": "...",
      "price": { "amount": "6790", "priceBeforeDiscount": "6790" },
      "duration": 21000,
      "sector": {
        "duration": 21000,
        "sectorSegments": [{
          "segment": {
            "source": {
              "station": { "code": "TPE", "name": "臺灣桃園國際機場", "type": "AIRPORT",
                "city": { "name": "台北" }, "country": { "code": "TW" }
              },
              "localTime": "2026-04-01T02:50:00"
            },
            "destination": {
              "station": { "code": "NRT", "name": "成田國際機場", "type": "AIRPORT",
                "city": { "name": "東京" }, "country": { "code": "JP" }
              },
              "localTime": "2026-04-01T10:15:00"
            },
            "duration": 8400,
            "code": "6154",
            "carrier": { "name": "Jeju Air", "code": "7C" },
            "operatingCarrier": { "name": "Jeju Air", "code": "7C" },
            "cabinClass": "ECONOMY"
          },
          "layover": null
        }]
      },
      "bagsInfo": { "..." },
      "bookingOptions": [{ "edges": [{ "node": { "bookingUrl": "https://...", "price": { "amount": "6790" } } }] }]
    }]
  }
}
```

#### Travel-AI 使用的 Kiwi 端點

| 用途 | Endpoint | 參數 | 讀取欄位 |
|---|---|---|---|
| 飯店地點座標 | `/flights/auto-complete` | `query` | 城市 `gps.lat` / `gps.lng`（Redis 快取 7 天） |
| 飯店搜尋 | `/stays/search/by-coordinates` | `latitude`, `longitude`, `checkin_date`, `checkout_date`, `adults`, `currency_code`, `sort=popularity` | `data.results[]` |
| 特惠（冒險模式、Deal Digest） | `/deals/search` | `query=<出發地 IATA>`, 幣別 TWD | `data.itineraries[]` |

**stays/search/by-coordinates**（每筆 `data.results[]`）：
- `basicPropertyData.name`、`basicPropertyData.location`（lat / lng / address）、`basicPropertyData.starRating.value`
- `basicPropertyData.reviews.totalScore` / `reviewsCount`（評分 0 且評論數 0 → 無評分）
- `basicPropertyData.photos.main.lowResJpegUrl.absoluteUrl`
- `priceDisplayInfo.displayPrice.amountPerStay.amountUnformatted`：整段住宿總價（TWD），÷ 晚數 = 每晚價格
- 無訂房深連結

**deals/search**（每筆 `data.itineraries[]`）：
- `destination.code`、`destination.city.name`、`destination.city.country.name`
- `price.amount`（TWD，字串）、`departureDate`
- 出發日期由 Kiwi 決定，無法依日期查詢

---

### A.3 常見航空公司 IATA 代碼

| 代碼 | 航空公司 | 聯盟 |
|---|---|---|
| NH | ANA 全日空 | Star Alliance |
| BR | EVA Air 長榮 | Star Alliance |
| JX | StarLux 星宇 | — |
| CI | China Airlines 華航 | SkyTeam |
| CX | Cathay Pacific 國泰 | oneworld |
| JL | JAL 日本航空 | oneworld |
| SQ | Singapore Airlines 新航 | Star Alliance |
| TG | Thai Airways 泰航 | Star Alliance |
