const states = {open:"待分派",assigned:"已分派",processing:"处理中",blocked:"阻塞",review:"待复核",closed:"复核关闭"};
const actions = {create:"建立任务",assign:"分派任务",start:"开始处理",block:"记录阻塞",unblock:"解除阻塞",
  submit:"提交复核",return:"退回处理",close:"复核关闭",reopen:"重开任务"};
const proofStates = {triggered:"仍触发",pass:"未发现异常",unassessable:"无法评估",not_applicable:"不适用"};
const priorities = {risk:"风险",due:"时限",age:"等待",workflow:"状态"};
const nextStates = {assign:"assigned",start:"processing",block:"blocked",unblock:"processing",submit:"review",
  return:"processing",close:"closed",reopen:"open"};
const stateGlyphs = {
  open:'<circle cx="12" cy="12" r="8"/><path d="M9 12h6"/>',
  assigned:'<circle cx="9" cy="8" r="3"/><path d="M4 19v-2a5 5 0 0 1 5-5h1m4 2 2 2 4-4"/>',
  processing:'<path d="M5 10a7 7 0 0 1 12-3l2 2m0-4v4h-4M19 14a7 7 0 0 1-12 3l-2-2m0 4v-4h4"/>',
  blocked:'<path d="M9 4h6l5 5v6l-5 5H9l-5-5V9zM8 12h8"/>',
  review:'<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4m-10-8 1.2 1.2 2.3-2.5"/>',
  closed:'<circle cx="12" cy="12" r="8"/><path d="m8 12 2.6 2.6 5.4-5.4"/>',
};
const stateIcon = key => `<svg class="desk-status-icon" viewBox="0 0 24 24" width="15" height="15" fill="none"
  stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${stateGlyphs[key]}</svg>`;

export function createTaskDesk({app,request,esc,icon,utc,severity,notice,render}) {
  let current;
  const drafts = new Map();
  const q = selector => app.querySelector(selector);
  const active = model => model === current && location.hash === model.hash;
  const params = config => new URLSearchParams(config);
  const filters = () => ({status:"",severity:"",q:"",offset:0});
  const lane = key => current.queue.lanes[key] || (key === "review" ? "复核席" : "未分派");
  const tag = key => `<span class="desk-state ${esc(key)}">${stateIcon(key)}<span>${states[key]}</span></span>`;
  const remaining = value => value < 0 ? `逾期 ${-value} 分` : `距截止 ${value} 分`;

  const suffix = config => {
    const values = new URLSearchParams();
    for (const [key,value] of Object.entries(config)) if (value) values.set(key,value);
    return values.size ? "?"+values.toString() : "";
  };
  const href = (...segments) => current.caseScope ? esc(current.caseScope.link(...segments)) :
    esc("#"+["tasks",...segments].map(encodeURIComponent).join("/")+suffix(current.config));
  const importResults = new Map();

  async function load(key = "",runPrefill = "",step = "",caseScope = null) {
    const search = new URLSearchParams(location.hash.split("?")[1] || "");
    const config = filters();
    for (const name of ["status","severity","q"]) config[name] = search.get(name) || "";
    config.offset = Math.max(0, Number.parseInt(search.get("offset"),10)||0);
    const [queue,history] = await Promise.all([request("/api/tasks?" + params(config)),request("/api/runs?limit=50")]);
    const taskKey = key;
    const item = taskKey ? await request("/api/tasks/" + encodeURIComponent(taskKey)) : null;
    const runs = history.runs.filter(row => row.snapshot_available && row.total > 0);
    if (runPrefill && !runs.some(row => row.run_key===runPrefill)) {
      const run = await request("/api/runs/"+encodeURIComponent(runPrefill));
      if (run.snapshot_available) {
        const total = run.snapshot.cases.reduce((count,row) => count+row.summary.total,0);
        if (total) runs.unshift({run_key:run.run_key,total});
      }
    }
    return {config,queue,item,runs,runPrefill,step,caseScope};
  }

  function open(model) {
    current = {...model, hash:location.hash, pending:false, requestId:0, arrangement:false, origin:""};
  }

  function header() {
    const queue = current.queue;
    return `<div class="desk-head"><div><h1>整改任务台</h1><p>将质控发现交给整改席。复核时逐项核对冻结的副本证据。</p></div>
      <img class="task-desk-art" src="/static/assets/task-desk.webp" width="208" height="78" alt=""></div>
      <div class="desk-state-strip" role="group" aria-label="按任务状态筛选">
        ${Object.entries(states).map(([key,label]) => `<button type="button" class="${key}" data-desk-status="${key}" aria-pressed="${current.config.status === key}">
          <span>${stateIcon(key)}${label}</span><b>${queue.states[key]}</b></button>`).join("")}</div>`;
  }

  function imports() {
    const options = current.runs.map(row => `<option value="${esc(row.run_key)}" ${current.runPrefill===row.run_key?"selected":""}>${esc(row.run_key)} · ${row.total} 项</option>`).join("");
    return `<details class="desk-imports" ${current.origin === "import" || current.runPrefill ? "open" : ""}><summary>从运行快照建立任务</summary>
      <form id="desk-import" class="desk-import-control">
        <label>来源快照<select name="run_key" required ${current.pending?"disabled":""}><option value="">选择快照</option>${options}</select></label>
        <label>限定病例<input name="case_id" placeholder="可选，如 RX-001" maxlength="20"></label>
        <button class="btn quiet" type="submit" ${current.pending?"disabled":""}>导入发现</button></form>
      <p>同一病例、发现、原文指纹和规则版本只建立一个任务。</p></details>`;
  }

  function queue() {
    const {queue,config,item} = current;
    const rows = queue.items;
    return `<aside class="desk-queue" aria-label="整改队列">
      <div class="desk-panel-title"><div><h2>工作队列</h2><p>${queue.total} 项符合筛选</p></div>
        <button class="btn quiet" type="button" data-desk-reset ${current.pending?"disabled":""}>全部</button></div>
      <form id="desk-filter" class="desk-filter">
        <input type="search" name="q" placeholder="病例、编号、缺陷" aria-label="搜索队列" value="${esc(config.q)}" maxlength="100">
        <select name="severity" aria-label="按风险筛选"><option value="">全部风险</option>
          ${[["high","高风险"],["medium","中风险"],["low","提示"]].map(([key,label]) => `<option value="${key}" ${config.severity===key?"selected":""}>${label}</option>`).join("")}</select>
        <button class="btn quiet" type="submit" ${current.pending?"disabled":""}>筛选</button></form>
      ${rows.length ? `<ul class="desk-items">${rows.map(row => `<li><a href="${href(row.key)}" ${row.key===item?.key?'aria-current="page"':""}>
          <span>${esc(row.key)} · ${esc(row.case_id)}</span><b class="desk-score">${row.priority.score}</b>
          <strong>${esc(row.title)}</strong><span class="desk-item-trace">${tag(row.status)}<small class="${row.status!=="closed" && row.priority.remaining<0?"late":""}">${row.status==="closed"?"复核已登记":remaining(row.priority.remaining)}</small></span>
          </a></li>`).join("")}</ul>` : '<p class="desk-empty">当前范围没有任务。可导入冻结快照或载入演练。</p>'}
      ${queue.total>queue.limit ? `<div class="desk-pager"><button class="btn quiet" type="button" data-desk-page="-1" ${queue.offset?"":"disabled"}>上一页</button>
        <button class="btn quiet" type="button" data-desk-page="1" ${queue.offset+queue.limit<queue.total?"":"disabled"}>下一页</button></div>` : ""}
      ${imports()}
      <button type="button" class="btn ${rows.length?"quiet":"primary"} desk-demo" data-desk-demo ${current.pending?"disabled":""}>载入模拟任务与复查样例</button>
      </aside>`;
  }

  function schedule() {
    const {schedule:plan,as_of:asOf} = current.queue;
    return `<section class="desk-plan" aria-label="排程建议">
      <div class="desk-panel-title"><div><h2>整改席建议排程</h2><p>${plan.count} / ${plan.eligible} 项 · 当前筛选前 ${plan.limit} 项可派发任务</p></div>
        <button class="btn quiet" type="button" data-desk-refresh ${current.pending?"disabled":""}>重算</button></div>
      ${plan.count ? `<div class="desk-lanes">${plan.lanes.map(row => `<div class="desk-lane ${esc(row.lane)}"><div><h3><i aria-hidden="true"></i>${lane(row.lane)}</h3><small>${row.occupied_minutes ? "预计占用 "+row.occupied_minutes+" 分" : "可立即派发"}</small></div>
          <div>${row.work.map(job => `<a href="${href(job.key)}" class="${job.tardy?"late":""}"><b>${esc(job.key)}</b><span>${job.start}–${job.finish} 分</span>${job.tardy?`<small>逾期 ${job.tardy} 分</small>`:""}</a>`).join("") || "<span>暂无候选任务</span>"}</div>
        </div>`).join("")}</div><details class="desk-plan-method"><summary>核对排序与排程口径</summary>
        <p>先最小化风险加权逾期，再最小化风险加权完工时间。两席已分派任务留在原席。时长为演示估计。</p>
        <p>${esc(asOf.replace("T"," "))} UTC · ${plan.tested_extensions} 次状态扩展 · 加权逾期 ${plan.objective.weighted_tardiness} · 加权完工 ${plan.objective.weighted_completion}</p></details>`
       : '<p class="desk-empty">待分派或已分派的任务才会纳入排程。处理中任务占用原席。</p>'}</section>`;
  }

  function evidence() {
    const item = current.item;
    if (!item) return `<section class="desk-evidence"><h2>任务证据</h2><p class="desk-empty">选择任务后可查看原始运行证据和整改动作。</p></section>`;
    return `<section class="desk-evidence" aria-label="任务证据"><div class="desk-panel-title"><div><h2>${esc(item.title)}</h2>
      <p>${esc(item.key)} · ${esc(item.case_id)} · ${esc(item.department)} · 规则 ${esc(item.rule_version)}</p></div>${severity(item.severity)}</div>
      <div class="desk-source-links"><a href="#run/${esc(item.run_key)}">原始快照 ${esc(item.run_key)} ${icon("arrow",14)}</a>
        <a href="#recheck/${esc(item.case_id)}">建立复查副本 ${icon("arrow",14)}</a></div>
      <div class="desk-anchors">${item.finding.evidence.map(anchor => `<div><strong>${esc(anchor.document)} · ${esc(anchor.field)}</strong><blockquote>${esc(anchor.excerpt)}</blockquote></div>`).join("")}</div>
      <a class="desk-citation" href="${esc(item.finding.source.url)}">${esc(item.finding.source.title)} · ${esc(item.finding.source.clause)}</a>
      <details class="desk-priority"><summary>优先分 ${item.priority.score} · 查看组成</summary>
        <dl>${Object.entries(item.priority.components).map(([key,value]) => `<dt>${priorities[key]}</dt><dd>${value}</dd>`).join("")}</dl></details>
      ${item.proof ? proof(item.proof,item.case_id) : ""}</section>`;
  }

  function proof(result,caseId) {
    return `<section class="desk-proof ${result.supports_close?"supported":"unresolved"}" aria-label="复查证据">
      <div class="desk-panel-title"><div><h3>${result.supports_close?"证据可支持关闭":"证据尚不能关闭任务"}</h3>
        <p>冻结复查状态 · ${proofStates[result.before.state]} → ${proofStates[result.after.state]}</p></div>
        <a href="#recheck/${esc(caseId)}/${esc(result.archive_key)}">${esc(result.archive_key)} ${icon("arrow",14)}</a></div>
      <p>${esc(result.after.why)}${result.new_high.length ? " 本副本新增高风险规则 "+esc(result.new_high.join("、"))+"。" : ""}</p>
      <details><summary>对照任务规则读取的字段</summary><div class="desk-proof-fields">
         ${[["原始样例",result.before,"original"],["整改副本",result.after,"copy"]].map(([label,row,style]) => `<div class="${style}"><h4>${label}</h4>
          ${row.fields.map(anchor => `<p class="${anchor.blocking?"blocks":""}"><strong>${esc(anchor.document)} · ${esc(anchor.field)}</strong><br>${esc(anchor.excerpt)}</p>`).join("")}</div>`).join("")}
      </div></details></section>`;
  }

  function resetDraft(item, preserve) {
    const old = preserve ? drafts.get(item.key) : null;
    const oldAction = old && item.available_actions.some(spec => spec.action===old.action) ? old.action : "";
    const suggested = {open:"assign",assigned:"start",processing:item.archives.length ? "submit" : "block",
      blocked:"unblock",review:item.proof?.supports_close ? "close" : "return",closed:"reopen"};
    const action = oldAction || suggested[item.status] || "";
    const draft = {revision:item.revision, action, assignee:old?.assignee || "", recheck_key:old?.recheck_key || "", note:old?.note || "", command:null, config:""};
    drafts.set(item.key,draft);
    return draft;
  }

  function decision() {
    const item = current.item;
    if (!item) return `<aside class="desk-decisions"><h2>整改与复核</h2><p class="desk-empty">选择任务后显示当前可用操作。</p></aside>`;
    const prior = drafts.get(item.key);
    const draft = prior?.revision===item.revision ? prior : resetDraft(item,Boolean(prior));
    const available = item.available_actions.find(spec => spec.action === draft.action);
    const possible = item.available_actions.filter(spec => spec.action !== "close" || item.proof?.supports_close);
    if (!possible.some(spec => spec.action===draft.action)) draft.action = possible[0]?.action || "";
    const choice = possible.find(spec => spec.action===draft.action);
    return `<aside class="desk-decisions" id="desk-decision"><div class="desk-panel-title"><div><h2>整改与复核</h2>
      <p>版本 ${item.revision} · ${lane(item.assignee)}</p></div>${tag(item.status)}</div>
      <p class="desk-deadline">目标截止 ${utc(item.due_at)} UTC</p>
      ${possible.length ? `<form id="desk-action" class="desk-action">
        <label>下一步<select name="action" ${current.pending?"disabled":""}>
          ${possible.map(spec => `<option value="${spec.action}" ${draft.action===spec.action?"selected":""}>${actions[spec.action]}</option>`).join("")}</select></label>
        <p class="desk-actor">操作席位 · ${lane(choice.actor)}</p>
        ${draft.action==="assign" ? `<label>整改席<select name="assignee" required><option value="">请选择</option>
            ${Object.entries(current.queue.lanes).filter(([key]) => key !== item.assignee).map(([key,label]) => `<option value="${key}" ${draft.assignee===key?"selected":""}>${label}</option>`).join("")}</select></label>` : ""}
        ${draft.action==="submit" ? `<label>冻结复查档案<select name="recheck_key" required><option value="">请选择同一病例档案</option>
          ${item.archives.map(row => `<option value="${esc(row.key)}" ${draft.recheck_key===row.key?"selected":""}>${esc(row.key)} · ${row.edit_count} 字段</option>`).join("")}</select></label>
          ${item.archives.length?"":`<a href="#recheck/${esc(item.case_id)}">先建立复查副本</a>`}` : ""}
        <label>${available?.requires_note ? "原因（必填）" : "操作说明"}<textarea name="note" rows="2" maxlength="300" ${choice.requires_note?"required":""}>${esc(draft.note)}</textarea></label>
        <button type="submit" class="btn desk-action-button ${nextStates[draft.action]}" ${current.pending || (draft.action==="submit"&&!item.archives.length)?"disabled":""}>
          ${stateIcon(nextStates[draft.action])}${current.pending?"正在提交…":actions[draft.action]}</button></form>` : ""}
      <section class="desk-history" aria-label="任务操作历史"><h3>操作轨迹</h3>
        <ol>${[...item.history].reverse().map(event => `<li><span class="desk-event ${esc(event.to_state)}">${stateIcon(event.to_state)}${actions[event.action]}</span><small>${lane(event.actor)} · v${event.revision} · ${utc(event.at)}</small>
          ${event.note ? `<p>${esc(event.note)}</p>` : ""}${event.recheck_key?`<a href="#recheck/${esc(item.case_id)}/${esc(event.recheck_key)}">${esc(event.recheck_key)}</a>`:""}</li>`).join("")}</ol>
      </section></aside>`;
  }

  function html() {
    const {item,step,caseScope} = current;
    if (step==="from") {
      const runKey = current.runPrefill;
      const cacheKey = "imported-tasks:"+runKey+":"+(caseScope?.digest || "");
      let previous = importResults.get(cacheKey);
      try { if (!previous && caseScope) previous = JSON.parse(sessionStorage.getItem(cacheKey)); } catch {}
      return `<div class="task-desk task-folder"><header class="case-heading"><div><p class="case-reference">${esc(runKey)}</p><h1>从快照建立任务</h1></div></header>
        ${caseScope ? `<form id="desk-import" class="scoped-import"><p>将 ${esc(caseScope.id)} 在此快照中的发现交给整改席。</p>
        <input type="hidden" name="run_key" value="${esc(runKey)}"><input type="hidden" name="case_id" value="${esc(caseScope.id)}">
        <button class="btn primary" type="submit" ${current.pending?"disabled":""}>从此快照导入发现</button></form>` : imports()}
        ${previous ? `<div class="section-title"><h2>关联任务</h2><span>新建 ${previous.created.length} 项 · 已存在 ${previous.existing.length} 项</span></div><div class="folder-lines">${[...previous.created,...previous.existing].map(key=>`<a class="folder-line" href="${href(key)}"><span class="folder-symbol">${icon("tasks",18)}</span><strong>${esc(key)}</strong>${icon("chevron",15)}</a>`).join("")}</div>`:""}</div>`;
    }
    if (step==="schedule") return `<div class="task-desk task-folder"><h1>整改席建议排程</h1>${schedule()}</div>`;
    if (!item) return `<div class="task-desk task-folder">${header()}${queue()}
      <a class="folder-line desk-folder-link" href="${href("schedule")}"><span class="folder-symbol">${icon("clock",20)}</span><span><strong>整改席建议排程</strong><small>按当前筛选查看任务派发顺序与时限</small></span>${icon("chevron",16)}</a></div>`;
    const destination = (branch,title,text,glyph) => `<a class="folder-line" href="${href(item.key,branch)}"><span class="folder-symbol">${icon(glyph,20)}</span><span><strong>${title}</strong><small>${text}</small></span>${icon("chevron",16)}</a>`;
    const title = step==="evidence" ? "任务证据" : step==="action" ? "整改与复核" : item.title;
    return `<div class="task-desk task-folder"><header class="case-heading"><div><p class="case-reference">${esc(item.key)} · ${esc(item.case_id)} · ${esc(item.department)}</p><h1>${esc(title)}</h1>${step?`<p>${esc(item.title)}</p>`:""}</div>${tag(item.status)}</header>
      ${step==="evidence" ? evidence() : step==="action" ? decision() : `<div class="folder-lines">${destination("evidence","任务证据","核对原始快照、规则出处及可用的复查证据。","audit")}${destination("action","整改与复核","登记整改动作、核对处理说明及操作轨迹。","shield")}</div>`}</div>`;
  }

  function show(focus = "") {
    render();
    if (focus) q(focus)?.focus({preventScroll:true});
  }

  async function applyFilters(config) {
    if (current.pending) return;
    const model = current;
    const ticket = ++model.requestId;
    try {
      const queue = await request("/api/tasks?" + params(config));
      if (active(model) && ticket===model.requestId) {
        model.queue = queue;
        model.config = config;
        model.hash = location.hash.split("?")[0]+suffix(config);
        history.replaceState(history.state,"",model.hash);
        show();
      }
    } catch (error) {
      if (active(model) && ticket===model.requestId) notice(error.message,true);
    }
  }

  async function mutate(work, data) {
    if (current.pending) return;
    const model = current;
    model.pending = true;
    model.requestId += 1;
    show();
    try {
      const result = await request(work,data);
      if (!active(model)) return;
      if (result.task) {
        model.item = result.task;
        resetDraft(result.task,false);
        notice(result.replayed ? "该操作已记录，已读取当前版本。" : "任务更新已记录。");
      } else if (model.step==="from") {
        const cacheKey = "imported-tasks:"+result.run_key+":"+(model.caseScope?.digest || "");
        importResults.set(cacheKey,result);
        if (model.caseScope) sessionStorage.setItem(cacheKey,JSON.stringify(result));
        notice(`新建 ${result.created.length} 项，已存在 ${result.existing.length} 项。`);
      } else {
        const [queue,history] = await Promise.all([request("/api/tasks?"+params(filters())),request("/api/runs?limit=50")]);
        if (!active(model)) return;
        model.queue = queue;
        model.config = filters();
        model.runs = history.runs.filter(row => row.snapshot_available && row.total > 0);
        model.runPrefill = "";
        model.origin = "";
        model.item = null;
        notice(`新建 ${result.created.length} 项，已存在 ${result.existing.length} 项。`);
      }
      const queue = await request("/api/tasks?"+params(model.config));
      if (active(model)) model.queue = queue;
    } catch (error) {
      if (active(model)) {
        notice(error.message,true);
        if (error.status===409 && model.item) {
          try {
            const latest = await request("/api/tasks/"+encodeURIComponent(model.item.key));
            if (active(model) && latest.revision!==model.item.revision) {
              resetDraft(latest,true);
              model.item = latest;
            }
          } catch (_) {}
        }
      }
    } finally {
      model.pending = false;
      if (active(model)) show();
    }
  }

  function input(event) {
    if (event.target.form?.id !== "desk-action" || !current.item) return;
    const draft = drafts.get(current.item.key);
    if (event.target.name==="note") draft.note = event.target.value;
  }

  function change(event) {
    if (event.target.form?.id !== "desk-action" || !current.item) return;
    const draft = drafts.get(current.item.key);
    if (["assignee","recheck_key","action"].includes(event.target.name)) draft[event.target.name] = event.target.value;
    if (event.target.name==="action") show("[name=action]");
  }

  async function submit(event) {
    const form = event.target;
    if (!["desk-filter","desk-import","desk-action"].includes(form.id)) return;
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    if (form.id==="desk-filter") await applyFilters({...current.config,...values,offset:0});
    else if (form.id==="desk-import") {
      current.origin = "import";
      current.runPrefill = values.run_key;
      await mutate("/api/tasks/from-run",{run_key:values.run_key,...(values.case_id.trim() ? {case_id:values.case_id.trim().toUpperCase()} : {})});
    } else if (current.item) {
      const draft = drafts.get(current.item.key);
      const spec = current.item.available_actions.find(item => item.action===values.action);
      const data = {action:values.action,actor:spec.actor,note:values.note,revision:current.item.revision,
        ...(values.assignee ? {assignee:values.assignee} : {}), ...(values.recheck_key ? {recheck_key:values.recheck_key} : {})};
      const signal = JSON.stringify(data);
      if (draft.config!==signal) {
        draft.command = Array.from(crypto.getRandomValues(new Uint8Array(16)),byte => byte.toString(16).padStart(2,"0")).join("");
        draft.config = signal;
      }
      await mutate("/api/tasks/"+encodeURIComponent(current.item.key)+"/transition",{...data,request_key:draft.command});
    }
  }

  async function click(event) {
    const data = event.target.closest("button")?.dataset;
    if (!data || current.pending) return;
    if ("deskDemo" in data) return mutate("/api/tasks/demo",{});
    if ("deskReset" in data) return applyFilters(filters());
    if ("deskRefresh" in data) return applyFilters({...current.config});
    if (data.deskStatus) return applyFilters({...current.config,status:current.config.status===data.deskStatus ? "" : data.deskStatus,offset:0});
    if (data.deskPage) return applyFilters({...current.config,offset:current.queue.offset+Number(data.deskPage)*current.queue.limit});
  }

  return {load,open,html,input,change,submit,click};
}
