(function () {
  const BUNDLE = window.EPISODE_BUNDLE;
  const hudDate = document.getElementById("hud-date");
  const hudChapters = document.getElementById("hud-chapters");
  const root = document.getElementById("scene-root");
  const subPill = document.getElementById("subtitle-pill");

  hudDate.textContent = BUNDLE.episode_date.replaceAll("-", ".");
  hudChapters.innerHTML = BUNDLE.hud_chapters
    .map((c) => `<div class="hud-ch" data-ch="${c.id}">${c.label}</div>`)
    .join("");

  function esc(v) {
    return String(v ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function clamp01(x) {
    return Math.max(0, Math.min(1, x));
  }

  function findSceneAt(t) {
    const scenes = BUNDLE.scenes;
    for (let i = 0; i < scenes.length; i += 1) {
      const sc = scenes[i];
      if (t >= sc.start && t <= sc.end) return sc;
    }
    return scenes[scenes.length - 1];
  }

  function findSubtitleAt(t) {
    const subs = BUNDLE.subtitles;
    for (let i = 0; i < subs.length; i += 1) {
      if (t >= subs[i].start && t <= subs[i].end) return subs[i].text;
    }
    return "";
  }

  function renderScene(sc, t) {
    const elapsed = Math.max(0, t - sc.start);
    const anim = clamp01(elapsed / 0.78);
    const d = sc.data || {};
    const comp = sc.component;

    // Update HUD highlight
    document.querySelectorAll(".hud-ch").forEach((el) => {
      el.classList.toggle("is-active", el.dataset.ch === sc.chapter);
    });

    if (comp === "headline_ledger") {
      const rows = d.rows || [];
      const htmlRows = rows
        .map((r, idx) => {
          const threshold = idx * 0.14;
          const op = clamp01((anim - threshold) / 0.25);
          const tone = r.tone === "mint" ? "tone-mint" : r.tone === "coral" ? "tone-coral" : "tone-gold";
          return `<div class="ledger-row" style="opacity:${op.toFixed(2)};transform:translateY(${((1 - op) * 14).toFixed(1)}px)">
            <div class="ledger-left"><strong>${esc(r.left)}</strong><span>${esc(r.sub_left)}</span></div>
            <div class="ledger-right ${tone}">${esc(r.right)}</div>
          </div>`;
        })
        .join("");
      root.innerHTML = `<div class="ledger-wrap"><p class="eyebrow">${esc(d.eyebrow || "本週關鍵訊號")}</p>${htmlRows}</div>`;
      return;
    }

    if (comp === "toc_reveal") {
      const items = d.items || [];
      const list = items
        .map((it, idx) => {
          const op = clamp01((anim - idx * 0.12) / 0.25);
          return `<div class="toc-item" style="opacity:${op.toFixed(2)}">
            <span class="toc-num">${esc(it.num)}</span>
            <span>${esc(it.label)}<span class="toc-desc">${esc(it.desc || "")}</span></span>
          </div>`;
        })
        .join("");
      root.innerHTML = `<div class="toc-wrap"><div class="toc-title">${esc(d.title || "本期五大焦點")}</div>${list}</div>`;
      return;
    }

    if (comp === "portrait_spotlight") {
      const portrait = BUNDLE.assets.portraits?.[sc.id];
      const rightHtml = portrait?.path
        ? `<div class="portrait-tear"></div><img class="portrait-img" src="${esc(portrait.url_local)}" alt="" />`
        : `<div class="portrait-fallback"><strong>${esc(d.eyebrow || "焦點人物／機構")}</strong><span>${esc(d.caption || d.subtext || "")}</span></div>`;
      root.innerHTML = `<div class="portrait-layout">
        <div class="portrait-copy">
          <p class="eyebrow">${esc(d.eyebrow)}</p>
          <h1>${esc(d.headline)}</h1>
          <p>${esc(d.subtext)}</p>
        </div>
        <div class="portrait-frame">${rightHtml}</div>
      </div>`;
      return;
    }

    if (comp === "source_spotlight") {
      const asset = BUNDLE.assets.scenes?.[sc.id];
      const box = asset?.box || { x_pct: 10, y_pct: 20, w_pct: 75, h_pct: 12 };
      const zoom = 1.0 + 0.04 * anim;
      const hlProg = clamp01((anim - 0.15) / 0.70);
      const imgHtml = asset?.url_local
        ? `<img src="${esc(asset.url_local)}" alt="" />`
        : `<div style="padding:48px;color:#111;font-size:28px;">${esc(d.headline)}</div>`;
      root.innerHTML = `<div class="source-layout">
        <div class="doc-stage">
          <div class="doc-canvas" style="transform:scale(${zoom.toFixed(3)})">
            ${imgHtml}
            <div class="hl-mark" style="left:${box.x_pct}%;top:${box.y_pct}%;width:${(box.w_pct * hlProg).toFixed(2)}%;height:${box.h_pct}%;opacity:${hlProg > 0.02 ? 1 : 0}"></div>
          </div>
        </div>
        <div class="source-info">
          <p class="eyebrow">${esc(d.eyebrow || "真實來源查核")}</p>
          <h2>${esc(d.headline)}</h2>
          <div class="source-takeaway">${esc(d.takeaway)}</div>
          <div class="source-badge">來源：${esc(d.source_label)}</div>
        </div>
      </div>`;
      return;
    }

    if (comp === "bar_chart") {
      const bars = d.bars || [];
      const maxVal = Math.max(1, ...bars.map((b) => Math.abs(Number(b.value) || 0)));
      const grow = clamp01(anim / 0.85);
      const rows = bars
        .map((b) => {
          const pct = Math.max(8, (Math.abs(Number(b.value) || 0) / maxVal) * 100 * grow);
          const tone = b.tone === "mint" ? "mint" : b.tone === "coral" ? "coral" : "gold";
          return `<div class="bar-row">
            <div class="bar-label">${esc(b.label)}</div>
            <div class="bar-track"><div class="bar-fill ${tone}" style="width:${pct.toFixed(1)}%"></div></div>
            <div class="bar-val tone-${tone}">${esc(b.display)}</div>
          </div>`;
        })
        .join("");
      root.innerHTML = `<div class="chart-wrap">
        <div class="chart-head"><h2>${esc(d.title)}</h2><p>${esc(d.subtitle || "")}</p></div>
        ${rows}
      </div>`;
      return;
    }

    if (comp === "term_explainer") {
      root.innerHTML = `<div class="term-wrap">
        <div class="term-card">
          <p class="eyebrow">名詞白話翻譯</p>
          <h2>${esc(d.term)}</h2>
          <p class="term-plain">${esc(d.plain_zh)}</p>
          <p class="term-ex">${esc(d.example || "")}</p>
        </div>
      </div>`;
      return;
    }

    if (comp === "big_statement") {
      root.innerHTML = `<div class="stmt-wrap">
        <p class="eyebrow">${esc(d.kicker || "本週重點")}</p>
        <h1>${esc(d.statement)}</h1>
        ${d.subtext ? `<p class="stmt-sub">${esc(d.subtext)}</p>` : ""}
      </div>`;
      return;
    }

    if (comp === "newsletter_cta") {
      const bullets = (d.bullets || []).map((b) => `<li>${esc(b)}</li>`).join("");
      root.innerHTML = `<div class="cta-layout">
        <div class="cta-screen"><img src="${esc(BUNDLE.assets.radar_site_local)}" alt="" /></div>
        <div class="cta-right">
          <p class="eyebrow">神經前沿｜每日文獻雷達</p>
          <h2>${esc(d.title || "免費訂閱日報與週報")}</h2>
          <ul class="cta-bullets">${bullets}</ul>
          <div class="cta-qr-row">
            <img src="${esc(BUNDLE.assets.qr_local)}" alt="QR" />
            <div class="cta-qr-copy">
              <strong>掃碼立即訂閱電子報</strong>
              <span>${esc(d.url_label || "a7662888.github.io/neurology-literature-alert")}</span>
            </div>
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
