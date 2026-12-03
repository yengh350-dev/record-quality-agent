import {caseSheet, manualNote, printButton, sheetHead} from "./case-sheets.js";

export function renderCaseFolder(detail, view, ui) {
  const {esc, icon, severity, stateTag, words, caseLink, findingDetail, runInspection} = ui;
  const record = detail.case;
  const findings = detail.review.findings;
  const item = findings.find(entry => entry.id === view.finding);
  const link = (...parts) => esc(caseLink(record.id, ...parts));
  const root = record.id;
  const row = (href, title, subtitle, glyph, accent = "") => `<a class="folder-line ${accent}" href="${href}"><span class="folder-symbol">${icon(glyph,20)}</span><span><strong>${esc(title)}</strong><small>${esc(subtitle)}</small></span>${icon("chevron",16)}</a>`;
  const header = (title, subtitle, extra = "") => `<header class="case-heading folio-heading"><div><p class="case-reference">${title === root ? "" : esc(root)+" <span>·</span> "}${esc(record.meta.dept)}</p><h1>${esc(title)}</h1><p>${esc(subtitle)}</p></div>${extra}</header>`;
  const current = item ? ["finding",item.id] : [];
  const norm = value => String(value ?? "").trim();
  const renderPaper = (doc, path = "", excerpt = false) => {
    const docTitle = detail.documents[doc];
    const source = doc === "meta" ? record.meta : record.docs[doc];
    const entries = source ? Object.entries(source) : [];
    const target = item?.evidence.find(anchor => anchor.path === path);
    const targetIndex = entries.findIndex(([field])=>doc+"."+field===path);
    const visible = excerpt ? (targetIndex<0 ? [] : entries.slice(Math.max(0,targetIndex-1),targetIndex+2)) : entries;
    return `<article class="record-paper"><header>${icon("audit",20)}<h2>${esc(docTitle || doc)}</h2><span>${esc(root)}</span></header>${visible.map(([field,value])=>{
      const key = doc+"."+field;
      const matched = path === key;
      const matches = view.caseStep!=="document" ? [] : findings.filter(f => f.evidence.some(anchor => anchor.path === key));
      return `<div class="field-line ${matched ? "selected" : ""}" id="${excerpt?"evidence":"anchor"}-${esc(key)}"><div>${esc(detail.fields[field] || field)}${matched ? '<small>本项证据</small>' : ""}</div><p>${norm(value) ? esc(value) : "未填写"}${matches.map(f=>`<a href="${link("finding",f.id)}">${esc(f.title)} ${icon("arrow",12)}</a>`).join("")}</p></div>`;
    }).join("")}${!source || (path && !entries.some(([field])=>doc+"."+field===path)) ? `<div class="field-line ${path ? "selected" : ""}"><div>${esc(target?.field || "文书状态")}</div><p>${esc(target?.excerpt || "本病例未附此文书。")}</p></div>` : ""}</article>`;
  };
  if (view.caseStep === "snapshot") return runInspection();
  if (view.caseStep === "documents") {
    return header("病历文书目录",record.label) + `<div class="folder-lines document-index">${Object.entries(detail.documents).map(([id,title])=>{
      const count = findings.filter(f=>f.evidence.some(a=>a.document_id===id)).length;
      return row(link("documents",id),title,(id === "meta" || record.docs[id] ? "已附" : "未附")+" · "+count+" 项关联发现","audit");
    }).join("")}</div>`;
  }
  if (view.caseStep === "document") return header(detail.documents[view.document] || "文书原文","本次质控所用的合成病历原文。")+renderPaper(view.document);
  if (view.caseStep === "evidence") {
    const anchor = item.evidence.find(a=>a.path === view.anchorPath);
    return header("证据原文",item.title) + `<div class="source-locator">${icon("search",17)}<span>${esc(anchor.document)} <b>／</b> ${esc(anchor.field)}</span></div>` + renderPaper(anchor.document_id,anchor.path,true) + `<details class="case-more"><summary>展开完整文书</summary>${renderPaper(anchor.document_id)}</details>` +
      (view.fromQueue ? `<a class="btn" href="${link(...current,"review")}">返回本项复核</a>` : "");
  }
  if (view.caseStep === "review") {
    const onRound=view.fromQueue && Boolean(view.queueScope?.handover);
    const recordHead=sheetHead(esc,"病历质控人工复核单",words[item.disposition.decision],[
      ["病案编号",root],["科室",record.meta.dept],["规则编号",item.rule_id],["规则版本",detail.review.rule_version]],onRound);
    return (onRound?"":header("人工复核",item.title)) + `<article class="clinical-sheet manual-chart">${recordHead}
      <div class="chart-section-title"><h3>原始发现</h3><span>${severity(item.severity)}</span></div><p class="chart-manual-title">${esc(item.title)}</p>
      <dl class="chart-evidence-list chart-evidence-pair">${item.evidence.map((a,i)=>`<div><dt><span class="source-seq">原文 ${i+1}</span> ${esc(a.document)} · ${esc(a.field)}</dt><dd>${esc(a.excerpt)}<a class="chart-evidence-link" href="${link(...current,"evidence",a.path)}" aria-label="打开原文，${esc(a.document)}，${esc(a.field)}">打开原文</a></dd></div>`).join("")}</dl>
      <div class="chart-section-title"><h3>人工登记</h3>${printButton("data-case-print")}</div>
      <div class="chart-manual-decision">${manualNote(esc,item.disposition,words)}</div>
      <section class="review-sheet">${findingDetail(item)}</section>
      <div class="chart-signoff"><span>病案镜 · 合成文书质控</span></div></article>`;
  }
  if (view.caseStep === "finding") {
    return header(item.title,`${words[item.layer]} · ${item.rule_id}`,severity(item.severity))+
      `<section class="source-section evidence-leaf"><div class="evidence-paperhead"><h2>原文依据</h2><span>${esc(item.rule_id)}　／　${item.evidence.length} 处证据</span></div>
      <div class="source-excerpts">${item.evidence.map((anchor,i)=>`<a class="source-excerpt source-${i%2}" href="${link(...current,"evidence",anchor.path)}"><span>${icon("audit",17)} ${esc(anchor.document)}</span><small>${esc(anchor.field)}</small><blockquote>${esc(anchor.excerpt)}</blockquote><strong>打开证据原文 ${icon("arrow",14)}</strong></a>`).join("")}</div></section>
      <section class="finding-advice"><h2>核对要点</h2><p>${esc(item.advice)}</p><a class="source" href="${esc(item.source.url)}" ${item.source.url.startsWith("https")?'target="_blank" rel="noopener noreferrer"':""}>${icon("external",14)} ${esc(item.source.title)} · ${esc(item.source.clause)}</a></section>
      <div class="folder-lines review-destination">${row(link(...current,"review"),"人工复核",words[item.disposition.decision]+" · 记录采纳、申诉或恢复待复核","shield","coral")}</div>`;
  }
  const filtered = findings.filter(f=>!view.findingLayer || f.layer===view.findingLayer);
  const layers = [["","全部",findings.length],["form","形式",detail.review.summary.form],["content","内涵",detail.review.summary.content]];
  return header(record.id,`${record.label} · ${record.meta.ward || "病区未登记"}`,`<button class="btn primary" data-run-case>${icon("refresh",16)} 运行质控</button>`)
    + caseSheet(detail, filtered, ui, `<div class="finding-filters" role="group" aria-label="按缺陷类型筛选">${layers.map(([key,label,count])=>`<button data-find-layer="${key}" aria-pressed="${key===view.findingLayer}">${label} <span>${count}</span></button>`).join("")}</div>`) + `
    <section class="case-related"><div class="section-title"><h2>病例资料</h2></div><div class="folder-lines">${row(link("documents"),"病历文书","浏览登记信息和本次住院文书","audit")}${view.lastRun ? row(link("runs",view.lastRun),"本次运行快照",view.lastRun+" · 查看归档结果并导出","runs") : ""}</div></section>
    <section class="case-related"><div class="section-title"><h2>整改与复查</h2></div><div class="folder-lines">${row(esc(ui.relatedLink("recheck",record.id)),"整改复查","核对原记录、修订字段与复查结论","recheck")}</div><details class="case-more"><summary>其他核查工具</summary><div class="folder-lines">${row(esc(ui.relatedLink("planner",record.id)),"冲突推演","比较此病例的处理方案和受影响规则","planner")}</div></details></section>`;
}
