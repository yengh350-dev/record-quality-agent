// The URL carries the worklist scope through case, evidence, and review pages.
const PAGE_SIZE=8;
const filters=[["dept","科室"],["severity","文书风险"],["layer","质控类型"]];
const paramsFor=scope=>new URLSearchParams(filters.filter(([k])=>scope[k]).map(([k])=>[k,scope[k]]));

export function queueScope(params) {
  const handover=params.get("handover") || "";
  return {handover:/^H-[1-9][0-9]{0,17}$/.test(handover)?handover:"",dept:params.get("qd") || "",severity:params.get("qs") || "",layer:params.get("ql") || "",
          page:Math.min(9999,Math.max(1,parseInt(params.get("qp"),10)||1))};
}

export function queueParams(scope) {
  const p=new URLSearchParams();
  for(const [k,value] of [["qd",scope.dept],["qs",scope.severity],["ql",scope.layer],["qp",scope.page>1?scope.page:""],["handover",scope.handover]]) {
    if(value) p.set(k,value);
  }
  return p;
}

export function queueLink(scope) {
  const p=queueParams(scope);
  p.delete("handover");
  return "#review-queue"+(p.size?"?"+p:"");
}

export function queueReview(row,scope) {
  const params=queueParams(scope);
  params.set("queue","1");
  return "#case/"+encodeURIComponent(row.case_id)+"/finding/"+encodeURIComponent(row.finding_id)+"/review?"+params;
}

export function readQueue(scope,request) {
  return request("/api/review-queue?"+paramsFor(scope));
}

export function queueList(report,scope,{esc,words,severity,icon,freezeControl}) {
  const pages=Math.max(1,Math.ceil(report.total/PAGE_SIZE));
  const page=Math.min(scope.page,pages);
  const bounds=(page-1)*PAGE_SIZE;
  const options={dept:report.departments,severity:["high","medium","low"],layer:["form","content"]};
  const label=(k,v)=>k==="dept"?v:(words[v] || v);
  const body=report.rows.slice(bounds,bounds+PAGE_SIZE).map(r=>
    `<li><a href="${esc(queueReview(r,{...scope,page}))}">${severity(r.severity)}<span class="queue-issue"><strong>${esc(r.title)}</strong>
    <small>${esc(r.case_id)} · ${esc(r.dept)} · ${esc(r.documents.join("、"))}${r.stale?" · 原登记已过期":""}</small></span>
    <span class="queue-rule">${esc(r.rule_id)}</span>${icon("chevron",15)}</a></li>`).join("");
  return `<section class="review-queue"><header class="queue-heading"><div><h1>待复核交班单</h1><p>病案索引中尚待人工复核的发现，按文书风险、病案号和规则号排序。</p></div>
    <div class="shift-actions"><a class="btn" href="#review-queue/archive">交班簿</a><button class="btn" data-queue-export>${icon("download",15)} 导出交班 CSV</button></div></header>
    <div class="queue-fields">${filters.map(([k,name])=>`<label>${name}<select data-queue-filter="${k}"><option value="">全部</option>${options[k].map(v=>
      `<option value="${esc(v)}" ${scope[k]===v?"selected":""}>${esc(label(k,v))}</option>`).join("")}</select></label>`).join("")}
      <button class="btn quiet" data-queue-refresh>刷新清单</button></div>
    ${freezeControl()}<div class="queue-ledger"><div class="queue-caption"><h2>未办发现</h2><span>${report.total} 项 · 涉及 ${report.case_count} 份病案</span></div>
    ${body?`<ol>${body}</ol>`:'<p class="queue-empty">当前范围的发现均已处理，或没有符合筛选的发现。</p>'}
    ${pages>1?`<nav class="queue-pages" aria-label="清单分页">${page>1?`<a href="${esc(queueLink({...scope,page:page-1}))}">上一页</a>`:""}
    <span>第 ${page} / ${pages} 页</span>${page<pages?`<a href="${esc(queueLink({...scope,page:page+1}))}">下一页</a>`:""}</nav>`:""}</div></section>`;
}

export function queueReviewBar(scope,item,ui) {
  const {esc,words}=ui;
  const label=[scope.dept || "全部科室",words[scope.severity],words[scope.layer]].filter(Boolean).join(" · ");
  if(scope.handover) return `<div class="queue-review-bar"><span>接班底单 ${esc(scope.handover)}</span><a href="#review-queue/archive/${esc(scope.handover)}">返回接班对照</a></div>`;
  return `<div class="queue-review-bar"><span>交班范围　${esc(label)}</span><a href="${esc(queueLink(scope))}">返回交班单</a>
    ${item.disposition.decision!=="pending"?'<button class="btn primary" type="button" data-queue-next>继续下一项待复核</button>':""}</div>`;
}

export async function exportQueue(scope,report) {
  const query=paramsFor(scope);
  query.set("digest",report.digest);
  const response=await fetch("/api/export/review-queue?"+query);
  if(!response.ok) {
    const message=await response.json();
    throw new Error(message.error || "导出失败，请刷新清单重试。");
  }
  const url=URL.createObjectURL(await response.blob());
  const a=document.createElement("a");
  a.href=url;
  a.download="待复核交班单.csv";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),5000);
}
