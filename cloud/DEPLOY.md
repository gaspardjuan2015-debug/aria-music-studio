# Aria Studio Cloud — `$0 / 月` 免費部署指南

本資料夾是 **Aria Studio 公開雲端體驗版**（**僅接受上傳音檔**、不抓 YouTube、支援 **RoFormer 頂規三件套＋MIT `HTDemucs_6s`**、音檔處理完立即刪除）。

> **小提醒**：RoFormer 模型權重會在首次使用時由 Modal 容器自動下載並快取到獨立的 `aria-model-cache` Volume（只快取公開權重、不存任何使用者音檔），不會塞胖映像檔。若未來要對外公開營利，建議僅開放 MIT 授權的 `HTDemucs_6s`。

架構：
- **前端（`$0 / 月`，無限流量）**：Cloudflare Pages（部署 `cloud/web/`）
- **雲端 GPU（`$0 / 月`，Starter 每月送 `$30` 額度）**：Modal Serverless GPU（`L4 / A10G / T4` 自動搶卡，部署 `cloud/modal_app.py`）

---

## ⚠️ 安全原則（必看）
- **絕對不要把 Modal Token / API Key 貼到聊天室或寫進 GitHub。**
- 所有認證都在你自己的電腦終端機透過 `modal token new` 瀏覽器登入完成。

---

## 步驟 1｜註冊 Modal 並立刻設 `$0` 硬上限
1. 前往 https://modal.com 註冊帳號（Starter 方案，`$0 / 月`，每月送 `$30` 運算額度）。
2. 綁定信用卡（防濫用驗證用）。
3. **立刻設定硬上限**：到 Workspace 設定 → **Billing / Spend Limit** → 把 **Spend Limit（實付上限）設為 `$0`**。
   - 如此一來就算 `$30` 免費額度用完，Modal 會**自動停止工作，保證不會多扣一毛錢**。

---

## 步驟 2｜在本機部署後端 GPU
打開 PowerShell：

```powershell
pip install modal
modal token new      # 會自動開瀏覽器登入，金鑰只存你本機 ~/.modal.toml
cd <你的 AriaStudio 專案資料夾>
modal deploy cloud/modal_app.py
```

*(註：首次部署會建置 Linux 容器並預快取 MIT `HTDemucs_6s` 權重，約需 2～4 分鐘。)*

部署完成後，終端機會印出一條 HTTPS 網址，例如：
```
https://你的名稱--aria-studio-cloud-web-api.modal.run
```

> **選用安全設定**：想防止陌生人狂刷免費額度，可到 Modal 後台設定環境變數 `ARIA_ACCESS_CODE=你想設的通行碼`（不設就是完全公開，但仍有預設每 IP 每日 5 首上限＋`max_containers=2`）。

---

## 步驟 3｜填入網址並免費部署到 Cloudflare Pages
1. 編輯 `cloud/web/config.js`，把你的 Modal 網址貼進去（**結尾不加斜線**）：
   ```js
   window.ARIA_CLOUD_URL = "https://你的名稱--aria-studio-cloud-web-api.modal.run";
   ```
2. 前往 https://dash.cloudflare.com → **Workers & Pages** → **Create** → **Pages** → **Upload assets**（Direct Upload）。
3. 直接把 **`cloud/web/`** 整個資料夾拖進去，按 **Deploy site**！
4. 你會立刻拿到一個免費的 `https://xxxx.pages.dev` 公開網址，直接丟給同學、樂團朋友或寫進履歷即可！

*(之後如果想鎖 CORS 來源，可在 Modal 設定 `ARIA_ALLOW_ORIGINS=https://xxxx.pages.dev`。)*

---

## 內建防爆保護一覽
- 單檔上限 **25 MB**、最長 **6 分鐘**
- 每日每 IP 上限 **5 首**
- `max_containers=2`（同時最多只開 2 台 GPU）
- `scaledown_window=30`（30 秒閒置立刻歸零，省下免費額度）
- 音檔只在 `/tmp` 暫存處理，回傳後即清空，**不寫入任何永久儲存空間**
