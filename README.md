# 神經前沿週報｜全自動 YouTube 週報影片系統

對標《言選週報》深色編輯台動態圖卡風格，每週自動彙整全球與台灣神經科學重大新聞、高影響力期刊與《神經前沿每日文獻雷達》，產出 8–12 分鐘 1080p 繁中影片、3 款金框封面、`.srt` 字幕與完整可追溯 `EVIDENCE_REGISTRY` / `CREDITS`，先供本人審閱，**不自動上傳 YouTube（包含 Unlisted）**。

## 管線架構

1. `scripts/01_collect_sources.py`：收集神經前沿每日文獻雷達 + PubMed 頂刊（含 Europe PMC OA 檢測）+ 全球/台灣官方與權威新聞 RSS。
2. `scripts/02_plan_episode.py`：產出 5 章節分鏡與 2,200–2,700 字繁中逐字稿（`episode_plan.json` / `narration.json`）。
3. `scripts/02b_fact_audit.py`：強制查核來源 ID、統計數字、因果語氣與藥事法 §67/§70 廣告紅線。
4. `scripts/03_capture_assets.py`：Wikimedia 開放授權肖像 + Playwright 網站實拍 + PyMuPDF 288 DPI OA 全文截圖與座標定位 + 訂閱 QR Code。
5. `scripts/04_render_video.py`：Edge-TTS（`zh-TW-YunJheNeural`）配音 + Playwright 分段關鍵幀渲染 + FFmpeg 1080p30 合成（`loudnorm -16 LUFS`）+ QA 接觸表。
6. `scripts/04b_make_thumbnails.py`：產出 3 款 2560×1440 金框封面與 170px 手機縮圖預覽。
7. `scripts/05_upload_youtube.py`：獨立人工上傳。以 `--dry-run` 查成片版本碼，需取得本人對該版的核准，再以 `--approved-sha256` 放行；成片、字幕、文案、封面或可見性有變即失效。合成內容標記固定開啟。

## 本機執行

```powershell
py -3 -X utf8 D:\secondbrain\Codex\neuro-weekly-video\scripts\run_weekly.py --preview-dir <週五預告產物解壓目錄>
```

## 週五預告、週六審閱、核准才上傳

- 週五預告依原排程寄送。週六只接受本週週五成功排程的資料；長片沿用該大綱，Shorts 預設採候選 #1，手動重製才可選 #2 或 #3，且必須保留該候選的標題與來源。
- 公開 GitHub 不留未核准的明文成片。若要在公開 repo 使用雲端算圖，先在 Actions Variables 設定審閱者的 age **公鑰** `VIDEO_REVIEW_AGE_RECIPIENT`，解密私鑰由本人保管；未設定就不產生雲端成片。也可下載週五預告產物在本機算圖。私人 repo 的成果依其成員存取權限保存。
- 週六排程沒有 YouTube 憑證。人工審閱時，將成片、字幕、文案及封面（長片）一併交給本人；記錄下列 dry run 所列版本碼。收到該版核准後，才用同一組檔案與可見性把 `--dry-run` 改成 `--approved-sha256 <已核准版本碼>`。不要用重算的版本碼代替已核准的版本碼。

```bash
python scripts/05_upload_youtube.py --mp4 <成片.mp4> --srt <字幕.srt> --yt-doc <文案.md> --thumb <封面.jpg> --privacy unlisted --dry-run
```

Shorts 不使用封面參數，改加 `--is-short`。

### Windows 內建加密審閱（不需安裝 age）

公開 repo 可使用 `.github/video-review-recipient.cer.b64`，內含 **Windows 公開憑證的 Base64 DER**，不可放 PFX、私鑰或憑證庫匯出檔。若要讓另一台電腦可解密，需事先另行安排憑證；本機不可匯出的私鑰不會隨公開憑證移轉。未上架公鑰或公開憑證前不算圖、不分享成片。

在 GitHub Actions 的當期 run 下載 `weekly-windows-encrypted-review` 並解壓外層 ZIP。以當期 run summary 所列的 SHA256 先核對，再由保有私鑰的同一個 Windows 帳號解密。若工作環境限制 PowerShell 腳本檔，請依原有政策處理，不要更改執行原則。
