const STATES = {
  triggered:{label:"已触发", code:"T", icon:"shield"},
  pass:{label:"未触发", code:"P", icon:"check"},
  unassessable:{label:"无法评估", code:"U", icon:"clock"},
  not_applicable:{label:"不适用", code:"N", icon:"filter"},
};
const PHASES = Object.keys(STATES);
const CATEGORIES = {
  masked:["证据不足","复测无法判断，须补齐证据"],
  new_trigger:["复测新增触发","首测可判断且未触发"],
  newly_visible:["复测检出","首测无法判断或不适用"],
  rescoped:["复测不适用","规则适用范围变化"],
  coverage_lost:["覆盖下降","复测缺少可判断的证据"],
  persistent_evidence:["持续触发 · 证据变动","规则依然触发，原文或前提有变动"],
  cleared:["可判断且不再触发","复测可判断，且规则未触发"],
  state_changed:["其他判定变化","对照前提及原文"],
  evidence_changed:["判定不变 · 证据变动","检查取值与比较前提"],
  unchanged:["判定与证据一致","未发现判定、取值与来源变化"],
};
export const RULE_REASONS = {
  condition_triggered:"符合规则的触发条件", condition_clear:"现有证据可判断，规则未触发",
  document_unavailable:"依赖文书未附，无法判断", missing_operand:"比较字段未填写",
  invalid_datetime:"日期或时间无法解析", invalid_operand:"比较字段格式不支持",
  guard_missing:"比较前提字段未记录", guard_mismatch:"两处记录的检验项目不同",
  procedure_explicitly_absent:"明确登记未操作，且未附操作文书",
  operation_not_declared:"未登记为已执行该操作", operation_unknown:"未明确登记是否执行操作",
  no_change:"相关判断记录一致，变更原因规则不适用",
};
const FIELD_STATES = {
  mapped:"已映射", absent:"未提供", null:"显式空值", blank:"空白文本", format:"格式异常",
  document_present:"已附文书", document_absent:"未附文书",
};
const percent = value => value == null ? "—" :
  new Intl.NumberFormat("zh-CN",{style:"percent",maximumFractionDigits:1}).format(value);
const PAGE_SIZE = 8;

export function createIntakeCompare({app, request, esc, icon, utc, severity, notice, render}) {
  let catalog = [], report = null, sources = {before:"",after:""};
  let query = {caseId:"", kind:"", matrix:null, page:0};
  let active = null, cell = null, detailError = "", loading = false, demoBusy = false, inspectionVersion = 0;
  let ruleById = {};

  function params(pair, extra = {}) {
    return new URLSearchParams({...pair,...extra}).toString();
  }

  async function load(before, after) {
    const [data, comparison] = await Promise.all([
      request("/api/intake/compare"),
      before || after ? request("/api/intake/compare?" + params({before:before || "",after:after || ""})) : null,
    ]);
    return {data, comparison};
  }

  function open({data, comparison}) {
    catalog = data.archives;
    report = comparison;
    sources = {before: report?.before.key || "", after: report?.after.key || ""};
    ruleById = Object.fromEntries((report?.rules || []).map(rule => [rule.id, rule]));
    query = {caseId:"",kind:"",matrix:null,page:0};
    clearEvidence();
  }

  function clearEvidence() {
    inspectionVersion++;
    active = null;
    cell = null;
    detailError = "";
    loading = false;
  }

  function status(state) {
    return `<span class="ret-state" data-state="${state}">${icon(STATES[state].icon,13)}${STATES[state].label}</span>`;
  }

  function hero() {
    return `<header class="ret-header">
      <div><div class="ret-heading-reference"><a href="#intake">病历接入</a>${icon("chevron",12)}<span>批次复测</span></div>
      <h1>接入批次复测对照</h1>
      <p>将同编号病例逐项配对，复核规则变化和首测、复测证据。</p>
      ${report ? `<div class="ret-source-pair"><code>${esc(report.before.key)}</code>${icon("arrow",15)}<code>${esc(report.after.key)}</code><span>共用规则包 ${esc(report.before.rule_version)}</span></div>` : ""}</div>
      <img class="compare-desk-art" src="/static/assets/intake-compare-desk.webp" width="900" height="600" alt="">
    </header>`;
  }

  function options(side) {
    const current = catalog.some(archive => archive.key === sources[side]);
    return `<option value="">选择归档</option>
      ${!current && sources[side] ? `<option value="${esc(sources[side])}" selected>${esc(sources[side])} · 已选归档</option>` : ""}
      ${catalog.map(archive => `<option value="${esc(archive.key)}" ${archive.comparable ? "" : "disabled"} ${sources[side] === archive.key ? "selected" : ""}>
        ${esc(archive.key)} · ${archive.case_count} 例${archive.comparable ? "" : " · 缺少逐项记录"}
      </option>`).join("")}`;
  }

  function controls() {
    const ready = sources.before && sources.after && sources.before !== sources.after;
    return `<aside class="ret-controls">
      <form data-compare-form>
        <div class="ret-controls-head"><h2>${icon("runs",17)}选择两份归档</h2><span>仅全虚构样例</span></div>
        <label class="ret-picker ret-picker-before"><span><i></i>首测</span><select id="ret-before" required>${options("before")}</select></label>
        <label class="ret-picker ret-picker-after"><span><i></i>复测</span><select id="ret-after" required>${options("after")}</select></label>
        <button type="submit" class="ret-primary" ${ready ? "" : "disabled"}>${icon("applicability",16)}运行配对对照</button>
      </form>
      <div class="ret-controls-secondary">
        <button type="button" class="ret-soft" data-compare="demo" ${demoBusy ? "disabled" : ""}>${icon("plus",15)}${demoBusy ? "载入中…" : "载入教学对照"}</button>
        <a href="/api/intake/followup-example">${icon("download",15)}下载复测样例</a>
      </div>
      ${report ? cohort() : '<p class="ret-control-note">选择需对照的首测和复测。较早版本的归档可继续查看，需用原始样例重做接入收集逐项记录。</p>'}
    </aside>`;
  }

  function cohort() {
    const {cohort, before, after} = report;
    return `<section class="ret-cohort"><h2>病例构成</h2>
      ${[["paired","同编号配对"],["added","复测新增"],["removed","仅首测有"]].map(([id,label]) => `<div data-cohort="${id}"><strong>${cohort[id].length}</strong><span>${label}</span>
        ${cohort[id].length ? `<small>${cohort[id].map(esc).join(" · ")}</small>` : ""}</div>`).join("")}
      <p>新增、退出病例分别列出，配对矩阵只统计同编号病例。</p>
      <details class="ret-provenance"><summary>归档来源与对照指纹</summary>
        <dl>${[["首测",before],["复测",after]].map(([label,entry]) => `<dt>${label} · <a href="#intake/${esc(entry.key)}">${esc(entry.key)}</a> · ${utc(entry.at)} UTC</dt><dd>${esc(entry.report_digest)}</dd>`).join("")}
        <dt>对照 SHA-256</dt><dd>${esc(report.digest)}</dd></dl>
      </details>
    </section>`;
  }

  function start() {
    return `<section class="ret-start">
      <div><h2>先确认判定，再复核原文</h2><p>用两份冻结报告，分清判定好转与缺少证据造成的触发数下降。</p></div>
      <ol>
        <li>${icon("runs",19)}<div><strong>选择两份已归档批次</strong><p>两批采用同一接入契约与规则包。</p></div></li>
        <li>${icon("applicability",19)}<div><strong>按病例编号逐规则配对</strong><p>首测与复测的四种判定各占一行或一列。</p></div></li>
        <li>${icon("audit",19)}<div><strong>查看变化项的字段证据</strong><p>核对原文、格式和比较前提，确认是否需要补充记录。</p></div></li>
      </ol>
      <a class="ret-return" href="#adjudication">${icon("adjudication",16)}双人盲审与仲裁</a>
    </section>`;
  }

  function matrixTone(before, after) {
    if (before === "triggered" && after === "pass") return "clear";
    if (before === "triggered" && after === "unassessable") return "mask";
    if (before === "triggered" && after === "not_applicable") return "scope";
    if (before !== "triggered" && after === "triggered") return "risk";
    return before === after ? "steady" : "other";
  }

  function matrix() {
    return `<section class="ret-matrix-block">
      <header><div><h2>首测 → 复测</h2><p>${report.cohort.total_cells} 个病例 × 规则配对项</p></div>
        <button type="button" class="ret-soft" data-compare="reset" ${query.matrix ? "" : "hidden"}>清除矩阵筛选</button></header>
      <table class="ret-matrix" aria-label="首测与复测规则判定转换">
        <thead><tr><th scope="col">首测 / 复测</th>${PHASES.map(state => `<th scope="col">${status(state)}</th>`).join("")}</tr></thead>
        <tbody>${PHASES.map(before => `<tr><th scope="row">${status(before)}</th>${PHASES.map(after => {
          const count = report.matrix[before][after];
          const id = before + ":" + after;
          return `<td><button type="button" data-compare="matrix" data-pair="${id}" data-tone="${matrixTone(before,after)}"
            aria-label="${STATES[before].label}至${STATES[after].label}，${count} 项" aria-pressed="${query.matrix === id}" ${count ? "" : "disabled"}>${count}</button></td>`;
        }).join("")}</tr>`).join("")}</tbody>
      </table>
      <p class="ret-matrix-note">选择任一非零格，查看对应的规则与字段证据。</p>
    </section>`;
  }

  function interpretation() {
    const {matrix, both_evaluable: same, coverage} = report;
    return `<section class="ret-interpretation" aria-label="对照口径">
      <h3>首测触发去向</h3>
      ${[["pass","clear","可判断且不再触发"],["unassessable","mask","证据不足"],["not_applicable","scope","适用范围改变"]].map(([state,tone,label]) =>
        `<button type="button" data-compare="matrix" data-pair="triggered:${state}" data-tone="${tone}" aria-pressed="${query.matrix === "triggered:" + state}" ${matrix.triggered[state] ? "" : "disabled"}><span>${icon(STATES[state].icon,15)}${label}</span><strong>${matrix.triggered[state]}</strong></button>`).join("")}
      <div class="ret-denominator"><h3>两次均可判断</h3>
        <p><strong>${same.before_triggered} → ${same.after_triggered}</strong> 项触发 / ${same.denominator} 项</p>
        <p>配对触发率 ${percent(same.before_rate)} → ${percent(same.after_rate)}</p>
        <p>各次覆盖率 ${percent(coverage.before.coverage)} → ${percent(coverage.after.coverage)}</p></div>
    </section>`;
  }

  function filters() {
    return `<div class="ret-filters">
      <label>病例 <select id="ret-case"><option value="">全部配对病例</option>${report.cohort.paired.map(id => `<option value="${esc(id)}" ${query.caseId === id ? "selected" : ""}>${esc(id)}</option>`).join("")}</select></label>
      <label>判定 <select id="ret-kind"><option value="">${query.matrix ? "当前矩阵格" : "所有有变化项"}</option>${Object.entries(CATEGORIES).map(([id,[label]]) => `<option value="${id}" ${query.kind === id ? "selected" : ""}>${esc(label)}</option>`).join("")}</select></label>
    </div>`;
  }

  function visibleRows() {
    let rows = report.rows;
    if (query.matrix || query.kind === "unchanged") {
      rows = rows.concat(report.unchanged.map(([case_id,rule_id,state]) => ({
        case_id, rule_id, before:state, after:state, kind:"unchanged",
      })));
    }
    const [first, second] = (query.matrix || ":").split(":");
    return rows.filter(row => (!query.caseId || row.case_id === query.caseId) &&
      (!query.kind || row.kind === query.kind) && (!first || (row.before === first && row.after === second)));
  }

  function queue() {
    const rows = visibleRows();
    const offset = query.page * PAGE_SIZE;
    const page = rows.slice(offset, offset + PAGE_SIZE);
    return `<section class="ret-queue">
      <header><div><h2>配对规则与证据</h2><p>${rows.length} 项 · 优先显示高风险与需补证变化</p></div>${filters()}</header>
      ${report.blockers.length ? `<div class="ret-blockers"><strong>${icon("clock",15)}优先补证</strong>${report.blockers.slice(0,3).map(row =>
        `<span><code>${esc(row.path)}</code> · ${row.cells} 项，其中 ${row.high} 项高风险</span>`).join("")}</div>` : ""}
      ${page.length ? `<div class="ret-list">${page.map(row => {
        const rule = ruleById[row.rule_id];
        const id = row.case_id + "/" + row.rule_id;
        return `<button type="button" class="ret-row" data-compare="detail" data-id="${esc(id)}" aria-pressed="${id === active}">
          <span class="ret-row-title"><code>${esc(row.case_id)} · ${esc(row.rule_id)}</code><strong>${esc(rule.title)}</strong></span>
          <span class="ret-row-states">${status(row.before)}${icon("arrow",14)}${status(row.after)}</span>
          <span class="ret-row-kind">${severity(rule.severity)}<span>${esc(CATEGORIES[row.kind][0])}</span></span>
          ${icon("chevron",15)}
        </button>`;
      }).join("")}</div>` : `<p class="ret-empty">${report.cohort.paired.length ? "当前筛选没有对应的规则项。" : "两份归档没有同编号病例。"}</p>`}
      ${rows.length > PAGE_SIZE ? `<div class="ret-pagination"><button type="button" class="ret-soft" data-compare="prev" ${offset ? "" : "disabled"}>上一页</button><span>第 ${query.page + 1} / ${Math.ceil(rows.length/PAGE_SIZE)} 页</span><button type="button" class="ret-soft" data-compare="next" ${offset+PAGE_SIZE >= rows.length ? "disabled" : ""}>下一页</button></div>` : ""}
    </section>`;
  }

  function anchorValue(anchor, side, blocking) {
    const statusLabel = anchor ? FIELD_STATES[anchor.state] : "未记录取证位置";
    return `<div class="ret-anchor-value ret-field-${side}">
      <span>${esc(statusLabel)}${blocking ? ' · 影响判定' : ""}</span>
      ${anchor?.excerpt ? `<strong>${esc(anchor.excerpt)}${anchor.truncated ? "…" : ""}</strong>` : ""}
      ${anchor?.digest ? `<small title="${esc(anchor.digest)}">字段指纹 ${esc(anchor.digest.slice(0,10))}</small>` : ""}
    </div>`;
  }

  function detail() {
    if (!active) return "";
    if (loading || detailError) return `<section id="ret-inspection" class="ret-detail"><p role="${loading ? "status" : "alert"}">${loading ? "正在读取成对证据…" : esc(detailError)}</p></section>`;
    if (!cell) return "";
    const [tag, note] = CATEGORIES[cell.kind];
    return `<section id="ret-inspection" class="ret-detail">
      <header><div><h2 id="ret-detail-heading" tabindex="-1">首测与复测原文</h2>
        <p><code>${esc(cell.case_id)} · ${esc(cell.rule_id)}</code><strong>${esc(cell.rule.title)}</strong></p></div>
        <button type="button" class="ret-soft" data-compare="close">关闭证据</button></header>
      <div class="ret-detail-duo">
        <div><span>首测</span>${status(cell.before)}<p>${esc(RULE_REASONS[cell.before_reason])}</p><small title="${esc(cell.before_case_digest)}">病例指纹 ${esc(cell.before_case_digest.slice(0,10))}</small></div>
        <div><span>复测</span>${status(cell.after)}<p>${esc(RULE_REASONS[cell.after_reason])}</p><small title="${esc(cell.after_case_digest)}">病例指纹 ${esc(cell.after_case_digest.slice(0,10))}</small></div>
      </div>
      <div class="ret-detail-disposition"><strong>${esc(tag)}</strong><span>${esc(note)}</span></div>
      ${cell.anchors.map(anchor => `<div class="ret-anchor" data-changed="${cell.evidence_changes.includes(anchor.path)}">
        <p><strong>${esc((anchor.after || anchor.before)?.label || anchor.path)}</strong><code>${esc(anchor.path)}</code><span>${anchor.role === "guard" ? "比较前提" : anchor.role === "operand" ? "规则取值" : "文书条件"}</span></p>
        ${anchorValue(anchor.before,"before",anchor.before_blocking)}${anchorValue(anchor.after,"after",anchor.after_blocking)}
      </div>`).join("")}
      <p class="ret-detail-note">${icon("shield",15)}证据用于模拟质控演练，规则变化须由人工复核。</p>
    </section>`;
  }

  function results() {
    return `<div class="ret-results">
      <div class="ret-report-actions"><div><h2>逐规则复测报告</h2><p>只读对照 · 基于已冻结的两批证据</p></div>
        <div><a class="ret-soft" href="#adjudication/${esc(report.before.key)}/${esc(report.after.key)}">${icon("adjudication",15)}发起双人审阅</a>
        <button type="button" class="ret-soft" data-compare="copy">${icon("audit",15)}复制智能体摘要</button>
        <a class="ret-soft" href="/api/export/intake/compare?${esc(params({before:report.before.key,after:report.after.key},{digest:report.digest}))}">${icon("download",15)}导出对照 JSON</a></div></div>
      <div class="ret-findings-layout">${matrix()}${interpretation()}</div>
      ${active ? detail() : ""}${queue()}
    </div>`;
  }

  function html() {
    return `<article class="ret-workspace">${hero()}<div class="ret-layout">${controls()}${report ? results() : start()}</div></article>`;
  }

  function live() {return location.hash.startsWith("#intake-compare");}
  function change(event) {
    if (["ret-before","ret-after"].includes(event.target.id)) {
      sources[event.target.id.slice(4)] = event.target.value;
      app.querySelector("[data-compare-form] button").disabled = !sources.before || !sources.after || sources.before === sources.after;
      return;
    }
    if (!["ret-case","ret-kind"].includes(event.target.id)) return;
    const id = event.target.id;
    query[id === "ret-case" ? "caseId" : "kind"] = event.target.value;
    query.page = 0;
    clearEvidence();
    render();
    app.querySelector("#" + id)?.focus({preventScroll:true});
  }

  function submit(event) {
    if (!event.target.matches("[data-compare-form]")) return;
    event.preventDefault();
    if (sources.before && sources.after && sources.before !== sources.after) {
      location.hash = `#intake-compare/${sources.before}/${sources.after}`;
    }
  }

  async function inspect(id) {
    if (active === id && !detailError) {
      clearEvidence();
      render();
      return;
    }
    const version = ++inspectionVersion;
    active = id;
    cell = null;
    detailError = "";
    loading = true;
    render();
    const [case_id,rule_id] = id.split("/");
    const pair = {before:report.before.key,after:report.after.key};
    try {
      const result = await request("/api/intake/compare/cell?" + params(pair,{digest:report.digest,case_id,rule_id}));
      if (!live() || version !== inspectionVersion) return;
      cell = result;
    } catch (error) {
      if (!live() || version !== inspectionVersion) return;
      detailError = error.message;
    } finally {
      if (live() && version === inspectionVersion) {
        loading = false;
        render();
        app.querySelector("#ret-inspection")?.scrollIntoView({block:"nearest"});
        app.querySelector("#ret-detail-heading")?.focus({preventScroll:true});
      }
    }
  }

  async function copySummary() {
    const summary = JSON.stringify({
      schema:"qc-intake-retest-summary.v1", paired_cases:report.cohort.paired.length, rules_per_case:report.rules.length,
      added_cases:report.cohort.added.length, removed_cases:report.cohort.removed.length,
      matrix:PHASES.map(first => PHASES.map(second => report.matrix[first][second])),
    }, null, 2);
    try {
      await navigator.clipboard.writeText(summary);
      notice("已复制匿名矩阵摘要");
    } catch {
      const url = URL.createObjectURL(new Blob([summary], {type:"application/json"}));
      const link = Object.assign(document.createElement("a"),{href:url,download:"qc-intake-retest-summary.json"});
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      notice("已下载匿名矩阵摘要");
    }
  }

  async function click(event) {
    const control = event.target.closest("[data-compare]");
    if (!control) return;
    const {compare: action, id, pair} = control.dataset;
    if (action === "demo") {
      demoBusy = true;
      render();
      try {
        const keys = await request("/api/intake/compare/demo",{});
        if (live()) location.hash = `#intake-compare/${keys.before}/${keys.after}`;
      } catch (error) {
        if (live()) notice(error.message,true);
      } finally {
        demoBusy = false;
        if (live()) render();
      }
    } else if (action === "copy") {
      await copySummary();
    } else if (action === "detail") {
      await inspect(id);
    } else if (action === "close") {
      const former = active;
      clearEvidence();
      render();
      app.querySelector(`[data-id="${CSS.escape(former)}"]`)?.focus();
    } else {
      clearEvidence();
      if (action === "matrix" || action === "reset") {
        query.matrix = action === "reset" || query.matrix === pair ? null : pair;
        query.kind = "";
        query.page = 0;
      } else {
        query.page += action === "next" ? 1 : -1;
      }
      render();
      const target = pair ? `[data-pair="${CSS.escape(pair)}"]` : `[data-compare="${action}"]`;
      app.querySelector(target)?.focus({preventScroll:true});
    }
  }

  return {html, load, open, change, submit, click};
}
