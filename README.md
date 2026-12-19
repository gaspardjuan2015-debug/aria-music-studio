# Aria Studio — 本機 GPU 練唱伴奏與樂器分軌轉調工作室（v1.3.2）

> **讓音樂，適合你的聲音。**  
> 一套完全運行於使用者本機（`127.0.0.1`）的個人練唱伴奏與音源工具：支援**貼上公開網址直接下載原曲（不去人聲、保留原始位元流）**，並整合 **UVR MDX-Net 人聲分離**、**SCNet XL IHF 四軌樂器分離（鼓保持原調）** 與 **Rubber Band 4.0 R3 高品質保速轉調**，從匯入、分離、A/B 盲聽比較到匯出四軌一次完成。

---

## 角色定位與開發模式

本專案由我以 **AI-Assisted Product Owner / Junior PM** 角色從 0 到 1 主導規劃與交付：

- **由我主導**：使用場景與痛點定義、產品規格與範圍控管（詳見 [`docs/PRD.md`](docs/PRD.md)，MVP → GPU → 分軌實驗 → 穩定性與邊界防禦迭代）、UI/UX 互動流程設計、AI 模型選型與技術取捨拍板（公開 SDR 數據與 VRAM／授權評估）、UAT 驗收測試、實機故障日誌根因排查與版本演進決策。
- **AI 協作落地**：結合 AI Coding 工具進行 FastAPI 後端、音訊推論管線、前端介面與自動化壓測腳本的快速實作與重構。

---

## 產品介面預覽

### 1. 主工作區：本機 GPU 偵測、模型切換與 ±12 半音保速設定
![Aria Studio 主工作區與 RTX 5060 Ti 引擎狀態](screenshots/10-gpu-workspace.png)

### 2. 實驗性「樂器分軌轉調」開關（鼓軌保留原調）
![SCNet XL IHF 樂器分軌轉調開關](screenshots/11-scnet-switch.png)

### 3. A/B 波形同步試聽（整首轉調 vs 分軌鼓原調）與單鍵匯出
![A/B 波形同步試聽與匯出結果](screenshots/12-scnet-ab.png)

### 4. 直接下載原曲模式（不去人聲、保留原始音訊位元流與波形試聽）
![直接下載原曲與本機波形試聽](screenshots/06-original-player.png)

---

## 解決的真實痛點（Before / After）

| 練唱備料痛點 | 過去的做法（Before） | Aria Studio（After） |
|---|---|---|
| **工具碎片化** | 需在下載工具 → UVR5 → DAW／Audacity（掛載變調外掛）之間來回轉檔，一首歌耗時 10～15 分鐘。 | 單一瀏覽器介面串接「匯入 → 分離 → 保速轉調 → 試聽 → 匯出」，全程一鍵完成。 |
| **只想單純抓原曲練唱或留存** | 免費線上轉檔網站充滿彈窗廣告，且常強制二次轉成低碼率 MP3 破壞音質。 | 內建**「只下載原曲」模式**：貼上公開網址即可**跳過去人聲與轉調**，直接保留原始位元流無損下載與試聽，後續想再做伴奏也能自動複用本機快取。 |
| **線上工具限制多** | 免費網頁伴奏網站充斥廣告、限制時長與音質（多為低碼率 MP3），且需上傳音訊至外部伺服器。 | **100% 本機推論與處理**（僅監聽 `127.0.0.1`），無上傳隱私疑慮，最高支援 24-bit WAV / 無損 FLAC。 |
| **整首轉調導致鼓聲悶濁** | 傳統升降 ±2 以上半音時，底鼓與鈸跟著變調，產生明顯「電子音／悶罐感」。 | 提供實驗性 **SCNet XL IHF 四軌分軌轉調**：**鼓軌維持原調**、貝斯／其他樂器各自 R3 轉調並併入重建殘差無損混回，且支援同進度 A/B 切換試聽。 |
| **長歌處理誤降 CPU（v1.3.1 根因修復）** | Windows NTFS 檔案鎖死（`WinError 5`）在高頻進度寫入時被誤判為 GPU 失敗，3 分鐘歌曲從 11 秒退化為 280 秒。 | 導入獨立暫存檔 + 指數退避重試與非致命進度保護；180 秒長歌在 10 Hz 高頻併發輪詢下零錯誤、全程維持 GPU。 |

---

## 系統架構與音訊管線

```mermaid
flowchart LR
    A["輸入來源<br/>本機音檔 / 公開單曲網址"] -->|"只下載原曲（不去人聲）"| B0["跳過分離與轉調<br/>保留原始位元流直接試聽與下載"]
    A -->|"製作伴奏"| B["FFmpeg 標準化<br/>44.1 kHz 立體聲 32-bit Float"]
    B --> C["Stage 1: UVR MDX-Net GPU<br/>Inst HQ 3 或 KARA 2<br/>Segment 512 / UVR Default"]
    C --> D1["A 版：整首 Rubber Band R3<br/>--fine 保速升降調"]
    C -->|"開啟實驗分軌"| E["Stage 2: SCNet XL IHF GPU<br/>四軌分離 11s 窗 / 75% 重疊"]
    E --> E1["鼓軌：維持原調 0st"]
    E --> E2["貝斯 / 其他+殘差 / 殘留人聲<br/>各自 Rubber Band R3 轉調"]
    E1 --> F["B 版無損混回 + 四軌 32-bit WAV / ZIP"]
    E2 --> F
    D1 --> G["共用峰值保護增益<br/>A/B 同步試聽與 WAV/FLAC/MP3 匯出"]
    F --> G
```

---

## 模型選型與關鍵產品取捨摘要

### 1. 第一階段伴奏分離（UVR MDX-Net）
- 提供 **`Inst HQ 3`（預設）** 與 **`KARA 2`** 兩組已驗證模型，均採 **Segment 512 / UVR Default**，以 `Fraction(n_fft, chunk_size)` 精確對齊 UVR 官方整數步長（避免浮點誤差）。
- 未將尚未完成本機穩定性與顯存驗證的 RoFormer / VR 模型強行塞入選單，優先確保可用性與結果可重現。

### 2. 第二階段樂器分軌（為何拍板 `SCNet XL IHF` 而非 `HTDemucs 六軌`？）

| 候選模型 | Multisong 公開 SDR（鼓 / 貝斯 / Other） | 產品與工程取捨結論 |
|---|---|---|
| **SCNet XL IHF（採用）** | **11.58 / 11.94 / 6.48 dB** | 鼓與 Other 指標領先、單檔約 214 MB、MIT 授權清晰、RTX 5060 Ti 峰值 VRAM 僅 ~2.1 GB。 |
| HTDemucs FT（四 target） | 11.13 / 11.96 / 5.85 dB | 需載入四個 checkpoint（~337 MB），已實測作為基準對照，但綜合指標與體積不如 SCNet XL IHF。 |
| HTDemucs 六軌 | 10.22 / 11.22 / — | 官方明載 piano 軌串音與瑕疵偏高，不因「軌數多」犧牲聽感與穩定度。 |
| 四軌 BS RoFormer | 11.29 / 11.08 / 5.96 dB | 鼓與 Other 指標均低於 SCNet XL IHF，未列入整合。 |

> 完整評估細節、SHA-256 校驗與重建殘差設計請見 [`docs/MODEL-SELECTION.md`](docs/MODEL-SELECTION.md)。

---

## RTX 5060 Ti 實測效能數據

測試環境：Windows 11 / NVIDIA GeForce RTX 5060 Ti 16 GB / PyTorch 2.11.0+cu128 / CUDA 12.8 / ONNX Runtime 1.26.0 / FP32（關閉 TF32）。

### A. 64 秒合成音訊 GPU vs CPU 加速對比（v1.1 基準）

| 模型 | CPU 分離耗時 | GPU 分離耗時（暖機後） | 分離加速倍率 | CPU vs GPU 相對 RMS 誤差 |
|---|---:|---:|---:|---:|
| `Inst HQ 3` | 24.80 s | **4.78 s** | **5.19x** | 0.00634% |
| `KARA 2` | 15.83 s | **4.11 s** | **3.85x** | 0.00321% |

### B. 180 秒（3 分鐘）長歌高頻併發壓測（v1.3.1 實測）
為杜絕先前僅測 8 秒短檔漏抓的 Windows 檔案鎖競態，v1.3.1 在 180 秒立體聲完整歌曲全程施加 **6～10 Hz 雙執行緒併發 HTTP 輪詢**（高於前端實際頻率 6～10 倍）：

| 測試場景（180 秒立體聲） | GPU 分離耗時 | 峰值 VRAM（SCNet） | 總耗時（含 R3 轉調匯出） | 併發輪詢 / HTTP 500 | 備註 |
|---|---:|---:|---:|---:|---|
| `Inst HQ 3`（+2 半音 WAV） | **23.24 s** | — | 115.89 s | 1,190 / **0** | 全程 CUDA、無 fallback |
| `Inst HQ 3`（-2 半音 MP3） | **28.03 s** | — | 91.11 s | 521 / **0** | 全程 CUDA、無 fallback |
| `Inst HQ 3 + SCNet XL IHF`（-2 半音 FLAC + 四軌 ZIP） | MDX **25.91 s** + SCNet **74.11 s** | **2,121.5 MB** | 240.98 s | 1,366 / **0** | 四軌 ZIP 完整、鼓原調 |
| `KARA 2`（-2 半音 WAV） | **11.44 s** | — | 50.46 s | 585 / **0** | 修復前誤降 CPU 曾耗時 281.5 s |

> 完整自動化驗證紀錄與歷史基準見 [`docs/VERIFICATION.md`](docs/VERIFICATION.md) 與 [`tests/v131-stress-verification.json`](tests/v131-stress-verification.json)。

---

## 產品版本演進（v1.0 → v1.3.2）

| 版本 | 里程碑 | 核心產品與工程交付 |
|---|---|---|
| **v1.0.0** | MVP 落地 | 本機 `127.0.0.1` Web 工作室、UVR MDX-Net 雙模型、Rubber Band R3 保速轉調、原曲無損下載與取消／重試機制。 |
| **v1.1.0** | GPU 加速 | 導入 CUDA 12.8 / ONNX Runtime GPU（分離提速 3.85x～5.19x）、自動 CPU 退回與 Windows Selector Event Loop 修正。 |
| **v1.2.0** | 樂器分軌轉調 | 整合 SCNet XL IHF 四軌分離、鼓保持原調、重建殘差無損混回與同位置 A/B 切換試聽。 |
| **v1.2.1** | 演算法精準對齊 | 第一階段 MDX 參數對齊 UVR 官方 Segment 512 / UVR Default（`Fraction` 精確整數步長）。 |
| **v1.3.0** | 四軌試聽與匯出 | 新增鼓／貝斯／其他／殘留人聲獨立試聽面板、32-bit float 單軌與 ZIP 下載、播放競態防護。 |
| **v1.3.1** | 穩定性與併發修復 | 修復長歌 Windows `WinError 5` 鎖檔誤降 CPU、補齊壞檔隔離／空上傳清理／重試暫存清理，並通過 180 秒長歌高頻壓測。 |
| **v1.3.2** | PRD 邊界補強與 UX 升級 | 所見即所得「匯出目前試聽版本」（原曲／原調伴奏／轉調／A／B 同步）、AMD／Intel 無 CUDA 提示、缺模型導引至 GitHub、以及下載與製作前硬碟空間不足攔截（HTTP 507）。 |

> 完整逐版變更紀錄請參閱 [`CHANGELOG.md`](CHANGELOG.md)。

---

## 原始碼開發快速開始

> **開源範圍說明**：為遵守第三方授權並保持儲存庫輕量，本 GitHub Repo **僅包含原始碼與文件**，不含大型模型權重（`.onnx` / `.ckpt`）、GPL 二進位檔（FFmpeg / Rubber Band）與 CUDA runtime。

1. **複製專案並安裝 Python 環境**（建議 Python 3.12）：
   ```powershell
   git clone https://github.com/gaspardjuan2015-debug/aria-music-studio.git
   cd aria-music-studio
   ```
   - GPU 版（Windows + NVIDIA CUDA 12.8）：先執行 `.\Setup.ps1` 再執行 `.\Setup-GPU.ps1`（依 `requirements-gpu-lock.txt` 建立 `.venv-gpu`）
   - CPU 版：執行 `.\Setup.ps1`（依 `requirements-lock.txt` 建立 `.venv`）
2. **準備外部執行檔於 `bin/`**：
   - `ffmpeg.exe`（[FFmpeg](https://ffmpeg.org/)）
   - `rubberband.exe` 與 `sndfile.dll`（[Rubber Band 4.0](https://breakfastquay.com/rubberband/)）
   - 若需網址下載，系統需安裝 [Node.js](https://nodejs.org/)
3. **放置模型權重於 `models/`**：
   - `models/UVR-MDX-NET-Inst_HQ_3.onnx`
   - `models/UVR_MDXNET_KARA_2.onnx`
   - （選用，開啟樂器分軌轉調用）`models/scnet_xl_ihf/model_scnet_ep_36_sdr_10.0891.ckpt` 與 `config.yaml`（詳見 [`docs/MODEL-SELECTION.md`](docs/MODEL-SELECTION.md)）
4. **啟動本機服務**：
   ```powershell
   .\Start.ps1
   ```
   服務僅監聽 `127.0.0.1`（預設埠 `18749`），自動開啟本機瀏覽器頁面；停止服務請執行 `.\Stop.ps1`。

---

## 授權條款與個人練唱免責聲明

- **本專案原始碼授權**：採 [MIT License](LICENSE) 開源釋出。
- **第三方元件授權**：本專案串接之所有開源模型、函式庫與外部工具來源與授權條款，詳見 [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md)。
- **個人練唱與著作權聲明**：
  - Aria Studio 僅供**個人練唱、音樂練習、音訊研究與非營利學習用途**，所有分離與轉調運算皆於使用者本機執行，不提供任何公開音訊託管或分享服務。
  - 網址匯入僅接受平台公開免費頁面，**不支援**亦不提供任何繞過會員權限、登入驗證、付費牆或 DRM 加密之功能。
  - 使用者應自行確認所處理音訊之合法使用權，並遵守所在地著作權法規與各音訊平台之服務條款，請勿將產出伴奏或分軌用於未經授權之商業重製或公開散布。
