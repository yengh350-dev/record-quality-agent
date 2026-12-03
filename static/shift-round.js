import {queueReview} from "./review-queue.js";

const dateFormat=new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",
  hour:"2-digit",minute:"2-digit",hour12:false,timeZoneName:"short"});
const riskLabel={high:"文书高风险",medium:"文书中风险",low:"文书提示"};
const sourceLabel={added:"新增待办",pending:"原单待办"};
const documentNames=row=>row.documents.join("、");
const pathFor=(entry,row)=>queueReview(row,{...entry.sheet.scope,handover:entry.id});
export const roundSheet=id=>"#review-queue/archive/"+encodeURIComponent(id);
const logLink=(key,offset=0)=>roundSheet(key)+"/followups"+(offset?"?offset="+offset:"");

export function roundLead(entry,{esc,icon}) {
  const {ready,held}=entry.round;
  const row=ready[0];
  const next=row?`<div class="round-next"><div class="round-line"><span class="round-risk risk-${row.severity}">${esc(riskLabel[row.severity])}</span>
    <span class="round-origin">${sourceLabel[row.source]} · ${esc(row.case_id)}</span></div>
    <h3>${esc(row.title)}</h3><p class="round-docs">${icon("audit",15)} ${esc(documentNames(row))}</p>
    <a class="btn primary" href="${esc(pathFor(entry,row))}">核对这一项 ${icon("arrow",15)}</a></div>`:
    `<p class="round-empty">${held.length?"本轮其余项目已阅。展开待补证事项，回看跟进便笺。":"当前没有可直接办理的待复核发现。"}</p>`;
  const heldRows=held.map(r=>`<li><a href="${esc(pathFor(entry,r))}">${esc(r.case_id)} · ${esc(r.title)}</a><p>${esc(r.note)}</p></li>`).join("");
  return `<section class="round-front"><header><h2>下一项文书核对</h2><span>${ready.length} 项可办理</span></header>
    ${next}<details class="round-order"><summary>查看阅办顺序</summary><p>先按文书风险排序，同风险先看交班后新增待办，再按病案号和规则号排序。待补证事项在下栏跟进。</p></details>
    <div class="round-notebook"><details ${held.length&&!row?"open":""}><summary>${icon("audit",16)} 待补证 <b>${held.length}</b></summary>
    ${held.length?`<ul>${heldRows}</ul>`:"<p>本单暂无待补证便笺。</p>"}</details>
    <a href="${logLink(entry.id)}">跟进记录 ${icon("chevron",12)}</a></div></section>`;
}

export function roundHistory(id,log,{esc}) {
  const rows=log.items.map(r=>`<li><time>${esc(dateFormat.format(new Date(r.at)))}</time><div><b>${r.action==="hold"?"标为待补证":"放回本轮"}</b>
    <small>${esc(r.finding)} · 规则 ${esc(r.rule_version)}</small>${r.note?`<p>${esc(r.note)}</p>`:""}</div></li>`).join("");
  return `<section class="shift-sheet"><header class="queue-heading"><div><h1>跟进记录</h1><p>交班底单 ${esc(id)} · 共 ${log.total} 条登记</p></div></header>
    ${rows?`<ol class="round-history">${rows}</ol>`:"<p class='round-empty'>此底单尚无跟进便笺。</p>"}
    <nav class="queue-pages">${log.offset?`<a href="${logLink(id,Math.max(0,log.offset-log.limit))}">上一页</a>`:""}
    ${log.offset+log.items.length<log.total?`<a href="${logLink(id,log.offset+log.limit)}">下一页</a>`:""}</nav></section>`;
}

export function locateRound(entry,review,finding) {
  const same=r=>r.finding_id===finding.id && r.record_digest===review.record_digest &&
    r.rule_version===review.rule_version && r.event_id===(finding.disposition.id??null);
  return entry.round.ready.find(same)||entry.round.held.find(same);
}

export function noteKey(entry,review,finding) {
  return "clinical-handover-draft/"+[entry.id,entry.fingerprint,review.record_digest,review.rule_version,finding.id].join("/");
}

export function roundBar(entry,review,finding,{esc,icon}) {
  const current=locateRound(entry,review,finding);
  const next=entry.round.ready.find(r=>r.finding_id!==finding.id);
  const advance=(!current||current.note) && next ? '<button class="btn primary" data-round-next>继续核对下一项</button>':"";
  return `<aside class="round-return"><div class="round-route">${icon("audit",16)} <b>接班阅办 · ${esc(entry.id)}</b>
    <span>可办理 ${entry.round.ready.length} · 待补证 ${entry.round.held.length}</span>
    <a href="${roundSheet(entry.id)}">返回接班对照</a>${advance}</div></aside>`;
}

export function followupPanel(entry,review,finding,esc) {
  const current=locateRound(entry,review,finding);
  const held=Boolean(current?.note);
  let followup="";
  if(current && held) {
    followup=`<div class="round-note"><b>待补证便笺</b><p>${esc(current.note)}</p><button class="btn" data-round-action="resume">放回本轮</button></div>`;
  } else if(current) {
    let draft="";
    try {draft=sessionStorage.getItem(noteKey(entry,review,finding)) || "";} catch {}
    followup=`<details class="round-mark" ${draft?"open":""}><summary>留待补证</summary><label>下一步需要核对什么
      <textarea maxlength="240" rows="2" data-round-note placeholder="例如：待核对合成出院记录中的部位与操作记录。">${esc(draft)}</textarea></label>
      <button class="btn" data-round-action="hold">保存待补证便笺</button></details>`;
  }
  return followup;
}
