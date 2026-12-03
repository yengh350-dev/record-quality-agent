const operators = {
  mismatch:"跨字段一致性", required:"必填字段", deadline:"完成时限", earlier:"事件时序",
  time_mismatch:"时间一致性", declared_missing:"关联文书", document:"必备文书",
  change_unexplained:"变更说明", conditional_empty:"条件必填", date_format:"日期格式", pattern:"格式", number_range:"数值范围",
};

export function createPlanner({app, request, esc, icon, severity, notice, render, stage}) {
  let current;
  let watch;
  let scenarios;
  const q = selector => app.querySelector(selector);
  const requestPlan = (caseId, budget, locked) => request("/api/planner/" + encodeURIComponent(caseId) + "?" +
    new URLSearchParams({budget, locked:[...locked].sort().join(",")}));
  const chosen = () => current.payload.plans.find(plan => plan.plan_key === current.plan);
  const ruleset = () => current.payload.graph.rules.filter(rule => current.filter === "all" || rule.active === (current.filter === "active"));
  const original = value => String(value ?? "").trim() ? esc(value) : '<span class="planner-missing">未填写</span>';
  const ruleLabel = rule => current.payload.graph.rules.find(item => item.id === rule)?.title || rule;

  async function load(caseId) {
    const budget = caseId === "RX-901" ? 2 : 4;
    const [payload, catalog] = await Promise.all([requestPlan(caseId, budget, []), scenarios || request("/api/planner")]);
    scenarios = catalog;
    return payload;
  }

  function open(payload) {
    current = {payload, filter:"active", rule:payload.graph.rules[0]?.id, plan:payload.plans[0]?.plan_key, pending:false};
  }

  function graph() {
    const rules = ruleset();
    const selected = rules.find(rule => rule.id === current.rule);
    const related = current.payload.graph.edges.filter(edge => edge.rule === current.rule);
    const fields = related.map(edge => ({
      ...current.payload.graph.fields.find(field => field.path === edge.field), edge,
    }));
    return `<section class="planner-graph" aria-label="文书与规则关系">
      <div class="planner-section-title"><div><h2>规则与原文</h2><p>选中一条规则，查看它具体读取的文书字段。</p></div>
        <div class="planner-filters" role="group" aria-label="筛选规则">
          ${[["active","已触发"],["related","受影响"],["all","全部"]].map(([key,label]) => `<button class="btn quiet"
            data-plan-filter="${key}" aria-pressed="${current.filter === key}">${label}</button>`).join("")}
        </div>
      </div>
      ${rules.length ? `<div class="planner-path-map" id="planner-map">
        <canvas aria-hidden="true"></canvas>
        <div class="planner-node-column"><h3>质控规则</h3><div class="planner-rule-scroll" id="planner-rules">
          ${rules.map(rule => `<button class="planner-rule" data-plan-rule="${esc(rule.id)}" aria-pressed="${current.rule === rule.id}">
            <span>${rule.active ? severity(rule.severity) : '<span class="planner-dormant">未触发</span>'}</span>
            <strong>${esc(rule.title)}</strong><small>${esc(rule.id)}</small></button>`).join("")}
        </div></div>
        <div class="planner-node-column"><h3>原文索引</h3><div class="planner-fields">
          ${fields.map(({path,document,field,edge,value,editable}) => `<div class="planner-field" data-plan-node="${esc(path)}">
            <strong>${esc(document)}<small>${edge.role === "guard" ? "比较前提" : "规则取值"}</small></strong>
            <span>${esc(field)}</span><blockquote>${original(value)}</blockquote>
            ${editable ? `<button class="planner-lock" data-plan-lock="${esc(path)}" aria-pressed="${current.payload.locked.includes(path)}"
              ${current.pending ? "disabled" : ""}>${current.payload.locked.includes(path) ? "已锁定 · 解锁" : "锁定字段"}</button>` : ""}
            </div>`).join("")}
        </div></div>
      </div>
      ${selected ? `<div class="planner-citation"><strong>${esc(operators[selected.op] || selected.op)}</strong><a href="${esc(selected.source.url)}">${esc(selected.source.title)} · ${esc(selected.source.clause)}</a></div>` : ""}`
      : '<p class="planner-empty">没有符合当前筛选的规则。可切换到其他规则或模拟病例。</p>'}
    </section>`;
  }

  function comparison() {
    const {baseline, greedy, joint, search} = current.payload;
    return `<div class="planner-proof">
      <table><caption>全量重跑结果</caption><thead><tr><th scope="col">做法</th><th scope="col">高风险</th>
      <th scope="col">总发现</th><th scope="col">改动</th></tr></thead>
      <tbody>
        <tr><th scope="row">原始样例</th><td>${baseline.summary.high}</td><td>${baseline.summary.total}</td><td>0</td></tr>
        <tr><th scope="row">逐步贪心</th><td>${greedy.summary.high}</td><td>${greedy.summary.total}</td><td>${greedy.edits.length}</td></tr>
        <tr><th scope="row">联合搜索</th><td>${joint.summary.high}</td><td>${joint.summary.total}</td><td>${joint.edits}</td></tr>
      </tbody></table>
      ${joint.strict_gain ? '<p class="planner-gain">在本次预算内，联合搜索找到了优于逐步贪心的组合。</p>' : ""}
      <p>检查 ${search.considered} 种组合，排除 ${search.incompatible} 种互斥组合，逐次重跑 ${search.replayed} 次。
      ${search.complete ? "候选集已完整搜索。" : `已取优先度靠前的 ${search.candidate_cap} 项候选，结果仅覆盖该范围。`}</p>
    </div>`;
  }

  function chosenPlan() {
    const plan = chosen();
    if (!plan) return '<p class="planner-empty">在当前预算和锁定条件下，没有可改善规则总结果的同源候选。可调整约束，或去整改复查人工输入虚构记录。</p>';
    const impact = [["disappeared", "不再触发"], ["introduced", "新增触发"], ["evidence_changed", "证据变化"]];
    return `<div class="planner-plan-detail">
      <p class="planner-current">此方案剩余 <b>${plan.summary.high}</b> 项高风险、<b>${plan.summary.total}</b> 项总发现 · 试改 ${plan.edits.length} 处</p>
      <div class="planner-impact">${impact.map(([key,label]) => `<details class="${key}"><summary>${label} <b>${plan.impact[key].length}</b></summary>
        ${plan.impact[key].length ? `<ul>${plan.impact[key].map(rule => `<li><button class="planner-impact-link" data-plan-rule="${esc(rule)}" data-from-impact>${esc(ruleLabel(rule))}</button></li>`).join("")}</ul>` : "<p>无</p>"}</details>`).join("")}</div>
      <ol class="planner-edits">${plan.edits.map(edit => `<li>
        <strong>${esc(edit.target.document)} · ${esc(edit.target.field)}</strong>
        <div class="planner-edit-values"><span>${original(edit.target.value)}</span>${icon("arrow",15)}<b>${esc(edit.after)}</b></div>
        ${edit.sources.map(source => `<p>取自 ${esc(source.document)} · ${esc(source.field)}
          ${source.guards.length ? `<span>· 同项依据 ${source.guards.map(anchor => esc(anchor.value)).filter((value,index,array) => array.indexOf(value) === index).join(" / ")}</span>` : ""}</p>`).join("")}
      </li>`).join("")}</ol>
      <p class="planner-minor">数值来自同一模拟病例。试改结果须结合左侧原文核对。</p>
      <button class="btn primary" data-plan-stage ${current.pending ? "disabled" : ""}>载入复查副本 ${icon("arrow",16)}</button>
    </div>`;
  }

  function plans() {
    const {payload} = current;
    return `<section class="planner-result" aria-label="试改方案">
      <div class="planner-section-title"><div><h2>联合试改方案</h2><p>按残余高风险、总发现、新增发现、改动量排序。</p></div></div>
      ${comparison()}
      ${payload.plans.length ? `<div class="planner-option-strip" role="group" aria-label="选择方案">
        ${payload.plans.map((plan,index) => `<button class="btn quiet" data-plan-choice="${esc(plan.plan_key)}" aria-pressed="${current.plan === plan.plan_key}">方案 ${index + 1}</button>`).join("")}</div>` : ""}
      ${chosenPlan()}
    </section>`;
  }

  function html(cases) {
    const data = current.payload;
    const catalog = scenarios.scenarios;
    const intro = catalog.find(caseItem => caseItem.id === data.case_id);
    return `<div class="planner-title"><div><h1>文书冲突推演</h1>
      <p>${intro ? esc(intro.purpose) : "把涉及同一份原文的规则放到一起，复查每种试改的连带影响。"}</p></div>
      <picture class="planner-picture"><img class="planner-art" src="/static/assets/planner-evidence.webp" alt="" width="190" height="86"></picture></div>
      <div class="planner-constraints" aria-label="推演约束">
        <label>模拟病例<select id="planner-case">${[...catalog, ...cases].map(item =>
          `<option value="${esc(item.id)}" ${item.id === data.case_id ? "selected" : ""}>${esc(item.id)} · ${esc(item.title || item.dept || item.id)}</option>`).join("")}</select></label>
        <label>最多试改字段<select id="planner-budget" ${current.pending ? "disabled" : ""}>${[1,2,3,4].map(count =>
          `<option value="${count}" ${count === data.budget ? "selected" : ""}>${count} 处</option>`).join("")}</select></label>
        <div class="planner-lock-state"><span>${data.locked.length} 处锁定</span>
          ${data.locked.length ? `<button data-plan-clear class="btn quiet" ${current.pending ? "disabled" : ""}>清除锁定</button>` : ""}</div>
        <p class="planner-run-status" role="status">${current.pending ? "逐组重跑质控规则…" : `规则 ${esc(data.baseline.rule_version)} · ${data.search.candidates} 项同源候选`}</p>
      </div>
      <div class="planner-grid">${graph()}${plans()}</div>`;
  }

  function draw() {
    const map = q("#planner-map");
    const canvas = map?.querySelector("canvas");
    const input = map?.querySelector("[data-plan-rule][aria-pressed='true']");
    if (!input || !canvas) return;
    const box = map.getBoundingClientRect();
    const area = q("#planner-rules").getBoundingClientRect();
    const source = input.getBoundingClientRect();
    const scale = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.ceil(box.width * scale);
    canvas.height = Math.ceil(box.height * scale);
    const context = canvas.getContext("2d");
    context.scale(scale, scale);
    if (source.bottom <= area.top || source.top >= area.bottom) return;
    const x1 = source.right - box.left;
    const y1 = source.top - box.top + source.height / 2;
    const edges = current.payload.graph.edges.filter(edge => edge.rule === current.rule);
    map.querySelectorAll("[data-plan-node]").forEach(node => {
      const target = node.getBoundingClientRect();
      const x2 = target.left - box.left;
      const y2 = target.top - box.top + target.height / 2;
      const pivot = (x1 + x2) / 2;
      const edge = edges.find(edge => edge.field === node.dataset.planNode);
      const guarded = edge.role === "guard";
      context.strokeStyle = guarded ? "#b27538" : "#6c59ac";
      context.lineWidth = 1 + edge.weight / 8;
      context.setLineDash(guarded ? [4,4] : []);
      context.beginPath();
      context.moveTo(x1, y1);
      context.bezierCurveTo(pivot, y1, pivot, y2, x2, y2);
      context.stroke();
    });
  }

  function detach() {
    watch?.disconnect();
    watch = null;
  }

  function attach() {
    detach();
    const map = q("#planner-map");
    if (!map) return;
    watch = new ResizeObserver(draw);
    watch.observe(map);
    q("#planner-rules").addEventListener("scroll", draw, {passive:true});
    draw();
  }

  function show(focus) {
    const oldScroll = q("#planner-rules")?.scrollTop;
    render();
    if (oldScroll != null && q("#planner-rules")) q("#planner-rules").scrollTop = oldScroll;
    q(focus)?.focus({preventScroll:true});
    draw();
  }

  async function rerun(budget, locked, focus) {
    if (current.pending) return;
    const model = current;
    const hash = location.hash;
    model.pending = true;
    show(focus);
    try {
      const payload = await requestPlan(model.payload.case_id, budget, locked);
      if (model !== current || hash !== location.hash) return;
      model.payload = payload;
      model.plan = payload.plans[0]?.plan_key;
      if (!ruleset().some(rule => rule.id === model.rule)) model.rule = ruleset()[0]?.id;
    } catch (error) {
      if (model === current && hash === location.hash) notice(error.message, true);
    } finally {
      model.pending = false;
      if (model === current && hash === location.hash) show(focus);
    }
  }

  async function click(event) {
    const data = event.target.closest("button")?.dataset;
    if (!data) return;
    if (data.planRule) {
      current.rule = data.planRule;
      if (!ruleset().some(rule => rule.id === current.rule)) current.filter = "all";
      const selector = `.planner-rule[data-plan-rule="${CSS.escape(current.rule)}"]`;
      show(selector);
      if ("fromImpact" in data) q(selector)?.scrollIntoView({block:"nearest", behavior:"auto"});
    } else if (data.planFilter) {
      current.filter = data.planFilter;
      current.rule = ruleset()[0]?.id;
      show(`[data-plan-filter="${current.filter}"]`);
    } else if (data.planChoice) {
      current.plan = data.planChoice;
      show(`[data-plan-choice="${current.plan}"]`);
    } else if (data.planLock) {
      const locks = new Set(current.payload.locked);
      if (locks.has(data.planLock)) locks.delete(data.planLock);
      else locks.add(data.planLock);
      await rerun(current.payload.budget, locks, `[data-plan-lock="${CSS.escape(data.planLock)}"]`);
    } else if ("planClear" in data) {
      await rerun(current.payload.budget, [], "#planner-budget");
    } else if ("planStage" in data && chosen() && !current.pending) {
      const plan = chosen();
      stage(current.payload.case_id, current.payload.baseline.record_digest, plan,
        {key:plan.plan_key, budget:current.payload.budget, locked:current.payload.locked});
      location.hash = "#recheck/" + encodeURIComponent(current.payload.case_id);
    }
  }

  async function change(event) {
    if (event.target.id === "planner-case") location.hash = "#planner/" + encodeURIComponent(event.target.value);
    else if (event.target.id === "planner-budget") {
      await rerun(Number(event.target.value), current.payload.locked, "#planner-budget");
    }
  }

  return {load, open, html, attach, detach, click, change};
}
