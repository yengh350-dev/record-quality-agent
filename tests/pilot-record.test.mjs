import test from "node:test";
import assert from "node:assert/strict";
import {digest,limit,readReport,snapshot,taskState} from "../static/pilot-record.js";

const tasks = ["现场一","现场二","现场三"];
const checks = ["五年级语文","八年级数学","高三英语"].map(title => ({title,passed:true,detail:"样例",evidence:"逐项核对"}));
const baseline = {
  schema:"local-pilot/v1", product:"题研工坊", ran_at:"2026-11-30T05:00:00.000000+00:00",
  revision:"classroom-pilot-1", status:"passed", checks,
  manual:{tasks:tasks.map(task=>({task,outcome:"未评估",note:""})),baseline_minutes:null,workspace_minutes:null}
};
const file = input => new Blob([JSON.stringify(input)]);
const read = record => readReport(file(record),baseline.product,tasks);

test("v1 input keeps the original verdict, origin and time",async()=>{
  const previous=await read(baseline);
  assert.deepEqual(previous.checks,checks);
  assert.match(previous.proof,/旧版记录/);
  assert.equal(previous.release_version,null);
  assert.equal(previous.workspace_mode,null);
  assert.equal(previous.ran_at,baseline.ran_at);
});
test("v2 integrity survives JSON formatting and property order, excluding historical rounds",async()=>{
  const report={...baseline,schema:"local-pilot/v2",release_version:"2.4.0",workspace_mode:"trial",previous:baseline};
  const sha256=await digest(report);
  const imported=await read({sha256,...Object.fromEntries(Object.entries(report).reverse())});
  assert.equal(imported.workspace_mode,"trial");assert.equal(imported.release_version,"2.4.0");
  assert.equal(imported.previous,undefined);
  await assert.rejects(read({...report,sha256,workspace_mode:"regular"}),/校验值/);
});
test("contradictory, unrecognized and incomplete results are rejected",async()=>{
  for(const record of [
    {...baseline,status:"mismatch"}, {...baseline,ran_at:"2026"}, {...baseline,checks:[checks[0],checks[0],checks[2]]},
    {...baseline,workspace_mode:"other"}, {...baseline,manual:{...baseline.manual,baseline_minutes:-1}},
    {...baseline,status:"unavailable",checks:[],revision:null}
  ]) await assert.rejects(read(record));
  await assert.rejects(readReport(new Blob(["x".repeat(limit+1)]),baseline.product,tasks),/128 KB/);
  await assert.rejects(readReport(file(baseline),"病案镜",tasks),/其他产品/);
});
test("failure can be handed off without a fabricated environment or passing scores",()=>{
  const result=snapshot({...baseline,status:"unavailable",revision:null,checks:[],reason:"离线"},baseline.product,tasks);
  assert.equal(result.workspace_mode,null);
  assert.deepEqual(result.checks,[]);
  assert.equal(result.reason,"离线");
});
test("an unsubstantiated sign-off never satisfies the manual evidence requirement",()=>{
  assert.equal(taskState({outcome:"符合需要",note:"  "}),"待补现场依据");
  assert.equal(taskState({outcome:"需要改进",note:"  "}),"需改进，待补依据");
  assert.equal(taskState({outcome:"需要改进",note:"已记录阻塞事项"}),"需安排复验");
  assert.equal(taskState({outcome:"本次不适用",note:"本轮没有试点该科室"}),"已说明不适用");
});

test("a meeting entry is bound to machine and onsite evidence across re-runs", async()=>{
  const {meetingEntry,sameMeetingEvidence}=await import("../static/pilot-record.js");
  const entry=meetingEntry({verdict:"补证后再议",scope:"仅评估两个教学班",next:"补交打印样张",owner:"教研组",due:"2026-12-18",at:"2026-12-01T01:00:00Z",basis:baseline},baseline.product,tasks);
  assert.ok(sameMeetingEvidence(entry,{...baseline,ran_at:"2026-12-01T01:10:00Z"},tasks));
  const updated=structuredClone(baseline);updated.manual.tasks[0].note="新增现场观察";
  assert.equal(sameMeetingEvidence(entry,updated,tasks),false);
  assert.equal(sameMeetingEvidence(entry,{...baseline,checks:checks.map(x=>({...x,evidence:"不同证据"}))},tasks),false);
  const source={...updated,schema:"local-pilot/v2",meeting:entry};
  const result=await read({...source,sha256:await digest(source)});
  assert.equal(result.meeting.owner,"教研组");assert.equal(result.meeting.basis.manual.tasks[0].note,"");
  assert.equal(sameMeetingEvidence(result.meeting,result,tasks),false);
  for(const invalid of [{scope:" "},{due:"2026-02-30"},{verdict:"已采购"},{next:""},{basis:{}}]) {
    assert.throws(()=>meetingEntry({...entry,...invalid},baseline.product,tasks));
  }
});
