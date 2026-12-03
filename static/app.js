import {roundHistory,roundBar,followupPanel,locateRound,noteKey,roundSheet} from "./shift-round.js";
import {archiveLink,bookList,bookEntry,freezeControl} from "./shift-book.js";
import {exportQueue, queueLink, queueList, queueParams, queueReview, queueReviewBar, queueScope, readQueue} from "./review-queue.js";
import {sections, directory, hierarchy} from "./folders.js";
import {renderCaseFolder} from "./case-folder.js";
import {createRecheckWorkspace} from "./recheck.js";
import {createPlanner} from "./planner.js";
import {createApplicability} from "./applicability.js";
import {createReleaseGate} from "./release-gate.js";
import {createTaskDesk} from "./taskdesk.js";
import {createIntake} from "./intake.js";
import {createIntakeCompare} from "./intake-compare.js";
import {createAdjudication} from "./adjudication.js";

const $ = (selector) => document.querySelector(selector);
const app = $("#app");
const words = {
  overview: "质控总览", cases: "病历库", batch: "批量质控", intake: "病历接入", "intake-compare":"批次复测", adjudication:"双人仲裁", runs: "运行记录", recheck: "整改复查", tasks:"整改任务", planner: "冲突推演", applicability:"规则覆盖", rules: "规则库", "release-gate":"发布门禁", audit: "审计记录", guide: "使用说明",
  form: "形式质控", content: "内涵质控", high: "高风险", medium: "中风险", low: "提示",
  accepted: "已采纳", appealed: "已申诉", pending: "待复核",
  single: "单份质控",
};
const glyphs = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/>',
  cases: '<path d="M3 7h7l2 2h9v11H3zM3 7V4h8l2 2h7"/>',
  batch: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  rules: '<path d="M5 4h13a1 1 0 0 1 1 1v15H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M4 17h15M8 8h7M8 11h5"/>',
  audit: '<path d="M5 4h14v16H5zM8 8h8M8 12h8M8 16h4"/>',
  runs: '<path d="M4 12a8 8 0 1 0 2.3-5.7L4 9m0-4v4h4m4-2v5l3 2"/>',
  recheck: '<path d="M8 5H4v14h4m8-14h4v14h-4M8 10h8l-2-2m2 6H8l2 2"/>',
  planner: '<circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="12" r="2"/><path d="M8 6l8 5m-8 7 8-5"/>',
  applicability: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9 5v14m5-14v14M4 10h16m-16 4h16"/>',
  "release-gate": '<path d="M12 3 5 6v6c0 3.5 2 6.5 7 9 5-2.5 7-5.5 7-9V6zM8.7 12l2.1 2.2 4.4-4.7"/>',
  "intake-compare": '<rect x="4" y="5" width="7" height="14" rx="1"/><rect x="15" y="5" width="5" height="14" rx="1"/><path d="M8 11h8m-2-2 2 2-2 2"/>',
  adjudication: '<path d="M4 4h12v14H4zM8 7h5m-5 4h5m4-4h3v13H8v-2m0-3 2 2 3-3"/>',
  intake: '<path d="M5 3h10l4 4v13H5zM14 3v5h5m-7 2v7m-3-3 3 3 3-3"/>',
  tasks: '<rect x="5" y="5" width="14" height="15" rx="2"/><path d="M9 5V3h6v2m-7 7 1.5 1.5L12 11m2 2h2m-8 4h8"/>',
  arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
  back: '<path d="M19 12H5m5-5-5 5 5 5"/>',
  download: '<path d="M12 4v11m-4-4 4 4 4-4M5 16v4h14v-4"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/>',
  shield: '<path d="M12 3 4 6v6c0 4 4 7 8 9 4-2 8-5 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
  refresh: '<path d="M4 12a8 8 0 1 1 2 5m-2 2v-5h5"/>',
  external: '<path d="M13 5h6v6m0-6-9 9m7 0v5H5V7h5"/>',
  filter: '<path d="M4 6h16M7 12h10m-7 6h4"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  plus: '<path d="M12 5v14m-7-7h14"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 7v6h4"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
};
const icon = (name, size = 19) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true">${glyphs[name] || ""}</svg>`;
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;",
})[char]);

let cases = [];
let allRules = [];
let detail = null;
let sampleEvidence = null;
let batchResult = null;
let evalResult = null;
let audit = {events:[], total:0, limit:20, offset:0};
let runs = {runs:[], total:0, limit:20, offset:0};
let run = null;
let toastTimer;
let routeSequence = 0;
let archiveRequest = 0;
const view = { section:"cases", parts:[], caseStep:"", libraryPage:1, caseId:"", runKey:"", document:"admission", finding:"", anchorPath:"", findingLayer:"", caseQuery:"", dept:"", filter:"", ruleQuery:"", ruleLayer:"", batchSelected:new Set(), editDecision:false, lastRun:"" };
let queueReport=null, roundEntry=null, handoverToken="";
const routes = ["review-queue", "batches", "management", "overview", "cases", "batch", "intake", "intake-compare", "adjudication", "tasks", "applicability", "recheck", "planner", "runs", "rules", "release-gate", "audit"];
const runFilters = {kind:"", case_id:"", offset:0};
const auditFilters = {q:"", decision:"", since:"", until:"", offset:0};

const pct = (x) => x == null ? "—" : new Intl.NumberFormat("zh-CN", {style:"percent", maximumFractionDigits:1}).format(x);
const utc = (value) => value ? esc(value.slice(0, 19).replace("T", " ")) : "—";
const docTime = (value) => value ? esc(value.replace("T", " ")) : "—";
const severity = (value) => `<span class="badge ${esc(value)}"><i></i>${words[value] || value}</span>`;
const stateTag = (value) => `<span class="badge state-${esc(value)}">${words[value] || value}</span>`;
const page = (title, copy, action = "") => `<div class="page-intro"><div><h1>${title}</h1><p>${copy}</p></div>${action}</div>`;
const empty = (text) => `<p class="empty">${text}</p>`;
const rechecks = createRecheckWorkspace({app, request, esc, icon, severity, utc, notice, render});
const planner = createPlanner({app, request, esc, icon, severity, notice, render, stage:rechecks.stage});
const applicability = createApplicability({app, request, esc, icon, notice, render});
const releaseGate = createReleaseGate({app, request, esc, icon, utc, notice, render});
const taskDesk = createTaskDesk({app, request, esc, icon, utc, severity, notice, render});
const intake = createIntake({app, request, esc, icon, utc, severity, notice, render});
const intakeCompare = createIntakeCompare({app, request, esc, icon, utc, severity, notice, render});
const adjudication = createAdjudication({app, request, esc, icon, utc, severity, notice, render});

async function request(path, data) {
  const response = await fetch(path, data === undefined ? undefined : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data),
  });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error || "本地服务无法完成请求");
    error.status = response.status;
    throw error;
  }
  return body;
}

function notice(text, error = false) {
  const box = $("#toast");
  box.textContent = text;
  box.dataset.error = error;
  box.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("visible"), 4800);
}

async function loadCases() {
  ({cases} = await request("/api/cases"));
}

function querySuffix(includeLayer = true) {
  const params = includeLayer && view.fromQueue ? queueParams(view.queueScope) : new URLSearchParams();
  if(includeLayer && view.fromQueue) params.set("queue","1");
  if (view.caseQuery) params.set("q",view.caseQuery);
  if (view.dept) params.set("dept",view.dept);
  if (view.filter) params.set("risk",view.filter);
  if (view.libraryPage > 1) params.set("page",view.libraryPage);
  if (includeLayer && view.findingLayer) params.set("layer",view.findingLayer);
  return params.size ? "?"+params.toString() : "";
}
const libraryLink = () => "#cases"+querySuffix(false);
const libraryQueueLink = () => queueLink({dept:view.dept,severity:view.filter==="high"?"high":""});
const caseLink = (id,...segments) => "#"+["case",id,...segments].map(encodeURIComponent).join("/")+querySuffix();
const relatedLink = (area,id) => "#"+area+"/"+encodeURIComponent(id)+querySuffix();
let previousLocation = "";
let renderedTrail = [];
const appealDrafts = new Map();
function reviewDraftKey(item) {
  return JSON.stringify([view.caseId,item.id,item.disposition.id,detail.review.record_digest,detail.review.rule_version]);
}
function crumbs() {
  if(view.section==="review-queue") {
    const trail=[{href:"#cases",label:"病历质控"},{href:queueLink(view.queueScope),label:"待复核交班单"}];
    if(view.parts[1]==="archive") trail.push({href:archiveLink(),label:"交班簿"});
    if(view.parts[2]) trail.push({href:archiveLink(view.parts[2]),label:view.parts[2]});
    if(view.parts[3]==="followups") trail.push({href:archiveLink(view.parts[2])+"/followups",label:"跟进记录"});
    return trail;
  }
  const trail=hierarchy({section:view.section, parts:view.parts, labels:words, libraryLink, caseLink,
    caseTitle:view.parts[1], caseStep:view.caseStep, documentId:view.document, sourcePath:view.anchorPath,
    finding:detail?.review.findings.find(f=>f.id === view.finding), detail,
    query:location.hash.includes("?") ? "?"+location.hash.split("?")[1] : "",
    caseExists:id=>cases.some(c=>c.id === id)});
  if(view.fromQueue) trail.splice(1,0,{href:queueLink(view.queueScope),label:"待复核交班单"});
  if(view.fromQueue && view.queueScope.handover) trail.splice(2,0,{href:archiveLink(),label:"交班簿"},
    {href:archiveLink(view.queueScope.handover),label:view.queueScope.handover});
  return trail;
}
function syncNavigation() {
  const trail = crumbs();
  const root = trail[0].href.split("?")[0];
  $("#navigation").innerHTML = Object.entries(sections).map(([key,{title,icon:glyph}])=>
    `<a href="${key==="cases" && root==="#cases"?esc(libraryLink()):"#"+key}" ${root === "#"+key ? 'aria-current="location"' : ""}>${icon(glyph)}<span>${title}</span></a>`).join("");
  $("#breadcrumb").innerHTML = trail.map((node,i) =>
    (i ? icon("chevron",12) : "")+(i===trail.length-1 ? `<strong aria-current="page">${esc(node.label)}</strong>` : `<a href="${esc(node.href)}">${esc(node.label)}</a>`)).join("");
  document.title = (document.documentElement.hasAttribute("data-trial-workspace") ? "【现场试用】" : "") + (trail.at(-1)?.label || "病历质控")+" · 病案镜";
  return trail;
}
function updateLocation(hash) {
  history.replaceState(history.state,"",hash);
  previousLocation = hash;
}
async function route() {
  const sequence = ++routeSequence;
  planner.detach();
  clearTimeout(toastTimer);
  $("#toast").classList.remove("visible");
  const raw = location.hash.slice(1);
  const mark = raw.indexOf("?");
  const params = new URLSearchParams(mark<0 ? "" : raw.slice(mark+1));
  const oldLocation = previousLocation;
  const ancestors = renderedTrail.slice(0,-1).map(n=>n.href);
  previousLocation = location.hash || "#cases";
  const parts = (mark<0 ? raw : raw.slice(0,mark)).split("/");
  const next = location.pathname === "/guide" && ["form","content",""].includes(parts[0]) ? "guide" : parts[0] || "cases";
  view.section = [...routes,"case","run","guide"].includes(next) ? next : "cases";
  view.parts = parts;
  view.queueScope=queueScope(params);
  view.fromQueue=view.section==="case" && params.get("queue")==="1";
  view.caseId = view.section === "case" ? parts[1] || "" : "";
  view.runKey = view.section === "run" ? parts[1] || "" : "";
  view.caseStep = "";
  view.editDecision = false;
  view.finding = "";
  view.anchorPath = "";
  view.document = "";
  if (["cases","case","recheck","planner"].includes(view.section)) {
    view.caseQuery = params.get("q") || "";
    view.dept = params.get("dept") || "";
    view.filter = ["high","pending","clean"].includes(params.get("risk")) ? params.get("risk") : "";
    view.libraryPage = Math.max(1,parseInt(params.get("page"),10) || 1);
    view.findingLayer = ["form","content"].includes(params.get("layer")) ? params.get("layer") : "";
  }
  app.innerHTML = '<p class="workspace-loading" role="status">正在加载工作区…</p>';
  try {
    if (oldLocation && ["cases","overview"].includes(view.section)) {
      const loaded=await request("/api/cases");
      if (sequence !== routeSequence) return;
      cases=loaded.cases;
    }
    if (view.section === "case") {
      const [loaded,activeHandover]=await Promise.all([
        request("/api/cases/"+encodeURIComponent(view.caseId)),
        view.fromQueue && view.queueScope.handover ? request("/api/handovers/"+view.queueScope.handover) : null
      ]);
      if (sequence !== routeSequence) return;
      detail = loaded;
      roundEntry=activeHandover;
      const [branch,key,child,source,taskStep] = parts.slice(2).map(decodeURIComponent);
      view.lastRun = sessionStorage.getItem("case-run:"+view.caseId) || "";
      if (branch === "documents") {
        if (key && !Object.hasOwn(detail.documents,key)) throw new Error("未找到此文书。");
        view.caseStep = key ? "document" : "documents";
        view.document = key || "";
      } else if (branch === "runs") {
        const saved = await request("/api/runs/"+encodeURIComponent(key || ""));
        if (sequence !== routeSequence) return;
        if ((saved.snapshot?.kind || saved.kind)!=="single" || !(saved.case_id===view.caseId || saved.snapshot?.cases.some(c=>c.case_id===view.caseId))) throw new Error("这份快照不属于当前病例。");
        run = saved;
        view.caseStep = "snapshot";
        if (child === "tasks") {
          if (taskStep && !["evidence","action"].includes(taskStep)) throw new Error("未找到此任务下的页面。");
          const scope = {id:view.caseId,digest:saved.payload_digest,link:(...args)=>caseLink(view.caseId,"runs",key,"tasks",...args)};
          const loadedTask = await taskDesk.load(source || "",source ? "" : key,source ? taskStep : "from",scope);
          if (sequence !== routeSequence) return;
          if (source) {
            const archived = saved.snapshot?.cases.find(c=>c.case_id===view.caseId);
            const task = loadedTask.item;
            if (!task || task.case_id!==view.caseId || task.record_digest!==archived?.record_digest ||
                task.rule_version!==saved.snapshot.rule_version || !archived.findings.some(f=>f.id===task.finding_id))
              throw new Error("该任务与此快照的发现不匹配。");
          }
          taskDesk.open(loadedTask);
          view.caseStep = "snapshot-task";
        } else if (child) throw new Error("未找到快照中的位置。");
      } else if (branch) {
        const requested = branch === "finding" ? key : branch;
        const found = detail.review.findings.find(f=>f.id===requested);
        if (!found) throw new Error("当前规则中未找到这项发现。请从此病例重新选择，或查阅归档快照。");
        view.finding = found.id;
        if (branch !== "finding") {
          updateLocation(caseLink(view.caseId,"finding",found.id));
          view.parts = ["case",view.caseId,"finding",encodeURIComponent(found.id)];
        }
        view.caseStep = child || "finding";
        if (child === "review") view.editDecision = appealDrafts.has(reviewDraftKey(found));
        if (!["finding","review","evidence"].includes(view.caseStep)) throw new Error("未找到此发现下的页面。");
        if (child === "evidence") {
          const anchor = found.evidence.find(a=>a.path === source);
          if (!anchor) throw new Error("这项发现未包含该证据位置。");
          view.anchorPath = anchor.path;
          view.document = anchor.document_id;
        }
      }
    } else if (view.section === "review-queue") {
      let loaded;
      if(!parts[1]) {
        loaded=await readQueue(view.queueScope,request);
        handoverToken=crypto.randomUUID();
      } else if(parts[1]==="archive" && parts[3]==="followups" && parts.length===4) {
        loaded=await request("/api/handovers/"+encodeURIComponent(parts[2])+"/followups?limit=20&offset="+encodeURIComponent(params.get("offset")||"0"));
      } else if(parts[1] === "archive" && parts.length <= 3) {
        loaded=parts[2] ? await request("/api/handovers/"+encodeURIComponent(parts[2])) :
          await request("/api/handovers?limit=15&offset="+encodeURIComponent(params.get("offset")||"0"));
      } else throw new Error("找不到此交班位置。");
      if(sequence!==routeSequence) return;
      queueReport=loaded;
    } else if (view.section === "overview") {
      const example = await request("/api/cases/RX-001");
      const finding = example.review.findings.find(item => item.rule_id === "C-PRC_DSC_SIDE");
      if (sequence !== routeSequence) return;
      sampleEvidence = finding ? { id: example.review.case_id, finding } : null;
    } else if (view.section === "audit") {
      const page = await request("/api/audit?" + new URLSearchParams(auditFilters));
      if (sequence !== routeSequence) return;
      audit = page;
    } else if (view.section === "runs") {
      const page = await request("/api/runs?" + new URLSearchParams(runFilters));
      if (sequence !== routeSequence) return;
      runs = page;
    } else if (view.section === "run") {
      const saved = await request("/api/runs/" + encodeURIComponent(view.runKey));
      if (sequence !== routeSequence) return;
      run = saved;
    } else if (view.section === "recheck") {
      const loaded = await rechecks.load((parts[1] || "RX-001").toUpperCase(), parts[2]);
      if (sequence !== routeSequence) return;
      rechecks.open(loaded);
    } else if (view.section === "planner") {
      const loaded = await planner.load((parts[1] || "RX-900").toUpperCase());
      if (sequence !== routeSequence) return;
      planner.open(loaded);
    } else if (view.section === "applicability") {
      const loaded = await applicability.load((parts[1] || "").toUpperCase());
      if (sequence !== routeSequence) return;
      applicability.open(loaded);
    } else if (view.section === "release-gate") {
      const loaded = await releaseGate.load(parts[1]);
      if (sequence !== routeSequence) return;
      releaseGate.open(loaded);
    } else if (view.section === "adjudication") {
      const loaded = await adjudication.load(parts[1], parts[2]);
      if (sequence !== routeSequence) return;
      adjudication.open(loaded);
    } else if (view.section === "intake-compare") {
      const loaded = await intakeCompare.load(parts[1], parts[2]);
      if (sequence !== routeSequence) return;
      intakeCompare.open(loaded);
    } else if (view.section === "intake") {
      const loaded = await intake.load(parts[1]);
      if (sequence !== routeSequence) return;
      intake.open(loaded);
    } else if (view.section === "tasks") {
      const loaded = await taskDesk.load(["from","schedule"].includes(parts[1]) ? "" : parts[1], parts[1] === "from" ? parts[2] : "", parts[1] === "from" || parts[1] === "schedule" ? parts[1] : parts[2]);
      if (sequence !== routeSequence) return;
      taskDesk.open(loaded);
    } else if (view.section === "rules" && !allRules.length) {
      ({rules:allRules} = await request("/api/rules"));
    }
    if (sequence !== routeSequence) return;
    render();
    if (oldLocation && oldLocation !== previousLocation) {
      const returning = ancestors.includes(previousLocation) && [...app.querySelectorAll("a[href]")].find(a=>a.getAttribute("href")===oldLocation);
      const target = returning || app.querySelector("h1");
      if (target && !returning) target.setAttribute("tabindex","-1");
      target?.focus({preventScroll:true});
      if (returning) { returning.scrollIntoView({block:"nearest"}); return; }
    }
    if (view.section === "guide" && ["form", "content"].includes(parts[0])) {
      document.getElementById(parts[0])?.scrollIntoView();
    } else window.scrollTo({top:0});
  } catch (error) {
    if (sequence !== routeSequence) return;
    syncNavigation();
    if (view.section==="case") {
      const back = cases.some(row=>row.id===view.caseId) ? caseLink(view.caseId) : libraryLink();
      app.innerHTML = page("未能打开此位置",esc(error.message),`<a class="btn" href="${esc(back)}">返回${back.startsWith("#case/") ? "病例" : "病历质控"}</a>`);
      return;
    }
    const back = view.section === "recheck" ? ["recheck", "整改复查"] :
      view.section === "planner" ? ["planner", "冲突推演"] :
      view.section === "applicability" ? ["applicability", "规则覆盖"] :
      view.section === "release-gate" ? ["release-gate", "发布门禁"] :
      view.section === "adjudication" ? ["adjudication", "双人仲裁"] :
      view.section === "intake-compare" ? ["intake-compare", "批次复测"] :
      view.section === "intake" ? ["intake", "病历接入"] :
      view.section === "review-queue" ? ["review-queue","全部待复核发现"] :
      view.section === "tasks" ? ["tasks", "整改任务"] : ["overview", "总览"];
    app.innerHTML = page("工作区暂不可用", esc(error.message), `<a class="btn" href="#${back[0]}">返回${back[1]}</a>`);
  }
}

function render() {
  const trail = syncNavigation();
  renderedTrail = trail;
  const folder = () => directory(view.section,view.parts[1],{icon,esc});
  const queuePage=()=>view.parts[3]==="followups"?roundHistory(view.parts[2],queueReport,{esc}):view.parts[1]==="archive"
    ? (view.parts[2]?bookEntry(queueReport,{esc,words,icon}):bookList(queueReport,{esc,words}))
    : queueList(queueReport,view.queueScope,{esc,words,severity,icon,freezeControl});
  const pages = {"review-queue":queuePage,batches:folder, management:folder, overview, cases:caseLibrary, case:() => view.caseStep==="snapshot-task" ? taskDesk.html() : renderCaseFolder(detail,view,{esc,icon,words,severity,stateTag,caseLink,relatedLink,findingDetail,runInspection}), batch, rules, runs:runHistory, run:runInspection,
    audit:auditPage, guide, recheck:() => rechecks.html(cases), planner:() => planner.html(cases),
    applicability:() => applicability.html(cases), "release-gate":() => releaseGate.html(), tasks:() => taskDesk.html(), intake:() => intake.html(), "intake-compare":() => intakeCompare.html(), adjudication:() => adjudication.html()};
  const parent = trail.at(-2);
  app.dataset.section = view.section;
  app.innerHTML = (parent ? `<a class="folder-up" href="${esc(parent.href)}" aria-label="返回上一级，${esc(parent.label)}">${icon("back",15)}<span>返回上一级</span></a>` : "") + pages[view.section]();
  if(view.fromQueue && view.caseStep==="review") {
    const finding=detail.review.findings.find(f=>f.id===view.finding);
    if(roundEntry) app.querySelector(".chart-evidence-pair")?.insertAdjacentHTML("afterend",followupPanel(roundEntry,detail.review,finding,esc));
    app.querySelector(".manual-chart")?.insertAdjacentHTML("beforebegin",roundEntry?roundBar(roundEntry,detail.review,finding,{esc,icon}):queueReviewBar(view.queueScope,finding,{esc,words}));
  }
  if (view.section === "recheck") rechecks.updateActions();
  if (view.section === "planner") planner.attach();
  app.querySelectorAll("[data-chart-width]").forEach(bar => {
    bar.style.width = `${bar.dataset.chartWidth}%`;
  });
}

function evidencePlate() {
  if (!sampleEvidence) return "";
  const {id, finding} = sampleEvidence;
  const disposition = finding.disposition?.decision || "pending";
  const comparison = finding.evidence.map(anchor => `
    <div class="plate-document">
      <header>${icon("audit", 15)} <span>${esc(anchor.document)}</span></header>
      <div class="plate-field"><span>${esc(anchor.field)}</span><strong>${esc(anchor.excerpt)}</strong></div>
    </div>`).join("");
  return `<a class="evidence-plate" href="${esc(caseLink(id,"finding",finding.id))}" aria-label="查看模拟病例 ${esc(id)} 的原文对照">
    <div class="plate-heading">
      <div><span class="plate-case">${esc(id)} <span>· 模拟病历</span></span><h2>跨文书证据对照</h2></div>
      <span class="plate-state" data-decision="${esc(disposition)}"><i></i>${disposition === "pending" ? "待人工复核" : esc(words[disposition])}</span>
    </div>
    <div class="plate-comparison">${comparison}</div>
    <div class="plate-footer"><span>${esc(finding.title)}</span><span class="plate-open">查看原文 ${icon("arrow", 16)}</span></div>
  </a>`;
}

function overview() {
  const groups = Object.entries(cases.reduce((out, row) => {
    const group = out[row.meta.dept] ||= { total:0, form:0, content:0 };
    group.total += row.summary.total;
    group.form += row.summary.form;
    group.content += row.summary.content;
    return out;
  }, {})).sort((a,b) => b[1].total - a[1].total);
  const counts = cases.reduce((out, row) => {
    out.pending += row.states.pending || 0;
    out.accepted += row.states.accepted || 0;
    out.appealed += row.states.appealed || 0;
    out.high += row.summary.high;
    return out;
  }, {pending:0,accepted:0,appealed:0,high:0});
  const done = counts.accepted + counts.appealed;
  const maxDepartment = Math.max(1, groups[0]?.[1].total || 0);
  const priority = cases.filter(row => row.states.pending).sort((a,b) =>
    (b.pending_risk.high || 0) - (a.pending_risk.high || 0) ||
    (b.pending_risk.medium || 0) - (a.pending_risk.medium || 0) ||
    b.states.pending - a.states.pending || a.id.localeCompare(b.id)
  ).slice(0,5);
  return `
    <section class="hero">
      <div class="hero-content"><h1>病历质控工作台</h1><p>检查文书时效和跨文书一致性。从规则回到原文，逐项复核。</p>
      <div class="actions"><a class="btn primary" href="#cases">打开病历库 ${icon("arrow", 16)}</a><a class="btn soft" href="#applicability">规则判定矩阵 ${icon("arrow", 15)}</a></div></div>
      <figure class="hero-photo"><img src="/static/assets/applicability-evidence.webp" alt="" width="900" height="600"></figure>
      ${evidencePlate()}
    </section>
    <div class="metrics" aria-label="工作区统计">
      <button class="metric metric-cases" data-overview-filter="all"><span class="metric-icon">${icon("cases",18)}</span><span>模拟病历<strong>${cases.length}</strong></span>${icon("chevron",15)}</button>
      <a class="metric metric-pending" href="#review-queue"><span class="metric-icon">${icon("clock",18)}</span><span>待复核缺陷<strong>${counts.pending}</strong></span>${icon("chevron",15)}</a>
      <button class="metric metric-risk" data-overview-filter="high"><span class="metric-icon">${icon("shield",18)}</span><span>高风险发现<strong>${counts.high}</strong></span>${icon("chevron",15)}</button>
      <a class="metric metric-reviewed" href="#audit"><span class="metric-icon">${icon("audit",18)}</span><span>已处理缺陷<strong>${done}</strong></span>${icon("chevron",15)}</a>
    </div>
    <div class="dashboard-grid">
      <section class="panel"><div class="panel-h"><div><h2>待复核病例</h2><p>优先展示高风险发现</p></div><a class="link" href="#review-queue">查看全部待复核 ${icon("arrow", 15)}</a></div>
      ${priority.length ? table(priority, true) : empty("当前没有待复核病例。")}</section>
      <section class="panel dept"><div class="panel-h"><div><h2>科室缺陷分布</h2><p>选择科室，查看对应病历</p></div></div>
      <div class="chart-legend"><span><i class="key-form"></i>形式</span><span><i class="key-content"></i>内涵</span></div>
      <div class="bars">${groups.map(([name, stats]) => `<button class="dept-row" data-overview-dept="${esc(name)}" aria-label="查看${esc(name)}病历，形式 ${stats.form}，内涵 ${stats.content}">
        <span class="dept-name">${esc(name)}</span><strong>${stats.total}</strong>
        <span class="chart-track" aria-hidden="true"><i class="key-form" data-chart-width="${100 * stats.form / maxDepartment}"></i><i class="key-content" data-chart-width="${100 * stats.content / maxDepartment}"></i></span>
        <span class="dept-counts">形式 ${stats.form} · 内涵 ${stats.content}</span></button>`).join("")}</div>
      <div class="dept-foot"><div>${icon("shield", 17)}<span>合成病例 · 可按批次复查</span></div><a class="link" href="#runs">查看运行记录 ${icon("arrow", 14)}</a></div>
      </section>
      <section class="panel review-progress">
        <div class="panel-h"><div><h2>复核进度</h2><p>${done} / ${done + counts.pending} 项已处理</p></div><a class="link" href="#audit">查看审计 ${icon("arrow", 15)}</a></div>
        <div class="review-progress-body">
          <progress value="${done}" max="${Math.max(1, done + counts.pending)}" aria-label="人工复核进度"></progress>
          <div class="review-breakdown"><span class="breakdown-pending">待复核 <b>${counts.pending}</b></span><span class="breakdown-accepted">已采纳 <b>${counts.accepted}</b></span><span class="breakdown-appealed">已申诉 <b>${counts.appealed}</b></span></div>
        </div>
      </section>
    </div>`;
}

function table(rows, compact = false) {
  const body = rows.map(row => {
    const riskCounts = compact ? row.pending_risk : row.summary;
    const risk = ["high","medium","low"].find(level=>riskCounts[level]);
    return `<tr><td><a class="case-code" href="${esc(caseLink(row.id))}">${row.id}</a>${compact ? "" : `<small>${esc(row.description)}</small>`}</td>
      <td>${esc(row.meta.dept)}</td>${compact ? "" : `<td>${docTime(row.meta.admit_at)}</td>`}
      <td class="tabular">${compact ? row.states.pending : row.summary.total}</td>${compact ? "" : `<td class="tabular index-pending">${row.states.pending || 0}</td>`}<td>${risk ? severity(risk) : '<span class="badge clean">无异常</span>'}</td>
      <td><a class="icon-btn" href="${esc(caseLink(row.id))}" aria-label="打开 ${row.id}">${icon("chevron", 15)}</a></td></tr>`;
  }).join("");
  return `<div class="table-wrap"><table><thead><tr><th>病例编号</th><th>科室</th>${compact ? "" : "<th>入院时间</th>"}<th>${compact ? "待复核" : "检出项"}</th>${compact ? "" : "<th>待复核项</th>"}<th>${compact ? "待复核风险" : "检出风险"}</th><th><span class="sr">操作</span></th></tr></thead><tbody>${body}</tbody></table></div>`;
}

function filteredCases() {
  return cases.filter(row =>
    (!view.dept || row.meta.dept === view.dept) &&
    (!view.filter || (view.filter === "clean" ? !row.summary.total : view.filter === "high" ? row.summary.high : row.states.pending)) &&
    (!view.caseQuery || [row.id,row.label,row.description].join(" ").toLowerCase().includes(view.caseQuery.trim().toLowerCase()))
  );
}

function caseLibrary() {
  const names = [...new Set(cases.map(row => row.meta.dept))];
  return `<div class="case-register">
    <section class="chart-front" aria-labelledby="register-heading">
      <div class="chart-front-scene"><img src="/static/assets/task-desk.webp" alt="" fetchpriority="high"></div>
      <div class="chart-front-type"><h1 id="register-heading">病历质控</h1>
        <p>检索病案，调阅原文并核对质控发现。</p>
        <dl class="chart-census"><div><dt>合成病案</dt><dd>${cases.length}<small>份</small></dd></div>
          <div><dt>归档科室</dt><dd>${names.length}<small>个</small></dd></div>
          <div><dt>待复核发现</dt><dd>${cases.reduce((count,row)=>count+(row.states.pending || 0),0)}<small>项</small></dd></div></dl>
      </div>
    </section>
    <section class="register-leaves" aria-labelledby="register-index-title">
      <header class="register-index-head"><h2 id="register-index-title">病案索引</h2><div class="register-links"><a class="link" id="libraryQueueLink" href="${esc(libraryQueueLink())}">待复核交班单 ${icon("arrow",15)}</a><a class="link" href="#overview">质控总览 ${icon("arrow",15)}</a></div></header>
      <div class="register-cover-fields">
        <label class="register-field"><span>检索病历</span><span class="register-search">${icon("search",16)}<input id="caseQuery" value="${esc(view.caseQuery)}" placeholder="输入病例编号或记录" aria-label="搜索病例"></span></label>
        <div class="register-filters">
          <label class="register-field"><span>归档科室</span><select id="dept" aria-label="筛选科室"><option value="">全部科室</option>${names.map(name => `<option ${view.dept === name ? "selected" : ""}>${esc(name)}</option>`).join("")}</select></label>
          <label class="register-field"><span>调阅范围</span><select id="risk" aria-label="筛选风险"><option value="">全部病例</option>${[["high","含高风险发现"],["pending","有待复核发现"],["clean","无异常"]].map(([key,label]) => `<option value="${key}" ${view.filter === key ? "selected" : ""}>${label}</option>`).join("")}</select></label>
        </div>
      </div>
      <details class="shift-retrieve"><summary>按交班号接班</summary>
        <form id="desk-handover-lookup"><label>交班底单号<input name="code" required maxlength="20" placeholder="如 H-1" autocomplete="off" spellcheck="false"></label>
          <button class="btn" type="submit">调阅底单</button><a href="${archiveLink()}">浏览交班簿</a></form><p role="status"></p>
      </details>
      <div id="caseRows">${rowsForLibrary()}</div>
    </section></div>`;
}

function rowsForLibrary() {
  const rows = filteredCases();
  const size = 8;
  const pages = Math.max(1,Math.ceil(rows.length/size));
  view.libraryPage = Math.min(view.libraryPage,pages);
  const start = (view.libraryPage-1)*size;
  const next = view.libraryPage+1;
  const previous = view.libraryPage-1;
  return `<div class="library-count" role="status">${rows.length} 份合成病历${rows.length ? " · 显示第 "+(start+1)+"–"+Math.min(start+size,rows.length)+" 份" : ""}</div>${rows.length ? table(rows.slice(start,start+size)) : empty("没有符合条件的病例，可调整关键词或筛选。")}
    ${pages>1 ? `<div class="library-pages"><button class="btn" data-library-page="${previous}" ${previous<1?"disabled":""}>上一页</button><span>第 ${view.libraryPage} / ${pages} 页</span><button class="btn" data-library-page="${next}" ${next>pages?"disabled":""}>下一页</button></div>` : ""}`;
}

function findingDetail(item) {
  return `<div class="finding-detail">
    <h3>复核依据与处理</h3>
    <p class="suggestion">${esc(item.advice)}</p>
    <a class="source" href="${esc(item.source.url)}" ${item.source.url.startsWith("https") ? 'target="_blank" rel="noopener noreferrer"' : ""}>${icon("external", 15)}<span>${esc(item.source.title)} · ${esc(item.source.clause)}</span></a>
    ${item.disposition.audit_scope === "legacy" ? '<p class="decision-note">此处置来自旧版本，未保存病例指纹和规则版本。</p>' : ""}
    ${item.disposition.audit_scope === "stale" ? '<p class="decision-note">病例或规则已变化，旧决定保留在审计中，请重新复核。</p>' : ""}
    ${item.disposition.note ? `<p class="decision-note">复核说明 · ${esc(item.disposition.note)}</p>` : ""}
    ${view.editDecision ? `<form id="appeal"><label for="appealNote">申诉说明</label><textarea id="appealNote" maxlength="500" required placeholder="填写已核对的原文、变更原因或补录说明。">${esc(appealDrafts.get(reviewDraftKey(item)) || "")}</textarea><div class="actions"><button class="btn primary">提交申诉</button><button type="button" class="btn" data-cancel-appeal>取消</button></div></form>` :
      `<div class="actions finding-actions"><button class="btn primary" data-decision="accepted" ${item.disposition.decision === "accepted" ? "disabled" : ""}>${icon("check", 15)} 采纳</button><button class="btn" data-appeal>提出申诉</button>${item.disposition.decision !== "pending" ? '<button class="btn quiet" data-decision="pending">恢复待复核</button>' : ""}</div>`}
  </div>`;
}

function batch() {
  const selected = view.batchSelected.size;
  return page("批量质控", "选择模拟病例并运行规则，按科室查看汇总。",
    `<button class="btn primary" data-run-batch ${!selected ? "disabled" : ""}>${icon("batch",17)} 运行 ${selected} 份</button>`) +
    `<div class="dashboard-grid batch-grid">
      <section class="panel"><div class="panel-h"><div><h2>选择病历</h2><p>已选择 ${selected} / ${cases.length} 份</p></div><div class="actions"><button class="btn" data-batch-all>全选</button><button class="btn quiet" data-batch-clear>清空</button></div></div>
      <div class="select-list">${cases.map(row => `<label><input type="checkbox" data-batch-id="${row.id}" ${view.batchSelected.has(row.id) ? "checked" : ""}><span><strong>${row.id}</strong><small>${esc(row.meta.dept)}</small></span><span class="badge clean">${row.summary.total} 项</span></label>`).join("")}</div></section>
      <section class="panel"><div class="panel-h"><div><h2>科室结果</h2><p>${batchResult ? `已处理 ${batchResult.cases} 份病历 · 规则耗时 ${batchResult.elapsed_ms} ms` : "运行质控后显示科室和病例结果"}</p></div>
      ${batchResult?.run_key ? `<a class="btn" href="#run/${esc(batchResult.run_key)}">${icon("runs",16)} 查看运行快照</a>` : '<a class="link" href="#runs">运行记录</a>'}</div>
      ${batchResult ? `<div class="table-wrap"><table><thead><tr><th>科室</th><th>病例</th><th>形式</th><th>内涵</th><th>高风险</th></tr></thead><tbody>${batchResult.departments.map(row => `<tr><td>${esc(row.name)}</td><td>${row.cases}</td><td>${row.form}</td><td>${row.content}</td><td>${row.high}</td></tr>`).join("")}</tbody></table></div>
       <div class="batch-results">${batchResult.results.map(row => `<a href="#case/${row.case_id}"><strong>${row.case_id}</strong><span>${row.summary.total} 条缺陷 ${icon("chevron", 15)}</span></a>`).join("")}</div>` : empty("尚未运行批量任务。")}</section>
    </div>`;
}

function rules() {
  return page("质控规则库", `${allRules.length} 条规则覆盖文书要素、时效与跨文书一致性。`) +
    `<section class="panel"><div class="toolbar"><label class="search">${icon("search", 17)}<input id="ruleQuery" value="${esc(view.ruleQuery)}" placeholder="搜索规则、出处或编号" aria-label="搜索规则"></label>
      <select id="ruleLayer" aria-label="筛选规则类型"><option value="">全部类型</option><option value="form" ${view.ruleLayer === "form" ? "selected" : ""}>形式质控</option><option value="content" ${view.ruleLayer === "content" ? "selected" : ""}>内涵质控</option></select>
     </div><div id="ruleRows">${rowsForRules()}</div></section>`;
}

function rowsForRules() {
  const rows = allRules.filter(item => (!view.ruleLayer || item.layer === view.ruleLayer) &&
      [item.id,item.title,item.source.title,item.source.clause].join(" ").toLowerCase().includes(view.ruleQuery.toLowerCase().trim()));
  return `<p class="table-count">${rows.length} 条匹配规则</p><div class="rules-list">${rows.map(item => `<details><summary><span class="rule-code">${esc(item.id)}</span><strong>${esc(item.title)}</strong>${severity(item.severity)}</summary>
    <div><p>${esc(item.advice)}</p><a class="source" href="${esc(item.source.url)}" ${item.source.url.startsWith("https") ? 'target="_blank" rel="noopener noreferrer"' : ""}>${icon("external",15)} ${esc(item.source.title)} · ${esc(item.source.clause)}</a><small>${esc(item.source.kind)}</small></div>
    </details>`).join("")}</div>${rows.length ? "" : empty("没有匹配的规则。")}`;
}

function pagination(kind, data) {
  if (data.total <= data.limit && data.offset === 0) return "";
  return `<div class="pagination" aria-label="分页"><span>${data.total ? data.offset + 1 : 0}–${Math.min(data.offset + data.limit, data.total)} / ${data.total}</span>
    <button class="btn" data-page-kind="${kind}" data-offset="${Math.max(0, data.offset - data.limit)}" ${data.offset ? "" : "disabled"}>上一页</button>
    <button class="btn" data-page-kind="${kind}" data-offset="${data.offset + data.limit}" ${data.offset + data.limit < data.total ? "" : "disabled"}>下一页</button></div>`;
}

function runHistory() {
  return page("运行记录", "回看单份和批量质控当时的缺陷、规则版本与病例指纹。",
    `<a class="btn primary" href="#batch">${icon("batch",16)} 启动批量质控</a>`) +
    `<section class="panel history-panel"><form class="toolbar history-filters" id="runFilters">
       <label>运行类型 <select name="kind"><option value="">全部运行</option>${["single","batch"].map(kind => `<option value="${kind}" ${runFilters.kind === kind ? "selected" : ""}>${words[kind]}</option>`).join("")}</select></label>
       <label>病例编号 <input type="search" name="case_id" maxlength="32" value="${esc(runFilters.case_id)}" placeholder="如 RX-001"></label>
       <button class="btn primary" type="submit">筛选运行</button><button class="btn quiet" type="button" data-clear-filters="runs">清空</button>
    </form><div class="panel-h"><div><h2>归档快照</h2><p>共 ${runs.total} 条记录，时间为 UTC</p></div></div>
    ${runs.runs.length ? `<div class="table-wrap"><table><thead><tr><th>运行编号</th><th>类型</th><th>时间</th><th>病例</th><th>缺陷</th><th>高风险</th><th>规则版本</th><th>归档状态</th></tr></thead><tbody>
      ${runs.runs.map(item => `<tr><td><a class="case-code" href="#run/${esc(item.run_key)}">${esc(item.run_key)}</a></td><td>${words[item.kind] || esc(item.kind)}</td><td class="tabular">${utc(item.at)}</td><td class="tabular">${item.case_count}</td><td class="tabular">${item.total}</td><td class="tabular">${item.high ?? "—"}</td><td>${esc(item.rule_version)}</td><td><span class="badge ${item.snapshot_available ? "archive-ready" : "clean"}">${item.snapshot_available ? "有证据" : "旧版摘要"}</span></td></tr>`).join("")}
      </tbody></table></div>` : empty("没有匹配的运行记录。单份或批量质控成功后会自动归档。")}
      ${pagination("runs", runs)}</section>`;
}

function runInspection() {
  const historyLink = view.section === "case" ? "" : `<a class="btn" href="#runs">${icon("back",16)} 运行记录</a>`;
  if (!run.snapshot_available) {
    return page(run.run_key, `${words[run.kind] || esc(run.kind)} · ${utc(run.created_at)} UTC · 规则 ${esc(run.rule_version)}`, historyLink) +
      `<section class="panel legacy-panel"><h2>旧版运行摘要</h2><p>当时记录了 ${run.total} 条缺陷，旧版没有保存证据快照。</p>
      <dl><dt>病例</dt><dd><a class="case-code" href="#case/${esc(run.case_id)}">${esc(run.case_id)}</a></dd><dt>病例指纹</dt><dd><code>${esc(run.record_digest)}</code></dd></dl></section>`;
  }
  const snapshot = run.snapshot;
  const totals = snapshot.cases.reduce((out, item) => {
    out.form += item.summary.form;
    out.content += item.summary.content;
    out.high += item.summary.high;
    return out;
  }, {form:0, content:0, high:0});
  const actions = `<div class="actions">${historyLink}<a class="btn" href="${view.section==="case"?esc(caseLink(view.caseId,"runs",run.run_key,"tasks")):"#tasks/from/"+esc(run.run_key)}">${icon("tasks",16)} 建立整改任务</a><a class="btn primary" href="/api/export/runs/${esc(run.run_key)}" download>${icon("download",16)} 导出 JSON</a></div>`;
  return page(run.run_key, `${words[snapshot.kind]} · ${utc(snapshot.created_at)} UTC · 规则 ${esc(snapshot.rule_version)}`, actions) +
    `<section class="record-summary">
      <div><span>快照病例</span><b>${snapshot.cases.length}</b></div><div><span>高风险发现</span><b>${totals.high}</b></div>
      <div><span>形式缺陷</span><b>${totals.form}</b></div><div><span>内涵缺陷</span><b>${totals.content}</b></div>
    </section>
    <section class="panel history-panel"><div class="panel-h"><div><h2>证据快照</h2><p>保存的是运行当时的规则与原文片段。当前人工复核显示在病例页。</p></div><span class="badge archive-ready">${icon("shield",13)} 指纹已核对</span></div>
      <details class="snapshot-integrity"><summary>查看 SHA-256</summary><code>${esc(run.payload_digest)}</code></details>
      <div class="snapshot-cases">
      ${snapshot.cases.map((item, index) => `<details class="snapshot-case" ${index === 0 ? "open" : ""}>
        <summary><span class="snapshot-case-id">${esc(item.case_id)}</span><span>${esc(item.department)}</span><span class="badge clean">${item.summary.total} 项缺陷</span></summary>
        <div class="snapshot-body">
          <div class="snapshot-meta"><span>病例指纹 <code>${esc(item.record_digest)}</code></span><a class="link" href="#case/${esc(item.case_id)}">查看当前病例 ${icon("arrow",14)}</a></div>
          ${item.findings.length ? `<div class="snapshot-findings">${item.findings.map(finding => `<article class="snapshot-finding"><div class="snapshot-heading"><div>${severity(finding.severity)} <span class="rule-code">${esc(finding.rule_id)}</span><h3>${esc(finding.title)}</h3></div><a class="link" href="${esc(caseLink(item.case_id,"finding",finding.id,"review"))}">进入当前复核 ${icon("arrow",14)}</a></div>
            <div class="snapshot-evidence">${finding.evidence.map(anchor => `<div><small>${esc(anchor.document)} / ${esc(anchor.field)}</small><blockquote>${esc(anchor.excerpt)}</blockquote></div>`).join("")}</div>
            <p class="snapshot-source">${esc(finding.source.title)} · ${esc(finding.source.clause)}</p></article>`).join("")}</div>` : '<p class="snapshot-source">本次运行未发现异常。</p>'}
        </div></details>`).join("")}</div>
    </section>`;
}

function auditPage() {
  const query = new URLSearchParams({...auditFilters, offset:0}).toString();
  return page("审计记录", "按时间回看人工采纳、申诉和恢复待复核的处理记录。",
    `<a class="btn primary" href="/api/export/audit?${esc(query)}" download>${icon("download", 16)} 导出 CSV</a>`) +
    `<section class="panel history-panel"><form class="toolbar history-filters" id="auditFilters">
      <label>病例、规则或说明 <input type="search" name="q" maxlength="100" value="${esc(auditFilters.q)}" placeholder="搜索审计记录"></label>
      <label>复核状态 <select name="decision"><option value="">全部操作</option>${["accepted","appealed","pending"].map(status => `<option value="${status}" ${auditFilters.decision === status ? "selected" : ""}>${status === "pending" ? "恢复待复核" : words[status]}</option>`).join("")}</select></label>
      <label>起始日 <input type="date" name="since" value="${esc(auditFilters.since)}"></label><label>结束日 <input type="date" name="until" value="${esc(auditFilters.until)}"></label>
      <button class="btn primary" type="submit">应用筛选</button><button class="btn quiet" type="button" data-clear-filters="audit">清空</button>
    </form><div class="panel-h"><div><h2>处理日志</h2><p>${audit.total} 条记录，日期和时间为 UTC</p></div></div>
    ${audit.events.length ? `<div class="table-wrap"><table><thead><tr><th>时间</th><th>病例</th><th>规则</th><th>复核决定</th><th>规则版本</th><th>说明</th></tr></thead><tbody>
      ${audit.events.map(item => `<tr><td class="tabular">${utc(item.at)}</td><td><a class="case-code" href="#case/${esc(item.case_id)}/${encodeURIComponent(item.finding_id)}">${esc(item.case_id)}</a></td><td>${esc(item.finding_id.split(":")[1])}</td><td>${stateTag(item.decision)}</td><td title="${esc(item.record_digest || "")}">${esc(item.rule_version || "旧版未记录")}</td><td class="audit-note">${esc(item.note || "—")}</td></tr>`).join("")}</tbody></table></div>` : empty("没有匹配的人工操作。可调整筛选，或在病历页采纳或申诉一项发现。")}
    ${pagination("audit", audit)}</section>`;
}

function guide() {
  return page("使用说明", "模拟数据规范与评测口径。", `<button class="btn primary" data-run-eval>${icon("refresh",16)} 复算评测</button>`) +
    `<section class="panel guide"><h2>证据核对流程</h2><ol><li>从病历库选择一份病例，运行质控。</li><li>打开缺陷发现，点击原文片段回到对应字段。</li><li>确认后采纳。若发现与资料不符，填写理由后申诉。</li><li>在审计记录中查看状态变更并导出 CSV。</li></ol>
    <h2 id="form">模拟记录与形式规则</h2><p>住院病例包括入院、首次病程、出院三类文书。演示具备操作和检验时，检查相应模拟字段。必填、日期与整数格式采用项目数据字典。带规范来源的条款可以跳转到原文。</p>
    <h2 id="content">跨文书一致性</h2><p>一致性问题关联同一病例明确对应的记录或事件。变更、部位差异和时序问题都须人工核对。结果供质控员参考，不改变原病历。</p>
    <h2>评测口径</h2><p>使用合成病历与独立标注，校验形式和内涵的缺陷检出、误报、原文定位及规则依据映射。</p>
    ${evalResult ? `<div class="table-wrap"><table><thead><tr><th>病例</th><th>形式检出</th><th>内涵检出</th><th>定位</th><th>来源映射</th></tr></thead><tbody><tr><td>${evalResult.cases}</td><td>${pct(evalResult.layers.form.recall)}</td><td>${pct(evalResult.layers.content.recall)}</td><td>${pct(evalResult.location)}</td><td>${pct(evalResult.citation_mapping)}</td></tr></tbody></table></div><p>${esc(evalResult.scope)}</p>` : ""}</section>`;
}

async function action(event) {
  if (view.section === "recheck") return rechecks.handleClick(event);
  if (view.section === "planner") return planner.click(event);
  if (view.section === "applicability") return applicability.click(event);
  if (view.section === "release-gate") return releaseGate.click(event);
  if (view.section === "adjudication") return adjudication.click(event);
  if (view.section === "intake-compare") return intakeCompare.click(event);
  if (view.section === "intake") return intake.click(event);
  if (view.section === "tasks" || view.caseStep==="snapshot-task") return taskDesk.click(event);
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  const sequence = routeSequence;
  try {
    if (data.roundAction!==undefined && roundEntry && view.caseStep==="review") {
      const finding=detail.review.findings.find(f=>f.id===view.finding);
      const item=locateRound(roundEntry,detail.review,finding);
      if(!item) {await route();return;}
      const input=app.querySelector("[data-round-note]");
      const note=data.roundAction==="hold"?input.value.trim():"";
      if(data.roundAction==="hold"&&!note) {input.focus();notice("请填写下一步要核对的事项。",true);return;}
      button.disabled=true;
      let conflict=false;
      const draftKey=noteKey(roundEntry,detail.review,finding);
      try {
        await request("/api/handovers/"+roundEntry.id+"/followups",{token:crypto.randomUUID(),finding_id:item.finding_id,
          record_digest:item.record_digest,rule_version:item.rule_version,event_id:item.event_id,
          marker_id:item.marker_id,action:data.roundAction,note});
        try {sessionStorage.removeItem(draftKey);} catch {}
      } catch(error) {
        if(error.status!==409) throw error;
        conflict=true;
      }
      if(sequence!==routeSequence) return;
      const reloaded=routeSequence+1;
      await route();
      if(reloaded!==routeSequence) return;
      // The rerender removed the submitted button. Continue at the next available task.
      const destination=conflict ? ".round-note button,.round-mark summary" :
        data.roundAction==="hold" ? "[data-round-next]" : "button[data-decision]:not(:disabled)";
      (app.querySelector(destination) || app.querySelector(".round-route a"))?.focus();
      notice(conflict?"状态已更新，请核对当前登记。":data.roundAction==="hold"?"已留待补证。":"已放回本轮。",conflict);
    } else if(data.roundNext!==undefined && roundEntry) {
      const live=await request("/api/handovers/"+roundEntry.id);
      if(sequence!==routeSequence) return;
      const next=live.round.ready[0];
      if(next?.finding_id===view.finding) {await route();notice("本项又成为当前待办，请核对。");}
      else location.hash=next?queueReview(next,{...live.sheet.scope,handover:live.id}):roundSheet(live.id);
    } else if (data.freezeShift!==undefined || data.receiveShift!==undefined) {
      const select=button.closest(".shift-actions").querySelector("select");
      if(!select.value) { select.focus();notice("请先选择实际班次。",true);return; }
      button.disabled=true;
      const frozen=data.freezeShift!==undefined;
      const saved=frozen ? await request("/api/handovers",{token:handoverToken,scope:queueReport.scope,digest:queueReport.digest,shift:select.value})
        : await request("/api/handovers/"+queueReport.id+"/receipt",{digest:queueReport.current.digest,shift:select.value});
      if(sequence!==routeSequence) return;
      if(frozen) location.hash=archiveLink(saved.id);
      else {await route();notice("已保存接班时的对照。");}
    } else if (data.queueExport!==undefined) {
      await exportQueue(view.queueScope,queueReport);
    } else if (data.queueRefresh!==undefined) {
      await route();
    } else if (data.queueNext!==undefined) {
      const scope=view.queueScope, current=view.finding;
      const loaded=await readQueue(scope,request);
      if(sequence!==routeSequence) return;
      const next=loaded.rows[0];
      if(next?.finding_id===current) {
        await route();
        notice("这项发现已恢复待复核，请核对最新登记。");
      } else {
        location.hash=next ? queueReview(next,{...scope,page:1}) : queueLink({...scope,page:1});
      }
    } else if (data.casePrint !== undefined && view.section === "case") {
      window.print();
    } else if (data.pageKind) {
      button.disabled = true;
      await refreshArchive(data.pageKind, {offset:Number(data.offset)}, ".pagination button:not([disabled])");
    } else if (data.clearFilters) {
      const defaults = data.clearFilters === "runs" ? {kind:"", case_id:""} : {q:"", decision:"", since:"", until:""};
      await refreshArchive(data.clearFilters, {...defaults, offset:0}, ".history-filters input");
    } else if (data.overviewFilter || data.overviewDept) {
      view.dept = data.overviewDept || "";
      view.filter = data.overviewFilter === "all" ? "" : data.overviewFilter || "";
      view.caseQuery = "";
      view.libraryPage = 1;
      location.hash = libraryLink();
    } else if (data.libraryPage) {
      view.libraryPage = Number(data.libraryPage);
      $("#caseRows").innerHTML = rowsForLibrary();
      updateLocation(libraryLink());
      syncNavigation();
      app.querySelector("[data-library-page]:not(:disabled)")?.focus({preventScroll:true});
    } else if (data.findLayer !== undefined) {
      view.findingLayer = data.findLayer;
      updateLocation(caseLink(view.caseId));
      render();
      app.querySelector(`[data-find-layer="${CSS.escape(view.findingLayer)}"]`)?.focus({preventScroll:true});
    } else if (data.runCase !== undefined) {
      button.disabled = true;
      const caseId = view.caseId;
      const reviewed = await request(`/api/cases/${encodeURIComponent(caseId)}/review`, {});
      await loadCases();
      if (sequence !== routeSequence) return;
      detail.review = reviewed;
      view.lastRun = reviewed.run_key || "";
      if (view.lastRun) sessionStorage.setItem("case-run:"+caseId,view.lastRun);
      render();
      app.querySelector("[data-run-case]")?.focus({preventScroll:true});
      notice(`本次质控已完成，发现 ${detail.review.summary.total} 项。`);
    } else if (data.appeal !== undefined || data.cancelAppeal !== undefined) {
      view.editDecision = data.appeal !== undefined;
      if (!view.editDecision) appealDrafts.delete(reviewDraftKey(detail.review.findings.find(f=>f.id===view.finding)));
      render();
      if (view.editDecision) $("#appealNote").focus();
      else $("[data-appeal]")?.focus();
    } else if (data.decision) {
      button.disabled = true;
      await feedback(data.decision, "");
    } else if (data.batchAll !== undefined || data.batchClear !== undefined) {
      view.batchSelected = new Set(data.batchAll !== undefined ? cases.map(row => row.id) : []);
      render();
    } else if (data.runBatch !== undefined) {
      button.disabled = true;
      button.textContent = "正在质控…";
      const result = await request("/api/batch", {case_ids:[...view.batchSelected]});
      await loadCases();
      if (sequence !== routeSequence) return;
      batchResult = result;
      render();
      app.querySelector("[data-run-batch]")?.focus({preventScroll:true});
      notice(`已完成 ${batchResult.cases} 份病历的质控。`);
    } else if (data.runEval !== undefined) {
      button.disabled = true;
      const result = await request("/api/evaluation");
      if (sequence !== routeSequence) return;
      evalResult = result;
      render();
      notice("已按锁定标注复算。");
    }
  } catch (error) {
    button.disabled = false;
    if (sequence === routeSequence) notice(error.message, true);
  }
}

async function refreshArchive(kind, changes, focusTarget) {
  const sequence = routeSequence;
  const revision = ++archiveRequest;
  const current = kind === "runs" ? runFilters : auditFilters;
  const checked = {...current, ...changes};
  const result = await request(`/api/${kind}?` + new URLSearchParams(checked));
  if (sequence !== routeSequence || revision !== archiveRequest) return;
  Object.assign(current, checked);
  if (kind === "runs") runs = result;
  else audit = result;
  render();
  app.querySelector(focusTarget)?.focus({preventScroll:true});
}

async function feedback(decision, note) {
  const {caseId, finding: findingId} = view;
  const sequence = routeSequence;
  const finding = detail.review.findings.find(item => item.id === findingId);
  if (!finding) return;
  const draftKey = reviewDraftKey(finding);
  const path = `/api/cases/${encodeURIComponent(caseId)}`;
  let conflict;
  try {
    await request(path + "/feedback", {finding_id:findingId, decision, note,
      expected_event_id:finding.disposition.id ?? null,
      expected_rule_version:detail.review.rule_version, expected_record_digest:detail.review.record_digest});
  } catch (error) {
    if (error.status !== 409) throw error;
    conflict = error;
  }
  if (!conflict) appealDrafts.delete(draftKey);
  const [loaded,handover]=await Promise.all([
    request(path),view.fromQueue && view.queueScope.handover ? request("/api/handovers/"+view.queueScope.handover) : null
  ]);
  await loadCases();
  if (sequence !== routeSequence) return;
  detail = loaded;
  roundEntry=handover;
  if (view.finding === findingId && !conflict) view.editDecision = false;
  render();
  if (conflict && view.editDecision) {
    const textarea = app.querySelector("#appealNote");
    if (textarea) {
      textarea.value = note;
      textarea.focus();
    }
  } else if (view.finding === findingId) {
    const next = view.fromQueue && app.querySelector("[data-round-next],[data-queue-next]");
    (next || app.querySelector("button[data-decision]:not(:disabled),[data-appeal]"))?.focus({preventScroll:true});
  }
  notice(conflict ? conflict.message : `已记录 · ${words[decision]}`, Boolean(conflict));
}

app.addEventListener("click", action);
app.addEventListener("submit", async event => {
  const id = event.target.id;
  if (id === "desk-handover-lookup") {
    event.preventDefault();
    const form = event.target;
    const status = form.nextElementSibling;
    const number = form.elements.code.value.normalize("NFKC").trim().toUpperCase().replace(/^H-/, "");
    if (!/^[1-9][0-9]{0,17}$/.test(number)) {
      status.textContent = "请输入交班号，例如 H-1。";
      form.elements.code.focus();
      return;
    }
    const code = "H-" + number;
    const submit = form.querySelector("button");
    if (submit.disabled) return;
    submit.disabled = true;
    status.textContent = "正在调阅…";
    try {
      await request("/api/handovers/" + code);
      if (form.isConnected && form.closest("details")?.open!==false && form.elements.code.value.normalize("NFKC").trim().toUpperCase().replace(/^H-/, "")===number) location.hash = archiveLink(code);
    } catch (error) {
      status.textContent = error.status === 404 ? "此工作库没有这份底单，请核对编号或浏览交班簿。" : error.message;
    } finally { submit.disabled = false; }
    return;
  }
  if (view.section === "applicability") return applicability.submit(event);
  if (view.section === "release-gate") return releaseGate.submit(event);
  if (view.section === "adjudication") return adjudication.submit(event);
  if (view.section === "intake-compare") return intakeCompare.submit(event);
  if (view.section === "intake") return intake.submit(event);
  if (view.section === "tasks" || view.caseStep==="snapshot-task") return taskDesk.submit(event);
  if (!["appeal","runFilters","auditFilters"].includes(id)) return;
  event.preventDefault();
  const sequence = routeSequence;
  const submit = event.target.querySelector('button[type="submit"], button:not([type])');
  if (submit) submit.disabled = true;
  try {
    if (id === "appeal") await feedback("appealed", $("#appealNote").value);
    else await refreshArchive(id === "runFilters" ? "runs" : "audit",
      {...Object.fromEntries(new FormData(event.target)), offset:0}, ".history-filters input");
  } catch (error) {
    if (sequence === routeSequence) notice(error.message, true);
  } finally {
    if (submit) submit.disabled = false;
  }
});
app.addEventListener("input", event => {
  if(event.target.matches("[data-round-note]")&&roundEntry&&view.caseStep==="review") {
    const finding=detail.review.findings.find(f=>f.id===view.finding);
    try {sessionStorage.setItem(noteKey(roundEntry,detail.review,finding),event.target.value);} catch {}
    return;
  }
  if (view.section === "release-gate") return releaseGate.input(event);
  if (view.section === "adjudication") return adjudication.input(event);
  if (view.section === "intake") return intake.input(event);
  if (view.section === "tasks" || view.caseStep==="snapshot-task") return taskDesk.input(event);
  if (view.section === "recheck") rechecks.handleInput(event);
  const {id,value} = event.target;
  if (id==="appealNote") {
    const finding = detail.review.findings.find(f=>f.id===view.finding);
    if (finding) appealDrafts.set(reviewDraftKey(finding),value);
  } else if (id === "caseQuery") {
    view.caseQuery = value;
    view.libraryPage = 1;
    updateLocation(libraryLink());
    syncNavigation();
    $("#caseRows").innerHTML = rowsForLibrary();
  } else if (id === "ruleQuery") {
    view.ruleQuery = value;
    $("#ruleRows").innerHTML = rowsForRules();
  }
});
app.addEventListener("change", event => {
  if (view.section === "release-gate") return releaseGate.change(event);
  if (view.section === "adjudication") return adjudication.change(event);
  if (view.section === "intake-compare") return intakeCompare.change(event);
  if (view.section === "intake") return intake.change(event);
  if (view.section === "tasks" || view.caseStep==="snapshot-task") return taskDesk.change(event);
  if (view.section === "recheck") rechecks.handleChange(event);
  if (view.section === "planner") planner.change(event);
  const {id,value,checked,dataset} = event.target;
  if(dataset.queueFilter && view.section==="review-queue") {
    location.hash=queueLink({...view.queueScope,[dataset.queueFilter]:value,page:1});
  } else if (id === "dept" || id === "risk") {
    view[id === "risk" ? "filter" : id] = value;
    view.libraryPage = 1;
    updateLocation(libraryLink());
    syncNavigation();
    $("#caseRows").innerHTML = rowsForLibrary();
    $("#libraryQueueLink").href = libraryQueueLink();
  } else if (id === "ruleLayer") {
    view.ruleLayer = value;
    $("#ruleRows").innerHTML = rowsForRules();
  } else if (dataset.batchId) {
    const position = app.querySelector(".select-list")?.scrollTop || 0;
    if (checked) view.batchSelected.add(dataset.batchId);
    else view.batchSelected.delete(dataset.batchId);
    render();
    app.querySelector(".select-list").scrollTop = position;
    app.querySelector(`[data-batch-id="${CSS.escape(dataset.batchId)}"]`)?.focus({preventScroll:true});
  }
});
document.querySelector(".skip").addEventListener("click",event=>{
  event.preventDefault();
  $("#workspace").focus();
});
window.addEventListener("hashchange", route);

try {
  await loadCases();
  await route();
} catch (error) {
  app.innerHTML = page("没有连接到本地数据", esc(error.message), '<button class="btn" id="retry">重试</button>');
  $("#retry").addEventListener("click", () => location.reload());
}
