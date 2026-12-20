# Changelog

本文件記錄 **Aria Studio** 自 v1.0.0 至 v1.4.0 的功能演進、工程架構調整與問題修復。詳細自動化與實機驗證紀錄請見 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。

---

## [1.4.0] — 2026-12-21（樂團 6 軌排練、$0 雲端版、M4A 原曲與 7 國語言）

### Added
- **桌面版「樂團 6 軌」排練模式（`band_engine.py`、`model_hub.py`、`app.py`、`worker.py`）**：
  - 支援 **BS-RoFormer-SW**（`667 MB`，Hugging Face 雙鏡像 8 執行緒並行下載，與第一階段伴奏模型清單隔離）。
  - 一次拆分 6 軌（人聲／鼓組／貝斯／吉他／鋼琴鍵盤／其他），可選「轉調時保持鼓組原調」，其餘軌道並行 Rubber Band R3 轉調並共用峰值保護增益。
  - 新增瀏覽器內建 **6 軌同步排練混音器**（`M` 靜音 / `S` 獨奏 / 獨立音量滑桿 / 單軌與整包 `樂團6軌.zip` 下載），與主播放器互斥播放，並補強 `/api/jobs/{jid}/band/{kind}` 路徑遍歷防護。
- **雲端網頁版（`cloud/`：Cloudflare Workers 靜態前端 + Modal Serverless GPU）**：
  - 免獨顯、純上傳、零留存（加密臨時容器運算完立即刪除）、25 MB / 6 分鐘 / 每日 5 首防護。
  - 支援 `HTDemucs_6s`（MIT，預快取）與 `BS-RoFormer-1297`、`Mel-Band RoFormer Karaoke`、`BS-RoFormer-SW`（首次使用自動快取於 Modal Volume）。
  - 雲端前端 `cloud/web/` 完整同步桌面版 BBF 四步驟極簡介面，並內建純 JS **`ZIP_STORED` 解包器**直接在瀏覽器展開 6 軌同步混音器（零外部依賴）。
  - 採用 **非同步 `.spawn()` + 輪詢架構**（`POST /api/jobs`、`GET /api/jobs/{id}`、`DELETE /api/jobs/{id}`），徹底避開 Modal 150 秒 HTTP 強制超時與 CORS `303` 斷線，取消等待亦會同步中止雲端 GPU 任務；`web_api` 記憶體升級為 `2048 MB`。
  - 雲端後端 GPU 搶卡池 `gpu=["L4", "A10G", "T4"]` 並升級 `cpu=8`，**5～6 軌 Rubber Band R3 轉調與 6 軌 MP3 壓縮改單批並行**，大幅減少 GPU 空轉等待與計費。
- **雙版本 7 國語言 i18n 與小地球語言切換器（`web/i18n.js`、`cloud/web/i18n.js`）**：
  - 完整支援 **繁體中文 / English / Français / Español / Português / 日本語 / 한국어**（桌面版 198 鍵、雲端版 128 鍵全齊，零外部套件）。
  - 右上角設定旁新增極簡圓形小地球按鈕與浮動滑落語言選單，首次開啟自動偵測瀏覽器語系、切換即時更新並記憶於 `localStorage`。
  - 雲端版切至日／韓文時動態載入 `Noto Sans JP` / `Noto Sans KR`；桌面版離線自動 fallback 至 Windows 內建 `Yu Gothic UI` / `Malgun Gothic`。

### Changed
- **桌面版「下載原曲」統一輸出 `.m4a`（`worker.py`）**：
  - 來源為 AAC / ALAC 時無損直拷或重新封裝（`-c:a copy -movflags +faststart`）；來源為 Opus/WebM 等非 AAC 格式時自動轉為 **AAC 256 kbps `.m4a`**（提升 Apple／剪輯軟體／車機相容性）。`source-cache.json` 仍保留最高音質原始下載檔供後續分離複用。
- **修正雲端版 `cloud/web/style.css` 字體路徑**（`/static/fonts/...` → `./fonts/PlusJakartaSans-Variable.woff2`），並收緊 6 軌混音列與波形高度，確保 `1280×860` 可一屏完整顯示 6 軌。

### Verified
- `py_compile`（5 檔）、`node --check`（6 檔）、`tests/verify_playback_race.cjs`、`tests/verify_v132_specs.py`（7/7 OK）全數通過。
- 桌面與雲端 DOM ID（125 / 90 ID）及 7 語系鍵值（198 / 128 鍵）零缺漏。
- 實機通過 Opus→M4A 與 AAC→M4A 無損直拷驗證、Python `ZIP_STORED` 中文檔名瀏覽器解包驗證、Modal 正式環境非同步輪詢與並行 `band6` 驗證，以及無頭 Edge 多語系截圖檢查。

---

## [1.3.4] — 2026-12-19（反向相消保鼓、模型庫直連下載與分類設定）

### Added & Changed
- **反向相消保鼓轉調（`0c96cb0`）**：B 版改以「原伴奏 − 鼓」無損反向相消取得無鼓伴奏後一次 R3 轉調，再混回原調鼓組，減少四軌各自變調疊加的失真與運算時間。
- **模型庫與多執行緒下載器（`model_hub.py`）**：支援推薦模型（HF 優先、GitHub 備援）8 執行緒並行 `Range` 下載、主機白名單防護，以及自訂模型資料夾掃描（`.onnx` / `.ckpt+.yaml` / `.pth`，相容 UVR `models/`）。
- **分類式設定視窗與介面精簡**：設定視窗分頁為 **模型庫 / 引擎 / 一般**；步驟 04 移除舊版四軌抽屜，保留簡潔的 A/B 切換試聽與匯出。

---

## [1.3.3] — 2026-12-19（BBF 極簡四步驟介面、離線字體與 GPU 並行加速）

### Added & Changed
- **BBF 畫廊感四步驟精靈介面（`043d34e`）**：導入 `(01) — (02) — (03) — (04)` 水平流程軸、雙層極光球、阻尼滑塊膠囊、左右滑動轉場與浮動動畫下拉選單；內建離線自託管字體 `Plus Jakarta Sans (ss03)` + 子集化 `IBM Plex Sans TC`。
- **管線並行加速**：Rubber Band R3 與 `direct.wav` 並行並與 `SCNet` 重疊執行，`yt-dlp` 改單次 `process_ie_result` 抓取。
- **SCNet 顯存自適應 FP16 AMP**：依可用 VRAM 自動切換 `bs=4/2/1`（STFT/iSTFT 維持 FP32），含 OOM 與 non-finite 安全退回。

---

## [1.3.2] — 2026-12-14（PRD 邊界盤點與所見即所得匯出升級）

### Added & Changed
- **所見即所得「匯出目前試聽版本」**：
  - `web/app.js`、`app.py`、`worker.py`：在「03 試聽你的新版本」切換 **原曲／原調伴奏／轉調伴奏／A 整首／B 分軌** 時，右下角匯出按鈕文字與下載連結同步切換，確保下載檔案與當下試聽版本 100% 一致（並為原調伴奏產生對應匯出格式檔案，同時相容舊版紀錄）。
- **非 NVIDIA 顯卡（AMD／Intel／無獨顯）明確提示**：
  - `hardware.py`、`web/index.html`、`web/app.js`：明確告知目前僅支援 NVIDIA CUDA 顯卡，偵測不到相容 GPU（含 AMD／Intel 顯卡）時自動切回 CPU 並於工作區清楚提示。
- **找不到模型檔案導引至 GitHub 下載**：
  - `app.py`、`web/app.js`：開啟程式或開始製作時若偵測缺少 `UVR MDX-Net` 或 `SCNet XL IHF` 模型檔，顯示明確缺檔名稱並導引至 GitHub `aria-music-studio` 依 README 說明下載。
- **硬碟剩餘空間不足前置檢查**：
  - `app.py`、`worker.py`：於匯入（≥ 512 MB）、下載原曲（≥ 300 MB）、製作伴奏（≥ 1024 MB）、樂器四軌分軌轉調（≥ 2048 MB）及重試前先檢查剩餘磁碟空間，不足時回傳 HTTP `507` 與具體剩餘容量提示，避免中途寫入失敗。

### Verified
- 新增 `tests/verify_v132_specs.py`（7 項自動化驗收測試全數通過，涵蓋所見即所得下載路由、AMD/Intel CPU 退回提示、缺模型 GitHub 導引、低磁碟空間 HTTP 507 攔截、以及 JS/Python 語法檢查）。

---

## [1.3.1] — 2026-12-14（穩定性與 Windows 併發鎖檔修復）

### Fixed
- **修復完整歌曲於 Windows NTFS 觸發 `[WinError 5]` 並誤降回 CPU 的根因**：
  - `worker.py`：`update()` 寫入 `status.json` 改用獨立行程暫存檔並加入指數退避重試（進度更新最多 12 次、終態 `complete/failed/cancelled` 最多 25 次）；非終態進度寫入若遇短暫鎖檔改為記錄警告並略過，不再向上拋出 `PermissionError` 導致誤觸 GPU → CPU fallback。
  - `worker.py`：`chunk_progress()` 移除硬性 `assert iterable.step`，改為防禦性檢查並將比對結果記錄於 `mdx_step_matched`；CUDA OOM 時回報更明確的友善退回提示。
  - `app.py`：`read_status()` 與 `write_status()` 加入針對 `PermissionError` / `OSError` / 短暫 `JSONDecodeError` 的重試與容錯，避免高頻輪詢噴發 HTTP 500。
  - `app.py`：`GET /api/jobs` 加入單筆 `job.json` 損毀隔離保護，不因單一異常資料夾導致整份「最近製作」列表癱瘓；`GET /api/jobs/{id}` 誤查上傳來源目錄時回傳 `404` 而非未捕獲例外。
  - `app.py`：`POST /api/upload` 在空檔（400）、超限（413）或寫入中斷時自動清除孤兒資料夾。
  - `app.py`：`POST /api/jobs/{id}/retry` 重試前在鎖內安全清理殘留的 `stems/`、`instruments/`、`stem_exports/` 與 `*.tmp` 暫存。
  - `instrument_pitch.py`：`樂器分軌.zip` 原子取代加入重試保護。

### Verified
- 新增 `tests/verify_v131_stress.py`，於 RTX 5060 Ti 完成 180 秒立體聲長歌 6～10 Hz 併發輪詢壓測（`Inst HQ 3`、`Inst HQ 3 + SCNet XL IHF` 四軌 ZIP、`KARA 2`、取消／重試），全數全程 CUDA 通過、零 HTTP 500、零 CPU fallback。

---

## [1.3.0] — 2026-09-22（樂器四軌瀏覽與 ZIP 下載）

### Added
- 開啟實驗性「樂器分軌轉調」後，工作結果頁展開 **鼓（原調）／貝斯／其他樂器／殘留人聲** 四軌獨立試聽面板，支援單軌播放、拖曳 seek、單軌 32-bit float WAV 下載及一鍵打包四軌 ZIP（`樂器分軌.zip`）。
- 0 半音亦支援產出四軌分軌並略過 Rubber Band R3 轉調。
- 主試聽區與四軌播放器互斥播放，並以 generation token 防止 metadata 載入競態。

---

## [1.2.1] — 2026-09-20（對齊 UVR Classic MDX Segment 512 / UVR Default）

### Changed
- 第一階段 UVR MDX-Net 統一調整為 **Segment 512 / UVR Default**（`hop_length=1024`、`batch_size=1`、`enable_denoise=False`）。
- 使用 Python `fractions.Fraction(n_fft, chunk_size)` 精確對齊 UVR 官方整數步長（KARA 2：`5/511` / 518,144 samples；Inst HQ 3：`6/511` / 517,120 samples），消除浮點四捨五入誤差。
- 狀態檔補記實際推論裝置、精度與觀察步長（`mdx_observed_step_samples`、`mdx_inference_device`、`mdx_inference_frames`）。

---

## [1.2.0] — 2026-09-16（實驗性樂器分軌轉調與 A/B 試聽）

### Added
- 新增實驗性開關 **樂器分軌轉調**：先由 UVR MDX-Net 取得伴奏，再由 **SCNet XL IHF** 拆出四軌；**鼓軌保持原調**，其餘樂器各自經 Rubber Band R3 保速轉調並將重建殘差併入 `other` 無損混回。
- 介面新增 **A（整首直接轉調）／B（分軌鼓原調轉調）** 無縫切換試聽（保留播放進度，共用峰值保護增益），匯出按鈕自動對應目前 A/B 版本。
- 完整模型評估與取捨紀錄收錄於 [`docs/MODEL-SELECTION.md`](docs/MODEL-SELECTION.md)。

---

## [1.1.0] — 2026-09-16（NVIDIA CUDA GPU 加速與可攜版）

### Added
- 導入 PyTorch CUDA 12.8 + ONNX Runtime GPU 加速管線，啟動時快速偵測硬體、實際推論時驗證執行裝置；GPU 不可用或失敗時自動退回 CPU。
- 64 秒音訊實測：`Inst HQ 3` 分離由 CPU 24.8s 縮短至 GPU 4.8s（約 5.19x），`KARA 2` 由 15.8s 縮短至 4.1s（約 3.85x）；CPU/GPU 相對 RMS 差異低於 0.01%。
- Windows 服務改採 `SelectorEventLoop`，修正冷啟動健康檢查斷線造成 Proactor 卡住問題。

---

## [1.0.0] — 2026-09-15（MVP 發行：一站式本機伴奏與保速轉調）

### Added
- 本機 `127.0.0.1` Web 工作室介面（FastAPI + 原生 HTML/CSS/JS，零外部前端 CDN 與追蹤腳本），含 `x-aria-token` CSRF 保護與單一可取消音訊 worker。
- 支援本機音檔（最高 500 MB / 30 分鐘）與免費公開單曲網址（YouTube / bilibili / 網易雲）匯入，並提供「只下載原曲（不重編碼）」與本機快取重用。
- 整合 UVR MDX-Net 雙模型（`Inst HQ 3`、`KARA 2`）、Rubber Band 4.0 R3（`--fine`）±12 半音保速轉調、24-bit WAV / FLAC / 320k MP3 匯出與波形同步試聽。
