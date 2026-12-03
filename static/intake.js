const FIELD_STATES = {
  mapped:["已映射","check"], absent:["未提供","audit"], null:["空值 null","audit"],
  blank:["空白文本","audit"], format:["格式异常","clock"],
};

const OUTCOMES = {
  triggered:"已触发", pass:"未触发", unassessable:"无法评估", not_applicable:"不适用",
};

const percent = value => value == null ? "—" :
  new Intl.NumberFormat("zh-CN", {style:"percent",maximumFractionDigits:1}).format(value);

export function createIntake({app, request, esc, icon, utc, severity, notice, render}) {
  let contract, archive, report;
  let stage = {text:"", confirmed:false, title:"", busy:false, error:"", revision:0};
  let selected = "", view = "fields", stateFilter = "attention", triageFilter = null;

  async function load(key) {
    const [catalog, saved] = await Promise.all([
      request("/api/intake"),
      key ? request("/api/intake/" + encodeURIComponent(key)) : Promise.resolve(null),
    ]);
    return {catalog, saved};
  }

  function open({catalog, saved}) {
    contract = catalog;
    if ((archive?.key || "") !== (saved?.key || "")) resetSelection();
    archive = saved;
  }

  function resetSelection() {
    selected = "";
    triageFilter = null;
    view = "fields";
    stateFilter = "attention";
  }

  const chip = (state, name, size = 13) => {
    const [label, symbol] = FIELD_STATES[state];
    return `<span class="intake-state intake-${state}">${icon(symbol, size)}${name || label}</span>`;
  };
  const short = value => esc(value?.slice(0, 12) || "—");
  const missing = mapping => mapping.absent + mapping.null + mapping.blank;

  function hero(current) {
    return `<header class="intake-header">
      <div class="intake-heading">
        <h1>病历接入与批量核查</h1>
        <p>确认字段映射，检查同批病例，再保存可逐条复核的证据。</p>
        <span class="intake-scope">${icon("shield", 14)} 仅限完全虚构的教学样例</span>
      </div>
      <img class="intake-desk-art" src="/static/assets/intake-desk.webp" alt="" width="900" height="600">
      <nav class="intake-steps" aria-label="接入步骤">
        <span class="${!current ? "is-step" : ""}">${icon("intake",15)}提交样例</span>
        ${icon("chevron",11)}
        <span class="${current && !archive ? "is-step" : ""}">${icon("applicability",15)}预检与核查</span>
        ${icon("chevron",11)}
        <span class="${archive ? "is-step" : ""}">${icon("runs",15)}冻结报告</span>
        <a href="#intake-compare" class="intake-compare-link">批次复测${icon("arrow",14)}</a>
      </nav>
    </header>`;
  }

  function archives(currentKey) {
    const rows = contract.archives.map(row => `<li><a href="#intake/${esc(row.key)}" ${row.key === currentKey ? 'aria-current="page"' : ""}>
      <strong>${esc(row.key)}</strong><span>${row.case_count} 例 · ${utc(row.at).slice(0, 10)}</span>${icon("chevron",14)}
    </a></li>`).join("");
    return `<section class="intake-history">
      <h2>${icon("runs",16)}历史归档</h2>
      ${rows ? `<ul>${rows}</ul>` : '<p>完成归档后，报告会保留在此处。</p>'}
    </section>`;
  }

  function source(current) {
    if (archive) return `<aside class="intake-source intake-archived-source">
      <a class="intake-back" href="#intake">${icon("back",16)}返回接入工作台</a>
      <h2>归档 ${esc(archive.key)}</h2>
      <p>${utc(archive.at)} UTC</p>
      <a class="intake-primary intake-export" href="/api/export/intake/${esc(archive.key)}">${icon("download",15)}下载归档 JSON</a>
      <details class="intake-digests" open><summary>核验指纹</summary>
      <dl><dt>报告</dt><dd>${esc(current.report_digest)}</dd>
      <dt>数据</dt><dd>${esc(current.input_digest)}</dd>
      <dt>规则</dt><dd>${esc(current.rule_digest)}</dd></dl></details>
      ${archives(archive.key)}
    </aside>`;
    return `<aside class="intake-source">
      <h2>${icon("intake",18)}本地数据源</h2>
      <p class="intake-source-caption">${contract.limits.cases} 例以内 · UTF-8 JSON · 96 KiB</p>
      <div class="intake-source-actions">
        <button type="button" class="intake-soft" data-intake-action="example" ${stage.busy ? "disabled" : ""}>${icon("plus",15)}载入示例</button>
        <label class="intake-soft intake-picker" for="intake-file">${icon("intake",15)}选择文件</label>
        <input class="intake-visually-hidden" id="intake-file" type="file" accept=".json,application/json" ${stage.busy ? "disabled" : ""}>
      </div>
      <form data-intake-form>
        <label class="intake-input-label" for="intake-json"><span>JSON 数据</span><span data-intake-source-title>${esc(stage.title)}</span></label>
        <textarea id="intake-json" name="bundle" spellcheck="false" autocomplete="off"
          aria-describedby="intake-local-info" ${stage.busy ? "readonly" : ""} placeholder="选择文件，或粘贴结构化 JSON">${esc(stage.text)}</textarea>
        <label class="intake-confirm"><input id="intake-confirm" type="checkbox" ${stage.confirmed ? "checked" : ""} ${stage.busy ? "disabled" : ""}>
          <span>我确认全部内容均为虚构，未填写真实病例或个人资料。</span></label>
        <p id="intake-local-info">只在本机核查。预检期间，文件和文本不会写入归档。</p>
        <div class="intake-form-error" id="intake-feedback" role="alert" ${stage.error ? "" : "hidden"}>${esc(stage.error)}</div>
        <button type="submit" class="intake-primary" ${stage.text.trim() && stage.confirmed && !stage.busy ? "" : "disabled"}>
          ${icon("applicability",17)}${stage.busy ? "处理中…" : "运行预检"}
        </button>
      </form>
      <a class="intake-sample" href="/api/intake/example">${icon("download",15)}下载示例 JSON</a>
      ${archives("")}
    </aside>`;
  }

  function contractBoard() {
    const fieldCount = contract.groups.reduce((total, group) => total + group.fields.length, 0);
    return `<section class="intake-contract intake-enter">
      <header class="intake-section-top">
        <div><h2>接入字段表</h2><p>将 JSON 的入出院事件及文书字段映射到同名核查字段。</p></div>
        <code>intake.v1</code>
      </header>
      <div class="intake-blueprint">
        <div><strong>${fieldCount}</strong><span>允许字段</span></div>
        <div><strong>${contract.groups.length}</strong><span>文书与事件分组</span></div>
        <p>展开分组，查看字段名和允许数据类型。</p>
      </div>
      <div class="intake-contract-groups">
        ${contract.groups.map(group => `<details>
          <summary><span>${icon("audit",17)}<b>${esc(group.label)}</b><code>${esc(group.id)}</code></span><span>${group.fields.length} 字段</span></summary>
          <dl>${group.fields.map(field => `<div><dt>${esc(field.label)}<code>${esc(field.key)}</code></dt><dd>${esc(field.type)}</dd></div>`).join("")}</dl>
        </details>`).join("")}
      </div>
      <p class="intake-note">${icon("shield",17)} 请勿接入真实病历。字段筛查无法识别所有个人信息，核查结果须经人工确认。</p>
    </section>`;
  }

  function rejectionBoard(current) {
    return current.rejected.length ? `<section class="intake-rejected">
      <h3>${icon("shield",18)} ${current.rejected.length} 条结构校验未通过</h3>
      <p>可查看通过校验的病例。修正以下错误后，才可以整批归档。</p>
      ${current.rejected.map(row => `<details ${current.rejected.length === 1 ? "open" : ""}><summary>第 ${row.row} 条${row.id ? ` · ${esc(row.id)}` : ""}</summary>
        <ul>${row.issues.map(issue => `<li><code>${esc(issue.path)}</code> ${esc(issue.label)}</li>`).join("")}</ul>
      </details>`).join("")}
    </section>` : "";
  }

  function triage(current) {
    if (!current.triage.length) return "";
    const visible = current.triage.slice(0, 4);
    return `<section class="intake-bottlenecks">
      <div class="intake-subheading"><div><h3>优先补齐的取证点</h3><p>按受阻的病例 × 规则去重计数；同一规则可能同时依赖多个取证点。</p></div>
        ${triageFilter !== null ? '<button type="button" class="intake-soft" data-intake-action="clear-triage">清除筛选</button>' : ""}</div>
      <div class="intake-hotspots">${visible.map((entry, index) => `<button type="button" data-intake-action="triage" data-index="${index}" aria-pressed="${triageFilter === index}">
        <span class="intake-hot-path">${icon("planner",15)}<code>${esc(entry.path)}</code></span>
        <strong>${entry.blocked_checks} 项受阻</strong><small>${entry.case_ids.length} 例 · ${esc(entry.label)}</small>
      </button>`).join("")}</div>
    </section>`;
  }

  function metrics(current) {
    const {mapping, coverage} = current;
    return `<div class="intake-metrics">
      <div class="intake-metric metric-blue"><span>${icon("check",16)}通过结构校验</span><strong>${current.cases.length}<small> / ${current.submitted} 例</small></strong></div>
      <div class="intake-metric metric-rose"><span>${icon("shield",16)}高风险规则发现</span><strong>${current.high}<small> 条</small></strong></div>
      <div class="intake-metric metric-amber"><span>${icon("audit",16)}未填字段 / 格式异常</span><strong>${missing(mapping)}<small> / </small>${mapping.format}</strong></div>
      <div class="intake-metric metric-plum"><span>${icon("applicability",16)}规则覆盖率</span><strong>${percent(coverage.coverage)}</strong><small>${coverage.evaluable} 项可判 / ${coverage.eligible} 项适用或待判</small></div>
    </div>`;
  }

  function queue(current, rows, active) {
    return `<nav class="intake-queue" aria-label="已核查病例">
      <div class="intake-queue-head"><h3>病例优先队列</h3><span>${rows.length} / ${current.cases.length} 例</span></div>
      ${rows.map(item => `<button type="button" data-intake-action="select" data-case="${esc(item.id)}" aria-pressed="${active?.id === item.id}">
        <span><code>${esc(item.id)}</code><small>${item.priority.unassessable} 项无法评估</small></span>
        <strong class="${item.priority.high ? "intake-risk" : ""}">${item.priority.high} 高风险</strong>
      </button>`).join("")}
      <p>依次按高风险、格式异常、无法评估、未填字段及发现数排序。</p>
    </nav>`;
  }

  function fieldBoard(item) {
    const selected = field => stateFilter === "all" ||
      (stateFilter === "attention" ? field.state !== "mapped" : stateFilter === "missing" ? ["absent","null","blank"].includes(field.state) : field.state === stateFilter);
    const groups = item.documents.map(group => ({...group, visible:group.fields.filter(selected)})).filter(group => group.visible.length);
    return `<div class="intake-fields">
      <div class="intake-field-toolbar"><span>${item.mapping.mapped} 项已映射 · ${missing(item.mapping)} 项未填 · ${item.mapping.format} 项格式异常</span>
        <label>显示 <select id="intake-field-filter">
          ${Object.entries({attention:"待检查",all:"全部字段",missing:"未填字段",format:"格式异常",mapped:"已映射"}).map(([id, label]) => `<option value="${id}" ${stateFilter === id ? "selected" : ""}>${label}</option>`).join("")}
        </select></label>
      </div>
      ${groups.length ? groups.map(group => `<details ${stateFilter === "attention" && group.present ? "open" : ""}>
        <summary><span>${icon("audit",16)}${esc(group.label)} <code>${esc(group.id)}</code></span><small>${group.present ? `${group.visible.length} 项` : "文书未附或为空"}</small></summary>
        <ul>${group.visible.map(field => `<li><div><strong>${esc(field.label)}</strong><code>${esc(field.path)}</code></div>${chip(field.state)}
          ${field.message ? `<p>${esc(field.message)}</p>` : ""}</li>`).join("")}</ul></details>`).join("") : '<p class="intake-clear">当前筛选下没有字段。</p>'}
    </div>`;
  }

  function coverageBoard(item) {
    const {coverage} = item;
    return `<div class="intake-outcomes">
      <div class="intake-outcome-counts">${Object.entries(OUTCOMES).map(([id, label]) => `<div data-coverage="${id}"><span>${esc(label)}</span><strong>${coverage[id]}</strong></div>`).join("")}</div>
      <p>${coverage.evaluable} 项可判 / ${coverage.eligible} 项适用或待判。明确“不适用”的规则不计入覆盖率分母。</p>
      ${item.blockers.length ? `<ul class="intake-blocker-list">${item.blockers.map(blocker => `<li><code>${esc(blocker.path)}</code><span>${blocker.rules.length} 项受阻</span><small>${blocker.rules.map(esc).join(" · ")}</small></li>`).join("")}</ul>` : ""}
    </div>`;
  }

  function findingBoard(item) {
    return item.findings.length ? `<div class="intake-findings">
      <p>沿用现有规则结果。覆盖状态另行检查比较前提。</p>
      ${item.findings.map((finding, idx) => `<details ${idx === 0 ? "open" : ""}>
        <summary><span><code>${esc(finding.rule_id)}</code><b>${esc(finding.title)}</b></span>${severity(finding.severity)}</summary>
        <div class="intake-anchors">${finding.evidence.map(anchor => `<blockquote><span>${esc(anchor.document)} · ${esc(anchor.field)}</span><code>${esc(anchor.path)}</code><p>${esc(anchor.excerpt)}</p></blockquote>`).join("")}</div>
        <p class="intake-finding-ref">${esc(finding.source.title)} · ${esc(finding.source.clause)}</p>
        <p class="intake-finding-advice">${esc(finding.advice)}</p>
      </details>`).join("")}
    </div>` : '<p class="intake-clear">现有质控规则未触发。可查看覆盖状态确认哪些项可以判定。</p>';
  }

  function inspection(item) {
    return `<section class="intake-inspection" aria-label="病例证据">
      <div class="intake-inspection-title"><h3><code>${esc(item.id)}</code> 核查证据</h3><span title="${esc(item.record_digest)}">病例指纹 ${short(item.record_digest)}</span></div>
      <nav class="intake-tabs" aria-label="病例证据视图">
        ${Object.entries({fields:"字段映射",findings:`规则发现 ${item.summary.total}`,coverage:`覆盖状态 ${item.coverage.total}`}).map(([id,label]) => `<button type="button" data-intake-action="view" data-view="${id}" aria-pressed="${id === view}">${label}</button>`).join("")}
      </nav>
      ${view === "fields" ? fieldBoard(item) : view === "findings" ? findingBoard(item) : coverageBoard(item)}
    </section>`;
  }

  function results(current) {
    const filter = triageFilter == null ? null : current.triage[triageFilter];
    const rows = filter ? current.cases.filter(row => filter.case_ids.includes(row.id)) : current.cases;
    const item = rows.find(row => row.id === selected) || rows[0];
    return `<section class="intake-results intake-enter">
      <header class="intake-section-top">
        <div><h2 id="intake-results-heading" tabindex="-1">${archive ? "批次核查档案" : "批次预检结果"}</h2>
          <p>${archive ? "已冻结规则、病例指纹及证据。" : "结构合格病例已运行病历核查规则。"} 规则包 <strong>${esc(current.rule_version)}</strong></p></div>
        ${archive ? '<span class="intake-state intake-mapped">已归档</span>' :
          `<button type="button" data-intake-action="archive" class="intake-primary" ${current.archive_eligible && !stage.busy && stage.confirmed ? "" : "disabled"}>${icon("runs",16)}归档本批</button>`}
      </header>
      ${metrics(current)}
      ${rejectionBoard(current)}
      ${triage(current)}
      ${item ? `<div class="intake-evidence-layout">${queue(current, rows, item)}${inspection(item)}</div>` : ""}
      <p class="intake-note">${icon("shield",17)} 规则发现和取证点用于教学复核，须由人工确认。</p>
    </section>`;
  }

  function html() {
    const current = archive?.report || report;
    return `<article class="intake-workspace">${hero(current)}
       <div class="intake-layout">${source(current)}${current ? results(current) : contractBoard()}</div></article>`;
  }

  function isLive() {
    return location.hash === "#intake";
  }

  function payload() {
    return {bundle_json:stage.text, synthetic_only:stage.confirmed};
  }

  async function run(kind) {
    if (stage.busy) return;
    const revision = stage.revision;
    stage.busy = true;
    stage.error = "";
    render();
    try {
      if (kind === "archive") {
        const saved = await request("/api/intake/archive", {...payload(), report_digest:report.report_digest});
        if (!isLive() || revision !== stage.revision) return;
        location.hash = "#intake/" + saved.key;
      } else {
        const preview = await request("/api/intake/preview", payload());
        if (!isLive() || revision !== stage.revision) return;
        report = preview;
        resetSelection();
      }
    } catch (error) {
      if (isLive() && revision === stage.revision) stage.error = error.message;
    } finally {
      stage.busy = false;
      if (isLive()) render();
    }
  }

  function resetText(text, title) {
    stage.text = text;
    stage.title = title;
    stage.error = "";
    stage.revision += 1;
    report = undefined;
    resetSelection();
  }

  async function click(event) {
    const control = event.target.closest("[data-intake-action]");
    if (!control || stage.busy) return;
    const action = control.dataset.intakeAction;
    if (action === "example") {
      const revision = stage.revision;
      try {
        const example = await request("/api/intake/example");
        if (!isLive() || revision !== stage.revision) return;
        resetText(JSON.stringify(example, null, 2), "内置虚构示例");
        render();
        app.querySelector("#intake-confirm")?.focus({preventScroll:true});
      } catch (error) {
        if (isLive()) notice(error.message, true);
      }
    } else if (action === "archive") {
      if (report?.archive_eligible && stage.confirmed) await run("archive");
    } else if (action === "select") {
      selected = control.dataset.case;
      render();
      app.querySelector(`[data-case="${selected}"]`)?.focus({preventScroll:true});
    } else if (action === "view") {
      view = control.dataset.view;
      render();
      app.querySelector(`[data-view="${view}"]`)?.focus({preventScroll:true});
    } else if (action === "triage" || action === "clear-triage") {
      const index = Number(control.dataset.index);
      triageFilter = action === "clear-triage" || triageFilter === index ? null : index;
      render();
      app.querySelector(`[data-intake-action="triage"][data-index="${Number.isFinite(index) ? index : 0}"]`)?.focus({preventScroll:true});
    }
  }

  async function submit(event) {
    if (!event.target.matches("[data-intake-form]")) return;
    event.preventDefault();
    if (stage.text.trim() && stage.confirmed) {
      await run("preview");
      if (isLive()) (stage.error ? app.querySelector("#intake-json") : app.querySelector("#intake-results-heading"))?.focus({preventScroll:true});
    }
  }

  function input(event) {
    if (event.target.id !== "intake-json") return;
    const {value, selectionStart, selectionEnd} = event.target;
    const refresh = Boolean(report || stage.error);
    resetText(value, "");
    if (refresh) {
      render();
      const next = app.querySelector("#intake-json");
      next.focus({preventScroll:true});
      next.setSelectionRange(selectionStart, selectionEnd);
    }
    const button = app.querySelector("[data-intake-form] button");
    const title = app.querySelector("[data-intake-source-title]");
    if (button) button.disabled = !value.trim() || !stage.confirmed || stage.busy;
    if (title) title.textContent = "";
  }

  async function change(event) {
    if (event.target.id === "intake-confirm") {
      stage.confirmed = event.target.checked;
      stage.revision += 1;
      stage.error = "";
      if (!stage.confirmed) {
        report = undefined;
        resetSelection();
      }
      render();
      app.querySelector("#intake-confirm")?.focus({preventScroll:true});
    } else if (event.target.id === "intake-field-filter") {
      stateFilter = event.target.value;
      render();
      app.querySelector("#intake-field-filter")?.focus({preventScroll:true});
    } else if (event.target.id === "intake-file") {
      const file = event.target.files[0];
      if (!file) return;
      const revision = stage.revision;
      try {
        if (file.size > contract.limits.bytes) throw new Error("文件超过 96 KiB。");
        const text = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
        if (!isLive() || revision !== stage.revision) return;
        resetText(text, "本地 JSON 文件");
        render();
      } catch (error) {
        if (isLive() && revision === stage.revision) {
          stage.error = error instanceof TypeError ? "文件编码无效，请使用 UTF-8 JSON。" : error.message;
          render();
        }
      }
    }
  }

  return {load, open, html, click, submit, input, change};
}
