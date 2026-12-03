// Handoffs are local files. Only verified fields are retained as the previous round.
const titles = {
  "病案镜": ["形式缺陷与预置标注对照", "内涵缺陷与预置标注对照", "核对同一病例整改前后的规则变化"],
  "题研工坊": ["五年级语文", "八年级数学", "高三英语"]
};
export const limit = 128 * 1024;
const decisions = ["未评估", "符合需要", "需要改进", "本次不适用"];

function requireField(condition, message) {
  if (!condition) throw new Error(message);
}
function boundedText(value, max) {
  return typeof value === "string" && value.length <= max;
}
function minutes(value) {
  return value === null || (Number.isFinite(value) && value >= 0.1 && value <= 10080 &&
    Math.abs(value * 10 - Math.round(value * 10)) < 1e-7);
}
function matchedRows(rows, names, key) {
  return Array.isArray(rows) && rows.length === names.length &&
    names.every(name => rows.some(row => row && row[key] === name));
}

function evidenceSnapshot(record, product, tasks) {
  requireField(record && record.product === product, "请选择本工作台导出的试用记录。");
  requireField(typeof record.ran_at === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(record.ran_at)
    && Number.isFinite(Date.parse(record.ran_at)), "记录中缺少有效的运行时间。");
  const version = record.release_version ?? null;
  const mode = record.workspace_mode ?? null;
  requireField(version === null || (typeof version === "string" && /^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]{1,24})?$/.test(version)),
    "运行程序版本格式有误。");
  requireField([null, "trial", "regular"].includes(mode), "工作区类型格式有误。");
  const status = record.status;
  let checks = [];
  if (status === "unavailable") {
    requireField(Array.isArray(record.checks) && record.checks.length === 0 && record.revision === null &&
      boundedText(record.reason, 1000) && record.reason.trim(), "失败记录中缺少原因，或含有冲突的核验成绩。");
  } else {
    requireField(boundedText(record.revision, 80) && record.revision.trim() &&
      matchedRows(record.checks, titles[product], "title"), "样例编号或样例版本不完整。");
    checks = titles[product].map(title => {
      const row = record.checks.find(value => value.title === title);
      requireField(typeof row.passed === "boolean" && boundedText(row.detail, 1600) && boundedText(row.evidence, 1600),
        "样例的结论或依据格式有误。");
      return {title, passed: row.passed, detail: row.detail, evidence: row.evidence};
    });
    requireField(status === (checks.every(row => row.passed) ? "passed" : "mismatch"), "样例明细与总结果不一致。");
  }
  const manual = record.manual;
  requireField(manual && matchedRows(manual.tasks,tasks,"task") &&
    minutes(manual.baseline_minutes) && minutes(manual.workspace_minutes), "现场任务、选定产品或用时不匹配。");
  const rows = tasks.map(task => {
    const row = manual.tasks.find(value => value.task === task);
    requireField(decisions.includes(row.outcome) && boundedText(row.note, 800), "现场判断或观察文字格式有误。");
    return {task, outcome: row.outcome, note: row.note};
  });
  return {product, release_version:version, workspace_mode:mode, revision:record.revision, ran_at:record.ran_at, status, checks,
    ...(status === "unavailable" ? {reason:record.reason} : {}),
    manual:{tasks:rows, baseline_minutes:manual.baseline_minutes, workspace_minutes:manual.workspace_minutes}};
}

export const meetingChoices = ["安排小范围试点", "补证后再议", "暂缓试点"];

export function meetingEntry(value, product, tasks) {
  if (value == null) return null;
  requireField(value && meetingChoices.includes(value.verdict), "试点意见类别无效。");
  for (const key of ["scope", "next"]) requireField(boundedText(value[key],400) && value[key].trim(), "请填写评审理由和下一步验证条件。");
  requireField(boundedText(value.owner,80), "跟进岗位格式有误。");
  requireField(value.due === "" || (typeof value.due === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value.due) &&
    Number.isFinite(Date.parse(value.due)) && new Date(value.due).toISOString().startsWith(value.due)), "复看日期格式有误。");
  requireField(typeof value.at === "string" && value.at.length < 40 && Number.isFinite(Date.parse(value.at)), "意见登记时间格式有误。");
  return {verdict:value.verdict,scope:value.scope.trim(),next:value.next.trim(),owner:value.owner.trim(),due:value.due,
    at:value.at,basis:evidenceSnapshot(value.basis,product,tasks)};
}

export function snapshot(record, product, tasks) {
  const result = evidenceSnapshot(record,product,tasks);
  return {...result,meeting:meetingEntry(record.meeting,product,tasks)};
}

export function sameMeetingEvidence(meeting, record, names) {
  if (!meeting || !record) return false;
  const current = evidenceSnapshot(record,record.product,names);
  // A new run of identical samples can confirm the same conclusions.
  return JSON.stringify({...meeting.basis,ran_at:null}) === JSON.stringify({...current,ran_at:null});
}

function ordered(value, depth = 0) {
  requireField(depth < 16, "记录层级过多。");
  if (Array.isArray(value)) return value.map(v => ordered(v, depth+1));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key], depth+1)]));
  }
  return value;
}
export async function digest(record) {
  const canonical = new TextEncoder().encode(JSON.stringify(ordered(record)));
  const bytes = await crypto.subtle.digest("SHA-256", canonical);
  return [...new Uint8Array(bytes)].map(byte => byte.toString(16).padStart(2, "0")).join("");
}

export async function readReport(file, product, tasks) {
  requireField(file && file.size > 0 && file.size <= limit, "请选择不超过 128 KB 的试用记录 JSON。");
  let record;
  try { record = JSON.parse(await file.text()); } catch { throw new Error("无法解析 JSON。请重新选择导出的原文件。"); }
  requireField(["local-pilot/v1", "local-pilot/v2"].includes(record?.schema), "不支持这一记录格式。请选择试用页导出的 JSON。");
  requireField(record.product === product, "这是其他产品的记录。请切换工作台或选择对应文件。");
  const result = snapshot(record, product, tasks);
  let proof = "旧版记录，无文件校验值";
  if (record.schema === "local-pilot/v2") {
    const {sha256, ...body} = record;
    requireField(typeof sha256 === "string" && /^[a-f0-9]{64}$/.test(sha256) &&
      await digest(body) === sha256, "文件校验值不一致。请重新导出原记录。");
    proof = "文件内容与导出校验值一致";
  }
  return {...result, proof};
}

export function taskState(row) {
  if (row.outcome === "未评估") return "待现场评估";
  if (!row.note.trim()) return row.outcome === "需要改进" ? "需改进，待补依据" : "待补现场依据";
  if (row.outcome === "需要改进") return "需安排复验";
  if (row.outcome === "本次不适用") return "已说明不适用";
  return "已有现场依据";
}
