/* Optional monthly Wikipedia interest sparklines for landmark cards.
   A card loads only the one of 256 small files that has its place. trending.json, the spikes of all places, is for the
   Trending order and loads when that is first used. A load that fails is tried again the next time. */
(() => {
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SCRIPT_SRC = typeof document !== "undefined" && document.currentScript?.src ? document.currentScript.src : null;
  const DATA_URL = SCRIPT_SRC ? new URL("trending.json?v=6", SCRIPT_SRC).href : "/static/trending.json?v=6";
  const SHARD_URL = (key) => (SCRIPT_SRC ? new URL(`trends/${key}.json?v=3`, SCRIPT_SRC).href : `/static/trends/${key}.json?v=3`);

  let trendData = null;
  let trendPromise = null;
  let trendFailed = false;
  const shardCache = new Map();
  const shardPromises = new Map();
  const utf8Encoder = typeof TextEncoder !== "undefined" ? new TextEncoder() : null;

  function shardKey(title) {
    const bytes = utf8Encoder
      ? utf8Encoder.encode(title)
      : Array.from(unescape(encodeURIComponent(title)), (c) => c.charCodeAt(0));
    let h = 2166136261;
    for (let i = 0; i < bytes.length; i++) {
      h = Math.imul(h ^ bytes[i], 16777619) >>> 0;
    }
    return (h & 0xff).toString(16).padStart(2, "0");
  }

  function formatViews(n) {
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
    if (n >= 1_000) return `${Math.round(n / 1_000)}k`;
    return String(n);
  }

  function formatMonth(ym) {
    const [y, m] = String(ym || "").split("-");
    const idx = Number(m) - 1;
    return idx >= 0 && idx < 12 ? `${MONTHS[idx]} ${y}` : ym;
  }

  function shortMonth(ym, withYear) {
    const [y, m] = String(ym || "").split("-");
    const idx = Number(m) - 1;
    return idx >= 0 && idx < 12 ? `${MONTHS[idx]}${withYear ? ` ’${y.slice(2)}` : ""}` : ym;
  }

  function titleOf(item) {
    if (!item?.wikipediaUrl || !item.wikipediaUrl.includes("/wiki/")) return null;
    try {
      return decodeURIComponent(item.wikipediaUrl.split("/wiki/")[1].split(/[?#]/)[0]).replaceAll("_", " ");
    } catch (_) {
      return null;
    }
  }

  async function getJson(url, isGood) {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`${res.status} for ${url}`);
    const doc = await res.json();
    if (!isGood(doc)) throw new Error(`Unexpected content in ${url}`);
    return doc;
  }

  // The spikes of all places, or null if they did not load. Asking again then tries again
  function ensureLoaded() {
    if (trendData) return Promise.resolve(trendData);
    trendFailed = false;
    trendPromise ||= getJson(DATA_URL, (doc) => Array.isArray(doc?.months) && doc.spikes)
      .then((doc) => (trendData = doc))
      .catch((e) => {
        console.warn("Trending data not loaded:", e);
        trendFailed = true;
        return null;
      })
      .finally(() => (trendPromise = null));
    return trendPromise;
  }

  // The monthly views of the places in one shard, or null if they did not load
  function ensureShard(key) {
    if (shardCache.has(key)) return Promise.resolve(shardCache.get(key));
    if (!shardPromises.has(key)) {
      const loading = getJson(SHARD_URL(key), (doc) => Array.isArray(doc?.months) && doc.series)
        .then((doc) => {
          shardCache.set(key, doc);
          return doc;
        })
        .catch((e) => {
          console.warn("Monthly views not loaded:", e);
          return null;
        })
        .finally(() => shardPromises.delete(key));
      shardPromises.set(key, loading);
    }
    return shardPromises.get(key);
  }

  function ensureForItem(item) {
    const title = titleOf(item);
    return title ? ensureShard(shardKey(title)) : Promise.resolve(null);
  }

  function renderSparkline(months, values) {
    if (!Array.isArray(months) || !Array.isArray(values) || months.length < 2 || values.length !== months.length) return "";
    const maxVal = Math.max(...values);
    if (maxVal <= 0) return "";

    const nonZero = values.filter((v) => v > 0).sort((a, b) => a - b);
    const mid = nonZero.length / 2;
    const medianVal = nonZero.length ? Math.round((nonZero[Math.ceil(mid) - 1] + nonZero[Math.floor(mid)]) / 2) : 0;
    // When a single spike dwarfs the baseline (>= 6x median), use a sqrt y-scale so baseline months don't flatten to 0
    const useSqrt = medianVal > 0 && maxVal / medianVal >= 6;
    const norm = (v) => (useSqrt ? Math.sqrt(Math.max(0, v) / maxVal) : Math.max(0, v) / maxVal);

    const W = 280;
    const H = 64;
    const padL = 34;
    const padR = 8;
    const padT = 8;
    const padB = 16;
    const innerW = W - padL - padR;
    const innerH = H - padT - padB;
    const baseY = padT + innerH;
    const step = innerW / (values.length - 1);

    let peakIdx = 0;
    const pts = values.map((v, i) => {
      if (v > values[peakIdx]) peakIdx = i;
      const x = padL + i * step;
      const y = baseY - norm(v) * innerH;
      return [Number(x.toFixed(1)), Number(y.toFixed(1))];
    });

    const linePts = pts.map(([x, y]) => `${x},${y}`).join(" ");
    const areaPts = `${pts[0][0]},${baseY} ${linePts} ${pts.at(-1)[0]},${baseY}`;
    const [px, py] = pts[peakIdx];
    const peakLabel = `Peak: ${formatMonth(months[peakIdx])} · ${formatViews(values[peakIdx])}`;
    const typicalText = medianVal > 0 ? `Typical ${formatViews(medianVal)}/mo` : "";
    const years = months[0].slice(0, 4) !== months.at(-1).slice(0, 4); // then the months need their year
    const midIdx = Math.floor((months.length - 1) / 2);
    const midVal = useSqrt ? Math.round(maxVal * 0.25) : Math.round(maxVal * 0.5);
    const midY = Number((baseY - norm(midVal) * innerH).toFixed(1));

    const hitBands = pts
      .map(([x, y], i) => {
        const bw = Number(Math.max(step, 10).toFixed(1));
        const bx = Number(Math.max(padL, x - bw / 2).toFixed(1));
        const label = `${formatMonth(months[i])} · ${formatViews(values[i])}`;
        return `<rect class="detail-trends-hit" x="${bx}" y="${padT}" width="${bw}" height="${innerH}" data-label="${label}" data-x="${x}" data-y="${y}"><title>${formatMonth(months[i])}: ${values[i].toLocaleString("en")} views</title></rect>`;
      })
      .join("");

    return `<div class="detail-trends" data-peak="${peakLabel}">
      <div class="detail-trends-head">
        <span>${typicalText}</span>
        <b class="detail-trends-readout">${peakLabel}</b>
      </div>
      <svg class="detail-trends-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Monthly Wikipedia views, ${peakLabel}">
        <line class="detail-trends-grid" x1="${padL}" y1="${padT}" x2="${W - padR}" y2="${padT}" />
        <line class="detail-trends-grid" x1="${padL}" y1="${midY}" x2="${W - padR}" y2="${midY}" />
        <line class="detail-trends-axis" x1="${padL}" y1="${baseY}" x2="${W - padR}" y2="${baseY}" />
        <text class="detail-trends-tick" x="${padL - 4}" y="${padT + 3}" text-anchor="end">${formatViews(maxVal)}</text>
        <text class="detail-trends-tick" x="${padL - 4}" y="${midY + 3}" text-anchor="end">${formatViews(midVal)}</text>
        <text class="detail-trends-tick" x="${padL - 4}" y="${baseY + 2}" text-anchor="end">0</text>
        <text class="detail-trends-tick" x="${pts[0][0]}" y="${H - 3}" text-anchor="start">${shortMonth(months[0], years)}</text>
        <text class="detail-trends-tick" x="${pts[midIdx][0]}" y="${H - 3}" text-anchor="middle">${shortMonth(months[midIdx], years)}</text>
        <text class="detail-trends-tick" x="${pts.at(-1)[0]}" y="${H - 3}" text-anchor="end">${shortMonth(months.at(-1), years)}</text>
        <polygon class="detail-trends-area" points="${areaPts}" />
        <polyline class="detail-trends-line" points="${linePts}" />
        <line class="detail-trends-guide" x1="${px}" y1="${padT}" x2="${px}" y2="${baseY}" />
        <circle class="detail-trends-peak" cx="${px}" cy="${py}" r="3" />
        ${hitBands}
      </svg>
    </div>`;
  }

  function bindHover(container) {
    const root = container?.querySelector?.(".detail-trends");
    if (!root || root.dataset.bound) return;
    root.dataset.bound = "1";
    const readout = root.querySelector(".detail-trends-readout");
    const guide = root.querySelector(".detail-trends-guide");
    const dot = root.querySelector(".detail-trends-peak");
    const peakText = root.dataset.peak || "";
    const origX = dot?.getAttribute("cx");
    const origY = dot?.getAttribute("cy");
    root.addEventListener("pointermove", (e) => {
      const hit = e.target.closest?.(".detail-trends-hit");
      if (!hit) return;
      if (readout) readout.textContent = hit.dataset.label;
      if (guide) {
        guide.setAttribute("x1", hit.dataset.x);
        guide.setAttribute("x2", hit.dataset.x);
      }
      if (dot) {
        dot.setAttribute("cx", hit.dataset.x);
        dot.setAttribute("cy", hit.dataset.y);
      }
    });
    root.addEventListener("pointerleave", () => {
      if (readout) readout.textContent = peakText;
      if (guide && origX) {
        guide.setAttribute("x1", origX);
        guide.setAttribute("x2", origX);
      }
      if (dot && origX && origY) {
        dot.setAttribute("cx", origX);
        dot.setAttribute("cy", origY);
      }
    });
  }

  const isLoaded = () => Boolean(trendData);
  const hasFailed = () => trendFailed;

  // As format_ratio in scripts/build_trends.py. toFixed would make 8.8 of 8.85
  function formatRatio(ratio) {
    return `${ratio >= 10 ? Math.round(ratio) : Math.round(ratio * 10) / 10}×`;
  }

  function spikeOf(item, customData = trendData) {
    if (!customData || !Array.isArray(customData.months) || !customData.spikes) return null;
    const title = titleOf(item);
    if (!title) return null;
    const entry = customData.spikes[title];
    if (!Array.isArray(entry) || entry.length < 3) return null;
    const [monthIdx, views, ratio] = entry;
    const month = customData.months[monthIdx];
    if (!month) return null;
    const monthLabel = formatMonth(month);
    return {
      month,
      monthLabel,
      views,
      ratio,
      badge: `${monthLabel} · ${formatRatio(ratio)}`,
    };
  }

  const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

  // What happened in the month of the peak. Written once, from the report that it links to
  function whyHtml([text, source]) {
    const link = /^https:\/\//.test(source) ? ` <a href="${escapeHtml(source)}" target="_blank" rel="noopener noreferrer">Source ↗</a>` : "";
    return `<p class="detail-trends-why"><b>Why the surge?</b> ${escapeHtml(text)}${link}</p>`;
  }

  function sparklineHtml(item, data) {
    const title = titleOf(item);
    if (!title) return "";
    const doc = data || shardCache.get(shardKey(title));
    const values = doc?.series?.[title];
    const chart = values ? renderSparkline(doc.months, values) : "";
    return chart && doc.why?.[title] ? chart + whyHtml(doc.why[title]) : chart;
  }

  globalThis.AtlasTrends = {
    formatViews,
    formatMonth,
    formatRatio,
    titleOf,
    shardKey,
    isLoaded,
    hasFailed,
    ensureLoaded,
    ensureForItem,
    spikeOf,
    renderSparkline,
    sparklineHtml,
    bindHover,
  };
})();
