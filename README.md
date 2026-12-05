# 神經前沿週報｜全自動 YouTube 週報影片系統

對標《言選週報》深色編輯台動態圖卡風格，每週自動彙整全球與台灣神經科學重大新聞、高影響力期刊與《神經前沿每日文獻雷達》，產出 8–12 分鐘 1080p 繁中影片、3 款金框封面、`.srt` 字幕與完整可追溯 `EVIDENCE_REGISTRY` / `CREDITS`，並自動上傳 YouTube 為 **不公開（Unlisted）草稿**。

## 管線架構

1. `scripts/01_collect_sources.py`：收集神經前沿每日文獻雷達 + PubMed 頂刊（含 Europe PMC OA 檢測）+ 全球/台灣官方與權威新聞 RSS。
2. `scripts/02_plan_episode.py`：產出 5 章節分鏡與 2,200–2,700 字繁中逐字稿（`episode_plan.json` / `narration.json`）。
3. `scripts/02b_fact_audit.py`：強制查核來源 ID、統計數字、因果語氣與藥事法 §67/§70 廣告紅線。
4. `scripts/03_capture_assets.py`：Wikimedia 開放授權肖像 + Playwright 網站實拍 + PyMuPDF 288 DPI OA 全文截圖與座標定位 + 訂閱 QR Code。
5. `scripts/04_render_video.py`：Edge-TTS（`zh-TW-YunJheNeural`）配音 + Playwright 分段關鍵幀渲染 + FFmpeg 1080p30 合成（`loudnorm -16 LUFS`）+ QA 接觸表。
6. `scripts/04b_make_thumbnails.py`：產出 3 款 2560×1440 金框封面與 170px 手機縮圖預覽。
7. `scripts/05_upload_youtube.py`：以 YouTube Data API v3 上傳為 `unlisted` 草稿。

## 本機執行

```powershell
py -3 -X utf8 D:\secondbrain\Codex\neuro-weekly-video\scripts\run_weekly.py --skip-upload
```
