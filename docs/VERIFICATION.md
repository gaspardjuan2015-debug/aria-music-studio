# Aria Studio 實測與驗證紀錄（Verification Log）

> 所有測試均於本機 Windows（NVIDIA GeForce RTX 5060 Ti 16 GB）真實執行 UVR MDX-Net、SCNet XL IHF 與 Rubber Band R3，不使用模擬輸出。測試音訊為程式合成多頻段訊號或 Creative Commons 授權之 Blender 官方素材。

---

## v1.3.1 — 穩定性修復與 180 秒長歌高頻併發壓測（2026-12-14）

### 問題根因回溯
從本機可攜版實際長歌工作紀錄（337 秒與 267 秒歌曲）中證實：先前 `KARA 2` 在完整歌曲處理期間異常退回 CPU（耗時由 ~30 秒暴增至 280 秒），並非顯卡 OOM 或模型錯誤，而是 Windows NTFS 上 `worker.py` 高頻覆寫 `status.tmp -> status.json` 與前端每秒輪詢 `app.py` `read_status()` 撞鎖，觸發 `PermissionError: [WinError 5] 存取被拒`，進而被外層 `except Exception` 誤判為 GPU 失敗。

### v1.3.1 壓測環境與結果（`tests/verify_v131_stress.py`）
- **硬體／環境**：NVIDIA GeForce RTX 5060 Ti 16 GB、PyTorch 2.11.0+cu128、CUDA 12.8、ONNX Runtime 1.26.0
- **測試策略**：使用 180 秒（3 分鐘）立體聲多頻段合成音訊（涵蓋 15+ 個 Segment 512 切片），在 GPU 推論全程以雙執行緒施加 **6～10 Hz 高頻併發 HTTP 輪詢**（高於實際瀏覽器 1 Hz 輪詢頻率 6～10 倍），驗證零 `WinError 5`、零 `HTTP 500`、零誤降 CPU。

| 測試項目 | 條件 | GPU 分離耗時 | 總耗時（含轉調匯出） | 併發輪詢次數 / HTTP 500 | 結果 |
|---|---|---:|---:|---:|---|
| API 邊界：空檔上傳清理 | 0 byte 上傳 → HTTP 400 | — | — | — | ✅ 通過（無殘留孤兒目錄） |
| API 邊界：壞檔隔離 | `data/` 內含損壞 `job.json` | — | — | — | ✅ 通過（`GET /api/jobs` 回 200） |
| API 邊界：source_id 誤查 | 以 `source_id` 查 `/api/jobs/{id}` | — | — | — | ✅ 通過（回 404 非 500） |
| **`Inst HQ 3` 180s 長歌（WAV）** | +2 半音、8 Hz 輪詢 | **23.24 s** | 115.89 s | 858 + 332 / **0** | ✅ 全程 CUDA、無 fallback |
| **`Inst HQ 3` 180s 長歌（MP3）** | -2 半音、6 Hz 輪詢 | **28.03 s** | 91.11 s | 521 / **0** | ✅ 全程 CUDA、無 fallback |
| **`Inst HQ 3 + SCNet XL IHF` 180s** | -2 半音 FLAC + 四軌 ZIP | MDX **25.91 s** / SCNet **74.11 s**（峰值 VRAM **2,121.5 MB**） | 240.98 s | 1,366 / **0** | ✅ 全程 CUDA、4 軌 ZIP 完整、鼓原調 |
| **`KARA 2` 180s 長歌（WAV）** | -2 半音、10 Hz 輪詢 | **11.44 s** | 50.46 s | 446 + 139 / **0** | ✅ 全程 CUDA、無 fallback |
| 取消與重試暫存清理 | 取消後植入舊暫存再重試 | **3.51 s**（12s 樣本） | — | — | ✅ 舊 `stems/`、`instruments/` 已清空並完成 |

- 完整自動化測試報告：[`tests/v131-stress-verification.json`](../tests/v131-stress-verification.json)

---

## v1.3.0 — 樂器四軌瀏覽與 ZIP 匯出驗證（2026-09-22）

- **真實 GPU / HTTP**：8 秒原創樣本，KARA 2 +2 實驗、0 實驗、-2 direct 全部成功；Segment 512 / CUDA 維持。
- **無損重建精度**：四軌 32-bit float WAV（44,100 Hz、352,800 stereo frames、finite）；+2 與 0 半音之四軌相加與 B 版最大誤差皆為 0；鼓軌與原鼓乘共同增益一致。
- **ZIP 與串流邊界**：ZIP 僅含 4 檔且採 UTF-8 檔名，內容與單軌下載逐 byte 一致；HTTP Range `206` 與超界 `416` 正確；歷史缺標記、缺檔、未完成狀態、非法路徑與 `source-only` 資料夾均正確拒絕不當下載。
- **合成相消測試（`gain < 1`）**：單軌峰值 1.998 保留浮點動態餘裕，合成 B 版誤差為 0；0 半音略過 R3 呼叫。
- **前端互動**：驗證四軌播放／seek／暫停、分軌與主試聽互斥、390 px 行動裝置寬度無水平溢出，以及 metadata 載入中切換續播的競態撤銷測試通過。

---

## v1.2.1 — 對齊 UVR MDX Segment 512 / UVR Default（2026-09-20）

第一階段 classic MDX-Net 調整為 **Segment 512 / UVR Default**（`batch=1`、`hop=1024`、`denoise=False`）。演算法對齊 [官方固定版本 separate.py](https://github.com/Anjok07/ultimatevocalremovergui/blob/b20ab2508066b0372631a1b3b5d6b0e04b45d7eb/separate.py#L535)：`chunk_size = 1024 * (512 - 1) = 523264`，`step = chunk_size - n_fft`，並以 Python `Fraction(n_fft, chunk_size)` 避免浮點四捨五入誤差：

| 模型 | `n_fft` | 精確重疊比例 | 約略百分比 | `step`（samples） |
|---|---:|---:|---:|---:|
| KARA 2 | 5,120 | 5 / 511 | 0.9785% | 518,144 |
| Inst HQ 3 | 6,144 | 6 / 511 | 1.1742% | 517,120 |

- 因兩模型原生 `dim_t=256`，指定 `segment_size=512` 時會由 `audio-separator` 轉換為 PyTorch 模型於 `cuda:0` 執行（`mdx_inference_device = cuda:0`、`mdx_inference_frames = 512`）。

---

## v1.2.0 — 實驗性樂器分軌轉調驗證（2026-09-16）

- 經由完整 HTTP 流程驗證 `UVR → SCNet XL IHF → Rubber Band R3 → 混回`，涵蓋 WAV、0 半音 FLAC、傳統直接轉調 MP3 與 KARA 2 取消／重試。
- 鼓軌輸入與輸出位元組一致；重建殘差併入 `other` 後重建數值誤差 < 2e-7；A/B 切換保留播放時間點（3.2 秒位置），匯出按鈕正確對應當前 A/B 選擇。

---

## v1.1.0 — GPU 加速對比與可攜包驗證（2026-09-16）

### 64 秒合成音訊 GPU vs CPU 基準比較（RTX 5060 Ti 16 GB，FP32，關閉 TF32，+2 半音 R3）

| 模型／裝置 | 分離耗時（秒） | 總耗時（含載入／轉調／匯出） | 備註 |
|---|---:|---:|---|
| Inst HQ 3 · CPU | 24.802 | 38.4 | 基準 |
| Inst HQ 3 · GPU（首次冷啟動） | 44.805 | 55.8 | 含首次 CUDA 快取建立 |
| **Inst HQ 3 · GPU（初始化後）** | **4.777** | **15.8** | **分離約 5.19x 加速** |
| KARA 2 · CPU | 15.832 | 26.0 | 基準 |
| **KARA 2 · GPU** | **4.108** | **15.1** | **分離約 3.85x 加速** |

- **數值一致性**：CPU 與 GPU 伴奏之相對 RMS 差異分別約 0.00634%（Inst HQ 3）與 0.00321%（KARA 2），64 秒輸出精確為 2,822,400 frames。
- **隔離環境與退回機制驗證**：於本機獨立隔離路徑（`<local-isolated-test-dir>/Aria Studio GPU Portable`）解壓可攜包，核對 26,146 個清單檔案 SHA-256；設定 `CUDA_VISIBLE_DEVICES=-1` 模擬無 GPU 環境時，能正確偵測並自動退回 CPU 完成工作。

---

## v1.0.0 — 核心音訊與網址來源驗證（2026-09-15）

- **純音頻率驗證（Rubber Band 4.0 R3）**：
  - 440 Hz 純音降 2 半音 → 實測主頻約 392 Hz（理論值 391.995 Hz）。
  - 440 Hz 純音升 2 半音 → 實測主頻約 494 Hz（理論值 493.883 Hz）。
- **公開授權網路音訊端到端測試**：
  - *Big Buck Bunny 60fps 4K*（634.578 秒，WEBM）：原曲下載保留原始音訊位元組，來源與匯出檔 SHA-256 完全一致；自製 MP4 移除影片畫面改封裝 M4A 驗證 AAC 位元流雜湊相同（無重新編碼）。
  - *Big Buck Bunny*（596.474 秒，26,304,512 frames）：下載 → Inst HQ 3 分離 → R3 降 2 半音 → 24-bit WAV 匯出全流程成功，輸出幀數與原曲完全一致。
- **安全性與介面邊界**：
  - 服務僅監聽 `127.0.0.1`；無 `x-aria-token` 之寫入請求回傳 `403`；非支援網域回傳 `400`；超出 ±12 半音回傳 `422`。
  - 桌面、600 px 與 375 px 窄視窗皆無橫向溢出，支援「減少動態效果」偏好。

---

## 測試範圍與尚未宣稱的能力

- 隔離驗證皆於同一台 Windows 電腦以獨立目錄／環境變數／代理封鎖完成，尚未在第二台全新 Windows 主機或乾淨虛擬機測試。
- 音訊分離為機器學習估算，實際聽感與殘留和聲仍高度取決於歌曲混音特性；尚未進行大規模真人盲聽評測。
- 免費公開網址下載仍受第三方平台地區限制、下架與反機器人策略影響。
