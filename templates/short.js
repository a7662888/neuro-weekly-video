(function () {
  const B = window.SHORT_BUNDLE;
  const root = document.getElementById("short-root");
  const subPill = document.getElementById("short-sub-pill");
  const progBar = document.getElementById("short-progress-bar");
  document.getElementById("sh-date").textContent = B.episode_date.replaceAll("-", ".");

  function esc(v) {
    return String(v ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }
  function clamp01(x) { return Math.max(0, Math.min(1, x)); }

  function findSceneAt(t) {
    for (const sc of B.scenes) {
      if (t >= sc.start && t <= sc.end) return sc;
    }
    return B.scenes[B.scenes.length - 1];
  }
  function findSubtitleAt(t) {
    for (const s of B.subtitles) {
      if (t >= s.start && t <= s.end) return s.text;
    }
    return "";
  }

  function renderScene(sc, t) {
    const elapsed = Math.max(0, t - sc.start);
    const anim = clamp01(elapsed / 0.72);
    const d = sc.data || {};
    const comp = sc.component;

    progBar.style.width = `${clamp01(t / Math.max(1, B.total_dur)) * 100}%`;

    if (comp === "short_hook") {
      const op = clamp01(anim / 0.6);
      root.innerHTML = `<div class="hook-card" style="opacity:${op.toFixed(2)};transform:translateY(${((1 - op) * 18).toFixed(1)}px)">
        <p class="eyebrow">${esc(d.eyebrow || "本週神經醫學焦點")}</p>
        <h1>${esc(d.headline)}</h1>
        <div class="hook-pills">
          <div class="hook-pill">${esc(d.pill_1)}</div>
          <div class="hook-pill mint">${esc(d.pill_2)}</div>
        </div>
      </div>`;
      return;
    }

    if (comp === "short_evidence") {
      const asset = B.asset || {};
      const box = asset.box || { x_pct: 8, y_pct: 22, w_pct: 82, h_pct: 14 };
      const zoom = 1.0 + 0.04 * anim;
      const hlProg = clamp01((anim - 0.15) / 0.70);
      const imgHtml = asset.url_local ? `<img src="${esc(asset.url_local)}" alt="" />` : "";
      root.innerHTML = `<div class="ev-wrap">
        <div class="ev-stage">
          <div class="ev-canvas" style="transform:scale(${zoom.toFixed(3)})">
            ${imgHtml}
            <div class="hl-mark" style="left:${box.x_pct}%;top:${box.y_pct}%;width:${(box.w_pct * hlProg).toFixed(2)}%;height:${box.h_pct}%;opacity:${hlProg > 0.02 ? 1 : 0}"></div>
          </div>
        </div>
        <div class="ev-takeaway">
          <h2>${esc(d.headline)}</h2>
          <p>${esc(d.takeaway)}</p>
          <div class="ev-src">來源：${esc(d.source_label)}</div>
        </div>
      </div>`;
      return;
    }

    if (comp === "short_stat") {
      const bars = d.bars || [];
      const maxVal = Math.max(1, ...bars.map((b) => Math.abs(Number(b.value) || 0)));
      const grow = clamp01(anim / 0.85);
      const rows = bars.map((b) => {
        const pct = Math.max(10, (Math.abs(Number(b.value) || 0) / maxVal) * 100 * grow);
        const tone = b.tone === "mint" ? "mint" : b.tone === "coral" ? "coral" : "gold";
        return `<div class="stat-row">
          <div class="stat-top"><span class="stat-label">${esc(b.label)}</span><span class="stat-val ${tone}">${esc(b.display)}</span></div>
          <div class="stat-track"><div class="stat-fill ${tone}" style="width:${pct.toFixed(1)}%"></div></div>
        </div>`;
      }).join("");
      root.innerHTML = `<div class="stat-wrap"><p class="eyebrow">${esc(d.eyebrow || "核心實證數據")}</p><h2>${esc(d.title)}</h2>${rows}</div>`;
      return;
    }

    if (comp === "short_cta") {
      root.innerHTML = `<div class="cta-card">
        <p class="eyebrow">完整解析 ＋ 每日文獻雷達</p>
        <h2>${esc(d.title || "完整 10 分鐘週報看這支")}</h2>
        <p>${esc(d.body || "完整數據對照與可追溯文獻來源已整理於本週長片與官網電子報。")}</p>
        <div class="cta-qr-box">
          <img src="${esc(B.qr_local)}" alt="QR" />
          <div class="cta-qr-text">
            <strong>免費訂閱日報／週報</strong>
            <span>點擊說明欄完整長片連結<br>或掃碼加入神經前沿電子報</span>
          </div>
        </div>
      </div>`;
    }
  }

  window.__seek = function (t) {
    const sc = findSceneAt(t);
    renderScene(sc, t);
    const sub = findSubtitleAt(t);
    if (sub) {
      subPill.textContent = sub;
      subPill.classList.remove("is-hidden");
    } else {
      subPill.classList.add("is-hidden");
    }
  };

  window.__seek(0);
  window.__ready = true;
})();
