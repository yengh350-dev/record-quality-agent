export const hint = "搜索病例、复测、规则或盲审";
export const roots = ["cases", "batches", "management"];
// [route, title, parent path, purpose, search terms]
export const features = [
  ["/static/pilot.html","试用验收","质控管理","运行内置样例并登记现场判断","采购 评估 试点 试用 留档 验收记录"],
  ["cases","病历质控","","选一份病历，核对发现和原文","检查 病历库 病例 文书 检索 首页"],
  ["batches","批次工作","","检查多份病历，接入和比较批次","批量 批次 文件 归档"],
  ["management","质控管理","","维护规则、安排整改和回查记录","规则 运行 治理 管理"],
  ["review-queue/archive","交班簿","病历质控 › 待复核交班单","重开交出底单，核对接班登记","签收 接班 交接 交班档案 底单"],
  ["review-queue","待复核交班单","病历质控","在同一范围逐项复核或导出交班清单","交接 值班 高风险 连续办理 CSV"],
  ["overview","质控总览","病历质控","查看科室风险和复核进度","统计 概览 汇总"],
  ["batch","批量质控","批次工作","按选定的病例批量检查","多份 科室 汇总"],
  ["intake","接入批次","批次工作","导入虚构病例并预检字段","病历接入 上传 JSON 字段 映射 归档"],
  ["intake-compare","批次复测","批次工作 › 接入批次","比对两次归档的判定和原文","复测 前后对照 配对 缺证"],
  ["adjudication","双人仲裁","批次工作 › 接入批次 › 批次复测","独立判断证据，逐项处理分歧","盲审 双人复核 一致性 补证 口令"],
  ["management/rules","规则管理","质控管理","查看规则、覆盖与发布","规范 规则集"],
  ["management/work","整改与复查","质控管理","办理任务、复查与推演","安排 待办 处理"],
  ["management/records","历史档案","质控管理","查看工作台操作和运行档案","历史 快照"],
  ["tasks","整改任务","质控管理 › 整改与复查","分派冻结发现并跟进处理","排程 待办 分配"],
  ["recheck","整改复查","质控管理 › 整改与复查","在合成副本修改字段并查证","副本 试改 修改"],
  ["planner","冲突推演","质控管理 › 整改与复查","比较可用的联合试改方案","联合 贪心 算法"],
  ["rules","规则库","质控管理 › 规则管理","按名称或编号查阅规则依据","规范 搜索 条文"],
  ["applicability","规则覆盖","质控管理 › 规则管理","核对适用范围与四态矩阵","适用 分母 矩阵"],
  ["release-gate","发布门禁","质控管理 › 规则管理","检查候选规则并复现差异","回归 验收 放行"],
  ["runs","运行记录","质控管理 › 历史档案","查阅运行台账和冻结快照","归档 历史 台账"],
  ["audit","审计记录","质控管理 › 历史档案","回看人工决定与申诉","历史 操作 申诉"],
  ["guide","使用说明","质控管理","查阅工作台的使用口径","帮助 手册"],
];

export function destination(route, locationHash, parent) {
  const [view, query] = locationHash.slice(1).split("?");
  const [section, first, second] = view.split("/");
  if (["case","recheck","planner"].includes(section) && /^RX-\d+$/.test(first) && ["recheck","planner"].includes(route)) {
    const source = new URLSearchParams(query);
    const kept = new URLSearchParams();
    for (const key of ["q","dept","risk","page","layer"]) {
      if (source.has(key)) kept.set(key,source.get(key));
    }
    return {hash:route + "/" + first + (kept.size ? "?" + kept : ""), path:"病历质控 › " + first};
  }
  if (section === "intake-compare" && route === "adjudication" && /^I-\d+$/.test(first) && /^I-\d+$/.test(second)) {
    return {hash:route + "/" + first + "/" + second, path:parent + "（" + first + " / " + second + "）"};
  }
  return {hash:route, path:parent};
}
