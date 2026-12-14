# Windows 免安裝版重建

## GPU 版 1.1

開發環境以 `Setup-GPU.ps1` 安裝獨立 `.venv-gpu`，固定 PyTorch 2.11.0 + CUDA 12.8、torchvision 0.26.0、ONNX Runtime GPU 1.26.0，詳見 `requirements-gpu-lock.txt`。
`patch_gpu_dependencies.py` 修正 audio-separator 0.47.0 對合法 ONNX provider tuple 的錯誤警告，不更動模型推論。
重建命令：`.venv-gpu\Scripts\python.exe packaging\build_portable.py --gpu`。
輸出 `release/AriaStudio-1.1-Windows-x64-GPU-Portable.zip`，保留舊 CPU ZIP。
執行 `hardware.py` 可驗證 CUDA 核心與實際 ONNX CUDA session，並回報 CPU fallback 原因。
首次 GPU 計算可能花時間初始化，快取保留在 `runtime-cache/cuda`；不需外部 CUDA Toolkit，仍需要相容的 NVIDIA 驅動程式。

在原開發專案執行 `.venv\Scripts\python.exe packaging\build_portable.py`。

建置端需要原專案已安裝的相依套件、完整 Python 3.12 x64 base runtime、Node.exe、Windows 內建 .NET Framework 4 C# 編譯器。
Node 可由 `ARIA_BUILD_NODE` 指定絕對路徑；未指定時從建置端 PATH 找出。建置結果不沿用該絕對路徑。
首次建置下載 Node 授權、UVR README 與 FFmpeg COPYING；後續使用 `vendor-licenses` 快取。

輸出：`release/AriaStudio-1.0-Windows-x64-Portable.zip`。
建置程式只清理自己固定的 `release/Aria Studio Portable` 暫存目錄；不動原專案音訊或歷史。
檔案清單與 SHA-256 在包內 `portable-manifest.json`；ZIP 雜湊及大小在 `release/build-result.json`。

## 搬移驗證

先把最終 ZIP 解壓到不同、包含中文及空白的可寫入路徑。
使用解壓包的 `runtime/python.exe -I` 執行本目錄 `verify_portable.py`，三個參數依序為：

1. 解壓後 `Aria Studio Portable` 的完整路徑。
2. 原專案 `tests/Aria_原創測試曲.wav` 的完整路徑。
3. 要寫入的驗證 JSON 完整路徑（放包外）。

測試會驗證初始檔案雜湊／空白歷史、EXE 啟動與停止、獨立連接埠、重複啟動、被封鎖代理環境的兩個模型、WAV/FLAC/MP3、取消重試及 YouTube 公開授權原曲下載。
測試資料只進入解壓驗證副本，不能重新壓回發行 ZIP。
這是本機搬移與受限程序環境驗證，不等於第二台乾淨 Windows 電腦／虛擬機測試。
