import {sheetHead, printButton} from "./case-sheets.js";

const states = {
  introduced: "新增触发", disappeared: "不再触发", evidence_changed: "证据有变化", persisting: "仍触发",
};

export function createRecheckWorkspace({app, request, esc, icon, severity, utc, notice, render}) {
  const drafts = new Map();
  let current;
  const routeFor = (caseId, key = "") => `#recheck/${encodeURIComponent(caseId)}${key ? "/" + key : ""}${location.hash.includes("?") ? "?"+location.hash.split("?")[1] : ""}`;
  const within = selector => app.querySelector(selector);
  const valueOf = value => String(value ?? "");
  const shown = value => valueOf(value).trim() ? esc(value) : '<span class="recheck-missing">未填写</span>';
  const entryFor = path => current.fields.get(path);

  function stage(caseId, digest, plan, origin) {
    const existing = drafts.get(caseId);
    const edits = plan.edits.map(edit => [edit.target.path, edit.after]);
    drafts.set(caseId, {digest, consent:false, planKey:plan.plan_key,
      edits:new Map(edits), origin:{configuration:origin, edits:new Map(edits)},
      previous:existing?.planKey ? existing.previous : existing,
    });
  }

  function restore() {
    const {caseId, draft, body, history} = current;
    if (draft.previous?.digest === draft.digest) drafts.set(caseId, draft.previous);
    else drafts.delete(caseId);
    open({caseId, history, body});
    render();
    within("#recheck-doc")?.focus();
  }

  async function load(caseId, key) {
    const historyRequest = request("/api/rechecks?case_id=" + encodeURIComponent(caseId));
    const [body, history, registrations] = await Promise.all([
      request(key ? "/api/rechecks/" + encodeURIComponent(key) : "/api/rechecks/cases/" + encodeURIComponent(caseId)),
      historyRequest,
      key ? request("/api/rechecks/" + encodeURIComponent(key) + "/registrations").catch(() => ({unavailable:true})) : null,
    ]);
    if (key && body.comparison.case_id !== caseId) throw new Error("归档和病例编号不匹配。");
    return {caseId, key, history, body, registrations};
  }

  function open({caseId, key, history, body, registrations}) {
    if (key) {
      current = {caseId, history, archived: body, result: body, registrations, filter: "all"};
      return;
    }
    const fields = new Map(body.documents.flatMap(doc => doc.fields.map(field => [field.path, {...field, doc:doc.label}])));
    const previous = drafts.get(caseId);
    const draft = previous?.digest === body.baseline.record_digest ? previous : {
      digest:body.baseline.record_digest, edits:new Map(), consent:false,
    };
    drafts.set(caseId, draft);
    const activePath = body.baseline.findings.flatMap(row => row.evidence).find(anchor => fields.has(anchor.path))?.path
      || fields.keys().next().value || "";
    current = {caseId, history, body, fields, draft, doc:activePath.split(".")[0], path:activePath, filter:"all"};
  }

  function archiveShelf() {
    const {caseId, archived, history} = current;
    return `<div class="recheck-list-header"><h2>复查档案</h2><span>${history.total} 份</span></div>
      ${history.comparisons.length ? `<ul class="recheck-archive">${history.comparisons.map(row => `<li>
        <a href="${routeFor(caseId, row.key)}" ${archived?.key === row.key ? 'aria-current="page"' : ""}>
          <strong>${esc(row.key)}</strong><span>${row.edit_count} 项改动</span>
          <small>${utc(row.at)} UTC</small><small>新增 ${row.introduced} · 不再触发 ${row.disappeared}</small>
        </a></li>`).join("")}</ul>` : '<p class="recheck-minor">保存复查结果后，可在此回看。</p>'}
      ${history.total > history.limit ? `<div class="recheck-pager">
        <button class="btn quiet" data-recheck-history="${Math.max(0, history.offset - history.limit)}" ${history.offset ? "" : "disabled"}>上一页</button>
        <button class="btn quiet" data-recheck-history="${history.offset + history.limit}" ${history.total <= history.offset + history.limit ? "disabled" : ""}>下一页</button>
      </div>` : ""}`;
  }

  function editList() {
    const rows = current.archived ? current.result.comparison.edits : [...current.draft.edits].map(([path, after]) => {
      const field = entryFor(path);
      return {path, after, before:field.value, document:field.doc, field:field.label};
    });
    return `<h3>字段改动 <span>${rows.length}</span></h3>
      ${rows.length ? `<ul>${rows.map(row => `<li><div>
        ${current.archived ? `<strong>${esc(row.field)}</strong>` :
          `<button class="recheck-edit-jump" data-recheck-field="${esc(row.path)}">${esc(row.field)}</button>`}
        <small>${esc(row.document)}</small></div>
        ${current.archived ? "" : `<button class="recheck-remove" data-recheck-remove="${esc(row.path)}" aria-label="撤销${esc(row.field)}改动">撤销</button>`}
        <dl><dt>原始值</dt><dd>${shown(row.before)}</dd><dt>副本值</dt><dd>${shown(row.after)}</dd></dl>
      </li>`).join("")}</ul>` : '<p class="recheck-minor">更改字段后会列出原值与副本值。</p>'}`;
  }

  function editor() {
    if (current.archived) return `<div class="panel-h"><div><h2>归档改动</h2><p>修改前后的记录值随快照保存</p></div></div>
      <div id="recheck-edits" class="recheck-edits">${editList()}</div>`;
    const {body, draft, doc, path} = current;
    const document = body.documents.find(item => item.id === doc);
    const field = entryFor(path);
    return `<div class="panel-h"><div><h2>副本文书修订单</h2><p>${esc(current.caseId)} · ${esc(body.department)} · 合成病例</p></div></div>
      <div class="recheck-editor-controls">
        ${draft.planKey ? '<p class="recheck-plan-note">已载入推演方案的字段。<button class="recheck-edit-jump" data-recheck-restore>撤回方案</button></p>' : ""}
        <div class="recheck-selectors">
          <label>文书 <select id="recheck-doc" ${!field ? "disabled" : ""}>${body.documents.map(item => `<option value="${esc(item.id)}" ${item.id === doc ? "selected" : ""}>${esc(item.label)}</option>`).join("")}</select></label>
          <label>字段 <select id="recheck-field" ${!field ? "disabled" : ""}>${(document?.fields || []).map(item => `<option value="${esc(item.path)}" ${item.path === path ? "selected" : ""}>${esc(item.label)}</option>`).join("")}</select></label>
        </div>
        ${field ? `<dl class="recheck-original"><dt>原始值</dt><dd>${shown(field.value)}</dd></dl>
          <label for="recheck-value">副本值</label><textarea id="recheck-value" maxlength="${body.max_field}" rows="3" placeholder="在此填写虚构记录">
${esc(draft.edits.get(path) ?? valueOf(field.value))}</textarea>
          <p class="recheck-minor">关联 ${field.rules.length} 条规则。留空表示清空这个字段。</p>` : '<p class="recheck-minor">这份病例没有可编辑文书。</p>'}
        ${Object.keys(body.demo_edits).length ? '<button class="btn recheck-demo" data-recheck-demo>载入示例改动</button>' : ""}
      </div>
      <div class="recheck-editor-actions">
        <label class="recheck-check"><input type="checkbox" id="recheck-consent" ${draft.consent ? "checked" : ""}> 我只填写虚构内容</label>
        <button class="btn primary" data-recheck-preview>运行复查 ${icon("arrow",15)}</button>
      </div>
      <div id="recheck-edits" class="recheck-edits">${editList()}</div>`;
  }

  function snapshotDetails(result) {
    const check = result.comparison;
    return `<details class="recheck-fingerprints"><summary>核对规则和数据指纹</summary>
      <dl>
        <dt>规则版本</dt><dd>${esc(check.rule_version)}</dd>
        <dt>原始数据</dt><dd><code>${esc(check.baseline.record_digest)}</code></dd>
        <dt>副本数据</dt><dd><code>${esc(check.proposed.record_digest)}</code></dd>
        <dt>对照快照</dt><dd><code>${esc(result.payload_digest)}</code></dd>
        ${check.plan_origin ? `<dt>推演方案</dt><dd><code>${esc(check.plan_origin.key)}</code> · ${check.plan_origin.budget} 处预算</dd>` : ""}
      </dl></details>`;
  }

  function finding(row) {
    const issue = row.after || row.before;
    return `<details class="recheck-finding ${row.status}">
      <summary><span class="recheck-flag">${states[row.status]}</span><span class="recheck-finding-title">
        <strong>${esc(issue.title)}</strong><small>${esc(row.rule_id)} · ${issue.layer === "form" ? "形式质控" : "内涵质控"}</small>
      </span>${severity(issue.severity)}<span class="recheck-disclosure">${icon("chevron",13)}</span></summary>
      <div class="recheck-finding-evidence">
      ${row.anchors.map(({before, after}) => {
        const side = anchor => anchor.missing ? `<span class="recheck-missing">${esc(anchor.excerpt)}</span>` : shown(anchor.excerpt);
        return `<div class="recheck-anchor-pair"><h4>${esc(before.document)} · ${esc(before.field)}</h4>
          <div><span>原始样例</span><blockquote>${side(before)}</blockquote></div>
          <div><span>修改副本</span><blockquote>${side(after)}</blockquote></div>
          ${!current.archived && current.fields.has(before.path) ? `<button class="recheck-edit-jump" data-recheck-field="${esc(before.path)}">编辑此字段 ${icon("arrow",14)}</button>` : ""}
        </div>`;
      }).join("")}
      <p class="recheck-source"><a href="${esc(issue.source.url)}">${esc(issue.source.title)} · ${esc(issue.source.clause)}</a></p>
      </div>
    </details>`;
  }

  function documentedEdits(rows) {
    return `<div class="chart-edits"><div class="chart-edit-labels" aria-hidden="true"><b>文书字段</b><b>原始记录</b><b>修改副本</b></div>
      ${rows.map(e=>`<div class="chart-edit-row"><strong>${esc(e.field)}<small>${esc(e.document)}</small></strong>
        <div><span>原始记录</span>${shown(e.before)}</div><div><span>修改副本</span>${shown(e.after)}</div></div>`).join("")}</div>`;
  }

  function registration() {
    const entries=current.registrations?.events || [];
    const actionLabel={submit:"提交复核", close:"复核关闭", return:"退回整改", reopen:"重开任务"};
    const seat={review:"复核席","desk-a":"整改席 A","desk-b":"整改席 B"};
    return `<div class="chart-section-title"><h3>关联人工登记</h3><span>整改任务记录</span></div>
      ${entries.length ? `<ol class="chart-events">${entries.map(e=>`<li><div><strong>${esc(actionLabel[e.action])}</strong>
        <a href="#tasks/${esc(e.task_key)}/action">${esc(e.task_key)} · ${esc(e.title)}</a></div>
        <span>${esc(seat[e.actor] || e.actor)} · ${utc(e.at)} UTC</span>${e.note?`<p>${esc(e.note)}</p>`:""}</li>`).join("")}</ol>`
        : `<p class="chart-empty">${current.registrations?.unavailable ? "暂未读取到整改任务登记，请刷新后核对。" : current.archived ? "暂无引用本归档的人工登记。" : "当前为副本预演。归档后，引用此单提交的整改与人工复核记录将列在这里。"}
        </p>`}`;
  }

  function printFindings(check) {
    return `<div class="print-chart-only">${check.deltas.length ? check.deltas.map((row,i)=>{
      const issue=row.after || row.before;
      return `<section class="chart-print-item"><h4>${i+1}. ${esc(issue.title)} · ${esc(states[row.status])}</h4>
        <p>${esc(row.rule_id)} · ${severity(issue.severity)}</p>
        ${row.anchors.map(({before,after})=>`<div><b>${esc(before.document)} · ${esc(before.field)}</b><p>原始记录　${shown(before.excerpt)}</p><p>修改副本　${shown(after.excerpt)}</p></div>`).join("")}
        <p>依据　${esc(issue.source.title)} · ${esc(issue.source.clause)}</p></section>`;}).join("") : "<p>两次规则检查均无发现。</p>"}</div>`;
  }

  function report() {
    const result = current.result;
    if (!result) {
      const {baseline} = current.body;
      return `<div class="panel-h"><div><h2>复查底稿</h2><p>规则 ${esc(baseline.rule_version)} · 原始 ${baseline.summary.total} 项发现</p></div></div>
        <div class="recheck-wait"><strong>${current.modified ? "副本已更改" : "等待运行复查"}</strong><p>${current.modified ? "再次运行后查看当前副本的结果。" : "修改字段并运行复查，核对前后发现和原文。"}</p></div>
        ${baseline.findings.length ? `<div class="recheck-baseline"><h3>原始发现</h3><ul>
          ${baseline.findings.map(issue => {
            const path = issue.evidence.find(anchor => current.fields.has(anchor.path))?.path;
            return `<li>${severity(issue.severity)}<span><strong>${esc(issue.title)}</strong><small>${esc(issue.rule_id)}</small></span>
              ${path ? `<button class="recheck-edit-jump" data-recheck-field="${esc(path)}">打开字段</button>`
                : `<a href="#case/${esc(current.caseId)}/${encodeURIComponent(issue.id)}">查看原文</a>`}
            </li>`;
          }).join("")}</ul></div>` : ""}`;
    }
    const {comparison: check} = result;
    const matched = current.filter === "all" ? check.deltas : check.deltas.filter(row => row.status === current.filter);
    const archived=current.archived;
    const heading=sheetHead(esc,"病历质控复查单",archived?"已归档":"未归档预演",[
      ["病案编号",check.case_id],["科室",check.department],["规则版本",check.rule_version],["档案号",archived?result.key:"待归档"]]);
    return `<article class="clinical-sheet recheck-chart">${heading}
      <div class="chart-section-title"><h3>规则复查结果</h3>${printButton("data-recheck-print")}</div>
      <div class="recheck-score">
        <div><span>原始发现</span><strong>${check.baseline.summary.total}</strong><small>高风险 ${check.baseline.summary.high}</small></div>
        <i aria-hidden="true">${icon("arrow",20)}</i>
        <div><span>复查发现</span><strong>${check.proposed.summary.total}</strong><small>高风险 ${check.proposed.summary.high}</small></div>
      </div>
      <div class="chart-section-title"><h3>字段更改记录</h3><span>${check.edits.length} 处</span></div>
      ${documentedEdits(check.edits)}
      <div class="chart-section-title"><h3>逐项核对</h3><span>${check.deltas.length} 项规则发现</span></div>
      <div class="screen-chart-only">
      <div class="recheck-filters" role="group" aria-label="筛选规则变化">
        <button data-recheck-filter="all" aria-pressed="${current.filter === "all"}">全部 <b>${check.deltas.length}</b></button>
        ${Object.entries(states).map(([status, label]) => `<button class="${status}" data-recheck-filter="${status}" aria-pressed="${current.filter === status}">${label} <b>${check.counts[status]}</b></button>`).join("")}
      </div>
      <div class="recheck-findings">${matched.length ? matched.map(finding).join("") : '<p class="recheck-minor">此类别没有发现。</p>'}</div>
      </div>${printFindings(check)}
      <p class="chart-caution">规则不再触发时仍须核对字段是否完整。字段缺失可使规则无法比较。</p>
      ${registration()}
      <div class="screen-chart-only">${snapshotDetails(result)}</div>
      <div class="recheck-result-actions">
        <small>合成病历 · ${archived ? "归档时间 "+utc(result.at)+" UTC" : "模拟副本预演"}</small>
        ${current.archived ? `<a class="btn primary" href="/api/export/rechecks/${esc(result.key)}" download>${icon("download",15)} 导出 JSON</a>`
          : '<button class="btn primary" data-recheck-save>保存对照</button>'}
      </div></article>`;
  }

  function html(cases) {
    const {caseId, archived, body} = current;
    const department = archived?.comparison.department || body.department;
    const training = archived?.comparison.training_only ?? body?.training_only;
    const origin = training ? `<a class="btn" href="#planner/${esc(caseId)}">${icon("back",16)} 返回冲突推演</a>` :
      `<a class="btn" href="#case/${esc(caseId)}">${icon("back",16)} 查看原始病例</a>`;
    const candidates = cases.some(row => row.id === caseId) ? cases : [...cases, {id:caseId, dept:department}];
    return `<div class="page-intro recheck-heading"><div><h1>${archived ? "复查档案 " + esc(archived.key) : "整改复查"}</h1>
      <p>${archived ? `${utc(archived.at)} UTC · 已保存的模拟复查结果` : "对内置模拟病历的副本试改，追踪规则与证据变化。"}</p></div>
      ${archived ? `<a class="btn" href="${routeFor(caseId)}">${icon("plus",16)} 新的复查</a>` : origin}</div>
      <div class="recheck-grid chart-desk ${current.result?"has-sheet":""}">
        <details class="chart-archive-tray"><summary>病案索引与复查档案 <span>${esc(caseId)} · ${current.history.total} 份归档</span></summary>
          <div class="recheck-shelf" aria-label="选择病例与复查档案"><div class="recheck-case"><label for="recheck-case">原始样例</label>
            <select id="recheck-case">${candidates.map(row => `<option value="${esc(row.id)}" ${row.id === caseId ? "selected" : ""}>${esc(row.id)}</option>`).join("")}</select>
            <p>${esc(department)} · 合成病例</p></div>
          <div id="recheck-history">${archiveShelf()}</div></div>
        </details>
        ${current.result ? `<details class="chart-edit-tray" ${current.editing?"open":""}><summary>${archived?"核对归档字段":"继续修改副本"}</summary><section class="panel recheck-editor">${editor()}</section></details>` : `<section class="panel recheck-editor">${editor()}</section>`}
        <section class="panel recheck-report" id="recheck-report" aria-label="复查结果">${report()}</section>
      </div>`;
  }

  function updateActions() {
    const preview = within("[data-recheck-preview]");
    if (preview) preview.disabled = current.pending || !current.draft.consent || current.draft.edits.size === 0;
    const save = within("[data-recheck-save]");
    if (save) save.disabled = Boolean(current.pending);
    const field = within("#recheck-value");
    if (field) field.readOnly = Boolean(current.pending);
  }

  function changed() {
    if (current.result) current.modified = true;
    current.result = null;
    current.filter = "all";
    within(".chart-desk")?.classList.remove("has-sheet");
    within("#recheck-edits").innerHTML = editList();
    within("#recheck-report").innerHTML = report();
    updateActions();
  }

  function select(path, focus = "#recheck-field") {
    current.doc = path.split(".")[0];
    current.path = path;
    current.editing = true;
    render();
    within(focus)?.focus({preventScroll:true});
    if (focus === "#recheck-value") within(focus)?.scrollIntoView({block:"nearest", behavior:"auto"});
  }

  function handleChange(event) {
    const {id, value, checked} = event.target;
    if (id === "recheck-case") location.hash = routeFor(value);
    if (id === "recheck-consent") {
      current.draft.consent = checked;
      updateActions();
    }
    if (id === "recheck-doc") {
      const field = current.body.documents.find(doc => doc.id === value)?.fields[0];
      if (field) select(field.path, "#recheck-doc");
    }
    if (id === "recheck-field") select(value);
  }

  function handleInput(event) {
    if (event.target.id !== "recheck-value" || current.pending) return;
    const text = event.target.value;
    if (text === valueOf(entryFor(current.path).value)) current.draft.edits.delete(current.path);
    else current.draft.edits.set(current.path, text);
    changed();
  }

  async function runOrSave(save) {
    const model = current;
    const route = location.hash;
    const button = within(save ? "[data-recheck-save]" : "[data-recheck-preview]");
    model.pending = true;
    updateActions();
    const prior = button.innerHTML;
    button.textContent = save ? "正在保存…" : "正在复查…";
    const data = {case_id:model.caseId, edits:Object.fromEntries(model.draft.edits),
      synthetic_only:model.draft.consent, baseline_digest:model.draft.digest};
    const origin = model.draft.origin;
    if (origin?.edits.size === model.draft.edits.size &&
        [...origin.edits].every(([path, value]) => model.draft.edits.get(path) === value))
      data.plan_origin = origin.configuration;
    if (save) data.payload_digest = model.result.payload_digest;
    try {
      const result = await request(save ? "/api/rechecks/save" : "/api/rechecks/preview", data);
      if (model !== current || route !== location.hash) return;
      if (save) {
        if (model.draft.previous?.digest === model.draft.digest) drafts.set(model.caseId, model.draft.previous);
        else drafts.delete(model.caseId);
        location.hash = routeFor(model.caseId, result.key);
      } else {
        model.result = result;
        model.modified = false;
        model.filter = "all";
        model.editing = false;
        render();
        const summary = result.comparison.counts;
        notice(`复查完成。新增 ${summary.introduced} 项，不再触发 ${summary.disappeared} 项。`);
        within("#recheck-report h2").setAttribute("tabindex", "-1");
        within("#recheck-report h2").focus({preventScroll:true});
        within("#recheck-report h2").scrollIntoView({block:"nearest", behavior:"auto"});
      }
    } catch (error) {
      if (model === current && route === location.hash) {
        notice(error.message, true);
        if (save && error.status === 409) changed();
      }
    } finally {
      model.pending = false;
      if (model === current && route === location.hash) {
        button.innerHTML = prior;
        updateActions();
      }
    }
  }

  async function handleClick(event) {
    const button = event.target.closest("button");
    if (!button) return;
    const data = button.dataset;
    if (data.recheckHistory != null) {
      const model = current;
      const route = location.hash;
      button.disabled = true;
      try {
        const history = await request("/api/rechecks?" + new URLSearchParams({case_id:model.caseId, offset:data.recheckHistory}));
        if (model !== current || route !== location.hash) return;
        model.history = history;
        within("#recheck-history").innerHTML = archiveShelf();
        within(".recheck-archive a")?.focus();
      } catch (error) {
        if (model === current && route === location.hash) notice(error.message, true);
      } finally {
        button.disabled = false;
      }
      return;
    }
    if (current.pending) return;
    if (data.recheckPrint != null && current.result) {
      window.print();
    } else if (data.recheckRestore != null) {
      restore();
    } else if (data.recheckDemo != null) {
      current.draft.edits = new Map(Object.entries(current.body.demo_edits));
      current.draft.consent = true;
      current.result = null;
      current.filter = "all";
      select(current.draft.edits.keys().next().value, "[data-recheck-preview]");
    } else if (data.recheckField) {
      select(data.recheckField, "#recheck-value");
    } else if (data.recheckRemove) {
      current.draft.edits.delete(data.recheckRemove);
      if (data.recheckRemove === current.path) within("#recheck-value").value = valueOf(entryFor(current.path).value);
      changed();
      within("#recheck-value")?.focus();
    } else if (data.recheckFilter) {
      current.filter = data.recheckFilter;
      within("#recheck-report").innerHTML = report();
      within(`[data-recheck-filter="${current.filter}"]`)?.focus({preventScroll:true});
    } else if (data.recheckPreview != null || data.recheckSave != null) {
      await runOrSave(data.recheckSave != null);
    }
  }

  return {load, open, stage, html, updateActions, handleChange, handleInput, handleClick};
}
