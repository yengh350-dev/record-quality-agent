const labels = {
  triggered:["已触发", "触发"], pass:["未发现异常", "未见"],
  unassessable:["无法评估", "待证"], not_applicable:["不适用", "不适用"],
};
const states = {T:"triggered", P:"pass", U:"unassessable", N:"not_applicable"};
const pageCases = 6;
const pageRules = 9;
const rate = value => value == null ? "—" : new Intl.NumberFormat("zh-CN", {style:"percent", maximumFractionDigits:1}).format(value);

export function createApplicability({app, request, esc, icon, notice, render}) {
  let current;
  const emptyConfig = {layer:"", department:"", q:"", comparison:"", archives:"", cases:""};
  const q = selector => app.querySelector(selector);
  const parameters = config => new URLSearchParams(Object.entries(config).filter(([,value]) => value !== ""));
  const reportURL = config => "/api/applicability?" + parameters(config);

  async function load(caseId = "") {
    const config = {...emptyConfig, cases:caseId};
    const [report, history] = await Promise.all([request(reportURL(config)), request("/api/rechecks?limit=100")]);
    return {config, report, archives:history.comparisons.filter(item => !["RX-900","RX-901"].includes(item.case_id))};
  }

  function open(model) {
    current = {...model, state:"", changes:false, casePage:0, rulePage:0, selected:null, detail:null,
      pending:false, cellTicket:0, showArchives:false};
  }

  function stateMark(code, full = false) {
    const state = states[code];
    return `<span class="reach-state ${state}">${labels[state][full ? 0 : 1]}</span>`;
  }

  function control(cases) {
    const {config, archives, showArchives, pending} = current;
    const possible = cases.filter(row => (!config.department || row.dept === config.department)
      && (!config.cases || row.id === config.cases));
    const archiveIds = new Set(config.archives ? config.archives.split(",") : []);
    const groups = [...new Set(archives.filter(row => possible.some(item => item.id === row.case_id)).map(row => row.case_id))];
    return `<form id="reach-filters" class="reach-controls">
        <label>科室<select id="reach-department" name="department"><option value="">全部科室</option>
          ${[...new Set(cases.map(row => row.dept))].map(dept => `<option value="${esc(dept)}" ${config.department === dept ? "selected" : ""}>${esc(dept)}</option>`).join("")}
        </select></label>
        <label>质控范围<select name="layer"><option value="">全部规则</option>
          <option value="form" ${config.layer === "form" ? "selected" : ""}>形式质控</option>
          <option value="content" ${config.layer === "content" ? "selected" : ""}>内涵质控</option>
        </select></label>
        <label class="reach-search">规则名称或编号<input name="q" type="search" value="${esc(config.q)}" maxlength="120" placeholder="如首次病程、检验项目"></label>
        <button class="btn primary" type="submit" ${pending ? "disabled" : ""}>${pending ? "正在复算…" : "复算批次"}</button>
        <button class="btn quiet" type="button" data-reach-reset ${pending ? "disabled" : ""}>恢复全部</button>
        <div class="reach-sources">
          <button class="btn quiet" type="button" data-reach-demo aria-pressed="${config.comparison === "demo"}" ${pending ? "disabled" : ""}>
            ${config.comparison === "demo" ? "退出演练对照" : "载入演练对照"}</button>
          <details class="reach-archives" ${showArchives ? "open" : ""}><summary>复查档案${archiveIds.size ? ` · ${archiveIds.size} 份` : ""}</summary>
            <div class="reach-archive-pop"><p>为同一病例最多选一份已保存的档案，再复算批次。</p>
              ${groups.length ? groups.map(id => `<label>${esc(id)}<select name="archive-${esc(id)}">
                <option value="">只评估原始记录</option>
                ${archives.filter(row => row.case_id === id).map(row => `<option value="${esc(row.key)}" ${archiveIds.has(row.key) ? "selected" : ""}>${esc(row.key)} · ${row.edit_count} 处改动</option>`).join("")}
              </select></label>`).join("") : '<p>当前病例还没有可对照的档案。<a href="#recheck">前往整改复查</a></p>'}
            </div>
          </details>
          ${config.cases ? `<b class="reach-single">${esc(config.cases)}</b>` : ""}
        </div>
      </form>`;
  }

  function summary() {
    const info = current.report.summary;
    const data = info.effective;
    return `<div class="reach-summary">
      <div><strong>${data.evaluable}<span> / ${data.eligible}</span></strong><p>实际可评估 · 适用或尚不能排除</p></div>
      <div><strong>${rate(data.coverage)}</strong><p>证据覆盖率</p></div>
      <div><strong>${rate(data.trigger_rate)}</strong><p>触发率 · 仅计可评估项</p></div>
      ${info.paired_cases ? `<div><strong>${info.changed}</strong><p>${info.paired_cases} 份对照中状态变化</p></div>` : ""}
      </div>`;
  }

  function scopedMatrix() {
    const data = current.report;
    const matches = (row, index) => {
      const before = row.before[index], after = row.after?.[index] || before;
      return (!current.state || states[after] === current.state) && (!current.changes || before !== after);
    };
    const all = data.cells.filter(row => data.rules.some((_,index) => matches(row, index)));
    const weights = row => [...(row.after || row.before)].reduce((total,value) => total + ({U:6, T:3, N:1, P:0})[value], 0);
    all.sort((a,b) => {
      const changed = row => row.after ? [...row.before].filter((value,index) => row.after[index] !== value).length : 0;
      return (current.changes ? changed(b) - changed(a) : weights(b) - weights(a)) || a.case_id.localeCompare(b.case_id);
    });
    const cases = all.slice(current.casePage * pageCases, (current.casePage + 1) * pageCases);
    const order = (rule, index) => cases.reduce((score, row) => {
      const before = row.before[index], after = row.after?.[index] || before;
      return score + (matches(row, index) ? ((before !== after ? 9 : 0) + ({U:5, T:3, N:1, P:0})[after]) : 0);
    }, 0);
    const rows = data.rules.map((rule,index) => ({rule,index})).filter(({index}) => cases.some(row => matches(row,index)));
    rows.sort((a,b) => order(b.rule,b.index) - order(a.rule,a.index) || a.rule.id.localeCompare(b.rule.id));
    const rulePage = rows.slice(current.rulePage * pageRules, (current.rulePage + 1) * pageRules);
    return {cases, rulePage, matches, totalCases:all.length, totalRules:rows.length};
  }

  function pager(kind, index, pageSize, total, label) {
    const pages = Math.ceil(total / pageSize);
    if (pages < 2) return "";
    return `<div class="reach-pager"><span>${label} ${index + 1} / ${pages}</span>
      <button type="button" class="btn quiet" data-reach-page="${kind}" data-offset="-1" ${index === 0 ? "disabled" : ""} aria-label="上一页${label}">${icon("back",14)}</button>
      <button type="button" class="btn quiet" data-reach-page="${kind}" data-offset="1" ${index + 1 >= pages ? "disabled" : ""} aria-label="下一页${label}">${icon("arrow",14)}</button></div>`;
  }

  function grid() {
    const {report, state, changes, selected, casePage, rulePage} = current;
    const {cases, rulePage:visibleRules, matches, totalCases, totalRules} = scopedMatrix();
    const {effective, paired_cases:paired} = report.summary;
    return `<section class="reach-grid" aria-label="可评估矩阵">
      <div class="reach-matrix-title"><div><h2>病例 × 规则</h2><p>靠前排列证据缺口与状态变化。点选单元格回看字段。</p></div>
        <a class="btn" href="/api/export/applicability?${esc(parameters({...current.config,digest:report.report_digest,state,changes_only:changes ? "1" : ""}))}" download>
          ${icon("download",15)} 导出 CSV</a></div>
      <div class="reach-state-filter" role="group" aria-label="按规则状态筛选">
        <button class="btn quiet" type="button" data-reach-state="" aria-pressed="${state === ""}">全部 <b>${effective.total}</b></button>
        ${Object.entries(labels).map(([key,[label]]) => `<button class="btn ${key}" type="button" data-reach-state="${key}" aria-pressed="${state === key}">${label} <b>${effective[key]}</b></button>`).join("")}
        ${paired ? `<button class="btn quiet" type="button" data-reach-changed aria-pressed="${changes}">仅看变化 ${report.summary.changed}</button>` : ""}
      </div>
      ${visibleRules.length ? `<div class="reach-scroll" tabindex="0" aria-label="规则状态表格"><table class="reach-matrix"><thead><tr>
        <th scope="col">规则</th>${cases.map(row => `<th scope="col"><span>${esc(row.case_id)}</span>${row.origin ? "<small>已对照</small>" : ""}</th>`).join("")}
        </tr></thead><tbody>${visibleRules.map(({rule,index}) => `<tr>
          <th scope="row"><strong>${esc(rule.title)}</strong><small>${esc(rule.id)}</small></th>
          ${cases.map(row => {
            const before = row.before[index], after = row.after?.[index] || before;
            const matching = matches(row,index);
            const cellActive = selected?.case_id === row.case_id && selected?.rule_id === rule.id;
            const name = `${row.case_id}，${rule.id}，${labels[states[before]][0]}${before !== after ? "变为" + labels[states[after]][0] : ""}`;
            return `<td>${matching ? `<button type="button" class="reach-cell" data-reach-case="${esc(row.case_id)}" data-reach-rule="${esc(rule.id)}" aria-label="${esc(name)}" aria-pressed="${Boolean(cellActive)}">
              ${before !== after ? `<i class="${states[before]}" aria-hidden="true"></i>` : ""}${stateMark(after)}</button>` : '<span class="reach-dim" aria-label="状态筛选未匹配">·</span>'}</td>`;
          }).join("")}</tr>`).join("")}</tbody></table></div>
        <div class="reach-pagination">${pager("casePage",casePage,pageCases,totalCases,"病例")}${pager("rulePage",rulePage,pageRules,totalRules,"规则")}</div>`
        : '<p class="reach-empty">当前组合没有匹配的状态。可清除状态、改科室或重跑。</p>'}
    </section>`;
  }

  function inspector() {
    const info = current.report.summary;
    const data = current.detail;
    if (!data) return `<aside class="reach-inspector" aria-label="证据检查"><h2>证据检查</h2>
      <p class="reach-empty">${current.loadingCell ? "正在核对字段版本…" : "选择任一矩阵单元格查看原文和判定依据。"}</p>
      <h3>主要未评估原因</h3><ol class="reach-causes">${info.reasons.slice(0,4).map(row => `<li><span>${esc(row.label)}</span><b>${row.total}</b></li>`).join("") || "<li>无</li>"}</ol>
      ${info.changed ? `<h3>前后状态变化</h3><ul class="reach-causes">${info.transitions.filter(row => row.before !== row.after).map(row => `<li><span>${labels[row.before][0]} → ${labels[row.after][0]}</span><b>${row.total}</b></li>`).join("")}</ul>` : ""}
      </aside>`;
    function pane(label,result) {
      const code = current.report.codes[result.state];
      return `<div class="reach-evidence-version">
        <div><h4>${label}</h4>${stateMark(code,true)}</div><p>${esc(result.why)}</p>
        <dl>${result.fields.map(anchor => `<div class="${anchor.blocking ? "blocks" : ""}">
          <dt>${esc(anchor.document)} · ${esc(anchor.field)} <small>${anchor.role === "guard" ? "比较前提" : anchor.role === "context" ? "判断上下文" : "规则取值"}</small></dt>
          <dd>${esc(anchor.excerpt)}</dd></div>`).join("")}</dl></div>`;
    }
    const origin = data.origin?.source;
    return `<aside class="reach-inspector reach-proof" aria-label="证据检查">
      <div class="reach-proof-head"><div><h2>证据检查</h2><p>${esc(data.case_id)} · ${esc(data.rule.id)}</p></div>
        <button class="btn quiet" type="button" data-reach-close>关闭</button></div>
      <h3>${esc(data.rule.title)}</h3>
      ${pane("原始记录",data.before)}${data.after ? pane(origin === "demo" ? "演练副本" : "复查档案 " + esc(origin),data.after) : ""}
      ${origin && origin !== "demo" ? `<a class="reach-source" href="#recheck/${esc(data.case_id)}/${esc(origin)}">查看复查档案 ${icon("arrow",14)}</a>` : ""}
      <a class="reach-source" href="${esc(data.rule.source.url)}">${esc(data.rule.source.title)} · ${esc(data.rule.source.clause)}</a>
      </aside>`;
  }

  function html(cases) {
    return `<div class="reach-title"><div><h1>规则覆盖与批量复查</h1>
      <p>先区分未见异常、无法评估与不适用，再核对整改副本的具体变化。</p></div>
      <div class="reach-art-field"><img class="applicability-art" src="/static/assets/applicability-evidence.webp" alt="" width="200" height="90"></div></div>
      ${control(cases)}${summary()}
      <div class="reach-workspace">${grid()}<div id="reach-inspection">${inspector()}</div></div>
      <p class="reach-scope">规则 ${esc(current.report.rule_version)} · ${current.report.cells.length} 份合成病例 · ${current.report.rules.length} 条筛选规则。<a href="#guide">查看质控口径</a></p>`;
  }

  function show(focus = "") {
    const scroll = q(".reach-scroll")?.scrollLeft;
    render();
    if (scroll != null && q(".reach-scroll")) q(".reach-scroll").scrollLeft = scroll;
    if (focus) q(focus)?.focus({preventScroll:true});
  }

  async function run(config) {
    if (current.pending) return;
    const model = current, route = location.hash;
    model.pending = true;
    model.showArchives = Boolean(q(".reach-archives")?.open);
    show("[type='submit']");
    try {
      const report = await request(reportURL(config));
      if (model !== current || route !== location.hash) return;
      open({config,report,archives:model.archives});
      show(".reach-matrix-title a");
    } catch (error) {
      if (model === current && route === location.hash) notice(error.message,true);
    } finally {
      if (model === current && route === location.hash) {
        model.pending = false;
        show("#reach-filters select");
      }
    }
  }

  async function detail(caseId, ruleId) {
    const model = current, route = location.hash, ticket = ++model.cellTicket;
    model.selected = {case_id:caseId, rule_id:ruleId};
    model.detail = null;
    model.loadingCell = true;
    const row = model.report.cells.find(record => record.case_id === caseId);
    const link = `[data-reach-case="${CSS.escape(caseId)}"][data-reach-rule="${CSS.escape(ruleId)}"]`;
    show(link);
    try {
      const data = await request("/api/applicability/cell?" + parameters({case_id:caseId, rule_id:ruleId,
        record_digest:row.record_digest, revised_digest:row.revised_digest || "",
        origin:row.origin?.source || "", schema:model.report.schema, rule_version:model.report.rule_version}));
      if (model !== current || route !== location.hash || ticket !== model.cellTicket) return;
      model.detail = data;
      q("#reach-inspection").innerHTML = inspector();
      const title = q("#reach-inspection h2");
      title.tabIndex = -1;
      title.focus({preventScroll:true});
      if (matchMedia("(max-width: 940px)").matches) title.scrollIntoView({block:"start",behavior:"auto"});
    } catch (error) {
      if (model === current && route === location.hash && ticket === model.cellTicket) notice(error.message,true);
    } finally {
      if (model === current && route === location.hash && ticket === model.cellTicket && model.loadingCell) {
        model.loadingCell = false;
        if (!model.detail) q("#reach-inspection").innerHTML = inspector();
      }
    }
  }

  async function submit(event) {
    if (event.target.id !== "reach-filters") return;
    event.preventDefault();
    const data = new FormData(event.target);
    const archiveKeys = [...data].filter(([name,value]) => name.startsWith("archive-") && value).map(([,value]) => value);
    const config = {...current.config, department:data.get("department"), layer:data.get("layer"), q:data.get("q"), archives:archiveKeys.join(",")};
    if (config.department !== current.config.department) config.archives = "";
    if (config.archives) config.comparison = "";
    await run(config);
  }

  async function click(event) {
    const data = event.target.closest("button")?.dataset;
    if (!data) return;
    if ("reachReset" in data) await run({...emptyConfig});
    else if ("reachDemo" in data) await run({...current.config, archives:"", comparison:current.config.comparison ? "" : "demo"});
    else if ("reachState" in data || "reachChanged" in data || "reachPage" in data) {
      if ("reachPage" in data) {
        current[data.reachPage] += Number(data.offset);
        if (data.reachPage === "casePage") current.rulePage = 0;
      } else {
        if ("reachState" in data) current.state = data.reachState;
        else current.changes = !current.changes;
        current.casePage = current.rulePage = 0;
      }
      current.cellTicket += 1;
      current.detail = current.selected = null;
      current.loadingCell = false;
      show("reachState" in data ? `[data-reach-state="${CSS.escape(current.state)}"]` :
        "reachChanged" in data ? "[data-reach-changed]" : `[data-reach-page="${data.reachPage}"][data-offset="${data.offset}"]`);
    } else if (data.reachCase) await detail(data.reachCase,data.reachRule);
    else if ("reachClose" in data) {
      const old = current.selected;
      current.cellTicket += 1;
      current.selected = current.detail = null;
      current.loadingCell = false;
      show(old ? `[data-reach-case="${CSS.escape(old.case_id)}"][data-reach-rule="${CSS.escape(old.rule_id)}"]` : "");
    }
  }
  return {load,open,html,submit,click};
}
