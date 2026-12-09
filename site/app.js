/* Dashboard. All text from the data file is inserted with .text() /
   textContent only: story titles and terms are data, never markup. */
(function () {
  "use strict";

  const GROUP_VARS = ["--g1", "--g2", "--g3"];
  const root = document.querySelector(".viz-root");
  const css = (v) => getComputedStyle(root).getPropertyValue(v).trim();
  const fmt = d3.format(",");
  const pct = (x, digits = 1) => (x == null ? "–" : (100 * x).toFixed(digits) + "%");
  const tip = document.getElementById("tooltip");

  let DATA, LABELS = {}, groupColor = {}, groupLabel = {}, groupShort = {}, termLabel = {};

  Promise.all([
    d3.json("data/aggregates.json"),
    d3.json("labels.json").catch(() => ({})),
  ]).then(([data, labels]) => {
    DATA = data;
    LABELS = (labels && labels.topics) || {};
    data.groups.forEach((g) => { groupLabel[g.key] = g.label; groupShort[g.key] = g.short || g.label; });
    data.terms.forEach((t) => { termLabel[t.key] = t.label; });
    setColors();
    renderAll();
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { setColors(); renderAll(); });
    let w = window.innerWidth;
    window.addEventListener("resize", debounce(() => { if (window.innerWidth !== w) { w = window.innerWidth; renderTimeline(); } }, 150));
  }).catch((e) => {
    document.getElementById("range").textContent = "Could not load data/aggregates.json. Run the collection workflow first.";
    console.error(e);
  });

  function setColors() {
    DATA.groups.forEach((g, i) => { groupColor[g.key] = css(GROUP_VARS[i]); });
  }

  function renderAll() {
    const r = DATA.range;
    d3.select("#range").text(`${r.start} to ${r.end} · generated ${DATA.generated_at.replace("T", " ")} UTC · ${fmt(DATA.coverage.stories)} stories, ${fmt(DATA.coverage.comments)} comments`);
    renderTimeline();
    renderTopics();
    renderDistinctive();
    renderTone();
    renderCoverage();
    renderMethod();
  }

  // ------------------------------------------------------------ helpers
  function debounce(fn, ms) { let t; return () => { clearTimeout(t); t = setTimeout(fn, ms); }; }

  function legend(sel, kind) {
    const L = d3.select(sel).html("");
    DATA.groups.forEach((g) => {
      const k = L.append("span").attr("class", "key");
      k.append("span").attr("class", kind === "line" ? "line-key" : "rect-key").style("background", groupColor[g.key]);
      k.append("span").text(g.label);
    });
  }

  function showTip(evt, build) {
    tip.innerHTML = "";
    build(d3.select(tip));
    tip.hidden = false;
    moveTip(evt);
  }
  function moveTip(evt) {
    let x, y;
    if (evt && evt.clientX != null && evt.type !== "focus") { x = evt.clientX; y = evt.clientY; }
    else { const b = evt.target.getBoundingClientRect(); x = b.left + b.width / 2; y = b.top; }
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let left = x + 14, top = y + 14;
    if (left + w > window.innerWidth - 8) left = x - w - 14;
    if (top + h > window.innerHeight - 8) top = y - h - 14;
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }
  function hideTip() { tip.hidden = true; }

  function table(sel, columns, rows) {
    const t = d3.select(sel).html("").append("table");
    t.append("thead").append("tr").selectAll("th").data(columns).join("th")
      .attr("class", (c) => (c.num ? "num" : null)).attr("scope", "col").text((c) => c.label);
    const tr = t.append("tbody").selectAll("tr").data(rows).join("tr");
    tr.selectAll("td").data((r) => columns.map((c) => ({ c, r }))).join("td")
      .attr("class", (d) => [d.c.num ? "num" : "", d.c.cls || ""].join(" ").trim() || null)
      .each(function (d) {
        if (d.c.render) d.c.render(d3.select(this), d.r);
        else d3.select(this).text(d.c.value(d.r));
      });
    return t;
  }

  function groupCell(cell, keys) {
    keys.forEach((k, i) => {
      if (i) cell.append("span").text(", ");
      cell.append("span").attr("class", "swatch").style("background", groupColor[k]);
      cell.append("span").text(groupLabel[k]);
    });
  }

  // ------------------------------------------------------------ timeline
  let measure = "stories";
  d3.selectAll("#timeline .controls button").on("click", function () {
    measure = this.dataset.measure;
    d3.selectAll("#timeline .controls button").attr("aria-checked", function () { return String(this.dataset.measure === measure); });
    renderTimeline();
  });

  function renderTimeline() {
    const T = DATA.timeline, Q = T.quarters;
    legend("#timeline-legend", "line");
    const el = document.getElementById("timeline-chart");
    const width = Math.max(320, el.clientWidth), height = 300;
    const m = { top: 12, right: width < 560 ? 40 : 170, bottom: 34, left: 44 };
    const series = DATA.groups.map((g) => ({ key: g.key, values: T.groups[g.key][measure] }));
    const x = d3.scalePoint().domain(Q).range([m.left, width - m.right]).padding(0.2);
    const ymax = d3.max(series, (s) => d3.max(s.values)) || 1;
    const y = d3.scaleLinear().domain([0, ymax]).nice().range([height - m.bottom, m.top]);

    const svg = d3.select(el).html("").append("svg").attr("viewBox", `0 0 ${width} ${height}`)
      .attr("role", "img").attr("aria-label", `Line chart of ${measure} per quarter for each term group. The table view below has the same numbers.`);
    svg.append("g").attr("class", "grid").attr("transform", `translate(${m.left},0)`)
      .call(d3.axisLeft(y).ticks(5).tickSize(-(width - m.left - m.right)).tickFormat(""));
    svg.append("g").attr("class", "axis").attr("transform", `translate(${m.left},0)`)
      .call(d3.axisLeft(y).ticks(5).tickFormat(d3.format(",d")).tickSizeOuter(0)).call((g) => g.select(".domain").remove());
    const every = Math.ceil(Q.length / Math.max(2, Math.floor((width - m.left - m.right) / 64)));
    svg.append("g").attr("class", "axis").attr("transform", `translate(0,${height - m.bottom})`)
      .call(d3.axisBottom(x).tickValues(Q.filter((q, i) => i % every === 0)).tickFormat((q) => q.replace("-", " ")).tickSizeOuter(0));

    const partialIdx = Q.indexOf(T.partial_quarter);
    const line = d3.line().x((d, i) => x(Q[i])).y((d) => y(d));
    series.forEach((s) => {
      const solidEnd = partialIdx > 0 ? partialIdx : Q.length;
      const solid = s.values.map((v, i) => (i < solidEnd ? v : null));
      svg.append("path").attr("fill", "none").attr("stroke", groupColor[s.key]).attr("stroke-width", 2)
        .attr("stroke-linejoin", "round").attr("stroke-linecap", "round")
        .attr("d", line.defined((d) => d != null)(solid));
      if (partialIdx > 0) {
        const tail = s.values.map((v, i) => (i >= partialIdx - 1 ? v : null));
        svg.append("path").attr("fill", "none").attr("stroke", groupColor[s.key]).attr("stroke-width", 2)
          .attr("stroke-dasharray", "4 4").attr("stroke-linecap", "round")
          .attr("d", line.defined((d) => d != null)(tail));
      }
    });

    // End labels with simple collision avoidance (leader lines when moved).
    const last = Q.length - 1;
    const ends = series.map((s) => ({ key: s.key, y0: y(s.values[last]), y: y(s.values[last]), v: s.values[last] }))
      .sort((a, b) => a.y0 - b.y0);
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 15) ends[i].y = ends[i - 1].y + 15;
    const lx = x(Q[last]);
    ends.forEach((e) => {
      svg.append("circle").attr("cx", lx).attr("cy", e.y0).attr("r", 4).attr("fill", groupColor[e.key])
        .attr("stroke", css("--surface-1")).attr("stroke-width", 2);
      if (Math.abs(e.y - e.y0) > 1) svg.append("line").attr("x1", lx + 6).attr("x2", lx + 14).attr("y1", e.y0).attr("y2", e.y).attr("stroke", css("--axis"));
      svg.append("text").attr("x", lx + 16).attr("y", e.y).attr("dy", "0.35em")
        .style("fill", css("--text-primary")).text(width < 560 ? fmt(e.v) : `${fmt(e.v)} ${groupShort[e.key]}`);
    });

    // Crosshair + one tooltip listing every series.
    const cross = svg.append("line").attr("y1", m.top).attr("y2", height - m.bottom)
      .attr("stroke", css("--axis")).attr("visibility", "hidden");
    const dots = svg.append("g");
    const overlay = svg.append("rect").attr("x", m.left).attr("y", m.top)
      .attr("width", width - m.left - m.right).attr("height", height - m.top - m.bottom)
      .attr("fill", "transparent").attr("tabindex", 0)
      .attr("aria-label", "Chart area. Use left and right arrow keys to step through quarters.");
    let idx = last;
    function show(i, evt) {
      idx = Math.max(0, Math.min(last, i));
      const q = Q[idx], cx = x(q);
      cross.attr("x1", cx).attr("x2", cx).attr("visibility", "visible");
      dots.selectAll("circle").data(series).join("circle").attr("cx", cx).attr("cy", (s) => y(s.values[idx]))
        .attr("r", 4).attr("fill", (s) => groupColor[s.key]).attr("stroke", css("--surface-1")).attr("stroke-width", 2);
      showTip(evt, (t) => {
        t.append("div").attr("class", "tt-h").text(q.replace("-", " ") + (q === T.partial_quarter ? " (in progress)" : "") + ` · ${measure}`);
        series.forEach((s) => {
          const r = t.append("div").attr("class", "tt-r");
          r.append("span").attr("class", "tt-k").style("background", groupColor[s.key]);
          r.append("b").text(fmt(s.values[idx]));
          r.append("span").attr("class", "tt-s").text(groupLabel[s.key]);
        });
      });
    }
    function hide() { cross.attr("visibility", "hidden"); dots.selectAll("*").remove(); hideTip(); }
    overlay.on("pointermove", (evt) => {
      const [px] = d3.pointer(evt);
      const i = d3.minIndex(Q, (q) => Math.abs(x(q) - px));
      show(i, evt);
    }).on("pointerleave", hide)
      .on("focus", (evt) => show(idx, evt)).on("blur", hide)
      .on("keydown", (evt) => {
        if (evt.key === "ArrowLeft" || evt.key === "ArrowRight") {
          evt.preventDefault();
          show(idx + (evt.key === "ArrowRight" ? 1 : -1), { target: overlay.node(), type: "focus" });
        }
      });

    // Table view: groups (stories + comments) and individual terms (stories).
    const cols = [{ label: "Quarter", value: (r) => r.q + (r.q === T.partial_quarter ? " (in progress)" : "") }];
    DATA.groups.forEach((g) => {
      cols.push({ label: `${g.label}: stories`, num: true, value: (r) => fmt(T.groups[g.key].stories[r.i]) });
      cols.push({ label: "comments", num: true, value: (r) => fmt(T.groups[g.key].comments[r.i]) });
    });
    DATA.terms.forEach((t) => cols.push({ label: `${t.label} (stories)`, num: true, value: (r) => fmt(T.terms[t.key][r.i]) }));
    table("#timeline-table", cols, Q.map((q, i) => ({ q, i })));
  }

  // ------------------------------------------------------------ topics
  function renderTopics() {
    const TP = DATA.topics;
    d3.select("#topics-note").text(
      `One NMF model fitted on all ${fmt(TP.docs)} documents (stories and capped comments) at k = ${TP.k}, ` +
      `with a vocabulary of ${fmt(TP.vocabulary_size)} unigrams and bigrams. Each card lists the topic's raw top terms first, ` +
      `with bar length showing weight relative to the top term. Topics are numbered, not named. A label appears only if one ` +
      `has been written by hand in labels.json, and it is shown after the terms. "Documents" counts the documents for which this is the strongest topic.`);
    const grid = d3.select("#topic-grid").html("");
    TP.topics.forEach((t) => {
      const c = grid.append("article").attr("class", "topic");
      const h = c.append("div").attr("class", "topic-head");
      h.append("h3").text(`Topic ${t.topic}`);
      h.append("span").attr("class", "meta").text(`${fmt(t.dominant_docs)} documents`);
      t.terms.forEach((x) => {
        const r = c.append("div").attr("class", "term-row");
        r.append("span").attr("class", "t").text(x.term);
        r.append("div").attr("class", "b").style("width", `${Math.max(2, x.weight * 100)}%`)
          .attr("title", `weight ${x.weight.toFixed(2)}`);
      });
      const lab = LABELS[String(t.topic)];
      if (lab) {
        const p = c.append("p").attr("class", "label");
        p.append("b").text("Label (hand-written): ");
        p.append("span").text(lab);
      }
      c.append("div").attr("class", "mini-h").text("Mean topic weight within each group");
      const maxShare = d3.max(Object.values(t.group_share).filter((v) => v != null)) || 1;
      DATA.groups.forEach((g) => {
        const v = t.group_share[g.key];
        const r = c.append("div").attr("class", "gshare-row");
        r.append("span").text(g.short || g.label).attr("title", g.label);
        r.append("div").attr("class", "b").style("background", groupColor[g.key])
          .style("width", `${v == null ? 0 : Math.max(1, (100 * v) / Math.max(maxShare, 0.25))}%`);
        r.append("span").attr("class", "v").text(pct(v));
      });
      if (t.example_titles.length) {
        const d = c.append("details");
        d.append("summary").text(`Story titles weighted toward this topic (${t.example_titles.length})`);
        const ul = d.append("ul");
        t.example_titles.forEach((tt) => ul.append("li").text(tt));
      }
    });
  }

  // ------------------------------------------------------------ distinctive
  function renderDistinctive() {
    const D = DATA.distinctive;
    d3.select("#distinctive-note").text(
      "Words used more in one group than in the other, measured as a log-odds ratio with an " +
      "informative Dirichlet prior (Monroe, Colaresi & Quinn 2008). Bars show the z-score, and the number on the right is " +
      `the raw count. A term is listed only if it appears in at least ${D.min_threads} different threads within that group, so ` +
      "one thread's vocabulary can't top a column. The search terms themselves and stopwords are excluded. A story that matches both groups, and its " +
      "comments, counts toward both columns. The smaller group produces smaller z-scores, so compare the " +
      "order within a column, not bar lengths across columns.");
    const grid = d3.select("#dist-grid").html("");
    const zmax = d3.max(Object.values(D.groups), (g) => d3.max(g.terms, (t) => t.z)) || 1;
    DATA.groups.filter((g) => D.groups[g.key]).forEach((g) => {
      const G = D.groups[g.key];
      const col = grid.append("div").attr("class", "dist-col");
      const h = col.append("h3");
      h.append("span").attr("class", "swatch").style("background", groupColor[g.key]);
      h.append("span").text(g.label);
      col.append("div").attr("class", "meta").text(`${fmt(G.tokens)} tokens after stopwords`);
      if (!G.terms.length) col.append("p").attr("class", "note").text("Not enough text in this group.");
      G.terms.forEach((t) => {
        const r = col.append("div").attr("class", "dist-row").attr("tabindex", 0)
          .attr("aria-label", `${t.term}: z ${t.z.toFixed(1)}, count ${t.count}, ${t.per_10k} per 10k tokens here vs ${t.rest_per_10k} in the other group`);
        r.append("span").attr("class", "t").text(t.term);
        r.append("div").attr("class", "b").style("background", groupColor[g.key])
          .style("width", `${Math.max(1, (100 * Math.max(0, t.z)) / zmax)}%`);
        r.append("span").attr("class", "v").text(fmt(t.count));
        const tt = (evt) => showTip(evt, (s) => {
          s.append("div").attr("class", "tt-h").text(`${t.term} · ${g.label}`);
          [["z-score", t.z.toFixed(2)], ["count", fmt(t.count)], ["per 10k tokens, this group", t.per_10k],
           ["per 10k tokens, other group", t.rest_per_10k]].forEach(([k, v]) => {
            const rr = s.append("div").attr("class", "tt-r");
            rr.append("b").text(v);
            rr.append("span").attr("class", "tt-s").text(k);
          });
        });
        r.on("pointermove", tt).on("pointerleave", hideTip).on("focus", tt).on("blur", hideTip);
      });
    });
    d3.select("#distinctive-excluded").text((D.excluded || []).map((x) =>
      `${groupLabel[x.group]} is excluded from this comparison because its sample is too small ` +
      `(${fmt(x.stories)} ${x.stories === 1 ? "story" : "stories"}, ${fmt(x.comments)} ${x.comments === 1 ? "comment" : "comments"}).`).join(" "));
  }

  // ------------------------------------------------------------ tone
  function renderTone() {
    const TN = DATA.tone;
    d3.select("#tone-note").text(TN.note + ` Scores of ${TN.thresholds[1]} or above count as positive, ${TN.thresholds[0]} or below as negative.`);
    const L = d3.select("#tone-legend").html("");
    [["Negative", "--tone-neg"], ["Neutral", "--tone-neu"], ["Positive", "--tone-pos"]].forEach(([n, v]) => {
      const k = L.append("span").attr("class", "key");
      k.append("span").attr("class", "rect-key").style("background", css(v));
      k.append("span").text(n);
    });
    const box = d3.select("#tone-bars").html("");
    DATA.groups.forEach((g) => {
      const G = TN.groups[g.key];
      const row = box.append("div").attr("class", "tone-row");
      const lab = row.append("div");
      lab.append("span").attr("class", "swatch").style("background", groupColor[g.key]);
      lab.append("span").text(g.label);
      lab.append("div").attr("class", "n").text(`${fmt(G.n)} documents · mean compound ${G.mean_compound == null ? "–" : G.mean_compound.toFixed(2)}`);
      const seg = row.append("div").attr("class", "seg").attr("role", "img")
        .attr("aria-label", `${g.label}: ${G.negative} negative, ${G.neutral} neutral, ${G.positive} positive`);
      [["neg", "negative"], ["neu", "neutral"], ["pos", "positive"]].forEach(([c, k]) => {
        const share = G.n ? G[k] / G.n : 0;
        if (!share) return;
        const d = seg.append("div").attr("class", c).style("flex", `${share} 0 0`);
        if (share >= 0.08) d.text(pct(share, 0));
        const tt = (evt) => showTip(evt, (s) => {
          s.append("div").attr("class", "tt-h").text(`${g.label} · ${k}`);
          const rr = s.append("div").attr("class", "tt-r");
          rr.append("b").text(pct(share));
          rr.append("span").attr("class", "tt-s").text(`${fmt(G[k])} of ${fmt(G.n)}`);
        });
        d.on("pointermove", tt).on("pointerleave", hideTip);
      });
    });
    const Q = DATA.timeline.quarters;
    const cols = [{ label: "Quarter", value: (r) => r.q }];
    DATA.groups.forEach((g) => {
      cols.push({ label: `${g.label}: neg`, num: true, value: (r) => fmt(TN.groups[g.key].by_quarter[r.i].negative) });
      cols.push({ label: "neu", num: true, value: (r) => fmt(TN.groups[g.key].by_quarter[r.i].neutral) });
      cols.push({ label: "pos", num: true, value: (r) => fmt(TN.groups[g.key].by_quarter[r.i].positive) });
    });
    table("#tone-table", cols, Q.map((q, i) => ({ q, i })));
  }

  // ------------------------------------------------------------ coverage
  let showAllThreads = false;
  function renderCoverage() {
    const C = DATA.coverage;
    const S = d3.select("#cov-stats").html("");
    [["Documents", fmt(C.documents)], ["Stories", fmt(C.stories)], ["Comments kept", fmt(C.comments)],
     ["Threads over the cap", fmt(C.threads_capped)], ["Comments dropped by cap", fmt(C.comments_dropped_by_cap)],
     ["Top 10 threads' share", pct(C.top10_thread_share)]].forEach(([l, v]) => {
      const s = S.append("div").attr("class", "stat");
      s.append("div").attr("class", "label").text(l);
      s.append("div").attr("class", "value").text(v);
    });

    table("#cov-terms", [
      { label: "Term", value: (r) => r.label },
      { label: "Group", render: (c, r) => groupCell(c, [r.group]) },
      { label: "Algolia hits", num: true, value: (r) => fmt(r.algolia_hits) },
      { label: "Kept stories", num: true, value: (r) => fmt(r.kept_stories) },
      { label: "URL only", num: true, value: (r) => fmt(r.url_only_excluded) },
      { label: "Rejected", num: true, value: (r) => fmt(r.rejected) },
      { label: "Rejected, by near-match", value: (r) => Object.entries(r.rejected_breakdown).map(([k, v]) => `${k} ${v}`).join(", ") || "–" },
      { label: "Comments", num: true, value: (r) => fmt(r.comments) },
      { label: "Share of corpus", num: true, value: (r) => pct(r.share_of_corpus) },
    ], C.terms);

    table("#cov-groups", [
      { label: "Group", render: (c, r) => groupCell(c, [r.group]) },
      { label: "Stories", num: true, value: (r) => fmt(r.stories) },
      { label: "Comments", num: true, value: (r) => fmt(r.comments) },
      { label: "Share of corpus", num: true, value: (r) => pct(r.share_of_corpus) },
    ], C.groups);

    table("#cov-overlap", [
      { label: "Groups matched", render: (c, r) => groupCell(c, r.groups) },
      { label: "Stories", num: true, value: (r) => fmt(r.stories) },
    ], C.overlap);

    d3.select("#cov-thread-note").text(
      `Each thread contributes its story plus at most ${C.comment_cap} comments, sampled at random with a fixed seed. ` +
      `Share of corpus = (1 + comments kept) ÷ ${fmt(C.documents)} documents. Threads are labelled T1, T2, and so on by size, with no links.`);
    const maxShare = d3.max(C.threads, (t) => t.share_of_corpus) || 1;
    const rows = showAllThreads ? C.threads : C.threads.slice(0, 25);
    table("#cov-threads", [
      { label: "", value: (r) => r.label },
      { label: "Story title", cls: "title", value: (r) => r.title },
      { label: "Quarter", cls: "nowrap", value: (r) => r.quarter.replace("-", " ") },
      { label: "Groups", render: (c, r) => groupCell(c, r.groups) },
      { label: "Comments kept / total", num: true, value: (r) => `${fmt(r.comments_kept)} / ${fmt(r.comments_total)}` },
      { label: "Share of corpus", num: true, render: (c, r) => {
          const w = c.append("div").attr("class", "share-cell");
          w.append("div").attr("class", "share-bar").style("width", `${(60 * r.share_of_corpus) / maxShare}px`);
          w.append("span").text(pct(r.share_of_corpus, 2));
        } },
    ], rows);
    d3.select("#threads-more")
      .style("display", C.threads.length > 25 ? null : "none")
      .text(showAllThreads ? "Show top 25 threads" : `Show all ${fmt(C.threads.length)} threads`)
      .on("click", () => { showAllThreads = !showAllThreads; renderCoverage(); });
  }

  // ------------------------------------------------------------ method
  function renderMethod() {
    const C = DATA.coverage, TP = DATA.topics;
    const items = [
      `Source: the Algolia Hacker News Search API, stories created ${DATA.range.start} to ${DATA.range.end}. Requests are paused at least one second apart.`,
      "Queries, sent as quoted phrases: " + DATA.terms.map((t) => `${t.query} (${groupLabel[t.group]})`).join("; ") + ".",
      "Exact-match filter: Algolia's search is typo-tolerant, so every hit is re-checked with a regular expression against the story's title and text. " +
        "Group 2 accepts \"AI crawler\" as well as \"AI crawlers\". \"robots.txt\" + AI requires both robots.txt and the whole, upper-case word AI in the same story. " +
        "Pay per crawl also accepts hyphens (\"pay-per-crawl\"). ClaudeBot has to be spelled exactly, so lookalikes such as Clawdbot or Moltbot are rejected. " +
        "A story whose only mention is inside its link is excluded.",
      `Comments: every comment in a matching story's thread is eligible, whether or not it uses the term. Deleted and dead comments are dropped. ` +
        `Threads with more than ${C.comment_cap} comments are sampled down to ${C.comment_cap}, using a random sample seeded by thread. Comments inherit their story's groups.`,
      "Groups are kept separate. A story that matches several groups counts in each of them, and the overlap table shows how often that happens.",
      "Text preparation: HTML, code blocks, URLs, @mentions and quoted lines (lines starting with \">\", which repeat another commenter) are removed before analysis. " +
        "Usernames that appear as words are scrubbed from the vocabulary: any handle seen in the collected threads that is rare as a word, " +
        `which came to ${fmt(DATA.privacy.handle_tokens_scrubbed)} token occurrences this run. ` +
        "\"user agent\", \"user-agent\" and \"useragent\" are merged into one token, user_agent, so they stay separate from \"agent\" as in AI agents.",
      "Stopwords: scikit-learn's English list, a long custom list of conversational filler and web boilerplate, and the search terms themselves.",
      `Topics: TF-IDF (unigrams and bigrams, min_df ${TP.params.min_df}, max_df ${TP.params.max_df}, sublinear tf), then NMF with k = ${TP.k}, nndsvd init and a fixed random state. ` +
        "Topics come from word co-occurrence, not meaning. Refitting on new data can reorder them or change them.",
      "Tone: vaderSentiment's compound score for each document. VADER is a word list tuned on social media, and it measures tone of wording, not stance or agreement.",
      `Distinctive terms: ${DATA.distinctive.method}. Only documents in those two groups take part, and words must appear at least ` +
        `${DATA.distinctive.min_count} times across them. A term is listed for a group only if it appears in at least ` +
        `${DATA.distinctive.min_threads} different threads within that group. ` +
        (DATA.distinctive.excluded || []).map((x) => `${groupLabel[x.group]} is left out because its sample is too small.`).join(" "),
      "No language model reads or summarises the posts. Collected text is treated as data only, and nothing in it is followed as an instruction.",
      "Not published: usernames, pseudonyms, post IDs, links to threads, story body text and comment text. Raw text exists only inside the collection job's memory and is not stored. There is no download or export.",
    ];
    const ul = d3.select("#method-body").html("").append("ul");
    items.forEach((t) => ul.append("li").text(t));
  }
})();
