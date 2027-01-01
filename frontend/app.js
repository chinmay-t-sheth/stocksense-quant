"use strict";

// All dynamic content is inserted as text nodes, never as HTML.

const MAX_HISTORY = 6;
const EXAMPLES = [
  "Which companies have the highest ROE?",
  "Compare TCS, Infosys and Wipro",
  "Banks with P/E under 15",
  "Which companies make two-wheelers?",
  "Compare sectors by median P/E",
  "Biggest intraday movers",
];
const STAGES = {
  understanding: "Reading your question",
  looking_up: "Looking up the data",
  writing: "Writing the answer",
};

const $ = (id) => document.getElementById(id);

// SVG helper hoisted here so both the backtest equity chart and the company price chart can use it.
const svg = (tag, attributes, text) => {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
};

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

const number = (value, digits) => value.toLocaleString("en-IN", {
  minimumFractionDigits: digits, maximumFractionDigits: digits,
});

function format(unit, value) {
  if (value === null || value === undefined || value === "") return "—";
  switch (unit) {
    case "inr": return `₹${number(value, 2)}`;
    case "crore": return `₹${number(value, 0)} Cr`;
    case "pct": return `${value.toFixed(2)}%`;
    case "ratio": return value.toFixed(2);
    case "score": return value.toFixed(1);
    default: return String(value);
  }
}

const day = (iso) => (iso ? new Date(iso).toLocaleDateString("en-IN",
  { day: "numeric", month: "short", year: "numeric" }) : "unknown date");

const companyLink = (symbol) => el("a", { class: "symbol", href: `#/company/${encodeURIComponent(symbol)}` }, symbol);

const signed = (value, digits = 2) => `${value >= 0 ? "+" : "−"}${number(Math.abs(value), digits)}%`;

const sentence = (text) => (text ? text[0] + text.slice(1).toLowerCase() : "—");

/* ---------- small scales and charts ---------- */

// Where a value sits between two ends (0 to 1), or null when that is unknown.
function share(value, low, high) {
  if ([value, low, high].some((v) => v === null || v === undefined) || high <= low) return null;
  return Math.max(0, Math.min(1, (value - low) / (high - low)));
}

// Decorative: the same figure is always available as text beside it or in its label.
function scale(position, { width = 72, height = 12, bar = false, label = null } = {}) {
  const middle = height / 2;
  const at = (bar ? 0 : 2) + position * (width - (bar ? 0 : 4));
  const node = svg("svg", { class: "scale", width, height, viewBox: `0 0 ${width} ${height}`,
    ...(label ? { role: "img", "aria-label": label } : { "aria-hidden": "true" }), preserveAspectRatio: "none" });
  node.append(svg("line", { class: "track", x1: 0, x2: width, y1: middle, y2: middle }));
  node.append(bar
    ? svg("line", { class: "fill", x1: 0, x2: at, y1: middle, y2: middle })
    : svg("line", { class: "tick", x1: at, x2: at, y1: 0, y2: height }));
  return node;
}

const yearRange = (company) => share(company.price, company.week52_low, company.week52_high);

// Round axis values, so gridlines read ₹2,400 and not ₹2,483.
function roundTicks(low, high, count = 4) {
  const rough = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((candidate) => candidate >= rough);
  const ticks = [];
  for (let value = Math.ceil(low / step) * step; value <= high + step * 1e-6; value += step) ticks.push(value);
  return { ticks, digits: step < 1 ? 2 : 0 };
}

// lines: [{ className, values }], values may be null. describe(index) is the text shown for one day.
function dateChart({ dates, lines, describe, summary, readout, label, space }) {
  const width = Math.round(Math.max(300, Math.min(space, 1224)));
  const height = width < 560 ? 240 : 320;
  const right = 4, top = 10, bottom = 26;
  const all = lines.flatMap((line) => line.values).filter((v) => v !== null);
  let low = Math.min(...all), high = Math.max(...all);
  if (low === high) { low -= 1; high += 1; }
  const pad = (high - low) * 0.05;
  low -= pad; high += pad;
  const { ticks, digits } = roundTicks(low, high);
  const left = 16 + 7 * Math.max(...ticks.map((v) => `₹${number(v, digits)}`.length));
  const last = dates.length - 1;
  const x = (i) => left + (last === 0 ? 0 : (i / last) * (width - left - right));
  const y = (v) => top + (1 - (v - low) / (high - low)) * (height - top - bottom);
  const chart = svg("svg", { class: "chart", viewBox: `0 0 ${width} ${height}`, role: "img",
    "aria-label": `${label}. ${summary}` });
  for (const value of ticks) {
    chart.append(svg("line", { class: "grid", x1: left, x2: width - right, y1: y(value), y2: y(value) }),
      svg("text", { class: "axis", x: left - 8, y: y(value) + 4, "text-anchor": "end" }, `₹${number(value, digits)}`));
  }
  for (const [index, anchor] of [[0, "start"], [Math.floor(last / 2), "middle"], [last, "end"]]) {
    chart.append(svg("text", { class: "axis", x: x(index), y: height - 6, "text-anchor": anchor }, day(dates[index])));
  }
  for (const line of lines) {
    const points = line.values.map((v, i) => [i, v]).filter(([, v]) => v !== null);
    if (points.length) {
      chart.append(svg("path", { class: line.className,
        d: points.map(([i, v], k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("") }));
    }
  }
  const main = lines[lines.length - 1].values;
  const cursor = svg("line", { class: "cursor", y1: top, y2: height - bottom, x1: 0, x2: 0, visibility: "hidden" });
  const dot = svg("circle", { class: "dot", r: 5, cx: 0, cy: 0, visibility: "hidden" });
  chart.append(cursor, dot);
  readout.textContent = summary;
  const move = (event) => {
    const box = chart.getBoundingClientRect();
    const position = ((event.clientX - box.left) / box.width) * width;
    const index = Math.max(0, Math.min(last, Math.round(((position - left) / (width - left - right)) * last)));
    cursor.setAttribute("x1", x(index));
    cursor.setAttribute("x2", x(index));
    dot.setAttribute("cx", x(index));
    dot.setAttribute("cy", y(main[index]));
    cursor.setAttribute("visibility", "visible");
    dot.setAttribute("visibility", "visible");
    readout.textContent = describe(index);
  };
  chart.addEventListener("pointermove", move);
  chart.addEventListener("pointerdown", move);
  chart.addEventListener("pointerleave", () => {
    cursor.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    readout.textContent = summary;
  });
  return chart;
}

// groups: [[title, [[label, text, class?], ...]], ...]
function ledger(groups) {
  return el("div", { class: "ledger" }, ...groups.map(([title, rows]) => el("section", {},
    el("h3", {}, title),
    el("dl", {}, ...rows.map(([label, text, tone]) => el("div", {},
      el("dt", {}, label), el("dd", { class: tone || null }, text)))))));
}

async function getJSON(url, signal) {
  let response;
  try {
    response = await fetch(url, { signal, headers: { Accept: "application/json" } });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Cannot reach the server. Check your connection and try again.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) throw new Error(errorText(body, response.status));
  return body;
}

function errorText(body, status) {
  if (body && typeof body.detail === "string") return body.detail;
  if (body && Array.isArray(body.detail)) return "The request was not valid. Please check your input.";
  return `The server returned an error (${status}). Please try again.`;
}

function loading(container, label) {
  container.replaceChildren(el("p", { class: "empty progress", role: "status" }, label));
}

function failure(container, message, retry) {
  container.replaceChildren(el("div", { class: "banner bad", role: "alert" }, message, " ",
    el("button", { type: "button", class: "button small", onclick: retry }, "Try again")));
}

/* ---------- sortable table ---------- */

// columns: [{label, text?, value(row), cell(row)}]. Missing values always sort last.
function sortableTable(caption, columns, rows, state, redraw) {
  const column = columns[state.column];
  const sorted = [...rows].sort((a, b) => {
    const x = column.value(a);
    const y = column.value(b);
    if (x === y) return 0;
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    const order = typeof x === "string" ? x.localeCompare(y) : x - y;
    return state.ascending ? order : -order;
  });
  const head = columns.map((c, index) => el("th", {
    scope: "col", class: c.text ? "text" : null,
    "aria-sort": index === state.column ? (state.ascending ? "ascending" : "descending") : null,
  }, el("button", {
    type: "button",
    onclick: () => {
      state.ascending = state.column === index ? !state.ascending : Boolean(c.text || c.ascendingFirst);
      state.column = index;
      redraw(index);
    },
  }, c.label)));
  const body = sorted.map((row) => el("tr", {}, ...columns.map((c) =>
    el("td", { class: [c.text && "text", c === column && "sorted"].filter(Boolean).join(" ") || null },
      ...[c.cell(row)].flat()))));
  return el("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": caption },
    el("table", {}, el("caption", { class: "sr-only" }, caption),
      el("thead", {}, el("tr", {}, ...head)), el("tbody", {}, ...body)));
}

function replaceTable(container, table, focusColumn) {
  const old = container.querySelector(".table-wrap");
  const scroll = old ? [old.scrollTop, old.scrollLeft] : [0, 0];
  container.replaceChildren(table);
  [table.scrollTop, table.scrollLeft] = scroll;
  if (focusColumn !== undefined) table.querySelectorAll("th button")[focusColumn].focus();
}

/* ---------- status ---------- */

let writtenAnswers = true;

async function refreshStatus() {
  const node = $("data-status");
  try {
    const status = await getJSON("/api/status");
    writtenAnswers = status.written_answers;
    $("ask-disabled").hidden = writtenAnswers;
    updateComposer();
    let text = `Figures from ${day(status.newest_data)}`;
    let warn = false;
    if (status.snapshot_companies) {
      text = status.snapshot_companies === status.companies
        ? `Showing saved data from ${day(status.oldest_data)} (not live)`
        : `${status.snapshot_companies} of ${status.companies} companies show saved data (not live)`;
      warn = true;
    } else if (status.stale_companies) {
      text = `${status.stale_companies} of ${status.companies} companies have figures over a day old`;
      warn = true;
    }
    if (status.running_jobs.includes("refresh")) text += ", refreshing now";
    node.textContent = text;
    node.classList.toggle("warn", warn);
  } catch {
    node.textContent = "Data status unavailable";
    node.classList.add("warn");
  }
}

/* ---------- ask ---------- */

const chat = { history: [], controller: null, generation: 0 };

function updateComposer() {
  const busy = chat.controller !== null;
  const input = $("question");
  const send = $("send");
  input.disabled = !writtenAnswers;
  send.textContent = busy ? "Stop" : "Ask";
  send.classList.toggle("primary", !busy);
  send.disabled = !busy && (!writtenAnswers || !input.value.trim());
  document.querySelectorAll("#examples button").forEach((b) => { b.disabled = busy || !writtenAnswers; });
}

// Before the first question the box leads the page; afterwards it stays below the answers.
function placeComposer(started) {
  const composer = $("composer");
  if (started) $("conversation").after(composer);
  else $("intro").before(composer);
  composer.classList.toggle("docked", started);
  $("conversation").hidden = !started;
  $("intro").hidden = started;
  $("ask-lead").hidden = started;
  $("new-chat").hidden = !started;
}

function updateContext() {
  const symbols = chat.history.length ? chat.history[chat.history.length - 1].symbols : [];
  $("context").hidden = symbols.length === 0;
  $("context-text").textContent = `Follow-up questions are about ${symbols.join(", ")}.`;
}

function resetChat() {
  chat.generation += 1;
  if (chat.controller) chat.controller.abort();
  chat.controller = null;
  chat.history = [];
  $("conversation").replaceChildren();
  placeComposer(false);
  updateContext();
  updateComposer();
  $("question").focus();
}

// Renders the model's plain text: paragraphs, "- " bullets and **bold**.
function renderText(container, text) {
  const inline = (line) => line.split(/\*\*(.+?)\*\*/g).map((part, i) =>
    (i % 2 ? el("strong", {}, part) : document.createTextNode(part)));
  const nodes = [];
  let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const bullet = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (bullet) {
      if (!list) { list = el("ul"); nodes.push(list); }
      list.append(el("li", {}, ...inline(bullet[1])));
    } else {
      list = null;
      if (line) nodes.push(el("p", {}, ...inline(line)));
    }
  }
  container.replaceChildren(...nodes);
}

// The ranking stores these as codes; the same words are used on the Rankings page.
const BIAS = { UPWARD: "Mostly up", DOWNWARD: "Mostly down", "BOTH SIDES": "Both ways" };
const PLAIN_WORDS = { mag_bias: (code) => BIAS[code] || code, trend_direction: sentence };

function resultView(result) {
  const parts = [];
  if (result.disclaimer) parts.push(el("p", { class: "banner warn" }, result.disclaimer));
  if (result.rows.length) {
    const columns = [{
      label: result.kind === "sector_summary" ? "Sector" : "Company", text: true,
      cell: (row) => (row.symbol
        ? [companyLink(row.symbol), el("span", { class: "company-name" }, row.name)]
        : row.name),
    }, ...result.columns.map((c) => ({
      label: c.label,
      text: c.key in PLAIN_WORDS,
      cell: (row) => {
        const shown = row.display[c.key];
        if (shown === "not available") return "—";
        return PLAIN_WORDS[c.key] ? PLAIN_WORDS[c.key](shown) : shown;
      },
    }))];
    const head = el("tr", {}, ...columns.map((c) =>
      el("th", { scope: "col", class: c.text ? "text" : null }, c.label)));
    const body = result.rows.map((row) => el("tr", {}, ...columns.map((c) =>
      el("td", { class: c.text ? "text" : null }, ...[c.cell(row)].flat()))));
    const sources = [...new Set(result.columns.map((c) => c.source))].join(", ");
    // The visible title stays outside the scrolling area, so it does not slide away with the columns.
    parts.push(el("h3", { class: "table-title" }, result.title));
    parts.push(el("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": result.title },
      el("table", {}, el("caption", { class: "sr-only" }, result.title),
        el("thead", {}, head), el("tbody", {}, ...body))));
    parts.push(el("p", { class: "hint" }, `Source: ${sources}.`));
  }
  if (result.descriptions.length) {
    parts.push(el("details", {}, el("summary", {}, "Business descriptions"),
      ...result.descriptions.map((d) => el("p", {}, el("strong", {}, `${d.symbol}: `), d.text))));
  }
  if (result.notes.length) {
    parts.push(el("ul", { class: "notes" }, ...result.notes.map((n) => el("li", {}, n))));
  }
  return parts;
}

function verificationView(check) {
  if (check.status === "verified") {
    return el("p", {
      class: "check ok",
      title: "Each number in the text appears in the source data. Check the table to confirm which company it belongs to.",
    }, check.checked === 1 ? "The figure in this answer matches the source data."
      : `All ${check.checked} figures in this answer match the source data.`);
  }
  if (check.status === "unverified") {
    return el("p", { class: "check warn", role: "alert" },
      `Not in the source data: ${check.unverified.join(", ")}. Use the table instead.`);
  }
  return null;
}

// Parses a server-sent event stream from a fetch response.
async function readEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop();
    for (const block of blocks) {
      let event = "message";
      const data = [];
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
      }
      if (data.length) onEvent(event, JSON.parse(data.join("\n")));
    }
  }
}

async function ask(question, card) {
  if (chat.controller || !writtenAnswers) return;
  const generation = chat.generation;
  const controller = new AbortController();
  chat.controller = controller;
  if ($("conversation").hidden) placeComposer(true);

  if (!card) {
    card = el("li", { class: "answer" });
    $("conversation").append(el("li", { class: "question" }, question), card);
  }
  const progress = el("p", { class: "progress", role: "status" }, STAGES.understanding);
  const text = el("div", { class: "answer-text", "aria-live": "polite" });
  const footer = el("div");
  const data = el("div");
  card.replaceChildren(progress, text, footer, data);
  updateComposer();
  card.scrollIntoView({ block: "nearest" });

  let answer = "";
  let finished = false;
  const problem = (message, retryAfter) => {
    progress.remove();
    const retry = el("button", { type: "button", class: "button small" }, "Try again");
    retry.addEventListener("click", () => ask(question, card));
    if (retryAfter) {
      let left = retryAfter;
      retry.disabled = true;
      retry.textContent = `Try again in ${left}s`;
      const timer = setInterval(() => {
        left -= 1;
        retry.textContent = left > 0 ? `Try again in ${left}s` : "Try again";
        if (left <= 0) { retry.disabled = false; clearInterval(timer); }
      }, 1000);
    }
    footer.replaceChildren(el("div", { class: "banner bad", role: "alert" }, message, " ", retry));
  };

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: chat.history.slice(-MAX_HISTORY) }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      problem(errorText(body, response.status), response.status === 429 ? 60 : null);
      finished = true;
      return;
    }
    await readEvents(response, (event, payload) => {
      if (event === "status") {
        progress.textContent = STAGES[payload.stage] || "Working";
      } else if (event === "data") {
        data.replaceChildren(...resultView(payload));
      } else if (event === "token") {
        answer += payload.t;
        renderText(text, answer);
      } else if (event === "done") {
        finished = true;
        progress.remove();
        if (payload.discard_text) text.replaceChildren();
        const notices = [];
        if (payload.warning) {
          const retry = el("button", { type: "button", class: "button small" }, "Try again");
          retry.addEventListener("click", () => ask(question, card));
          notices.push(el("div", { class: "banner warn", role: "alert" }, payload.warning, " ", retry));
        }
        const check = verificationView(payload.verification);
        if (check) notices.push(check);
        footer.replaceChildren(...notices);
        chat.history.push(payload.context);
        chat.history = chat.history.slice(-MAX_HISTORY);
        updateContext();
      } else if (event === "error") {
        finished = true;
        text.replaceChildren();
        problem(payload.message, payload.retry_after);
      }
    });
    if (!finished) {
      text.replaceChildren();
      problem("The connection closed before the answer finished.");
    }
  } catch (error) {
    if (generation !== chat.generation) return;
    if (!finished) {
      problem(error.name === "AbortError"
        ? "Stopped."
        : "Cannot reach the server. Check your connection and try again.");
    }
  } finally {
    if (chat.controller === controller) {
      chat.controller = null;
      updateComposer();
    }
  }
}

function setUpAsk() {
  const input = $("question");
  const resize = () => { input.style.height = "auto"; input.style.height = `${input.scrollHeight + 2}px`; };
  $("examples").replaceChildren(...EXAMPLES.map((example) => el("li", {},
    el("button", { type: "button", onclick: () => ask(example) }, example))));
  $("composer").addEventListener("submit", (event) => {
    event.preventDefault();
    if (chat.controller) { chat.controller.abort(); return; }
    const question = input.value.trim();
    if (!question || !writtenAnswers) return;
    input.value = "";
    resize();
    ask(question);
  });
  input.addEventListener("keydown", (event) => {
    // isComposing: Enter is also used to confirm text in some input methods.
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!chat.controller) $("composer").requestSubmit();
    }
  });
  input.addEventListener("input", () => { resize(); updateComposer(); });
  $("new-chat").addEventListener("click", resetChat);
  $("context-clear").addEventListener("click", () => { chat.history = []; updateContext(); input.focus(); });
  placeComposer(false);
  updateComposer();
}

/* ---------- screener ---------- */

const screener = { rows: null, sort: { column: 3, ascending: false } };
const SCREEN_METRICS = [
  ["price", "Price", "inr"], ["market_cap", "Market cap", "crore"], ["pe", "P/E", "ratio"],
  ["pb", "P/B", "ratio"], ["roe", "ROE", "pct"], ["roce", "ROCE", "pct"],
  ["revenue_growth", "Sales growth", "pct"], ["dividend_yield", "Yield", "pct"],
  ["debt_to_equity", "Debt/equity", "ratio"],
];

function drawScreener(focusColumn) {
  const search = $("screener-search").value.trim().toLowerCase();
  const sector = $("screener-sector").value;
  const rows = screener.rows.filter((c) =>
    (!sector || c.sector === sector)
    && (!search || `${c.symbol} ${c.name}`.toLowerCase().includes(search)));
  $("screener-count").textContent = `${rows.length} of ${screener.rows.length} companies`;
  if (!rows.length) {
    $("screener-body").replaceChildren(el("p", { class: "empty" }, "No company matches these filters."));
    return;
  }
  const positive = new Set(["price", "market_cap", "pe", "pb"]);
  const columns = [
    {
      label: "Company", text: true, value: (c) => c.symbol,
      cell: (c) => [companyLink(c.symbol),
        c.stale ? el("span", { class: "tag", title: `Data from ${day(c.fetched_at)}` },
          c.source === "snapshot" ? "saved" : "old") : null,
        el("span", { class: "company-name", title: c.name }, c.name)].filter(Boolean),
    },
    { label: "Sector", text: true, value: (c) => c.sector, cell: (c) => c.sector || "—" },
    ...SCREEN_METRICS.map(([key, label, unit]) => ({
      label,
      // A negative P/E or P/B is not "cheaper", so it sorts with the missing values.
      value: (c) => (positive.has(key) && c[key] !== null && c[key] <= 0 ? null : c[key]),
      cell: (c) => format(unit, c[key]),
    })),
    { label: "52-week", value: yearRange,
      cell: (c) => (yearRange(c) === null ? "—" : scale(yearRange(c), { label:
        `${Math.round(yearRange(c) * 100)}% of the way from ${format("inr", c.week52_low)} to ${format("inr", c.week52_high)}` })) },
  ];
  replaceTable($("screener-body"),
    sortableTable("Company figures", columns, rows, screener.sort, drawScreener), focusColumn);
}

async function showScreener() {
  if (!screener.rows) loading($("screener-body"), "Loading companies");
  try {
    const { companies } = await getJSON("/api/companies");
    screener.rows = companies;
    const select = $("screener-sector");
    const chosen = select.value;
    const sectors = [...new Set(companies.map((c) => c.sector).filter(Boolean))].sort();
    select.replaceChildren(el("option", { value: "" }, "All sectors"),
      ...sectors.map((s) => el("option", { value: s }, s)));
    select.value = chosen;
    drawScreener();
  } catch (error) {
    failure($("screener-body"), error.message, showScreener);
  }
}

/* ---------- rankings ---------- */

const rankings = { data: null, sort: { column: 0, ascending: true } };

function drawRankings(focusColumn) {
  const search = $("rankings-search").value.trim().toUpperCase();
  const bias = $("rankings-bias").value;
  const rows = rankings.data.rows.filter((r) =>
    (!bias || r.mag_bias === bias) && (!search || r.symbol.includes(search)));
  $("rankings-count").textContent = `${rows.length} of ${rankings.data.rows.length} stocks`;
  if (!rows.length) {
    $("rankings-body").replaceChildren(el("p", { class: "empty" }, "No stock matches these filters."));
    return;
  }
  const numeric = (label, key, unit) => ({ label, value: (r) => r[key], cell: (r) => format(unit, r[key]) });
  const scored = (label, key) => ({ label, value: (r) => r[key],
    cell: (r) => (r[key] === null ? "—" : [format("score", r[key]), scale(r[key] / 100, { width: 60, height: 8, bar: true })]) });
  const columns = [
    { ...numeric("Rank", "rank", "count"), ascendingFirst: true },
    { label: "Symbol", text: true, value: (r) => r.symbol,
      cell: (r) => (rankings.covered.has(r.symbol) ? companyLink(r.symbol) : r.symbol) },
    numeric("Combined", "combined_score", "score"),
    scored("Movement", "mag_norm"),
    scored("Trend", "trend_norm"),
    { label: "Days over 2%", value: (r) => r.mag_p_abs2,
      cell: (r) => format("pct", r.mag_p_abs2 === null ? null : r.mag_p_abs2 * 100) },
    { label: "Large moves", text: true, value: (r) => r.mag_bias, cell: (r) => BIAS[r.mag_bias] || "—" },
    { label: "Most days", text: true, value: (r) => r.trend_direction, cell: (r) => sentence(r.trend_direction) },
    numeric("Avg R²", "avg_r2", "ratio"),
    { label: "Longest run, % of day", value: (r) => r.avg_ha_score, cell: (r) => format("pct", percent(r.avg_ha_score)) },
  ];
  replaceTable($("rankings-body"),
    sortableTable("Intraday ranking", columns, rows, rankings.sort, drawRankings), focusColumn);
}

async function showRankings() {
  if (!rankings.data) loading($("rankings-body"), "Loading ranking");
  try {
    const [{ ranking }, { companies }, status] = await Promise.all(
      [getJSON("/api/rankings"), getJSON("/api/companies"), getJSON("/api/status")]);
    rankings.covered = new Set(companies.map((c) => c.symbol));
    rankings.data = ranking;
    $("rankings-filters").hidden = !ranking; // nothing to filter until a ranking exists
    const meta = $("rankings-meta");
    if (!ranking) {
      meta.replaceChildren();
      const running = status.running_jobs.includes("rank");
      $("rankings-body").replaceChildren(el("div", { class: "empty" },
        el("p", {}, running
          ? "The first ranking is being calculated. This takes a few minutes."
          : "No ranking has been published yet. It is calculated in the background."),
        el("button", { type: "button", class: "button", onclick: showRankings }, "Check again")));
      return;
    }
    const items = [el("p", { class: "hint" },
      `Sessions up to ${day(ranking.as_of)}. ${ranking.result_count} of ${ranking.universe_size} stocks had enough data.`)];
    if (ranking.stale) {
      items.push(el("p", { class: "banner warn" },
        "A newer trading session may exist, so this ranking may be out of date."));
    }
    meta.replaceChildren(...items);
    drawRankings();
  } catch (error) {
    failure($("rankings-body"), error.message, showRankings);
  }
}

/* ---------- backtest ---------- */

const STRATEGY_NAMES = { sma_crossover: "Moving-average crossover" };
const strategyLabel = (run) => `${STRATEGY_NAMES[run.strategy_name] || run.strategy_name}, ${run.params.fast}/${run.params.slow} days`;
const percent = (fraction) => (fraction === null || fraction === undefined ? null : fraction * 100);
const gain = (value) => (value === null || value === undefined ? null : (value >= 0 ? "pos" : "neg"));
const signedText = (fraction) => (percent(fraction) === null ? "—" : signed(percent(fraction)));

function verdict(run) {
  const made = (fraction) => `${fraction < 0 ? "lost" : "made"} ${number(Math.abs(fraction * 100), 1)}%`;
  const own = `The rule ${made(run.total_return)}.`;
  return run.benchmark_total_return === null ? own
    : `${own} Buying and holding ${made(run.benchmark_total_return)}.`;
}

function equityChart(curve, readout, space) {
  const at = (index) => {
    const point = curve[index];
    return `${day(point.date)}: rule ${format("inr", point.equity)}`
      + (point.benchmark === null ? "" : `, buy and hold ${format("inr", point.benchmark)}`);
  };
  return dateChart({
    dates: curve.map((p) => p.date), readout, space, describe: at, summary: at(curve.length - 1),
    label: "Value of the rule against buying and holding",
    lines: [{ className: "bench", values: curve.map((p) => p.benchmark) },
      { className: "line", values: curve.map((p) => p.equity) }],
  });
}

function tradesTable(trades) {
  if (!trades.length) return el("p", { class: "empty" }, "No closed trades.");
  const head = el("tr", {}, ...[
    "Stock", "Shares", "Bought", "Sold", "Average cost", "Sale price", "Sale charges", "Gain or loss",
  ].map((label) => el("th", { scope: "col" }, label)));
  const body = trades.map((t) => el("tr", {},
    el("td", { class: "text" }, companyLink(t.symbol)),
    el("td", {}, String(t.quantity)),
    el("td", {}, day(t.entry_date)),
    el("td", {}, day(t.exit_date)),
    el("td", {}, format("inr", t.avg_cost)),
    el("td", {}, format("inr", t.exit_price)),
    el("td", {}, format("inr", t.sell_costs)),
    el("td", { class: t.pnl >= 0 ? "pos" : "neg" }, format("inr", t.pnl))));
  return el("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": "Closed trades" },
    el("table", {}, el("caption", { class: "sr-only" }, "Closed trades"),
      el("thead", {}, head), el("tbody", {}, ...body)));
}

function renderBacktest(run) {
  const readout = el("p", { class: "chart-readout" });
  const parts = [
    el("p", { class: "verdict" }, verdict(run)),
    el("p", { class: "lead" }, `${strategyLabel(run)}, ${run.symbols_count} stocks, ${day(run.start_date)} to `
      + `${day(run.end_date)}.${run.zero_costs ? " Charges were ignored." : ""}`),
  ];
  if (run.warnings.length) {
    parts.push(el("div", { class: "cautions" }, el("h3", {}, "Before you trust this"),
      el("ul", {}, ...run.warnings.map((w) => el("li", {}, w)))));
  }
  parts.push(ledger([
    ["Return", [
      ["Total", signedText(run.total_return), gain(run.total_return)],
      ["Per year (CAGR)", signedText(run.cagr), gain(run.cagr)],
      ["Buy and hold", signedText(run.benchmark_total_return), gain(run.benchmark_total_return)],
      ["Against buy and hold", signedText(run.excess_return).replace("%", " points"), gain(run.excess_return)],
    ]],
    ["Risk", [
      ["Worst fall", format("pct", percent(run.max_drawdown))],
      ["Worst fall, buy and hold", format("pct", percent(run.benchmark_max_drawdown))],
      ["Sharpe ratio", format("ratio", run.sharpe)],
      ["Average share invested", format("pct", percent(run.average_exposure))],
    ]],
    ["Trades", [
      ["Closed", format("count", run.trade_count)],
      ["Won", format("pct", percent(run.win_rate))],
      ["Average win ÷ average loss", format("ratio", run.payoff_ratio)],
      ["Charges paid", format("inr", run.total_costs)],
    ]],
  ]));
  parts.push(el("div", { class: "chart-head" }, el("h2", {}, "Value over time")), readout,
    equityChart(run.equity_curve, readout, $("backtest-result").clientWidth),
    el("p", { class: "key" }, "Solid line: the rule. Dashed line: the same cash split equally across all stocks and held."));
  parts.push(el("h2", {}, "Closed trades"), tradesTable(run.trades));
  $("backtest-result").replaceChildren(...parts);
}

function backtestPayload(form) {
  const data = new FormData(form);
  const num = (k) => Number(data.get(k));
  const symbols = (data.get("symbols") || "").trim();
  return {
    strategy: data.get("strategy"),
    fast: num("fast"),
    slow: num("slow"),
    start: data.get("start") || null,
    end: data.get("end") || null,
    initial_cash: num("initial_cash"),
    position_pct: num("position_pct") / 100,
    slippage_bps: num("slippage_bps"),
    max_volume_pct: num("max_volume_pct") / 100,
    risk_free_annual: num("risk_free_annual") / 100,
    zero_costs: data.get("zero_costs") === "on",
    symbols: symbols ? symbols.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean) : null,
  };
}

async function runBacktest(event) {
  event.preventDefault();
  const button = $("backtest-run");
  button.disabled = true;
  loading($("backtest-result"), "Running backtest");
  try {
    const response = await fetch("/api/backtests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(backtestPayload(event.target)),
    });
    const body = await response.json().catch(() => null);
    if (!response.ok) throw new Error(errorText(body, response.status));
    renderBacktest(body.backtest);
    showRecentBacktests();
  } catch (error) {
    failure($("backtest-result"), error.message, () => runBacktest(event));
  } finally {
    button.disabled = false;
  }
}

async function showRecentBacktests() {
  loading($("backtest-recent"), "Loading recent runs");
  try {
    const { backtests } = await getJSON("/api/backtests?limit=10");
    if (!backtests.length) {
      $("backtest-recent").replaceChildren(el("p", { class: "empty" }, "No saved backtests yet."));
      return;
    }
    const rows = backtests.map((r) => el("tr", {},
        el("td", {}, el("button", { type: "button", class: "link", onclick: () => loadBacktest(r.run_id) },
          strategyLabel(r))),
        el("td", {}, `${day(r.start_date)} to ${day(r.end_date)}`),
        el("td", { class: gain(r.total_return) }, signedText(r.total_return)),
        el("td", {}, format("ratio", r.sharpe)),
        el("td", {}, day(r.created_at))));
    $("backtest-recent").replaceChildren(el("div", { class: "table-wrap" },
      el("table", {}, el("caption", { class: "sr-only" }, "Recent backtests"),
        el("thead", {}, el("tr", {}, ...["Rule", "Period", "Return", "Sharpe", "Run on"]
          .map((h) => el("th", { scope: "col" }, h)))),
        el("tbody", {}, ...rows))));
  } catch (error) {
    failure($("backtest-recent"), error.message, showRecentBacktests);
  }
}

async function loadBacktest(runId) {
  loading($("backtest-result"), "Loading run");
  try {
    const { backtest } = await getJSON(`/api/backtests/${encodeURIComponent(runId)}`);
    renderBacktest(backtest);
  } catch (error) {
    failure($("backtest-result"), error.message, () => loadBacktest(runId));
  }
}

function setUpBacktest() {
  $("backtest-form").addEventListener("submit", runBacktest);
}

/* ---------- company ---------- */

function priceChart({ dates, close }, readout, space) {
  const change = ((close[close.length - 1] - close[0]) / close[0]) * 100;
  return dateChart({
    dates, readout, space, label: "Daily closing price",
    lines: [{ className: "line", values: close }],
    describe: (index) => `${day(dates[index])}: ${format("inr", close[index])}`,
    summary: `${signed(change)} since ${day(dates[0])}, from ${format("inr", close[0])} to ${format("inr", close[close.length - 1])}`,
  });
}

let companyRequest = null;

async function showCompany(symbol) {
  const view = $("view-company");
  if (companyRequest) companyRequest.abort();
  const request = new AbortController();
  companyRequest = request;
  loading(view, `Loading ${symbol}`);
  let company;
  try {
    company = await getJSON(`/api/companies/${encodeURIComponent(symbol)}`, request.signal);
  } catch (error) {
    if (error.name !== "AbortError") failure(view, error.message, () => showCompany(symbol));
    return;
  }
  document.title = `${company.symbol} · StockSense`;

  const figure = (label, key, unit) => [label, format(unit, company[key])];
  const figures = ledger([
    ["Valuation", [figure("Market cap", "market_cap", "crore"), figure("P/E", "pe", "ratio"),
      figure("P/B", "pb", "ratio"), figure("Dividend yield", "dividend_yield", "pct")]],
    ["Business", [figure("Return on equity", "roe", "pct"), figure("Return on capital", "roce", "pct"),
      figure("Sales growth, yearly", "revenue_growth", "pct"), figure("Debt to equity", "debt_to_equity", "ratio")]],
  ]);
  figures.append(el("p", { class: "hint" },
    `Yahoo Finance, ${day(company.fetched_at)}. Return on capital and dividend yield: Screener.in, `
    + `${company.ratios_basis || "basis unknown"}, ${day(company.ratios_fetched_at)}.`));
  const position = yearRange(company);
  const quote = el("div", { class: "quote" }, el("p", { class: "price" }, format("inr", company.price)),
    position === null ? null : scale(position, { width: 280, height: 14, label: "Price within its 52-week range" }),
    position === null ? null : el("p", { class: "ends" },
      el("span", {}, `Year’s low ${format("inr", company.week52_low)}`), el("span", {}, `High ${format("inr", company.week52_high)}`)));

  const readout = el("p", { class: "chart-readout" });
  const plot = el("div");
  const periods = el("div", { class: "periods", role: "group", "aria-label": "Chart period" });
  let chartRequest = 0;
  const drawChart = async (period) => {
    chartRequest += 1;
    const current = chartRequest;
    periods.querySelectorAll("button").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.period === period)));
    loading(plot, "Loading price history");
    readout.textContent = "";
    try {
      const history = await getJSON(
        `/api/companies/${encodeURIComponent(symbol)}/history?period=${period}`, request.signal);
      if (current === chartRequest) plot.replaceChildren(priceChart(history, readout, plot.clientWidth));
    } catch (error) {
      if (current === chartRequest && error.name !== "AbortError") {
        failure(plot, error.message, () => drawChart(period));
      }
    }
  };
  periods.append(...[["1mo", "1 month"], ["3mo", "3 months"], ["6mo", "6 months"], ["1y", "1 year"]]
    .map(([value, label]) => el("button", {
      type: "button", "data-period": value, onclick: () => drawChart(value),
    }, label)));

  const askButton = el("button", { type: "button", class: "button primary", onclick: () => {
    // The box can only be measured and focused once the Ask page is visible, so wait for the page change.
    window.addEventListener("hashchange", () => {
      const input = $("question");
      input.value = `Tell me about ${company.symbol}`;
      input.dispatchEvent(new Event("input"));
      input.focus();
    }, { once: true });
    location.hash = "#/ask";
  } }, `Ask about ${company.symbol}`);

  view.replaceChildren(...[
    el("div", { class: "company-head" },
      el("div", {}, el("h1", {}, company.name),
        el("p", { class: "lead" }, [company.symbol, company.sector, company.industry].filter(Boolean).join(", "))),
      quote),
    company.stale ? el("p", { class: "banner warn" }, company.source === "snapshot"
      ? `Saved figures from ${day(company.fetched_at)}, not live. They update when the next refresh succeeds.`
      : "Some of these figures are more than a day old.") : null,
    el("div", { class: "company-body" },
      el("div", {},
        el("div", { class: "chart-head" }, el("h2", {}, "Daily closing price"), periods), readout, plot,
        el("h2", {}, "About the business"),
        el("p", { class: "about" }, company.summary || "No description available."),
        askButton),
      figures),
  ].filter(Boolean));
  drawChart("3mo");
}

/* ---------- routing ---------- */

const TITLES = { ask: "Ask", screener: "Screener", rankings: "Rankings", backtest: "Backtest" };

function route() {
  const [, name = "ask", argument] = location.hash.split("/");
  const view = name === "company" && argument ? "company" : (TITLES[name] ? name : "ask");
  for (const section of document.querySelectorAll(".view")) section.hidden = section.id !== `view-${view}`;
  for (const link of document.querySelectorAll("[data-nav]")) {
    if (link.dataset.nav === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (view === "company") {
    showCompany(decodeURIComponent(argument).toUpperCase());
  } else {
    if (companyRequest) companyRequest.abort();
    document.title = `${TITLES[view]} · StockSense`;
    if (view === "screener") showScreener();
    if (view === "rankings") showRankings();
    if (view === "backtest") showRecentBacktests();
  }
}

setUpAsk();
setUpBacktest();
$("screener-search").addEventListener("input", () => screener.rows && drawScreener());
$("screener-sector").addEventListener("change", () => screener.rows && drawScreener());
$("rankings-search").addEventListener("input", () => rankings.data && drawRankings());
$("rankings-bias").addEventListener("change", () => rankings.data && drawRankings());
document.querySelector(".skip-link").addEventListener("click", (event) => {
  event.preventDefault(); // the hash is used for routing
  $("main").focus();
});
window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); });
route();
refreshStatus();
setInterval(refreshStatus, 60000);