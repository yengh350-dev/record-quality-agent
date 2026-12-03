const stateNames = {
  triggered:"已触发", pass:"未发现异常", unassessable:"无法评估", not_applicable:"不适用", disabled:"未启用", not_triggered:"应不触发",
};
const issueNames = {
  false_negative:"漏检", false_positive:"误报", state_mismatch:"状态偏差", anchor_shift:"锚点偏差", observed_change:"证据或状态变化",
};
const riskNames = {high:"高风险", medium:"中风险", low:"提示"};
const percentage = value => value == null ? "—" : new Intl.NumberFormat("zh-CN",{style:"percent",maximumFractionDigits:1}).format(value);
const pageSize = 7;

export function createReleaseGate({app, request, esc, icon, utc, notice, render}) {
  let current;
  const q = selector => app.querySelector(selector);
  const active = model => model === current && location.hash === model.hash;
  const state = value => `<span class="gate-state ${esc(value)}">${stateNames[value] || esc(value)}</span>`;
  const verdict = value => value === "passed" ? "通过合成门禁" : "演练门禁阻断";

  async function load(key) {
    const index = await request("/api/release-gate");
    const params = index.presets.baseline.config;
    const packet = await (key ? request("/api/release-gate/" + encodeURIComponent(key)) :
      request("/api/release-gate/preview", {config:params}));
    return {index, packet};
  }

  function open({index, packet}) {
    current = {hash:location.hash,index,packet,values:{...packet.report.config}, pending:false,
      selection:"", risk:"", caseId:"", page:0, selected:null, replay:null};
  }

  function archive() {
    const {index, packet} = current;
    return `<section class="gate-archives" aria-label="门禁档案"><h2>冻结档案</h2>
      ${index.history.length ? `<ul>${index.history.map(row =>
        `<li><a href="#release-gate/${esc(row.key)}" ${packet?.key === row.key ? 'aria-current="page"' : ""}>
            <b>${esc(row.key)}</b><span>${verdict(row.verdict)}</span><small>${utc(row.at)} UTC</small></a></li>`).join("")}</ul>`
        : "<p>运行后可冻结此次结果。</p>"}</section>`;
  }

  function controls() {
    const {index, packet, values, pending} = current;
    return `<section class="gate-config" aria-label="规则试验">
      <div class="gate-config-head"><div><h2>${packet?.key ? "冻结的规则包" : "规则试验包"}</h2><p>正式规则版本 ${esc(packet?.report.rule_version || index.rule_version)}</p></div>
        ${packet?.key ? `<span class="gate-key">${esc(packet.key)}</span>` : ""}</div>
      ${!packet?.key ? `<div class="gate-presets" role="group" aria-label="试验预设">
        ${Object.entries(index.presets).map(([key, spec]) => `<button type="button" class="btn quiet" data-gate-preset="${esc(key)}" ${pending ? "disabled" : ""}
          aria-pressed="${Object.keys(values).every(field => spec.config[field] === values[field])}">${esc(spec.label)}</button>`).join("")}</div>` : ""}
      <form id="gate-experiment" class="gate-experiment">
        ${Object.entries(index.settings).map(([key, spec]) => {
          const chosen = values[key];
          const input = spec.type === "integer" ? `<span class="gate-number"><input type="number" name="${esc(key)}" value="${chosen}" required step="1" min="${spec.min}" max="${spec.max}" ${packet?.key || pending ? "disabled" : ""}><span>小时</span></span>`
            : `<input class="gate-toggle" type="checkbox" name="${esc(key)}" ${chosen ? "checked" : ""} ${packet?.key || pending ? "disabled" : ""}>`;
          return `<label class="gate-setting"><span>${esc(spec.label)}<small>${esc(spec.id)}</small></span>${input}</label>`;
        }).join("")}
        ${!packet?.key ? `<button type="submit" class="btn primary" ${pending ? "disabled" : ""}>${pending ? "正在验证…" : "运行门禁"} ${icon("arrow",15)}</button>`
          : '<a class="btn" href="#release-gate">开始新的验证</a>'}
      </form>
      <p class="gate-side-note">试验只使用虚构病例。更改参数会创建独立候选包。</p>
      </section>${archive()}`;
  }

  function policyTable(report) {
    return `<div class="gate-comparison"><table><caption>按锁定标注核对</caption>
      <thead><tr><th scope="col">范围</th><th scope="col">基线检出</th><th scope="col">试验检出</th><th scope="col">试验误报</th></tr></thead><tbody>
      ${[["all","全体检查"],["high","高风险规则"],["medium","中风险规则"],["low","提示规则"]].map(([key,label]) => {
        const base = report.metrics.baseline[key], value = report.metrics.candidate[key];
        return `<tr><th scope="row">${label}</th><td>${base.tp} / ${base.positive_denominator}</td>
          <td>${value.tp} / ${value.positive_denominator} <small>${percentage(value.recall)}</small></td>
          <td>${value.fp} / ${value.alert_denominator} <small>${percentage(value.false_discovery)}</small></td></tr>`;
      }).join("")}</tbody></table></div>`;
  }

  function witnesses(report) {
    const {witnesses} = report;
    if (!witnesses.obligations.length) return "";
    return `<section class="gate-witnesses" aria-label="最小复现样本组"><div><h3>复现样本组</h3>
      <p>${witnesses.cases.length} 份覆盖 ${witnesses.obligations.length} 类变化 · ${witnesses.exact ? "已证明此范围内最小" : "预算内贪心覆盖"}</p></div>
      <div class="gate-witness-list" role="group" aria-label="按复现病例筛选">
      ${witnesses.cases.map(row => `<button type="button" class="btn quiet" data-gate-case="${esc(row.id)}" aria-pressed="${current.caseId === row.id}">${esc(row.id)}
        <b>${row.obligations.length}</b></button>`).join("")}</div></section>`;
  }

  function explanation(row) {
    const pane = (label, item) => `<div class="gate-evidence-side"><div><strong>${label}</strong>${state(item.state)}</div>
      <p>${esc(item.why)}</p>${item.fields.length ? `<dl>${item.fields.map(anchor => `<div class="${anchor.blocking ? "blocks" : ""}">
        <dt>${esc(anchor.document)} · ${esc(anchor.field)} <small>${anchor.role === "guard" ? "比较前提" : anchor.role === "context" ? "判断上下文" : "规则取值"}</small></dt>
        <dd>${esc(anchor.excerpt)}</dd></div>`).join("")}</dl>` : ""}</div>`;
    return `<section class="gate-evidence" aria-label="回归差异证据"><div class="gate-evidence-heading"><div>
      <h3>${esc(row.case_id)} · ${esc(row.title)}</h3><p>${esc(row.case_label)} · ${esc(row.rule_id)} · 期望 ${stateNames[row.expected]}</p></div>
      <button type="button" class="btn quiet" data-gate-close>关闭</button></div>
      <div class="gate-evidence-grid">${pane("正式规则",row.before)}${pane("试验规则",row.after)}</div>
      ${row.expected_anchor ? `<p class="gate-anchor">标注主锚点 <code>${esc(row.expected_anchor)}</code></p>` : ""}</section>`;
  }

  function differences(report) {
    const picked = report.changes.filter(row => (!current.selection || row.issue === current.selection)
      && (!current.risk || row.risk === current.risk) && (!current.caseId || row.case_id === current.caseId));
    const {page, selected, caseId} = current;
    const selectedRow = report.changes.find(row => row.case_id + "/" + row.rule_id === selected);
    return `<section class="gate-differences" aria-label="逐项回归差异">
      <div class="gate-diff-head"><div><h3>逐项回归差异</h3><p>${picked.length} 项符合筛选${caseId ? " · " + esc(caseId) : ""}</p></div>
        <label>差异类型<select id="gate-diff-type"><option value="">全部差异</option>
          ${Object.entries(issueNames).map(([key,label]) => `<option value="${key}" ${current.selection === key ? "selected" : ""}>${label}</option>`).join("")}
        </select></label><label>风险<select id="gate-risk"><option value="">所有风险</option>
          ${Object.entries(riskNames).map(([key,label]) => `<option value="${key}" ${current.risk === key ? "selected" : ""}>${label}</option>`).join("")}
        </select></label></div>
      ${picked.length ? `<ol class="gate-diff-list">${picked.slice(page*pageSize,(page+1)*pageSize).map(row => {
        const key = row.case_id + "/" + row.rule_id;
        return `<li><button type="button" class="gate-diff-line" data-gate-diff="${esc(key)}" aria-pressed="${key === selected}">
          <span class="gate-issue ${row.issue}">${issueNames[row.issue]}</span>
          <span><strong>${esc(row.title)}</strong><small>${esc(row.case_id)} · ${riskNames[row.risk]}</small></span>
          <span class="gate-transition">${state(row.before.state)}${icon("arrow",13)}${state(row.after.state)}</span>
        </button></li>`;
      }).join("")}</ol>
      ${picked.length > pageSize ? `<div class="gate-paging"><span>${page+1} / ${Math.ceil(picked.length/pageSize)}</span>
        <button type="button" class="btn quiet" data-gate-page="-1" ${page ? "" : "disabled"}>上一页</button>
        <button type="button" class="btn quiet" data-gate-page="1" ${(page+1)*pageSize >= picked.length ? "disabled" : ""}>下一页</button>
      </div>` : ""}` : "<p class='gate-empty'>当前筛选下没有观测到差异。</p>"}
      ${selectedRow ? explanation(selectedRow) : ""}</section>`;
  }

  function dossier(packet) {
    const data = packet.report;
    const archiveProof = packet.key ? `<div class="gate-report-actions">
        <button type="button" class="btn" data-gate-replay ${current.pending ? "disabled" : ""}>校验重跑</button>
        <a class="btn primary" href="/api/export/release-gate/${esc(packet.key)}" download>${icon("download",15)} 导出 JSON</a>
        ${current.replay ? `<span class="gate-replay" role="status">${current.replay.matches ? "重跑指纹匹配" : "重跑指纹已变化"}${current.replay.matches ? " · " + current.replay.matched_witness_cases + " 份复现样本" : ""}</span>` : ""}
      </div>` : '<div class="gate-report-actions"><button type="button" class="btn primary" data-gate-save>冻结报告</button></div>';
    return `<div class="gate-verdict ${data.verdict}"><div><h2>${verdict(data.verdict)}</h2>
      <p>逐项比较正式与候选规则。规则、病例和标注的版本随报告保存。</p></div>
      <div class="gate-verdict-counts"><b>${data.gate.false_negative} 漏检</b><b>${data.gate.false_positive} 误报</b><span>${data.gate.high_false_negative} 项高风险漏检</span></div></div>
      <p class="gate-suites">${data.suites.map(row => `${esc(row.name)} ${row.cases} 份 / ${row.labels} 项`).join("　·　")}</p>
      ${policyTable(data)}${witnesses(data)}${differences(data)}
      <details class="gate-provenance"><summary>核对规则包、标注及快照指纹</summary><dl>
        <dt>正式规则包</dt><dd><code>${esc(data.base_pack_digest)}</code></dd>
        <dt>试验规则包</dt><dd><code>${esc(data.candidate_pack_digest)}</code></dd>
        ${Object.entries(data.oracle).map(([name, checksum]) => `<dt>${esc(name)}</dt><dd><code>${esc(checksum)}</code></dd>`).join("")}
        <dt>试验报告</dt><dd><code>${esc(packet.report_digest)}</code></dd></dl></details>${archiveProof}`;
  }

  function reading() {
    return current.packet ? dossier(current.packet) :
      `<div class="gate-pending"><h2>${current.pending ? "正在运行合成门禁" : "已更改试验参数"}</h2><p>运行门禁以取得当前候选包的结果。</p></div>`;
  }

  function html() {
    return `<div class="gate-title"><div><h1>规则发布门禁</h1><p>试验规则上线前，逐项核对锁定标注、时限边界与证据变化。</p></div>
      <img src="/static/assets/release-gate-evidence.webp" class="release-gate-art" width="180" height="80" alt="" loading="lazy"></div>
      <div class="gate-layout"><aside class="gate-sidebar">${controls()}</aside>
        <section id="gate-reading" class="gate-reading" aria-label="门禁报告">${reading()}</section></div>`;
  }

  function show(focus = "") {
    render();
    if (focus) q(focus)?.focus({preventScroll:true});
  }

  async function run(action) {
    if (current.pending) return;
    const model = current;
    model.pending = true;
    show();
    try {
      const target = action === "replay" ? "/api/release-gate/" + encodeURIComponent(model.packet.key) + "/replay" :
        "/api/release-gate/" + action;
      const payload = action === "replay" ? {} : {config:model.values, ...(action === "save" ? {report_digest:model.packet.report_digest} : {})};
      const result = await request(target,payload);
      if (!active(model)) return;
      if (action === "save") location.hash = "#release-gate/" + result.key;
      else if (action === "replay") model.replay = result;
      else {
        model.packet = result;
        model.selection = model.risk = model.caseId = "";
        model.page = 0;
        model.selected = null;
      }
    } catch (error) {
      if (active(model)) notice(error.message,true);
    } finally {
      model.pending = false;
      if (active(model)) show(action === "replay" ? "[data-gate-replay]" : "");
    }
  }

  function input(event) {
    const target = event.target;
    if (target.form?.id !== "gate-experiment" || !Object.hasOwn(current.index.settings,target.name)) return;
    current.values[target.name] = target.type === "checkbox" ? target.checked : target.valueAsNumber;
    current.packet = current.selected = null;
    q("#gate-reading").innerHTML = reading();
    q(".gate-presets")?.querySelectorAll("[aria-pressed]").forEach(button => button.setAttribute("aria-pressed","false"));
  }

  function change(event) {
    if (!["gate-diff-type","gate-risk"].includes(event.target.id)) return;
    current[event.target.id === "gate-risk" ? "risk" : "selection"] = event.target.value;
    current.page = 0;
    current.selected = null;
    show("#" + event.target.id);
  }

  async function submit(event) {
    if (event.target.id !== "gate-experiment") return;
    event.preventDefault();
    await run("preview");
  }

  async function click(event) {
    const data = event.target.closest("button")?.dataset;
    if (!data || current.pending) return;
    if (data.gatePreset) {
      current.values = {...current.index.presets[data.gatePreset].config};
      current.packet = current.selected = null;
      show(`[data-gate-preset="${data.gatePreset}"]`);
    } else if ("gateSave" in data) await run("save");
    else if ("gateReplay" in data) await run("replay");
    else if (data.gateCase || data.gatePage) {
      if (data.gateCase) {
        current.caseId = current.caseId === data.gateCase ? "" : data.gateCase;
        current.page = 0;
      } else current.page += Number(data.gatePage);
      current.selected = null;
      show(data.gateCase ? `[data-gate-case="${CSS.escape(data.gateCase)}"]` : `[data-gate-page="${data.gatePage}"]`);
    } else if (data.gateDiff) {
      current.selected = data.gateDiff;
      show(`[data-gate-diff="${CSS.escape(data.gateDiff)}"]`);
      q(".gate-evidence")?.scrollIntoView({block:"nearest", behavior:matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    } else if ("gateClose" in data) {
      const previous = current.selected;
      current.selected = null;
      show(`[data-gate-diff="${CSS.escape(previous)}"]`);
    }
  }
  return {load,open,html,input,change,submit,click};
}
