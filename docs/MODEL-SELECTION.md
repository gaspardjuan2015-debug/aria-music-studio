# 樂器分離模型選型評估（Model Selection）

> 評估日期：2026-09-16｜目標場景：UVR MDX-Net 取得伴奏後，將伴奏進一步拆成四軌，使**鼓保持原調**，其餘樂器各自以 Rubber Band R3 保速轉調後無損混回。

## 最終拍板：SCNet XL IHF（四軌）

「樂器分軌轉調」在產品介面中設為**實驗開關（預設關閉）**，並保留同一次 UVR 分離結果的 **A（整首直接轉調）／B（分軌鼓原調轉調）即時切換試聽**，讓使用者依歌曲聽感自行決定匯出版本，不強迫宣稱分軌必然優於整首。

### 候選模型公開指標與產品取捨

| 候選模型 | Multisong 公開 SDR（dB）：鼓 / 貝斯 / Other | 權重大小與產品取捨 |
|---|---|---|
| **SCNet XL IHF（採用）** | **11.58 / 11.94 / 6.48** | 鼓與 Other 指標領先，貝斯與 FT 持平；單一 checkpoint 約 214 MB，MIT 授權清晰、RTX 5060 Ti VRAM 可控（~2.1 GB），作為最終預設。 |
| SCNet XL | 11.49 / 11.87 / 6.19 | IHF 在本流程最關鍵的鼓與 Other 指標表現較佳。 |
| 四軌 BS RoFormer | 11.29 / 11.08 / 5.96 | 鼓與 Other 均低於 SCNet XL IHF，未列入進一步整合。 |
| HTDemucs FT（四 target） | 11.13 / 11.96 / 5.85 | 需載入四份 checkpoint（共約 337 MB），已通過 GPU 驗證並作為對照基準，但綜合指標與體積不如 SCNet XL IHF。 |
| HTDemucs | 10.88 / 11.76 / 5.74 | 單模型體積較小，但分離指標明顯落後。 |
| HTDemucs 六軌 | 10.22 / 11.22 / 未提供 | 官方文件明確指出 piano 軌存在串音與瑕疵，不因「軌數多」犧牲穩定度。 |

> **評估邊界聲明**：上表為模型作者公開之含人聲混音評測數據（SCNet XL IHF Multisong 平均 9.92 dB、MUSDB 平均 10.08 dB），非本專案重跑全資料集之結果；套用於 UVR 去人聲後伴奏屬於合理推論。SDR 差距無法保證所有曲風在轉調混回後聽感均較佳，且若鼓軌殘留旋律串音，該串音亦會維持原調。

---

## 工程實作與顯存／精度紀律

1. **可重現性與安全性**：
   - 官方 `v1.0.15` 權重（214,063,778 bytes），執行前校驗完整 SHA-256（`ac25975f0f5704f3d1a3c3c251505b7a0f417a22eafe82773440ee4f7e14b74f`）。
   - 使用 `torch.load(..., weights_only=True)` 與 `strict=True` 載入，避免反序列化風險。
   - 推論模組固定取自 upstream commit `050cae7345f4ac1e1e27e066c2c5cdc0a2cdb679`，未修改原始碼，隨附完整 MIT 授權於 `vendor_scnet/`。
2. **顯存控制與重建無損**：
   - 採官方 11 秒視窗、`num_overlap=4`（75% 重疊）、反射邊界填充與 10% 淡入淡出窗；`batch_size=1`、FP32 精度。
   - 完整音軌重疊緩衝置於 CPU，僅單一視窗進入 GPU；實測 RTX 5060 Ti 16 GB 處理 180 秒立體聲歌曲之 PyTorch 峰值配置僅 **2,121.5 MB**。
   - 計算並保存模型重建殘差（`residual = original - sum(4 stems)`），併入 `other` 軌一同轉調，確保 4 軌相加與 B 版混音之浮點誤差趨近於 0（< 2e-7），且 A/B 版共用同一峰值衰減增益，不對單軌各自正規化。

---

## 參考來源

1. [ZFTurbo/Music-Source-Separation-Training — Pretrained Models](https://github.com/ZFTurbo/Music-Source-Separation-Training/blob/main/docs/pretrained_models.md)
2. [SCNet XL IHF v1.0.15 Official Release](https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/tag/v1.0.15)
3. [starrytong/SCNet（原專案與 MIT 授權）](https://github.com/starrytong/SCNet)
4. [facebookresearch/demucs（HTDemucs / 六軌限制說明）](https://github.com/facebookresearch/demucs)
