import {RULE_REASONS} from "./intake-compare.js";

const SEATS = {a:"A 席",b:"B 席",lead:"仲裁席"};
const LABEL_ORDER = ["supports","needs_evidence","dispute","uncertain"];
const OUTCOME = {triggered:"已触发",pass:"未触发",unassessable:"无法评估",not_applicable:"不适用"};
const FIELD = {mapped:"已映射",absent:"未提供",null:"显式空值",blank:"空白文本",
  format:"格式异常",document_present:"已附文书",document_absent:"未附文书"};
const percent = value => value == null ? "—" :
  new Intl.NumberFormat("zh-CN",{style:"percent",maximumFractionDigits:1}).format(value);

export function createAdjudication({app, request, esc, icon, utc, severity, notice, render}) {
  let catalog, report, invite = null, session = null, credential = "", active = "", draft = {};
  let sources = {before:"",after:""}, selection = new Set(), busy = false, error = "";
  let showCodes = false, disagreementsOnly = false, epoch = 0;

  async function load(before, after) {
    const [settings, pair] = await Promise.all([
      request("/api/adjudication"),
      before && after ? request("/api/intake/compare?" + new URLSearchParams({before,after})) : null,
    ]);
    return {settings,pair};
  }

  function open({settings,pair}) {
    catalog = settings;
    if (pair && session && !canLeave()) {
      queueMicrotask(() => { location.hash = "#adjudication"; });
      return;
    }
    if (pair) {
      session = null;
      credential = "";
      sources = {before:pair.before.key,after:pair.after.key};
    }
    report = pair;
    selection = new Set((pair?.rows || []).slice(0,Math.min(6,catalog.max_items)).map(pairId));
    epoch++;
    error = "";
  }

  const pairId = item => item.case_id + "/" + item.rule_id;
  const short = v => esc(v?.slice(0,12) || "");
  const live = () => location.hash.startsWith("#adjudication");
  const editable = () => session && ["review","adjudicate"].includes(session.state);
  const hasDraft = () => editable() && Object.values(draft).some(vote => vote.label || vote.note);
  const canLeave = () => !hasDraft() || window.confirm("未提交的意见会清除。继续切换席位？");
  window.addEventListener("beforeunload",event => {
    if (!hasDraft()) return;
    event.preventDefault();
    event.returnValue = "";
  });
  const validVote = vote => Boolean(vote?.label && (vote.note?.trim() || (session.role !== "lead" && vote.label === "supports")));
  const voteCount = () => session?.snapshot.items.filter(item => validVote(draft[item.id])).length || 0;

  function selectOptions(side) {
    const archived = catalog.archives.filter(row => row.comparable);
    return `<option value="">选择归档</option>${archived.map(row =>
      `<option value="${esc(row.key)}" ${sources[side] === row.key ? "selected" : ""}>${esc(row.key)} · ${row.case_count} 例</option>`).join("")}`;
  }

  function heading() {
    return `<header class="adj-header">
      <div><div class="adj-return"><a href="#intake-compare">批次复测</a>${icon("chevron",13)}<span>双人审阅</span></div>
        <h1>双人盲审与仲裁</h1>
        <p>对同一复测证据独立标注，逐项确认可追溯的参考标签。</p>
        ${session ? `<span class="adj-current">${icon("shield",15)}${esc(session.key)} · ${SEATS[session.role]} · ${session.snapshot.items.length} 个配对项</span>` : ""}
      </div><img class="adj-desk-art" src="/static/assets/intake-compare-desk.webp" width="900" height="600" alt="">
    </header>`;
  }

  function invitations() {
    if (!invite || (session && invite.key !== session.key)) return "";
    return `<section class="adj-invites">
      <h2>席位码 · ${esc(invite.key)}</h2>
      <p>仅此处可取回创建时生成的席位码。请将各审阅席的代码分别交给对应人员。</p>
      <div class="adj-invite-actions">${Object.entries(SEATS).map(([role,name]) =>
        `<button type="button" class="adj-soft" data-adj="seat" data-role="${role}" ${busy ? "disabled" : ""}>${icon(role === "lead" ? "shield" : "arrow",14)}进入${name}</button>`).join("")}</div>
      <button type="button" class="adj-text" data-adj="codes" aria-expanded="${showCodes}">${showCodes ? "隐藏生成的席位码" : "显示生成的席位码"}</button>
      ${showCodes ? `<div class="adj-codes">${Object.entries(SEATS).map(([role,name]) =>
        `<label>${name}<input readonly type="text" value="${esc(invite.tokens[role])}" aria-label="${name}席位码"></label>`).join("")}</div>` : ""}
    </section>`;
  }

  function entry() {
    return `<aside class="adj-drawer"><section>
      <h2>${icon("runs",16)}从冻结证据开始</h2>
      <form data-adj-form="pair" class="adj-pair-picker">
        <label>首测归档 <select id="adj-before">${selectOptions("before")}</select></label>
        <label>复测归档 <select id="adj-after">${selectOptions("after")}</select></label>
        <button type="submit" class="adj-soft" ${sources.before && sources.after && sources.before !== sources.after && !busy ? "" : "disabled"}>读取复测变化</button>
      </form>
      <button type="button" class="adj-primary adj-demo" data-adj="demo" ${busy ? "disabled" : ""}>${icon("plus",16)}载入教学审阅</button>
    </section>
    ${invitations()}
    <section class="adj-access"><h2>${icon("shield",16)}凭席位码打开</h2>
      <form data-adj-form="enter"><label class="sr" for="adj-code">席位码</label>
      <input id="adj-code" type="password" autocomplete="off" spellcheck="false" placeholder="输入独立席位码" required maxlength="36">
      <button type="submit" class="adj-soft" ${busy ? "disabled" : ""}>打开席位</button></form>
    </section></aside>`;
  }

  function stages() {
    return `<section class="adj-start">
      <header><h2>独立判断，保留异议</h2><p>双席各自读取冻结证据，提交完毕后开放仲裁。全过程适用于虚构教学样例。</p></header>
      <ol>
        <li>${icon("applicability",21)}<div><strong>选择复测证据</strong><p>从同一对照选取出现变化的病例和规则。</p></div></li>
        <li>${icon("shield",21)}<div><strong>独立席位标注</strong><p>各席位码对应独立权限，审阅者仅可读取本席意见。</p></div></li>
        <li>${icon("audit",21)}<div><strong>逐项仲裁并冻结</strong><p>查看一致性和异议，记录最终标签与理由。</p></div></li>
      </ol>
    </section>`;
  }

  function selectionBoard() {
    const names = Object.fromEntries(report.rules.map(rule => [rule.id,rule]));
    return `<section class="adj-start adj-selection">
      <header><div><h2>从变化队列选取证据</h2><p>${esc(report.before.key)} → ${esc(report.after.key)} · 最多 ${catalog.max_items} 个配对项</p></div>
      <button type="button" class="adj-primary" data-adj="create" ${selection.size && !busy ? "" : "disabled"}>
      ${icon("plus",15)}建立审阅会话 · ${selection.size}</button></header>
      ${report.rows.length ? `<div class="adj-select-list">${report.rows.map(row => `<label>
        <input type="checkbox" data-adj-select="${esc(pairId(row))}" ${selection.has(pairId(row)) ? "checked" : ""} ${!selection.has(pairId(row)) && selection.size >= catalog.max_items ? "disabled" : ""}>
        <span><code>${esc(row.case_id)} · ${esc(row.rule_id)}</code><strong>${esc(names[row.rule_id].title)}</strong></span>
        ${severity(names[row.rule_id].severity)}<span>${OUTCOME[row.before]} → ${OUTCOME[row.after]}</span>
      </label>`).join("")}</div>` : '<p class="adj-empty">这两份归档没有可审阅的变化项。</p>'}
    </section>`;
  }

  function seatDrawer() {
    const {snapshot, own} = session;
    return `<aside class="adj-drawer adj-seat-drawer">
      <section><div class="adj-seat-meta"><h2>${icon("shield",18)}${SEATS[session.role]}</h2><span>会话 ${esc(session.key)}</span></div>
      <dl><dt>首测</dt><dd><a href="#intake/${esc(snapshot.before.key)}">${esc(snapshot.before.key)}</a></dd>
          <dt>复测</dt><dd><a href="#intake/${esc(snapshot.after.key)}">${esc(snapshot.after.key)}</a></dd></dl>
      <p class="adj-seat-scope">${session.role === "lead" ? "两席提交后可查看独立判断与统计。" : "当前席位仅可读取自己的意见。"}</p>
      <button type="button" class="adj-soft" data-adj="refresh" ${busy ? "disabled" : ""}>${icon("refresh",14)}刷新席位</button>
      <button type="button" class="adj-text" data-adj="exit">退出当前席位</button>
      ${own ? `<small>提交时间 ${utc(own.at)} UTC</small>` : ""}
      </section>
      ${invitations()}
    </aside>`;
  }

  function labelChip(label) {
    return `<span class="adj-label" data-label="${label}">${esc(session.labels[label])}</span>`;
  }

  function agreementBoard() {
    const a = session.agreement;
    const guidance = a.kappa_reason === "insufficient" ? `配对少于 ${a.minimum_items} 项，暂不展示 κ。` :
      a.kappa_reason === "degenerate" ? "标签分布没有足够变异，κ 无法计算。" :
      "κ 按两席边际分布扣除预期一致；小样本结果受标签构成影响。";
    return `<section class="adj-agreement">
      <header><div><h3>仲裁前的一致性</h3><p>行 A 席，列 B 席 · 暂不判断计入配对</p></div>
      <button type="button" class="adj-soft" data-adj="copy-agreement">${icon("audit",15)}复制匿名一致性</button></header>
      <div class="adj-agreement-body">
        <table aria-label="双席意见配对矩阵"><thead><tr><th scope="col">A / B</th>${LABEL_ORDER.map(label => `<th scope="col">${labelChip(label)}</th>`).join("")}</tr></thead>
        <tbody>${LABEL_ORDER.map(first => `<tr><th scope="row">${labelChip(first)}</th>${LABEL_ORDER.map(second =>
          `<td data-diagonal="${first === second}" data-count="${a.matrix[first][second] > 0}">${a.matrix[first][second]}</td>`).join("")}</tr>`).join("")}</tbody></table>
        <dl class="adj-metrics">
          <div><dt>一致 / 配对</dt><dd>${a.matches} / ${a.paired} <small>${percent(a.observed)}</small></dd></div>
          <div><dt>Cohen κ</dt><dd>${a.kappa == null ? "—" : a.kappa.toFixed(3)}</dd></div>
          <div><dt>待判断或有异议</dt><dd>${a.disagreements} <small>项异议 · ${a.uncertain_pairs} 项含暂不判断</small></dd></div>
        </dl></div><p class="adj-metric-note">${esc(guidance)}</p>
    </section>`;
  }

  function itemRows() {
    if (!session.reviewers) return session.snapshot.items;
    const by = role => Object.fromEntries(session.reviewers[role].votes.map(vote => [vote.id,vote]));
    const first = by("a"), second = by("b");
    const difference = item => first[item.id].label !== second[item.id].label;
    const uncertainty = item => [first[item.id].label,second[item.id].label].includes("uncertain");
    const rows = session.snapshot.items.map(item => ({...item,first:first[item.id],second:second[item.id]}));
    rows.sort((a,b) => Number(difference(b))-Number(difference(a)) || Number(uncertainty(b))-Number(uncertainty(a)));
    return disagreementsOnly ? rows.filter(item => difference(item) || uncertainty(item)) : rows;
  }

  function itemQueue(items, item) {
    return `<nav class="adj-queue" aria-label="配对证据索引"><div><h3>配对证据</h3><strong>${items.length} 项</strong></div>
      ${session.reviewers ? `<label class="adj-queue-filter"><input type="checkbox" id="adj-disagreements" ${disagreementsOnly ? "checked" : ""}>只看异议或不确定</label>` : ""}
      ${items.map(row => {
        const own = session.own?.votes.find(vote => vote.id === row.id) || draft[row.id];
        const disagree = row.first && row.first.label !== row.second.label;
        return `<button type="button" data-adj="item" data-id="${esc(row.id)}" aria-pressed="${item?.id === row.id}">
          <small>${esc(row.id)} · ${esc(row.case_id)}</small><span>${esc(row.rule.title)}</span>
          ${disagree ? '<b class="adj-dissents">意见有异</b>' : own ? '<b>已标注</b>' : ""}</button>`;
      }).join("")}</nav>`;
  }

  function anchorValue(anchor, changed, blocked) {
    return anchor ? `<div><span>${esc(FIELD[anchor.state])}${blocked ? " · 影响判定" : ""}</span>
      ${anchor.excerpt ? `<strong>${esc(anchor.excerpt)}${anchor.truncated ? "…" : ""}</strong>` : ""}
      ${changed && anchor.digest ? `<small title="${esc(anchor.digest)}">原值指纹 ${short(anchor.digest)}</small>` : ""}</div>` : "<div>未记录此取证点</div>";
  }

  function evidence(item) {
    return `<section class="adj-item-proof">
      <header><div><span>${esc(item.case_id)} · ${esc(item.rule_id)}</span><h3>${esc(item.rule.title)}</h3></div>${severity(item.rule.severity)}</header>
      <div class="adj-proof-split"><div>首测 <strong>${OUTCOME[item.before]}</strong><small>${esc(RULE_REASONS[item.before_reason])}</small></div>
      <div>复测 <strong>${OUTCOME[item.after]}</strong><small>${esc(RULE_REASONS[item.after_reason])}</small></div></div>
      ${item.anchors.map(anchor => {
        const changed = item.evidence_changes.includes(anchor.path);
        return `<div class="adj-proof-field" data-changed="${changed}"><p><strong>${esc((anchor.before || anchor.after)?.label || anchor.path)}</strong>
        <code>${esc(anchor.path)}</code><span>${anchor.role === "guard" ? "比较前提" : anchor.role === "context" ? "文书状态" : "规则取值"}</span></p>
        ${anchorValue(anchor.before,changed,anchor.before_blocking)}${anchorValue(anchor.after,changed,anchor.after_blocking)}</div>`;
      }).join("")}
    </section>`;
  }

  function opinion(item) {
    const recorded = session.own?.votes.find(vote => vote.id === item.id);
    const staged = draft[item.id] || {};
    return `<section class="adj-opinion"><h3>${session.role === "lead" ? "仲裁意见" : "本席意见"}</h3>
      ${item.first ? `<div class="adj-peer-notes">${[["A 席",item.first],["B 席",item.second]].map(([name,vote]) =>
        `<div><span>${name}</span>${labelChip(vote.label)}${vote.note ? `<p>${esc(vote.note)}</p>` : ""}</div>`).join("")}</div>` : ""}
      ${recorded ? `<div class="adj-recorded">${labelChip(recorded.label)}<p>${esc(recorded.note || "无附加说明")}</p></div>` : `
        <div class="adj-label-options" role="group" aria-label="标注标签">${LABEL_ORDER.map(label =>
          `<button type="button" data-adj="vote" data-label="${label}" aria-pressed="${staged.label === label}">${labelChip(label)}</button>`).join("")}</div>
        <label for="adj-note">理由${session.role === "lead" || (staged.label && staged.label !== "supports") ? "（必填）" : ""}</label>
        <textarea id="adj-note" rows="2" maxlength="240" placeholder="写下支持判定或需要补证的依据">${esc(staged.note || "")}</textarea>`}
    </section>`;
  }

  function submission() {
    if (!editable()) return "";
    const count = voteCount(), total = session.snapshot.items.length;
    return `<div class="adj-submit-bar"><span>已填写 <strong id="adj-vote-count">${count}</strong> / ${total} 项完整意见</span>
      ${session.teaching ? `<button type="button" class="adj-soft" data-adj="teaching" ${busy ? "disabled" : ""}>载入本席练习意见</button>` : ""}
      <button type="button" class="adj-primary" data-adj="submit" ${count === total && !busy ? "" : "disabled"}>
      ${icon("check",15)}${session.role === "lead" ? "冻结参考集" : "提交本席意见"}</button>
    </div>`;
  }

  function sessionBoard() {
    const stateContent = {
      waiting:["等待两席独立提交","两份完整意见到齐后开放一致性矩阵与逐项仲裁。"],
      review:["独立盲审","核对首测和复测证据，再选择本席独立意见。"],
      submitted:["本席意见已提交","可打开任一证据和冻结的本席意见。"],
      adjudicate:["逐项仲裁","先核对意见分歧，再为每项证据记录标签与理由。"],
      sealed:["参考集已冻结","包含逐项仲裁、原有两席独立意见和来源指纹。"],
    };
    const [title,copy] = stateContent[session.state];
    const items = itemRows();
    const item = items.find(row => row.id === active) || items[0];
    return `<section class="adj-work">
      <header class="adj-work-heading"><div><h2>${title}</h2><p>${copy}</p></div>
        ${session.state === "sealed" ? `<button type="button" class="adj-primary" data-adj="export">${icon("download",15)}导出参考集</button>` : ""}
      </header>
      ${session.reference_counts ? `<div class="adj-reference-counts" aria-label="最终标签分布">${LABEL_ORDER.map(label =>
        `<span>${labelChip(label)}<strong>${session.reference_counts[label]}</strong></span>`).join("")}</div>` : ""}
      ${session.agreement ? agreementBoard() : ""}
      ${session.state === "waiting" ? '<div class="adj-empty">审阅席独立提交期间，仲裁席无法查看任何一席的意见。</div>' : `
        ${submission()}
        <div class="adj-work-layout">${itemQueue(items,item)}
          ${item ? `<div class="adj-evidence" data-current-id="${esc(item.id)}">${evidence(item)}${opinion(item)}</div>` : '<p class="adj-empty">当前筛选没有对应的分歧项。</p>'}</div>`}
      <p class="adj-reference-note">${icon("shield",15)}独立标注和参考集适用于全虚构教学场景，不能作为临床评价。</p>
    </section>`;
  }

  function html() {
    return `<article class="adj-workspace">${heading()}${error ? `<p class="adj-error" role="alert">${esc(error)}</p>` : ""}
      <div class="adj-layout">${session ? seatDrawer() : entry()}
      ${session ? sessionBoard() : report ? selectionBoard() : stages()}</div></article>`;
  }

  function renew(view, token) {
    if (token !== credential) {
      draft = {};
      active = "";
      disagreementsOnly = false;
    }
    credential = token;
    session = view;
    showCodes = false;
  }

  async function perform(operation) {
    if (busy) return;
    const version = epoch;
    busy = true;
    error = "";
    render();
    try {
      const result = await operation();
      if (live() && version === epoch) result?.();
    } catch (problem) {
      if (live() && version === epoch) error = problem.message;
    } finally {
      busy = false;
      if (live()) render();
    }
  }

  async function readSeat(token) {
    await perform(async () => {
      const result = await request("/api/adjudication/read",{token});
      return () => renew(result, token);
    });
  }

  function submit(event) {
    const name = event.target.dataset.adjForm;
    if (!name) return;
    event.preventDefault();
    if (name === "pair") {
      location.hash = `#adjudication/${sources.before}/${sources.after}`;
    } else {
      const token = event.target.querySelector("#adj-code")?.value.trim();
      if (token) return readSeat(token);
    }
  }

  function change(event) {
    const {id,value,checked,dataset} = event.target;
    if (dataset.adjSelect) {
      if (checked && selection.size < catalog.max_items) selection.add(dataset.adjSelect);
      else selection.delete(dataset.adjSelect);
      render();
      app.querySelector(`[data-adj-select="${CSS.escape(dataset.adjSelect)}"]`)?.focus({preventScroll:true});
    } else if (id === "adj-disagreements") {
      disagreementsOnly = checked;
      render();
      app.querySelector("#adj-disagreements")?.focus({preventScroll:true});
    } else if (id === "adj-before" || id === "adj-after") {
      sources[id.slice(4)] = value;
      app.querySelector('[data-adj-form="pair"] button').disabled = !sources.before || !sources.after || sources.before === sources.after;
    }
  }

  function input(event) {
    if (event.target.id !== "adj-note" || !editable() || busy) return;
    const id = app.querySelector("[data-current-id]").dataset.currentId;
    draft[id] = {...draft[id],note:event.target.value};
    const count = voteCount();
    app.querySelector("#adj-vote-count").textContent = count;
    app.querySelector('[data-adj="submit"]').disabled = count !== session.snapshot.items.length;
  }

  function download(name, packet) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(packet,null,2)],{type:"application/json"}));
    const link = Object.assign(document.createElement("a"),{href:url,download:name});
    link.click();
    setTimeout(() => URL.revokeObjectURL(url),2000);
  }

  async function copyAgreement() {
    const matrix = LABEL_ORDER.map(a => LABEL_ORDER.map(b => session.agreement.matrix[a][b]));
    const packet = {schema_version:"clinical-review-agreement.v1",matrix};
    try {
      await navigator.clipboard.writeText(JSON.stringify(packet));
      notice("已复制匿名一致性矩阵");
    } catch {
      download("clinical-review-agreement.json",packet);
      notice("已下载匿名一致性矩阵");
    }
  }

  async function click(event) {
    const button = event.target.closest("[data-adj]");
    if (!button || busy) return;
    const {adj:action,id,role,label} = button.dataset;
    if (action === "seat" || action === "refresh") {
      const requested = action === "seat" ? invite.tokens[role] : credential;
      if (requested === credential || canLeave()) await readSeat(requested);
    } else if (action === "exit") {
      if (!canLeave()) return;
      session = null;
      credential = "";
      draft = {};
      active = "";
      render();
    } else if (action === "codes") {
      showCodes = !showCodes;
      render();
      app.querySelector('[data-adj="codes"]')?.focus({preventScroll:true});
    } else if (action === "item" || action === "vote") {
      if (action === "item") active = id;
      else {
        const id = app.querySelector("[data-current-id]").dataset.currentId;
        draft[id] = {...draft[id],label};
      }
      const position = button.getBoundingClientRect();
      render();
      const target = app.querySelector(action === "item" ? `[data-id="${CSS.escape(id)}"]` : `[data-adj="vote"][data-label="${label}"]`);
      if (action === "vote" && target) {
        if (event.detail) {
          target.style.setProperty("--adj-pulse-x", `${event.clientX - position.left}px`);
          target.style.setProperty("--adj-pulse-y", `${event.clientY - position.top}px`);
        }
        target.classList.add("adj-vote-pulse");
      }
      target?.focus({preventScroll:true});
    } else if (action === "teaching") {
      draft = Object.fromEntries(session.teaching.map(({id,label,note}) => [id,{label,note}]));
      render();
      notice("已载入本席练习意见，可逐项修改");
    } else if (action === "demo" || action === "create") {
      const packet = action === "demo" ? {} : {
        before:report.before.key,after:report.after.key,digest:report.digest,
        selected:[...selection].map(key => {
          const [case_id,rule_id] = key.split("/");
          return {case_id,rule_id};
        }),
      };
      await perform(async () => {
        const bundle = await request("/api/adjudication/" + action,packet);
        return () => {invite = bundle; showCodes = false; notice("已生成三个独立席位");};
      });
    } else if (action === "submit") {
      const packet = {token:credential,revision:session.revision,
        votes:session.snapshot.items.map(({id}) => ({id,label:draft[id]?.label || "",note:draft[id]?.note || ""}))};
      await perform(async () => {
        const result = await request("/api/adjudication/" + (session.role === "lead" ? "finalize" : "submit"), packet);
        return () => renew(result,credential);
      });
    } else if (action === "export") {
      await perform(async () => {
        const packet = await request("/api/adjudication/export",{token:credential});
        return () => download("record-quality-reference-" + packet.key + ".json",packet);
      });
    } else if (action === "copy-agreement") {
      await copyAgreement();
    }
  }
  return {load,open,html,click,change,submit,input};
}
