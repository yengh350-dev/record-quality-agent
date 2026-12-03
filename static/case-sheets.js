/* The simulated hospital forms share the same registration block on paper and screen. */
export function sheetHead(esc, title, state, fields, primary=false) {
  const heading=primary?"h1":"h2";
  return `<header class="chart-head"><div class="chart-heading-line"><${heading}>${esc(title)}</${heading}><span class="chart-state">${esc(state)}</span></div>
    <dl class="chart-register">${fields.map(([name,value])=>`<div><dt>${esc(name)}</dt><dd>${esc(value ?? "未记录")}</dd></div>`).join("")}</dl></header>`;
}

export function printButton(attribute) {
  return `<button type="button" class="btn chart-print" ${attribute}><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 8V3h10v5M7 17H4V9h16v8h-3M7 14h10v7H7zM16 11h1"/></svg>打印整单</button>`;
}

export function manualNote(esc, disposition, words) {
  const scope = disposition.audit_scope === "legacy" ? " · 旧版未记录指纹" :
      disposition.audit_scope === "stale" ? " · 原登记已过期" : "";
  return esc((words[disposition.decision] || disposition.decision) + scope) +
    (disposition.at ? ` · ${esc(disposition.at.slice(0,19).replace("T"," "))} UTC` : "") +
    (disposition.note ? `<p>${esc(disposition.note)}</p>` : "");
}

export function caseSheet(detail, visible, ui, filters) {
  const {esc, severity, stateTag, words, icon, caseLink} = ui;
  const record=detail.case, review=detail.review, items=review.findings;
  const route=f=>esc(caseLink(record.id,"finding",f.id));
  const evidence=f=>f.evidence.map(a=>`<div><b>${esc(a.document)} · ${esc(a.field)}</b><p>${esc(a.excerpt)}</p></div>`).join("");
  const head=sheetHead(esc, "住院病历质控记录单","合成病历",[
    ["病案编号",record.id],["科室 / 病区",[record.meta.dept,record.meta.ward].filter(Boolean).join(" / ")],
    ["入院时间",(record.meta.admit_at || "未记录").replace("T"," ")],["质控规则",review.rule_version]]);
  return `<article class="clinical-sheet case-chart">${head}
    <div class="chart-section-title"><h3>质控发现</h3><span>共 ${items.length} 项 · 高风险 ${review.summary.high} 项</span></div>
    <div class="screen-chart-only">${filters}
    ${visible.length ? `<div class="finding-lines">${visible.map(f=>`<a class="finding-line" data-layer="${esc(f.layer)}" href="${route(f)}"><span>${severity(f.severity)}</span><span><strong>${esc(f.title)}</strong><small>${esc(words[f.layer])} · ${esc(f.rule_id)} · ${f.evidence.length} 处证据</small></span><span>${stateTag(f.disposition.decision)}</span>${icon("chevron",16)}</a>`).join("")}</div>` : `<p class="chart-empty">${items.length ? "此类暂无发现。" : "本次规则检查未发现异常。"}</p>`}
    </div><div class="print-chart-only">${items.length ? items.map((f,i)=>`<section class="chart-print-item"><h4>${i+1}. ${esc(f.title)}</h4><p>${esc(f.rule_id)} · ${esc(words[f.severity])} · ${esc(words[f.layer])}</p>${evidence(f)}<p><b>人工复核</b>　${manualNote(esc,f.disposition,words)}</p><p>依据　${esc(f.source.title)} · ${esc(f.source.clause)}</p></section>`).join("") : "<p>本次规则检查未发现异常。</p>"}</div>
    <div class="chart-signoff"><span>病案镜 · 合成文书质控</span>${printButton("data-case-print")}</div>
    </article>`;
}
