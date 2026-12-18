/* PTT 運動看板聲量地圖：所有數字都從 site/data.json 計算，不手寫在 HTML。 */
(() => {
  "use strict";
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  const C = {};
  const $ = (s) => document.querySelector(s);
  const nf = new Intl.NumberFormat("zh-TW");
  const fmt = (x) => (x === null || x === undefined || Number.isNaN(x) ? "–" : nf.format(x));
  const pct = (x, d = 0) => (x === null || x === undefined ? "–" : `${(x * 100).toFixed(d)}%`);
  const sgn = (x) => (x === null || x === undefined ? "–" : `${x >= 0 ? "+" : ""}${(x * 100).toFixed(0)}%`);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  let D, META, BOARD, charts = {};

  fetch("site/data.json").then((r) => { if (!r.ok) throw new Error("尚未產生 site/data.json（真實資料擷取中，完成後會更新）"); return r.json(); }).then((d) => {
    D = d;
    Object.assign(C, {
      s1: css("--series-1"), s2: css("--series-2"), s3: css("--series-3"), s4: css("--series-4"),
      text: css("--text-primary"), text2: css("--text-secondary"), hair: css("--hair"), axis: css("--axis"),
      surface: css("--surface-1"), surface2: css("--surface-2"), yellow: css("--ptt-yellow"),
    });
    META = d.meta;
    BOARD = Object.fromEntries(d.boards.map((b) => [b.board, b]));
    if (META.synthetic) $("#synthetic-banner").hidden = false;
    hero(); brief(); rankTable(); trendInit(); seasonInit(); impactInit(); spikesInit(); topicsTable(); trendsSection(); methodBoxes();
    $("#foot-meta").textContent = `資料期間 ${META.start} ~ ${META.end} · 產生於 ${META.generated_at.replace("T", " ")} · 標註規則 v${META.rules_version} · 資料來源：PTT 網頁版公開看板（僅聚合欄位）`;
    window.addEventListener("resize", () => Object.values(charts).forEach((c) => c && c.resize()));
  }).catch((e) => { $("#hero-lede").textContent = `${e.message || e}`; });

  const zh = (b) => (BOARD[b] ? BOARD[b].zh : b);
  const nonMain = (b) => BOARD[b] && BOARD[b].tier === "非主流";
  const isPeak = (x) => x.verdict === "短暫高峰" || x.verdict === "高峰後維持";

  /* ---------------- 開場 ---------------- */
  function hero() {
    const days = D.dates.length;
    const top = D.ranking[0];
    $("#hero-lede").innerHTML = `我們整理了 PTT ${D.boards.length} 個運動看板在 ${META.start} 到 ${META.end}（${days} 天）的 <b>${fmt(META.total_posts)}</b> 篇文章，比較各板的發文量、推噓數，以及 ${D.events.length} 項賽事前後的變化。<b>${top.board}</b>（${top.zh}）每天平均 ${fmt(top.avg_daily)} 篇，是最熱鬧的看板。`;
    const intlPeaks = D.impact.filter((x) => x.kind === "國際賽" && x.tier === "非主流" && isPeak(x)).length;
    const intlPairs = D.impact.filter((x) => x.kind === "國際賽" && x.tier === "非主流").length;
    const stats = [
      [fmt(META.total_posts), "篇文章（未刪除）"],
      [D.boards.length, "個運動看板"],
      [D.events.length, "項標記賽事"],
      [`${intlPeaks} / ${intlPairs}`, "國際賽 × 非主流看板出現高峰"],
    ];
    $("#hero-stats").innerHTML = stats.map(([v, l]) => `<div class="stat"><div class="v">${v}</div><div class="l">${l}</div></div>`).join("");
  }

  /* ---------------- 情報摘要（資料驅動） ---------------- */
  function brief() {
    const R = D.ranking;
    const total = R.reduce((a, r) => a + r.posts, 0);
    const top2 = R.slice(0, 2);
    const share2 = (top2[0].posts + top2[1].posts) / total;
    const growable = R.filter((r) => r.avg_daily >= 1 && r.yoy_growth !== null);
    const grow = [...growable].sort((a, b) => b.yoy_growth - a.yoy_growth);
    const inter = [...R].filter((r) => r.posts >= 1000).sort((a, b) => b.baoh_per_1k - a.baoh_per_1k);
    const seas = Object.entries(D.season).filter(([, s]) => s.in_off_ratio).sort((a, b) => b[1].in_off_ratio - a[1].in_off_ratio);
    const nm = D.impact.filter((x) => x.kind === "國際賽" && x.tier === "非主流");
    const nmPeaks = nm.filter((x) => isPeak(x)).sort((a, b) => b.peak_ratio - a.peak_ratio);
    const transient = nmPeaks.filter((x) => x.verdict === "短暫高峰").length;
    const conf = nm.filter((x) => x.verdict === "同期干擾");
    const fp = Object.values(D.placebo || {}).map((p) => p.false_positive_rate).filter((x) => x !== null);
    const fpAvg = fp.length ? fp.reduce((a, b) => a + b, 0) / fp.length : null;
    const allSpikes = Object.entries(D.spikes).flatMap(([b, arr]) => arr.map((s) => ({ ...s, board: b })))
      .filter((s) => (D.ranking.find((r) => r.board === s.board) || {}).avg_daily >= 3).sort((a, b) => b.ratio - a.ratio);
    const items = [];
    items.push(`<strong>聲量高度集中：</strong>${top2[0].board}（${top2[0].zh}）與 ${top2[1].board}（${top2[1].zh}）合計占全部 ${D.boards.length} 板發文的 ${pct(share2)}；第三名 ${R[2].board} 只有日均 ${fmt(R[2].avg_daily)} 篇。基本盤仍是棒球與 NBA。`);
    if (grow.length) {
      const g = grow[0], l = grow[grow.length - 1];
      items.push(`<strong>成長與衰退：</strong>2026 年 1–11 月對比 2025 年同期，成長最多的是 ${g.board}（${g.zh}，${sgn(g.yoy_growth)}），${grow[1] ? `其次 ${grow[1].board}（${sgn(grow[1].yoy_growth)}）` : ""}；下滑最多的是 ${l.board}（${sgn(l.yoy_growth)}）。今年有大賽的運動，成長多半來自賽事當月，要分開看。`);
    }
    if (inter.length) items.push(`<strong>互動密度：</strong>每千篇的爆文數最高的是 ${inter[0].board}（${inter[0].baoh_per_1k}），其次 ${inter[1].board}（${inter[1].baoh_per_1k}）。量不大但一篇文能引來上百推，適合做深度或觀點稿。`);
    if (seas.length) items.push(`<strong>賽季效應：</strong>季內／季外發文倍數最大的是 ${seas.slice(0, 3).map(([b, s]) => `${b} ×${s.in_off_ratio}`).join("、")}。${seas[0][1].in_off_ratio >= 2 ? "這些板淡季的日均發文不到季內的一半，" : "職業聯賽板淡季聲量明顯下降，"}淡季的選題要提前排（轉會、選秀、國際賽）。`);
    if (nm.length) items.push(`<strong>子問題答案：</strong>${nm.length} 個「國際賽 × 非主流看板」組合中，有 ${nmPeaks.length} 個出現顯著高峰，其中 ${transient} 個在賽後 1 個月內回落到賽前 1.25 倍以內（短暫高峰）。${nmPeaks.slice(0, 3).map((x) => `${x.event_name} 時的 ${x.board}（×${x.peak_ratio}）`).join("、")}最明顯。${conf.length ? `另有 ${conf.length} 組雖有高峰，但同期該板自己的單項賽事也在進行（${conf.map((x) => `${x.event_name}×${x.board} 撞上${x.confounded_by}`).join("、")}），不算進答案。` : ""}${fpAvg !== null ? `同一套規則套用在沒有賽事的隨機期間，平均誤報率 ${pct(fpAvg, 1)}。` : ""}`);
    if (allSpikes.length) {
      const s = allSpikes[0];
      items.push(`<strong>單日最大爆量：</strong>${s.board} 在 ${s.peak_date} 衝到 ${fmt(s.peak_posts)} 篇（平日的 ${s.ratio} 倍）${s.event ? `，主要在談「${esc(s.event)}」` : ""}。`);
    }
    $("#brief-list").innerHTML = items.map((x) => `<li>${x}</li>`).join("");
    fetch("site/editorial.json").then((r) => (r.ok ? r.json() : null)).then((ed) => {
      if (ed && ed.paragraphs) $("#brief-editorial").innerHTML = ed.paragraphs.map((p) => `<p>${p}</p>`).join("");
    }).catch(() => {});
  }

  /* ---------------- 排行表 ---------------- */
  const RANK_COLS = [
    { k: "rank_posts", t: "#", f: (r) => `<span class="num">${r.rank_posts}</span>` },
    { k: "board", t: "看板", l: true, f: (r) => `<span class="bname">${r.board}</span>` },
    { k: "zh", t: "中文敘述", l: true, f: (r) => `${esc(r.zh)} <span class="tier-tag ${r.tier === "主流" ? "main" : ""}">${r.tier}</span>` },
    { k: "posts", t: "發文量", l: true, f: (r, mx) => `<span class="bar" style="width:${Math.max(2, (90 * r.posts) / mx.posts)}px"></span>${fmt(r.posts)}` },
    { k: "avg_daily", t: "日均", f: (r) => fmt(r.avg_daily) },
    { k: "nrec_sum", t: "推噓淨值", f: (r) => fmt(r.nrec_sum) },
    { k: "avg_nrec", t: "平均推噓", f: (r) => r.avg_nrec.toFixed(1) },
    { k: "baoh", t: "爆文", f: (r) => `<span class="bao">${fmt(r.baoh)}</span>` },
    { k: "baoh_per_1k", t: "爆文/千篇", f: (r) => r.baoh_per_1k.toFixed(1) },
    { k: "yoy_growth", t: "2026 vs 2025", f: (r) => `<span class="${r.yoy_growth >= 0 ? "up" : "down"}">${r.yoy_growth >= 0 ? "▲" : "▼"} ${sgn(r.yoy_growth)}</span>` },
    { k: "avg_monthly_authors", t: "月均參與帳號", f: (r) => fmt(r.avg_monthly_authors) },
    { k: "tagged_ratio", t: "賽事文占比", f: (r) => pct(r.tagged_ratio, 1) },
  ];
  let rankSort = { k: "posts", dir: -1 };
  function rankTable() {
    const mx = { posts: Math.max(...D.ranking.map((r) => r.posts)) };
    const rows = [...D.ranking].sort((a, b) => {
      const x = a[rankSort.k], y = b[rankSort.k];
      return (typeof x === "string" ? x.localeCompare(y) : (x ?? -1e9) - (y ?? -1e9)) * rankSort.dir;
    });
    $("#rank-table").innerHTML = `<thead><tr>${RANK_COLS.map((c) => `<th tabindex="0" data-k="${c.k}" class="${c.l ? "l" : ""} ${c.k === rankSort.k ? "sorted" : ""}" aria-sort="${c.k === rankSort.k ? (rankSort.dir > 0 ? "ascending" : "descending") : "none"}">${c.t}${c.k === rankSort.k ? (rankSort.dir > 0 ? " ↑" : " ↓") : ""}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr>${RANK_COLS.map((c) => `<td class="${c.l ? "l" : ""}">${c.f(r, mx)}</td>`).join("")}</tr>`).join("")}</tbody>`;
    $("#rank-table").querySelectorAll("th").forEach((th) => {
      const go = () => { const k = th.dataset.k; rankSort = { k, dir: rankSort.k === k ? -rankSort.dir : (k === "board" || k === "zh" || k === "rank_posts" ? 1 : -1) }; rankTable(); };
      th.addEventListener("click", go);
      th.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }

  /* ---------------- 共用：ECharts 基本樣式 ---------------- */
  function base() {
    return {
      backgroundColor: "transparent",
      textStyle: { color: C.text2, fontFamily: getComputedStyle(document.body).fontFamily },
      animationDuration: 300,
    };
  }
  const axisCommon = () => ({
    axisLine: { lineStyle: { color: C.axis } }, axisTick: { show: false },
    axisLabel: { color: C.text2 }, splitLine: { lineStyle: { color: C.hair } },
  });
  const tipStyle = () => ({ backgroundColor: "#0b0c10", borderColor: C.axis, textStyle: { color: C.text, fontSize: 12.5 }, extraCssText: "border-radius:8px;max-width:340px;white-space:normal;" });
  function chart(id) {
    if (!charts[id]) charts[id] = echarts.init(document.getElementById(id), null, { renderer: "canvas" });
    return charts[id];
  }

  /* ---------------- 聲量走勢 ---------------- */
  const SLOTS = () => [C.s1, C.s2, C.s3, C.s4];
  const T = { boards: [], slot: {}, metric: "posts", gran: "week", scale: "abs", ev: "related" };
  const METRIC_NAME = { posts: "發文量", nrec: "推噓淨值", baoh: "爆文" };

  function trendInit() {
    const order = D.ranking.map((r) => r.board);
    $("#board-chips").innerHTML = order.map((b) => `<button class="chip" data-b="${b}" aria-pressed="false"><span class="sw"></span>${b}<span class="tier">${zh(b)}</span></button>`).join("");
    $("#board-chips").querySelectorAll(".chip").forEach((el) => el.addEventListener("click", () => toggleBoard(el.dataset.b)));
    ["Baseball", "NBA"].filter((b) => BOARD[b]).forEach(toggleBoard);
    if (!T.boards.length) toggleBoard(order[0]);
    seg("#metric-seg", (v) => { T.metric = v; drawTrend(); });
    seg("#gran-seg", (v) => { T.gran = v; drawTrend(); });
    seg("#scale-seg", (v) => { T.scale = v; drawTrend(); });
    seg("#event-seg", (v) => { T.ev = v; drawTrend(); });
  }
  function seg(sel, cb) {
    document.querySelectorAll(`${sel} button`).forEach((b) => b.addEventListener("click", () => {
      document.querySelectorAll(`${sel} button`).forEach((x) => x.classList.toggle("on", x === b));
      cb(b.dataset.v);
    }));
  }
  function toggleBoard(b) {
    const i = T.boards.indexOf(b);
    if (i >= 0) { if (T.boards.length === 1) return; T.boards.splice(i, 1); delete T.slot[b]; }
    else {
      if (T.boards.length >= 4) { $("#trend-hint").textContent = "最多同時比較 4 個看板（顏色才分得清楚）。先取消一個再選。"; return; }
      const used = new Set(Object.values(T.slot));
      T.slot[b] = [0, 1, 2, 3].find((s) => !used.has(s));
      T.boards.push(b);
    }
    document.querySelectorAll("#board-chips .chip").forEach((el) => {
      const on = T.boards.includes(el.dataset.b);
      el.classList.toggle("on", on); el.setAttribute("aria-pressed", on);
      el.querySelector(".sw").style.background = on ? SLOTS()[T.slot[el.dataset.b]] : "";
    });
    drawTrend();
  }
  function bucketKey(date, gran) {
    if (gran === "day") return date;
    if (gran === "month") return date.slice(0, 7);
    const d = new Date(`${date}T00:00:00Z`);
    const dow = (d.getUTCDay() + 6) % 7; // 週一為一週開始
    d.setUTCDate(d.getUTCDate() - dow);
    return d.toISOString().slice(0, 10);
  }
  function aggregate(board, metric, gran) {
    const arr = D.series[board][metric];
    const keys = [], vals = [], n = [], idx = {};
    D.dates.forEach((dt, i) => {
      const k = bucketKey(dt, gran);
      if (!(k in idx)) { idx[k] = keys.length; keys.push(k); vals.push(0); n.push(0); }
      vals[idx[k]] += arr[i]; n[idx[k]] += 1;
    });
    if (gran !== "week") return { keys, vals };
    const keep = n.map((c) => c === 7); // 頭尾不滿 7 天的週會造成假的下跌，丟掉
    return { keys: keys.filter((_, i) => keep[i]), vals: vals.filter((_, i) => keep[i]) };
  }
  const median = (a) => { const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
  const evStart = (e) => (!e.official && e.observed_start ? e.observed_start : e.start);
  const evEnd = (e) => (!e.official && e.observed_end ? e.observed_end : e.end);
  function eventsFor(mode, boards) {
    if (mode === "none") return [];
    if (mode === "all") return D.events;
    if (mode === "intl") return D.events.filter((e) => e.kind === "國際賽");
    return D.events.filter((e) => boards.some((b) => BOARD[b] && (e.sport === BOARD[b].sport || (e.sport === "綜合" && e.boards.includes(b)))));
  }
  function drawTrend() {
    const c = chart("trend-chart");
    const series = [];
    let keys = [];
    T.boards.forEach((b) => {
      const a = aggregate(b, T.metric, T.gran);
      keys = a.keys;
      let vals = a.vals;
      if (T.scale === "idx") { const m = median(vals.filter((v) => v > 0)) || 1; vals = vals.map((v) => +(100 * v / m).toFixed(1)); }
      series.push({
        name: b, type: "line", data: vals, showSymbol: false, symbolSize: 8, lineStyle: { width: 2 },
        itemStyle: { color: SLOTS()[T.slot[b]] }, emphasis: { focus: "series" },
        endLabel: { show: T.boards.length > 1, formatter: b, color: C.text, fontSize: 12 },
      });
    });
    const evs = eventsFor(T.ev, T.boards);
    const keyOf = (date) => { const k = bucketKey(date, T.gran); return keys.includes(k) ? k : null; };
    const areas = evs.map((e) => {
      const s = keyOf(evStart(e)) || keys[0], en = keyOf(evEnd(e)) || keys[keys.length - 1];
      return [{ name: e.name, xAxis: s, itemStyle: { color: e.kind === "國際賽" ? "rgba(255,232,102,0.10)" : "rgba(156,161,173,0.10)" } }, { xAxis: en }];
    }).filter((a) => a[0].xAxis <= a[1].xAxis);
    if (series.length) series[0].markArea = { silent: false, label: { show: false }, emphasis: { label: { show: true, color: C.yellow, fontSize: 12, position: "insideTop" } }, data: areas };
    const evIn = (k) => evs.filter((e) => bucketKey(evStart(e), T.gran) <= k && k <= bucketKey(evEnd(e), T.gran));
    const unit = T.scale === "idx" ? "（指數，中位數=100）" : `（每${{ day: "日", week: "週", month: "月" }[T.gran]}）`;
    c.setOption({
      ...base(),
      grid: { left: 56, right: T.boards.length > 1 ? 96 : 24, top: 24, bottom: 74 },
      tooltip: {
        trigger: "axis", ...tipStyle(), axisPointer: { type: "line", lineStyle: { color: C.axis } },
        formatter: (ps) => {
          const k = ps[0].axisValue;
          const head = T.gran === "week" ? `${k} 當週` : k;
          const rows = ps.map((p) => `<div><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:${p.color};margin-right:6px"></span>${p.seriesName} ${zh(p.seriesName)}　<b>${fmt(p.value)}</b></div>`).join("");
          const ev = evIn(k).map((e) => `<div style="color:${C.yellow}">◆ ${esc(e.name)}${e.official ? "" : "（推定）"}</div>`).join("");
          return `<div style="margin-bottom:4px;color:${C.text2}">${head}・${METRIC_NAME[T.metric]}</div>${rows}${ev ? `<div style="margin-top:6px">${ev}</div>` : ""}`;
        },
      },
      xAxis: { type: "category", data: keys, boundaryGap: false, ...axisCommon(), splitLine: { show: false } },
      yAxis: { type: "value", name: METRIC_NAME[T.metric] + unit, nameTextStyle: { color: C.text2, align: "left" }, ...axisCommon() },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 22, bottom: 16, borderColor: C.hair, backgroundColor: C.surface2, fillerColor: "rgba(156,161,173,0.15)", dataBackground: { lineStyle: { color: C.axis }, areaStyle: { color: C.hair } }, textStyle: { color: C.text2 }, handleStyle: { color: C.text2 } }],
      legend: { show: false },
      series,
    }, true);
    $("#trend-hint").textContent = T.boards.length > 1 && T.scale === "abs"
      ? "大板與小板量差數十倍；比較走勢形狀請切到「指數」。黃色底＝國際賽，灰色底＝聯賽事件，滑過色塊可看名稱。"
      : "黃色底＝國際賽期間，灰色底＝聯賽事件（季後賽、交易大限等），滑過色塊或折線看名稱。拖曳下方滑桿可放大區間。";
    trendTable();
  }
  function trendTable() {
    const months = D.months;
    const head = `<tr><th class="l">月份</th>${T.boards.map((b) => `<th>${b} 發文</th><th>${b} 推噓淨值</th><th>${b} 爆文</th>`).join("")}</tr>`;
    const agg = Object.fromEntries(T.boards.map((b) => [b, Object.fromEntries(["posts", "nrec", "baoh"].map((m) => [m, aggregate(b, m, "month")]))]));
    const body = months.map((mo) => `<tr><td class="l">${mo}</td>${T.boards.map((b) => ["posts", "nrec", "baoh"].map((m) => { const a = agg[b][m]; return `<td>${fmt(a.vals[a.keys.indexOf(mo)])}</td>`; }).join("")).join("")}</tr>`).join("");
    $("#trend-table").innerHTML = `<table class="bbs-table compact"><thead>${head}</thead><tbody>${body}</tbody></table>`;
  }

  /* ---------------- 季節性 ---------------- */
  const SEQ = ["#18243a", "#1b3a6b", "#1b64be", "#338ced", "#84b9f3", "#cce3fd"];
  function seasonInit() {
    const boards = D.ranking.map((r) => r.board).reverse();
    const data = [];
    boards.forEach((b, y) => D.season[b].calendar_index.forEach((v, x) => data.push([x, y, v])));
    const vmax = Math.max(2, Math.ceil(Math.max(...data.map((d) => d[2])) * 2) / 2);
    chart("season-chart").setOption({
      ...base(),
      grid: { left: 150, right: 30, top: 10, bottom: 70 },
      tooltip: { ...tipStyle(), formatter: (p) => `${boards[p.value[1]]}（${zh(boards[p.value[1]])}）${p.value[0] + 1} 月<br>季節指數 <b>${p.value[2].toFixed(2)}</b>（全期平均=1）` },
      xAxis: { type: "category", data: Array.from({ length: 12 }, (_, i) => `${i + 1}月`), ...axisCommon(), splitArea: { show: false }, splitLine: { show: false } },
      yAxis: { type: "category", data: boards.map((b) => `${b}  ${zh(b)}`), ...axisCommon(), splitLine: { show: false } },
      visualMap: { min: 0, max: vmax, calculable: false, orient: "horizontal", left: "center", bottom: 8, itemWidth: 12, itemHeight: 220, text: [`${vmax}×`, "0"], textStyle: { color: C.text2 }, inRange: { color: SEQ } },
      series: [{ type: "heatmap", data, itemStyle: { borderColor: C.surface, borderWidth: 2, borderRadius: 3 }, emphasis: { itemStyle: { borderColor: C.text, borderWidth: 1 } } }],
    });
    const rows = D.ranking.map((r) => {
      const s = D.season[r.board];
      const sm = s.season_months ? `${s.season_months[0]}–${s.season_months[s.season_months.length - 1]} 月` : "全年巡迴";
      return `<tr><td class="l bname">${r.board}</td><td class="l">${esc(r.zh)}</td><td class="l">${sm}</td><td>${s.in_off_ratio ? `×${s.in_off_ratio}` : "–"}</td><td>${s.peak_month}</td><td>${s.low_month}</td></tr>`;
    }).join("");
    $("#season-table").innerHTML = `<thead><tr><th class="l">看板</th><th class="l">中文</th><th class="l">賽季（季內月份）</th><th>季內/季外日均倍數</th><th>最熱的月</th><th>最冷的月</th></tr></thead><tbody>${rows}</tbody>`;
  }

  /* ---------------- 子問題：賽事 × 看板 ---------------- */
  const IM = { kind: "intl", tier: "non" };
  function impactInit() {
    const th = D.thresholds;
    $("#events-method").innerHTML = `判定方式：每個賽事以開幕前 ${th.base[0]}–${th.base[1]} 天為基準期。賽事期間的 3 日平均發文同時達到 <b>≥ 基準 ×${th.peak_ratio}</b>、穩健 z ≥ ${th.peak_z}、Poisson p < ${th.poisson_p}，才算「高峰」。閉幕後 ${th.post[0]}–${th.post[1]} 天的日均回到基準 ×${th.post_back} 以內是「短暫高峰」，否則是「高峰後維持」。只比對相關組合：同運動、綜合賽會，或標註規則明確點名的看板。`;
    seg("#ev-kind-seg", (v) => { IM.kind = v; drawImpact(); });
    seg("#ev-tier-seg", (v) => { IM.tier = v; drawImpact(); });
    drawImpact();
    const rows = D.impact.filter((x) => x.verdict !== "無明顯變化").sort((a, b) => b.peak_ratio - a.peak_ratio);
    $("#impact-table").innerHTML = `<table class="bbs-table compact"><thead><tr><th class="l">賽事</th><th class="l">看板</th><th>基準日均</th><th>賽事期日均</th><th>3 日高峰</th><th>倍數</th><th>z</th><th>事後/基準</th><th>高峰日賽事文占比</th><th class="l">判定</th></tr></thead><tbody>${rows.map((x) => `<tr><td class="l">${esc(x.event_name)}</td><td class="l bname">${x.board}</td><td>${x.base_mean}</td><td>${x.event_mean}</td><td>${x.peak3}（${x.peak_date}）</td><td>×${x.peak_ratio}</td><td>${x.z}</td><td>${x.post_ratio ?? "–"}</td><td>${pct(x.tagged_share_peak)}</td><td class="l">${x.verdict}${x.confounded_by ? `（${esc(x.confounded_by)}）` : ""}${x.edge_of_period ? "＊" : ""}</td></tr>`).join("")}</tbody></table><p class="muted">＊ 賽事太靠近研究期間的頭尾，基準期或事後期不完整。「同期干擾」：高峰日前後 ${D.thresholds.confound_pad ?? 2} 天內，該板自己的單項賽事也在進行，高峰不歸因給這項賽事。</p>`;
  }
  function drawImpact() {
    const evs = D.events.filter((e) => IM.kind === "all" || e.kind === "國際賽").sort((a, b) => a.start.localeCompare(b.start)).map((e) => e.id);
    const boards = D.ranking.map((r) => r.board).filter((b) => IM.tier === "all" || nonMain(b));
    const rec = D.impact.filter((x) => evs.includes(x.event) && boards.includes(x.board));
    const evRows = evs.filter((id) => rec.some((x) => x.event === id));
    const name = Object.fromEntries(D.events.map((e) => [e.id, e.name]));
    const data = rec.map((x) => ({ value: [boards.indexOf(x.board), evRows.indexOf(x.event), Math.min(x.peak_ratio, 6)], rec: x }));
    const c = chart("impact-chart");
    c.getDom().style.height = `${Math.max(320, evRows.length * 26 + 90)}px`;
    c.resize();
    c.setOption({
      ...base(),
      grid: { left: 250, right: 20, top: 30, bottom: 60 },
      tooltip: { ...tipStyle(), formatter: (p) => { const x = p.data.rec; return `${esc(x.event_name)} × ${x.board}<br>3 日高峰 ${x.peak3} 篇／基準 ${x.base_median3}（×${x.peak_ratio}，z=${x.z}）<br>事後/基準 ${x.post_ratio ?? "–"}・高峰日賽事文 ${pct(x.tagged_share_peak)}<br><b>${x.verdict}</b>${x.confounded_by ? `（同期：${esc(x.confounded_by)}）` : ""}`; } },
      xAxis: { type: "category", position: "top", data: boards.map((b) => b), ...axisCommon(), axisLabel: { color: C.text2, interval: 0, rotate: boards.length > 8 ? 30 : 0 }, splitLine: { show: false } },
      yAxis: { type: "category", data: evRows.map((id) => name[id]), inverse: true, ...axisCommon(), axisLabel: { color: C.text2, width: 230, overflow: "truncate" }, splitLine: { show: false } },
      visualMap: { min: 1, max: 6, show: true, orient: "horizontal", left: "center", bottom: 6, itemWidth: 12, itemHeight: 200, text: ["≥6×", "1×"], textStyle: { color: C.text2 }, inRange: { color: SEQ }, dimension: 2 },
      series: [{
        type: "heatmap", data,
        label: { show: true, fontSize: 12, formatter: (p) => ({ 短暫高峰: "▲", 高峰後維持: "■", 同期干擾: "◇" }[p.data.rec.verdict] || "·"), color: C.text },
        itemStyle: { borderColor: C.surface, borderWidth: 2, borderRadius: 3 },
        emphasis: { itemStyle: { borderColor: C.text, borderWidth: 1 } },
      }],
    }, true);
    c.off("click");
    c.on("click", (p) => p.data && impactDetail(p.data.rec));
    const first = rec.filter((x) => isPeak(x)).sort((a, b) => b.peak_ratio - a.peak_ratio)[0];
    if (first) impactDetail(first);
  }
  function impactDetail(x) {
    const ev = D.events.find((e) => e.id === x.event);
    const addDays = (s, n) => { const d = new Date(`${s}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
    const from = addDays(x.window_start, -D.thresholds.base[0]), to = addDays(x.window_end, D.thresholds.post[1]);
    const i0 = Math.max(0, D.dates.indexOf(from)), i1 = D.dates.indexOf(to) < 0 ? D.dates.length - 1 : D.dates.indexOf(to);
    const dts = D.dates.slice(i0, i1 + 1), vals = D.series[x.board].posts.slice(i0, i1 + 1), tg = D.series[x.board].tagged.slice(i0, i1 + 1);
    $("#impact-detail").innerHTML = `<h4>${esc(x.event_name)} × ${x.board}（${zh(x.board)}）— ${x.verdict}</h4>
      <div class="kv"><span>賽期 <b>${x.window_start} ~ ${x.window_end}</b>${ev && !ev.official ? "（推定）" : ""}</span><span>基準日均 <b>${x.base_mean}</b></span><span>賽事期日均 <b>${x.event_mean}</b>（×${x.lift}）</span><span>3 日高峰 <b>${x.peak3}</b> @ ${x.peak_date}</span><span>事後/基準 <b>${x.post_ratio ?? "–"}</b></span><span>賽期內賽事標註文 <b>${fmt(x.tagged_in_event)}</b> 篇</span></div>
      <div id="impact-mini" style="height:220px;margin-top:8px" role="img" aria-label="賽事前後每日發文"></div>`;
    if (charts["impact-mini"]) { charts["impact-mini"].dispose(); delete charts["impact-mini"]; }
    chart("impact-mini").setOption({
      ...base(), grid: { left: 44, right: 16, top: 16, bottom: 28 },
      tooltip: { trigger: "axis", ...tipStyle(), formatter: (ps) => `${ps[0].axisValue}<br>${ps.map((p) => `${p.seriesName} <b>${p.value}</b>`).join("<br>")}` },
      xAxis: { type: "category", data: dts, ...axisCommon(), splitLine: { show: false } },
      yAxis: { type: "value", ...axisCommon() },
      series: [
        { name: "全部發文", type: "bar", data: vals, barMaxWidth: 10, itemStyle: { color: C.s1, borderRadius: [4, 4, 0, 0] },
          markArea: { silent: true, data: [
            [{ name: "基準期", xAxis: addDays(x.window_start, -D.thresholds.base[0]), itemStyle: { color: "rgba(156,161,173,0.10)" }, label: { color: C.text2 } }, { xAxis: addDays(x.window_start, -D.thresholds.base[1]) }],
            [{ name: "賽期", xAxis: x.window_start, itemStyle: { color: "rgba(255,232,102,0.12)" }, label: { color: C.yellow } }, { xAxis: x.window_end }],
            [{ name: "事後期", xAxis: addDays(x.window_end, D.thresholds.post[0]), itemStyle: { color: "rgba(156,161,173,0.10)" }, label: { color: C.text2 } }, { xAxis: addDays(x.window_end, D.thresholds.post[1]) }],
          ] } },
        { name: "其中賽事標註文", type: "bar", data: tg, barMaxWidth: 10, barGap: "-100%", itemStyle: { color: C.s4, borderRadius: [4, 4, 0, 0] } },
      ],
    });
  }

  /* ---------------- 異常高峰 ---------------- */
  let spikeBoard;
  function spikesInit() {
    const order = D.ranking.map((r) => r.board);
    spikeBoard = order[0];
    $("#spike-chips").innerHTML = order.map((b) => `<button class="chip" data-b="${b}">${b} <span class="tier">${D.spikes[b].length}</span></button>`).join("");
    $("#spike-chips").querySelectorAll(".chip").forEach((el) => el.addEventListener("click", () => { spikeBoard = el.dataset.b; drawSpikes(); }));
    drawSpikes();
  }
  function drawSpikes() {
    document.querySelectorAll("#spike-chips .chip").forEach((el) => el.classList.toggle("on", el.dataset.b === spikeBoard));
    const arr = D.spikes[spikeBoard];
    $("#spike-list").innerHTML = arr.length ? arr.map((s) => `<div class="spike">
      <div class="when">${s.start === s.end ? s.start : `${s.start} ~ ${s.end.slice(5)}`}</div>
      <div class="ratio">${fmt(s.peak_posts)} 篇 ×${s.ratio}</div>
      <div class="what">${s.event ? `◆ ${esc(s.event)}（該段 ${pct(s.event_share)} 文章被標為此賽事）` : "<span class='muted'>沒有對應的標記賽事</span>"}${s.topics.length ? `　<span class="muted">主題：${s.topics.join("、")}</span>` : ""}</div>
      <div class="titles">${s.top_titles.map((t) => `<div>${t.nrec >= 100 ? '<span class="bao">爆</span>' : `<span class="num">${t.nrec}</span>`} ${esc(t.title)}</div>`).join("")}</div>
    </div>`).join("") : `<p class="muted">${spikeBoard} 在研究期間沒有達到門檻的爆量日。</p>`;
  }

  /* ---------------- 主題 ---------------- */
  function topicsTable() {
    const names = D.topic_names;
    const mx = Object.fromEntries(names.map((n) => [n, Math.max(...D.ranking.map((r) => D.topics[r.board][n]))]));
    $("#topic-table").innerHTML = `<thead><tr><th class="l">看板</th>${names.map((n) => `<th>${n}</th>`).join("")}</tr></thead><tbody>${D.ranking.map((r) => `<tr><td class="l bname">${r.board}</td>${names.map((n) => { const v = D.topics[r.board][n]; return `<td${v === mx[n] && v > 0 ? ' style="color:var(--ptt-yellow);font-weight:600"' : ""}>${pct(v, 1)}</td>`; }).join("")}</tr>`).join("")}</tbody>`;
  }

  /* ---------------- Google Trends ---------------- */
  function trendsSection() {
    const tr = D.trends || [];
    if (!tr.length) {
      $("#trends-body").innerHTML = `<p class="muted">尚未匯入 Google Trends 資料。做法：在 Google Trends 選「台灣、過去 5 年」或自訂 ${META.start}～${META.end}，每個看板查一個代表詞（例如 Baseball→「中職」、Badminton→「羽球」），下載「時間趨勢」CSV 存成 <code>data/trends/&lt;看板&gt;.csv</code>，再執行 <code>uv run ptt_volume/analyze.py</code>。程式會比較兩者的週序列相關係數與前後 2 週的領先／落後。</p>`;
      return;
    }
    $("#trends-body").innerHTML = `<p class="sub">兩條線各自以平均=100 指數化後畫在同一軸（不用雙軸）。相關係數為週資料；「領先」欄是 Trends 平移 −2～+2 週中相關最高的位移。</p>
      <div class="chips" id="tr-chips">${tr.map((t, i) => `<button class="chip ${i ? "" : "on"}" data-i="${i}">${t.board}</button>`).join("")}</div>
      <div id="tr-chart" style="height:300px" role="img" aria-label="PTT 與 Google Trends 指數"></div>
      <div class="table-wrap"><table class="bbs-table compact"><thead><tr><th class="l">看板</th><th class="l">Trends 詞</th><th>週數</th><th>Pearson r</th><th>Spearman ρ</th><th>最佳位移（週）</th></tr></thead><tbody>${tr.map((t) => { const best = Object.entries(t.lags).sort((a, b) => b[1] - a[1])[0]; return `<tr><td class="l bname">${t.board}</td><td class="l">${esc(t.term)}</td><td>${t.weeks}</td><td>${t.pearson}</td><td>${t.spearman}</td><td>${best[0]}（r=${best[1]}）</td></tr>`; }).join("")}</tbody></table></div>`;
    const draw = (i) => {
      const t = tr[i];
      const n = (a) => { const m = a.reduce((x, y) => x + y, 0) / a.length || 1; return a.map((v) => +(100 * v / m).toFixed(1)); };
      chart("tr-chart").setOption({
        ...base(), grid: { left: 44, right: 110, top: 16, bottom: 30 },
        tooltip: { trigger: "axis", ...tipStyle() },
        xAxis: { type: "category", data: t.week, ...axisCommon(), splitLine: { show: false } }, yAxis: { type: "value", ...axisCommon() },
        series: [
          { name: `PTT ${t.board}`, type: "line", showSymbol: false, data: n(t.ptt), lineStyle: { width: 2 }, itemStyle: { color: C.s1 }, endLabel: { show: true, formatter: "PTT", color: C.text } },
          { name: "Google Trends", type: "line", showSymbol: false, data: n(t.trend), lineStyle: { width: 2 }, itemStyle: { color: C.s2 }, endLabel: { show: true, formatter: "Trends", color: C.text } },
        ],
      }, true);
    };
    document.querySelectorAll("#tr-chips .chip").forEach((el) => el.addEventListener("click", () => {
      document.querySelectorAll("#tr-chips .chip").forEach((x) => x.classList.toggle("on", x === el)); draw(+el.dataset.i);
    }));
    draw(0);
  }

  /* ---------------- 方法：成本、查證、抽查、品質 ---------------- */
  function kv(rows) { return `<table class="kvtable">${rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("")}</table>`; }
  function methodBoxes() {
    const est = (D.cost && D.cost.estimate) || {};
    const runs = (D.cost && D.cost.runs) || {};
    const r = [];
    if (est.fetch_requests) r.push(["事前估算：列表頁請求數", fmt(est.fetch_requests)], ["事前估算：耗時", `${est.fetch_hours} 小時（實測 ${est.measured_sec_per_request} 秒/請求）`], ["事前估算：下載量", `${est.fetch_megabytes} MB`]);
    if (est.plan_requests) r.push(["估算階段本身（二分搜尋頁碼）", `${est.plan_requests} 次請求、${est.plan_wall_seconds} 秒`]);
    for (const a of (D.cost && D.cost.estimate_addons) || []) r.push([`補估（${a.boards.join("、")}）`, `估算 ${a.plan_requests} 次請求；擷取約 ${fmt(a.fetch_requests)} 頁、${a.fetch_hours} 小時、${a.fetch_megabytes} MB`]);
    const NAMES = { plan: "估算階段", fetch: "擷取列表頁", verify: "查證文章頁" };
    for (const [k, v] of Object.entries(runs)) {
      const n = (v.passes || []).length;
      const parts = n > 1 ? `（分 ${n} 次：${v.passes.map((p) => fmt(p.requests)).join(" + ")}）` : "";
      r.push([`實際：${NAMES[k] || k}`, `${fmt(v.requests)} 次請求${parts}、${(v.wall_seconds / 60).toFixed(1)} 分、重試 ${v.retries}、失敗 ${v.errors}、${(v.bytes / 1e6).toFixed(1)} MB`]);
    }
    $("#cost-box").innerHTML = r.length ? kv(r) : `<p class="muted">尚無擷取紀錄。</p>`;
    const v = D.verify;
    $("#verify-box").innerHTML = v ? kv([
      ["抽查篇數", `${v.n}（每板 10 篇，固定隨機種子）`],
      ["發文時間一致", `${v.time["一致"] || 0} / ${v.n}`],
      ["推噓數一致", `${v.nrec["一致"] || 0} / ${v.n}`],
      ["推噓數小差異（≤2）", `${v.nrec["小差異"] || 0}`],
      ["推噓數不一致", `${v.nrec["不一致"] || 0}`],
      ["時間無法核對（文章頁無時間欄）", `${(v.time["無法核對"] || 0)}`],
    ]) + `<p class="muted">推噓數不一致的 3 篇都是文字轉播／賽程串：列表頁分數偏低，所以爆文數是保守下限。逐篇明細與原因：<a href="docs/查證紀錄.md">docs/查證紀錄.md</a></p>` : `<p class="muted">尚未執行查證。</p>`;
    const a = D.audit;
    $("#audit-box").innerHTML = a ? kv([
      ["抽查樣本（全看板，最近通過的一輪）", `${a.sample} 篇（有標註 ${a.tagged_checked}、事件期間未標註 ${a.untagged_checked}）`],
      ["標註精確率", pct(a.precision, 1)],
      ["事件期間漏標率", pct(a.miss_rate, 1)],
      ["驗收門檻", "精確率 ≥ 90%、漏標率 ≤ 15%"],
    ]) + (a.football_limitation ? `<p class="muted">足球（WorldCup 板）：${a.football_limitation}</p>` : "") + (Array.isArray(a.rounds) ? `<ul class="muted">${a.rounds.map((r) => `<li>第 ${r.round} 輪（${r.scope ? r.scope + "，" : "全看板，"}規則 v${r.rules_version}${r.seed ? "，種子 " + r.seed : ""}，${r.sample} 篇）：精確率 ${pct(r.precision, 1)}${r.miss_rate == null ? "" : "、漏標率 " + pct(r.miss_rate, 1)} → ${r.passed === null || r.passed === undefined ? (r.note || "只驗收規則變動") : r.passed ? "通過" : "未過，依 Subagent 建議修改規則後換種子重抽"}</li>`).join("")}</ul>` : "") : `<p class="muted">尚未抽查。</p>`;
    const q = D.quality.boards || {};
    const tot = Object.values(q).reduce((s, x) => ({ del: s.del + x.deleted, all: s.all + x.posts_in_range, mm: s.mm + x.mmdd_mismatch, miss: s.miss + (x.missing_pages || 0) }), { del: 0, all: 0, mm: 0, miss: 0 });
    $("#quality-box").innerHTML = kv([
      ["研究期間文章（含刪文）", fmt(tot.all)],
      ["刪文（只計數、無標題）", `${fmt(tot.del)}（${pct(tot.del / (tot.all || 1), 1)}）`],
      ["列表日期欄 ≠ 時間戳日期", fmt(tot.mm)],
      ["缺頁（擷取失敗未補）", fmt(tot.miss)],
    ]);
  }
})();
