export const sections = {
  cases: {title:"病历质控", icon:"cases"},
  batches: {title:"批次工作", icon:"batch"},
  management: {title:"质控管理", icon:"rules"},
};
const shelves = {
  batches: [
    ["batch","批量质控","从内置病历选取一批，按科室查看结果。","batch"],
    ["intake","接入批次","上传虚构病例、检查字段，归档后可复测或发起双人审阅。","intake"],
  ],
  management: [
    ["management/work","整改与复查","分派任务、复查病历副本、对照冲突方案。","recheck"],
    ["management/rules","规则管理","查阅规则出处，检查判定覆盖与发布条件。","rules"],
    ["management/records","历史档案","查找冻结的运行快照和人工复核的操作记录。","runs"],
  ],
  work: [
    ["tasks","整改任务","分派已经发现的问题，跟进处理与复核。","tasks"],
    ["recheck","整改复查","在虚构副本上调整字段并记录复查。","recheck"],
    ["planner","冲突推演","比较处理方案对不同规则的影响。","planner"],
  ],
  rules: [
    ["rules","质控规则库","按规则编号、名称或来源查阅条款。","rules"],
    ["applicability","规则覆盖","按病例与规则核查可评估范围和证据。","applicability"],
    ["release-gate","发布门禁","验收候选规则，复现放行或阻断依据。","release-gate"],
  ],
  records: [
    ["runs","运行记录","回看单份或批量质控的冻结快照。","runs"],
    ["audit","审计记录","按处理时间、病例与复核决定查找记录。","audit"],
  ],
};
const groups = Object.fromEntries(shelves.management.map(([path,title])=>[path.split("/")[1],title]));

export function directory(section, sub, {icon, esc}) {
  const key = section === "management" && Object.hasOwn(groups, sub) ? sub : section;
  const title = groups[key] || sections[key].title;
  return `<section class="folder-directory"><header><span class="folder-mark" aria-hidden="true">${icon(sections[section].icon,26)}</span><h1>${title}</h1></header>
    <div class="folder-lines">${shelves[key].map(([path,label,copy,glyph])=>
      `<a class="folder-line" href="#${esc(path)}"><span class="folder-symbol">${icon(glyph,22)}</span><span><strong>${label}</strong><small>${copy}</small></span>${icon("chevron",16)}</a>`).join("")}</div>${section==="management" && !sub ? '<a class="folder-up" href="#guide">使用说明</a>' : ""}</section>`;
}

// The same parent hierarchy drives the rail, breadcrumb and Up link on direct entry.
export function hierarchy({section, parts, labels, caseTitle, caseLink, libraryLink, finding, detail, caseStep, documentId, sourcePath, caseExists, query=""}) {
  const trail = [];
  const add = (path,label) => trail.push({href:path.startsWith("#") ? path : "#"+path, label});
  const lower = parts[1] || "";
  if (section === "case" || section === "cases" || section === "overview" ||
      ((section === "planner" || section === "recheck") && caseExists(lower))) {
    add(libraryLink(), sections.cases.title);
    if (section === "cases") return trail;
    if (section === "overview") { add("overview",labels.overview); return trail; }
    add(caseLink(lower), caseTitle || lower);
    if (section !== "case") {
      const query = caseLink(lower).split("?")[1];
      const suffix = query ? "?"+query : "";
      add(section+"/"+lower+suffix,labels[section]);
      if (parts[2]) add(parts.join("/")+suffix,parts[2]);
      return trail;
    }
    if (caseStep === "documents" || caseStep === "document") {
      add(caseLink(lower,"documents"),"病历文书");
      if (caseStep === "document") add(caseLink(lower,"documents",documentId), detail?.documents[documentId] || "文书原文");
    } else if (caseStep === "snapshot" || caseStep === "snapshot-task") {
      add(caseLink(lower,"runs",parts[3]),"运行快照");
      if (caseStep==="snapshot-task") {
        const scope = ["runs",parts[3],"tasks"];
        add(caseLink(lower,...scope),"从快照建立任务");
        if (parts[5]) add(caseLink(lower,...scope,parts[5]),parts[5]);
        if (parts[6]) add(caseLink(lower,...scope,parts[5],parts[6]),parts[6]==="evidence"?"任务证据":"整改与复核");
      }
    } else if (finding) {
      add(caseLink(lower,"finding",finding.id),finding.title);
      if (caseStep === "review") add(caseLink(lower,"finding",finding.id,"review"),"人工复核");
      if (caseStep === "evidence") add(caseLink(lower,"finding",finding.id,"evidence",sourcePath),"证据原文");
    }
    return trail;
  }
  if (["batches","batch","intake","intake-compare","adjudication"].includes(section)) {
    add("batches",sections.batches.title);
    if (section === "batches") return trail;
    if (section === "batch") { add("batch",labels.batch); return trail; }
    add("intake","接入批次");
    if (section === "intake") { if (lower) add(parts.join("/"),lower); return trail; }
    add("intake-compare",labels["intake-compare"]);
    if (lower && parts[2]) add(`intake-compare/${lower}/${parts[2]}`,`${lower} 与 ${parts[2]}`);
    if (section === "adjudication") add(parts.join("/"),labels.adjudication);
    return trail;
  }
  add("management",sections.management.title);
  if (section === "guide") {add("guide",labels.guide); return trail;}
  const sub = section === "management" ? lower : section === "run" ? "records" :
    Object.keys(groups).find(key => shelves[key].some(([route])=>route===section));
  if (groups[sub]) add("management/"+sub,groups[sub]);
  if (section === "management") return trail;
  if (section === "tasks") {
    add("tasks"+query,labels.tasks);
    if (lower==="schedule") add("tasks/schedule"+query,"整改席建议排程");
    else if (lower==="from") add(parts.join("/")+query,"从快照建立任务");
    else if (lower) {
      add("tasks/"+lower+query,lower);
      if (parts[2]) add(parts.join("/")+query,parts[2]==="evidence"?"任务证据":"整改与复核");
    }
    return trail;
  }
  if (section === "run") add("runs",labels.runs);
  add(section === "run" ? parts.join("/") : section,section === "run" ? lower : labels[section]);
  if (section !== "run" && lower) add(parts.join("/"),parts.slice(1).join(" / "));
  return trail;
}
