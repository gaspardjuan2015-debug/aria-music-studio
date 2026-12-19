# 第三方元件與授權聲明（Third-Party Notices）

Aria Studio 的核心原始碼（`app.py`、`worker.py`、`hardware.py`、`instrument_pitch.py`、`scnet_engine.py`、`web/`、`packaging/`）僅負責本機工作流程編排與使用者介面。本專案在執行時會串接以下第三方開源模型、函式庫與外部工具，原作者的授權條款各自適用。

> **開源套件邊界說明**：本公開原始碼儲存庫**不包含**任何第三方二進位執行檔（如 GPLv3 FFmpeg、GPLv2 Rubber Band、Microsoft VC++ DLL、Node.js 執行檔）、大型模型權重（`.onnx` / `.ckpt`）或 PyTorch CUDA wheels；使用者需依各專案官方來源與授權條款自行取得與配置。

---

## 一、隨附或直接參考的開源原始碼與模型

| 元件 | 授權條款 | 來源與說明 |
|---|---|---|
| **SCNet XL IHF（四軌樂器分離）** | **MIT** | 模型架構與推論切窗參考 [ZFTurbo/Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training)（固定 commit `050cae7345f4ac1e1e27e066c2c5cdc0a2cdb679`）與原論文實作 [starrytong/SCNet](https://github.com/starrytong/SCNet)。未修改之模型模組原始碼與雙方完整 MIT 授權檔保存於 [`vendor_scnet/`](vendor_scnet/)；官方發布權重為 `v1.0.15`（`model_scnet_ep_36_sdr_10.0891.ckpt`，SHA-256：`ac25975f0f5704f3d1a3c3c251505b7a0f417a22eafe82773440ee4f7e14b74f`），執行時僅載入使用者自行放置於 `models/scnet_xl_ihf/` 的權重檔。 |
| **audio-separator** | **MIT** | [nomadkaraoke/python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) — 用於驅動 UVR MDX-Net 伴奏分離流程。 |
| **UVR MDX-Net 模型（Inst HQ 3 / KARA 2）** | **MIT** | 模型與參數資料來源：[Anjok07/ultimatevocalremovergui](https://github.com/Anjok07/ultimatevocalremovergui)、[TRvlvr/model_repo](https://github.com/TRvlvr/model_repo)、[TRvlvr/application_data](https://github.com/TRvlvr/application_data)。保留原始模型檔名（`UVR-MDX-NET-Inst_HQ_3.onnx`、`UVR_MDXNET_KARA_2.onnx`），由使用者自行放置於 `models/`。感謝 UVR 與 Anjok07 等開發者。 |
| **yt-dlp / yt-dlp-ejs** | **Unlicense** | [yt-dlp/yt-dlp](https://github.com/yt-dlp/yt-dlp) — 用於取得支援平台之公開免費單曲音訊。 |
| **FastAPI / Uvicorn / Pydantic / NumPy / SciPy / SoundFile** | **MIT / BSD** | 詳見 `requirements-lock.txt`、`requirements-gpu-lock.txt` 及各套件之授權文件。 |
| **Plus Jakarta Sans（含 `ss03` Lingkar）** | **SIL OFL 1.1** | [tokotype/PlusJakartaSans](https://github.com/tokotype/PlusJakartaSans) — 隨附離線變體字型檔 `web/fonts/PlusJakartaSans-Variable.woff2`，負責西文與數字排版。 |
| **IBM Plex Sans TC（Light / Regular / Medium 子集）** | **SIL OFL 1.1** | [IBM/plex](https://github.com/IBM/plex)（`@ibm/plex-sans-tc`） — 隨附介面子集化離線字型檔 `web/fonts/IBMPlexSansTC-{300,400,500}.woff2`，負責繁體中文 UI 排版。 |
| **PyTorch / ONNX Runtime** | **BSD-3 / MIT** | [PyTorch](https://pytorch.org/)、[ONNX Runtime](https://onnxruntime.ai/)；GPU 版使用官方 PyTorch CUDA wheels（NVIDIA CUDA / cuDNN 授權依官方發行條款適用）。 |

---

## 二、外部執行期工具（需由使用者本機自行安裝／取得）

| 工具 | 授權條款 | 官方來源與用途 |
|---|---|---|
| **Rubber Band Library / CLI 4.0.0** | **GPL v2 or later** | [breakfastquay.com/rubberband](https://breakfastquay.com/rubberband/) — 使用 R3（`--fine`）引擎執行保速升降調。隨附 `libsndfile` 遵循 **LGPL**。 |
| **FFmpeg** | **GPL v3 / LGPL**（視建置配置） | [ffmpeg.org](https://ffmpeg.org/) — 負責 44.1 kHz 立體聲解碼、WAV/FLAC/MP3 匯出與原曲無損去畫面封裝。 |
| **Node.js** | **MIT** | [nodejs.org](https://nodejs.org/) — 供 `yt-dlp` 執行公開音源頁面解析腳本。 |

---

## 三、測試素材說明

- **合成測試音訊（`tests/verify_v131_stress.py` 等腳本動態生成）**：由程式合成之多頻段立體聲測試訊號（底鼓、貝斯、和弦、主旋律與 440 Hz 純音），不含任何受版權保護之商業錄音或使用者音檔。
- **公開授權網路音訊測試**：網址下載與原曲封裝驗證採用 Blender Foundation 發布、採 **Creative Commons Attribution** 授權之官方影片 *Big Buck Bunny*（[https://peach.blender.org/](https://peach.blender.org/)）。

> 如基於本專案另外打包散布包含上述第三方執行檔或模型權重的可攜套件，散布者必須完整遵守 GPL v2/v3、LGPL、MIT 與各模型及執行環境的原始碼提供義務與授權條款。
