# Changelog

本文件記錄 **Aria Studio** 自 v1.0.0 至 v1.3.2 的功能演進、工程架構調整與問題修復。詳細自動化與實機驗證紀錄請見 [`docs/VERIFICATION.md`](docs/VERIFICATION.md)。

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
