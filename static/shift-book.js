import {roundLead} from "./shift-round.js";
import {queueLink, queueReview} from "./review-queue.js";

export const archiveLink = (id="") => "#review-queue/archive"+(id?"/"+encodeURIComponent(id):"");
const states = [
  ["pending","原单仍待复核"], ["registered","原单已登记决定"],
  ["unmatched","原单需重新核对"], ["added","范围内新增待办"],
];
const shifts = ["早班","中班","夜班","值班"];
const clock = new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",
  minute:"2-digit",second:"2-digit",hour12:false,timeZoneName:"short"});
const localTime = iso => clock.format(new Date(iso));
const shiftSelect = name => '<select data-shift-select aria-label="'+name+'"><option value="">选择班次</option>'+
  shifts.map(shift=>'<option>'+shift+'</option>').join("")+'</select>';

export function freezeControl() {
  return '<details class="shift-freeze"><summary>交出当前清单</summary><div class="shift-actions">'+
    '<label>交出班次 '+shiftSelect("交出班次")+'</label><button class="btn primary" data-freeze-shift>冻结为交班底单</button>'+
    '</div><p>保存筛选范围内的全部待办，取得本工作库的交班编号。空清单也可交班。</p></details>';
}

function scopeTitle(scope, words) {
  return [scope.dept||"全部科室",words[scope.severity]||"全部风险",words[scope.layer]||"全部类型"].join(" · ");
}

export function bookList(data, {esc,words}) {
  const head='<header class="queue-heading"><div><h1>交班簿</h1><p>按交出时间查找底单，再核对接班登记。</p></div></header>';
  const rows=data.items.map(row=>`<li><a href="${archiveLink(row.id)}"><b>${esc(row.id)} · ${esc(row.shift)}</b>
    <span>${esc(scopeTitle(row.scope,words))}<small>${esc(localTime(row.as_of))} · 交出 ${row.total} 项</small></span>
    <strong>${row.received?"已接班":"待接班"}</strong></a></li>`).join("");
  const prev=data.offset?'<a href="'+archiveLink()+'?offset='+Math.max(0,data.offset-data.limit)+'">上一页</a>':"";
  const next=data.offset+data.items.length<data.total?'<a href="'+archiveLink()+'?offset='+(data.offset+data.limit)+'">下一页</a>':"";
  const lookup='<form id="desk-handover-lookup" class="round-lookup"><label for="handoverNumber">按底单编号打开</label>'+
    '<input id="handoverNumber" name="code" maxlength="22" autocomplete="off" placeholder="例如 H-12" required>'+
    '<button class="btn" type="submit">打开底单</button></form><p class="round-lookup-status" role="status"></p>';
  return `<section class="review-queue">${head}${lookup}<ol class="shift-index">${rows}</ol>
    ${!rows?'<p class="queue-empty">此页暂无底单。<a href="#review-queue">选择范围并交出清单</a>。</p>':""}
    <nav class="queue-pages">${prev}<span>共 ${data.total} 张底单</span>${next}</nav></section>`;
}

function groupsPanel(groups,entry,historic,ui) {
  const {esc,words}=ui;
  return states.map(([key,label])=>{
    const rows=groups[key];
    const list=rows.map(row=>{
      const extra=key==="registered"?words[row.decision]:row.event_changed?"登记已更新，仍待复核":row.stale?"原决定已过期":"";
      const title=esc(row.title);
      const text=historic || key==="unmatched"?title:
        `<a href="${esc(queueReview(row,{...entry.sheet.scope,handover:entry.id}))}">${title}</a>`;
      return `<li>${text}<small>${esc(row.case_id)} · ${esc(row.rule_id)}${extra?" · "+esc(extra):""}</small></li>`;
    }).join("");
    if(!rows.length) return `<p class="shift-zero">${label}<strong>0 项</strong></p>`;
    return `<details class="shift-group shift-${key}" ${key==="pending"&&!historic&&rows.length<=5?"open":""}><summary>${label}<strong>${rows.length} 项</strong></summary>
      ${key==="unmatched"?'<p>请查证原病历、规则版本及人工决定的适用版本。</p>':""}
      <ul>${list}</ul></details>`;
  }).join("");
}

export function bookEntry(entry,{esc,words,icon}) {
  const {sheet,current,receipt,id}=entry;
  const receiptPart=receipt?`<section class="shift-receipt"><h2>接班登记</h2><p>${esc(receipt.shift)} · ${esc(localTime(receipt.as_of))}</p>
    <details><summary>查看接班时的逐项对照</summary>${groupsPanel(receipt.groups,entry,true,{esc,words})}</details>
    <a href="/api/export/handover-receipt/${esc(id)}" download>下载底单与接班记录 JSON</a></section>`:
    `<section class="shift-receipt"><h2>接班登记</h2><p>核对以上待办后登记实际接班班次。登记会保留此刻的逐项对照。采纳或申诉可进入对应发现另行登记。</p>
    <div class="shift-actions"><label>接班班次 ${shiftSelect("接班班次")}</label><button class="btn primary" data-receive-shift>已核对，登记接班</button></div></section>`;
  return `<section class="review-queue shift-sheet"><header class="queue-heading round-heading"><div><h1>交班底单 ${esc(id)}</h1>
    <p>${esc(scopeTitle(sheet.scope,words))}</p></div><a class="btn" href="/api/export/handover/${esc(id)}" download>下载交出底单 CSV</a></header>
    <div class="shift-byline"><b>${esc(sheet.shift)}交出</b><span>${esc(localTime(sheet.as_of))}</span><span>${sheet.total} 项 · ${sheet.case_count} 份病案</span></div>
    ${roundLead(entry,{esc,icon})}<section class="shift-compare"><div class="queue-caption"><h2>当前接班对照</h2><button class="btn quiet" data-queue-refresh>刷新对照</button></div>
    <p class="shift-time">截至 ${esc(localTime(current.as_of))}。对照原范围，逐项匹配病案、规则和版本。</p>
    ${groupsPanel(current.groups,entry,false,{esc,words})}</section>${receiptPart}
    <a class="link" href="${esc(queueLink(sheet.scope))}">打开同范围实时交班单</a></section>`;
}
