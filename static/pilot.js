import {digest, readReport, snapshot, taskState, meetingEntry, sameMeetingEvidence} from "./pilot-record.js";

const byId = id => document.getElementById(id);
const textNode = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
const manual = byId("manual");
const entries = [...manual.querySelectorAll("[data-task]")];
const names = entries.map(field => field.querySelector("legend").textContent);
const product = document.body.dataset.product;
const storageKey = "pilot-notes-v1/" + document.body.dataset.project;
const statusLabels = {passed:"样例符合预期", mismatch:"样例有差异", unavailable:"样例核验失败"};
let previous = null, candidate = null, measured = null, importing = 0;
let savedText = null, conflicting = false;

const meetingForm = byId("meeting-form");
let meeting = null;
function formOpinion() {
  return Object.fromEntries(new FormData(meetingForm));
}
function fillOpinion(draft) {
  meetingForm.reset();
  for (const key of ["verdict","scope","next","owner","due"]) {
    if (typeof draft?.[key] === "string") meetingForm.elements[key].value = draft[key];
  }
}
function evidenceNow() {
  return measured && {...measured,manual:notes()};
}
function meetingStatus() {
  if (!meeting) return "待登记";
  if (!measured) return "待重跑核对";
  if (!manual.checkValidity()) return "用时待核对";
  return sameMeetingEvidence(meeting,evidenceNow(),names) ? "已登记" : "依据已变";
}
function listFields(target,pairs) {
  const dl = document.createElement("dl");
  for (const [label,value] of pairs) {
    if (!value) continue;
    dl.append(textNode("dt",label),textNode("dd",value));
  }
  target.append(dl);
}
function paintMeeting() {
  const state = meetingStatus();
  byId("meter-meeting").textContent = state;
  byId("meeting-state").textContent = !meeting ?
    "由现场评审人登记试点范围、安排和核对条件。" :
    state === "已登记" ? "所用依据与本轮登记一致。" :
    state === "依据已变" ? "本轮依据已变化，请复看登记意见。" : state+"后可确认意见是否仍适用。";
  byId("meeting-state").dataset.state = state;
  byId("meeting-saved").replaceChildren();
  byId("withdraw").hidden = !meeting;
  if (!meeting) return;
  const saved = byId("meeting-saved");
  saved.dataset.state = state;
  saved.append(textNode("h3",meeting.verdict));
  listFields(saved,[["范围与理由",meeting.scope],["下一步",meeting.next],["跟进岗位",meeting.owner],["复看日期",meeting.due],["登记时间",formatDate(meeting.at)]]);
  const freeze = document.createElement("details");
  freeze.append(textNode("summary","查看登记时依据"));
  freeze.append(textNode("p",statusLabels[meeting.basis.status]+" · "+environment(meeting.basis)));
  const pairs = meeting.basis.checks.map(r=>[r.title,datedCheck(r)+" · "+r.detail]);
  if (meeting.basis.reason) pairs.push(["运行情况",meeting.basis.reason]);
  pairs.push(...meeting.basis.manual.tasks.map(r=>[r.task,r.outcome+" · "+(r.note || "尚无观察")]),
    ["当次用时",timePair(meeting.basis.manual)]);
  listFields(freeze,pairs);saved.append(freeze);
}
meetingForm.addEventListener("submit",event=>{
  event.preventDefault();
  if (!measured) {
    byId("meeting-feedback").textContent = "请先在「样例实测」运行本轮核验。失败的运行也可据实登记。";
    return;
  }
  if (!manual.checkValidity()) {
    document.querySelector(".time-fold").open=true;
    manual.reportValidity();return;
  }
  try {
    meeting = meetingEntry({...formOpinion(),at:new Date().toISOString(),basis:evidenceNow()},product,names);
    fillOpinion(meeting);
    save();
    byId("meeting-editor").open=false;
    byId("meeting-feedback").textContent="";
    byId("meeting-editor").querySelector("summary").focus();
  } catch (error) { byId("meeting-feedback").textContent=error.message; }
});
meetingForm.addEventListener("input",()=>{
  byId("meeting-feedback").textContent="意见草稿已更新。点击「登记本轮意见」后会纳入导出记录。";
  save();
});
byId("withdraw").onclick=()=>{
  if (!window.confirm("撤回本轮意见并清空意见草稿？现场证据会保留。")) return;
  meeting=null;fillOpinion(null);save();
};

function notes() {
  return {
    tasks: entries.map((f,i) => ({task:names[i], outcome:f.querySelector("select").value, note:f.querySelector("textarea").value})),
    baseline_minutes: manual.elements.baseline.valueAsNumber || null,
    workspace_minutes: manual.elements.observed.valueAsNumber || null
  };
}
function formatDate(iso) {
  return new Date(iso).toLocaleString("zh-CN",{hour12:false});
}
function timePair(n) {
  const minutes = value => value === null ? "未记录" : value + " 分钟";
  return "常规方式 "+minutes(n.baseline_minutes)+" ／ 工作台 "+minutes(n.workspace_minutes);
}
function environment(round) {
  if (!round) return "待运行";
  const mode = {trial:"现场试用库", regular:"日常工作库"}[round.workspace_mode] || "工作区未记录";
  return (round.release_version ? "程序 "+round.release_version : "程序版本未记录")+" · "+mode;
}
function datedCheck(row) {
  return row ? row.passed ? "符合预期" : "有差异" : "无结果";
}
function compareRows(target, rows) {
  const list = document.createElement("dl");
  for (const [label, before, after] of rows) {
    const block = document.createElement("div");
    block.append(textNode("dt",label), textNode("dd","上轮　"+before), textNode("dd","本轮　"+after));
    list.append(block);
  }
  target.replaceChildren(list);
}
function paintComparison() {
  const panel = byId("comparison");
  panel.hidden = !previous;
  if (!previous) return;
  byId("prior-heading").textContent = "上轮 "+formatDate(previous.ran_at)+" · "+previous.proof+"。";
  const autoRows = [["自动核验",statusLabels[previous.status], measured ? statusLabels[measured.status] : "待重新运行"]];
  autoRows.push(["实际运行环境", environment(previous), environment(measured)]);
  const matching = previous.revision && measured?.revision === previous.revision;
  if (measured?.revision && previous.revision && !matching) {
    autoRows.push(["样例版本（版本不同，分别查看）",previous.revision,measured.revision]);
  } else if (matching) {
    for (const old of previous.checks) {
      const next = measured.checks.find(check => check.title === old.title);
      autoRows.push([old.title, datedCheck(old), datedCheck(next)]);
      if (next && (old.detail !== next.detail || old.evidence !== next.evidence)) {
        autoRows.push(["样例依据变化 · "+old.title, old.detail+" "+old.evidence, next.detail+" "+next.evidence]);
      }
    }
  }
  if (previous.reason || measured?.reason) autoRows.push(["运行情况",previous.reason || "已完成",measured?.reason || (measured ? "已完成" : "待运行")]);
  function priorOpinion(round) {
    const entry = round?.meeting;
    if (!entry) return "尚无登记";
    const status = !round.manual ? "待重跑核对" : sameMeetingEvidence(entry,round,names) ? "登记依据一致" : "登记依据已变化";
    return entry.verdict+" · "+status+" · "+entry.scope+" · 下一步："+entry.next+
      (entry.owner ? " · "+entry.owner : "")+(entry.due ? " · "+entry.due : "");
  }
  const currentOpinion = measured && manual.checkValidity() ? {...evidenceNow(),meeting} : {meeting};
  autoRows.push(["评审会意见",priorOpinion(previous),priorOpinion(currentOpinion)]);
  compareRows(byId("auto-compare"), autoRows);

  const current = notes();
  const leftOpen = previous.manual.tasks.filter((old, i) => old.outcome === "需要改进" &&
    !(current.tasks[i].outcome === "符合需要" && current.tasks[i].note.trim()));
  byId("carry-forward").textContent = leftOpen.length
    ? "上轮仍待跟进 · "+leftOpen.map(row=>row.task).join("、")
    : previous.manual.tasks.some(row=>row.outcome === "需要改进")
      ? "上轮改进项均已有本轮符合需要的现场登记。" : "上轮未登记需要改进的任务。";
  function change(old, row) {
    if (old.outcome === "需要改进") {
      if (row.outcome === "符合需要" && row.note.trim()) return "本轮已记录改善";
      if (row.outcome === "需要改进") return "仍需改进";
      return "上轮问题待核实";
    }
    return row.outcome === "需要改进" ? "本轮提出改进" : "";
  }
  const describe = row => row.outcome+" · "+(row.note.trim() || "尚无观察记录");
  compareRows(byId("manual-compare"), previous.manual.tasks.map((old,i) => [
    [old.task,change(old,current.tasks[i])].filter(Boolean).join(" · "), describe(old), describe(current.tasks[i])
  ]).concat([["各轮登记用时", timePair(previous.manual), timePair(current)]]));
}
function paintReview() {
  const rows = notes().tasks;
  const evidence = rows.filter(row => row.outcome !== "未评估" && row.note.trim()).length;
  const followUp = rows.filter(row => row.outcome === "需要改进").length;
  byId("review-summary").textContent = "现场已有依据 "+evidence+" / "+rows.length+" 项 · 需要改进 "+followUp+" 项。";
  byId("meter-manual").textContent=evidence+" / "+rows.length;
  byId("meter-auto").textContent=measured ? measured.status==="unavailable" ? "未完成" : measured.checks.filter(r=>r.passed).length+" / "+measured.checks.length : "待运行";
  const gaps = [];
  for (const [i,row] of rows.entries()) {
    const liveState=taskState(row);
    const priorNeedsReview=previous?.manual.tasks[i].outcome==="需要改进" && !(row.outcome==="符合需要" && row.note.trim());
    const closed=["已有现场依据","已说明不适用"].includes(liveState);
    entries[i].closest("details").querySelector("[data-task-state]").textContent=liveState;
    if (!closed || priorNeedsReview) gaps.push({label:row.task,note:priorNeedsReview ? "上轮问题待核实 · "+liveState : liveState,
      target:"task-"+i,rank:row.outcome==="需要改进" || priorNeedsReview ? 1 : 2});
  }
  if (!measured || measured.status==="unavailable") gaps.push({label:"样例实测",note:measured?"未完成，请复查运行情况":"待运行",target:"sample",rank:measured?0:2});
  else measured.checks.forEach((row,i)=>{if(!row.passed) gaps.push({label:row.title,note:"样例有差异",target:"auto-"+i,rank:0});});
  if (meeting && meetingStatus()==="依据已变") gaps.push({label:"复看试点意见",note:"登记依据已变化",target:"meeting",rank:1});
  const links=gaps.sort((a,b)=>a.rank-b.rank).map(gap=>{
    const li=document.createElement("li"), link=document.createElement("a");
    link.href="#"+gap.target;link.dataset.tone=gap.rank;
    link.append(textNode("strong",gap.label),textNode("small",gap.note));
    li.append(link);return li;
  });
  byId("review-gaps").replaceChildren(...links);
  byId("review-gaps").hidden=!links.length;

}
function paintValues() {
  for (const field of manual.querySelectorAll("input,select,textarea")) field.parentElement.dataset.print = field.value || "未填写";
  const {baseline_minutes:before, workspace_minutes:after} = notes();
  let difference = "";
  if (manual.checkValidity() && before && after) {
    difference = before === after ? "本次两种方式用时相同" :
      "本次任务"+(after > before ? "多用 " : "少用 ")+Math.abs(after-before).toFixed(1)+" 分钟";
  }
  byId("time-difference").textContent = difference;
  paintMeeting();paintReview();paintComparison();
}
function conflictNotice() {
  conflicting = true;
  byId("save-state").textContent = "另一标签页已更新草稿。本页内容仅在这里保留，可运行样例后导出，再刷新载入另一份。";
}
function save() {
  paintValues();
  if (conflicting) return;
  try {
    if (localStorage.getItem(storageKey) !== savedText) {conflictNotice();return;}
    const value = JSON.stringify({...notes(), previous, meeting, meetingDraft:formOpinion()});
    localStorage.setItem(storageKey,value);
    savedText = value;
    byId("save-state").textContent = "现场登记已保存在此浏览器。";
  } catch {byId("save-state").textContent = "此浏览器无法保存，请导出或打印本次记录。";}
}
window.addEventListener("storage", event => {
  if ((event.key === storageKey || event.key === null) && event.newValue !== savedText) conflictNotice();
});
try {
  savedText = localStorage.getItem(storageKey);
  const old = JSON.parse(savedText);
  if (old && Array.isArray(old.tasks)) {
    meeting=meetingEntry(old.meeting,product,names);
    fillOpinion(old.meetingDraft || meeting);
    if (old.previous) {
      const restored = snapshot(old.previous,product,names);
      previous = {...restored, proof:old.previous.proof === "文件内容与导出校验值一致" ?
        "文件内容与导出校验值一致" : "旧版记录，无文件校验值"};
    }
    entries.forEach((f,i) => {
      const item = old.tasks.find(x => x.task === names[i]);
      if (!item) return;
      const select = f.querySelector("select");
      if ([...select.options].some(o => o.value === item.outcome)) select.value = item.outcome;
      if (typeof item.note === "string") f.querySelector("textarea").value = item.note.slice(0,800);
    });
    manual.elements.baseline.value = old.baseline_minutes ?? "";
    manual.elements.observed.value = old.workspace_minutes ?? "";
  }
} catch {byId("save-state").textContent = "浏览器存储不可读取，仍可完成本次评估。";}
paintValues();
manual.addEventListener("input",save);
byId("review-gaps").addEventListener("click",event=>{
  const link=event.target.closest("a");if(!link)return;
  const target=byId(link.hash.slice(1));if(!target)return;
  if(target.tagName==="DETAILS") target.open=true;
  const control=target.querySelector("select,button,summary") || target;
  if(control===target) target.tabIndex=-1;
  control.focus({preventScroll:true});
});
byId("reset").onclick = () => {
  if (!window.confirm("清空本轮的现场结论、观察和用时？")) return;
  manual.reset();save();
};

function clearMeasured() {
  measured = null;
  byId("checks").replaceChildren();
  byId("download").disabled = true;
  byId("print").disabled = true;
  byId("run-state").textContent = "";
}
byId("import-file").onchange = async event => {
  const ticket = ++importing;
  candidate = null;
  byId("accept").hidden = true;
  const file = event.target.files[0];
  if (!file) return;
  try {
    const imported = await readReport(file,product,names);
    if (ticket !== importing) return;
    candidate = imported;
    byId("import-state").textContent = formatDate(imported.ran_at)+" · "+statusLabels[imported.status]+" · "+imported.proof+"。";
    byId("accept").hidden = false;
  } catch(error) {if (ticket === importing) byId("import-state").textContent = error.message;}
};
byId("accept").onclick = () => {
  if (!candidate || byId("run").disabled) return;
  const current = notes();
  if ((previous || measured || meeting || Object.values(formOpinion()).some(Boolean) || current.tasks.some(row => row.note || row.outcome !== "未评估")
      || current.baseline_minutes || current.workspace_minutes) &&
    !window.confirm("开始新一轮会清空本轮结果与现场草稿，并采用选定的上轮记录。请先导出需要留存的本轮内容。继续？")) return;
  previous = candidate;candidate = null;meeting=null;fillOpinion(null);
  manual.reset();clearMeasured();
  byId("import-file").value = "";
  byId("accept").hidden = true;
  byId("import-state").textContent = "";
  byId("handoff").open = false;
  byId("run").textContent = "运行本轮样例核验";
  save();
  byId("comparison").focus();
};
byId("detach").onclick = () => {
  if (!window.confirm("移除上轮参照？本轮登记会保留。")) return;
  previous = null;save();
  byId("handoff").querySelector("summary").focus();
};

async function run() {
  const trigger = byId("run");
  trigger.disabled = true;byId("accept").disabled = true;
  clearMeasured();paintValues();
  byId("run-state").textContent = "正在复算样例…";
  try {
    const response = await fetch("/api/trial-checks",{cache:"no-store"});
    if (!response.ok) throw new Error("核验服务暂时无法完成，请重试。");
    const data = await response.json();
    const result = {...data, status:data.checks.every(row=>row.passed) ? "passed" : "mismatch"};
    snapshot({...result, manual:{tasks:names.map(task=>({task,outcome:"未评估",note:""})), baseline_minutes:null, workspace_minutes:null}},product,names);
    const list = document.createDocumentFragment();
    for (const [index,row] of data.checks.entries()) {
      const article = document.createElement("article"), heading = textNode("h3",row.title);
      article.id = "auto-"+index;
      const verdict = textNode("span",datedCheck(row));
      verdict.className = row.passed ? "mark" : "mark fail";heading.prepend(verdict);
      article.append(heading,textNode("p",row.detail),textNode("p",row.evidence));
      const links = document.createElement("div");links.className = "row-links";
      for (const dest of row.links) {
        const a = textNode("a",dest.text);a.href = dest.href;
        if (!dest.href.startsWith("/api/")) {a.target = "_blank";a.rel = "noopener";}
        links.append(a);
      }
      article.append(links);list.append(article);
    }
    measured = result;byId("checks").append(list);
    byId("run-state").textContent = formatDate(data.ran_at)+" · "+data.checks.filter(c=>c.passed).length+" / "+data.checks.length+" 项符合预期 · "+environment(result);
  } catch(error) {
    const reason = error.message || "读取失败，请重试。";
    measured = {product,revision:null,ran_at:new Date().toISOString(),status:"unavailable",reason,checks:[]};
    byId("run-state").textContent = reason+" 本次失败可连同现场记录一起导出。";
  } finally {
    byId("download").disabled = false;byId("print").disabled = false;
    trigger.disabled = false;byId("accept").disabled = false;trigger.textContent = "重新运行核验";
    paintValues();
  }
}
byId("run").onclick = run;
let printOpened=[];
window.addEventListener("beforeprint", () => {
  printOpened=[...document.querySelectorAll(".task-fold,.time-fold,#compare-rows")].filter(el=>!el.open);
  const frozen=byId("meeting-saved").querySelector("details");
  if (frozen && meetingStatus()!=="已登记" && !frozen.open) printOpened.push(frozen);
  printOpened.forEach(el=>el.open=true);
});
window.addEventListener("afterprint", () => {printOpened.forEach(el=>el.open=false);printOpened=[];});
function validManual() {
  if (!manual.checkValidity()) document.querySelector(".time-fold").open=true;
  return manual.reportValidity();
}
byId("print").onclick = () => {if (validManual()) window.print();};
byId("download").onclick = async () => {
  if (!measured || !validManual()) return;
  const current = notes();
  const record = {schema:"local-pilot/v2",...measured,scope:byId("scope").textContent,manual:current,
    exported_at:new Date().toISOString(), previous, meeting, follow_up:current.tasks.map(row => ({task:row.task, state:taskState(row)}))};
  try {
    record.sha256 = await digest(record);
    const blob = new Blob([JSON.stringify(record,null,2)], {type:"application/json;charset=utf-8"});
    const url = URL.createObjectURL(blob), a = document.createElement("a");a.href = url;
    a.download = product+"-试用记录-"+record.exported_at.replace(/[:.]/g,"-")+".json";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  } catch {byId("save-state").textContent = "无法生成带校验值的文件，请使用本机地址重新打开，或先打印记录。";}
};
