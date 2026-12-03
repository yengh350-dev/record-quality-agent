// Run in the project root with: node --test tests/navigation.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import {sections,directory,hierarchy} from "../static/folders.js";

const caseLink = (id,...parts) => "#"+["case",id,...parts].map(encodeURIComponent).join("/")+"?q=RX&layer=content";
const libraryLink = () => "#cases?q=RX";
const leaf = {id:"RX-001:C-PRC_DSC_SIDE",title:"部位不一致"};
function path(section,parts=[],extra={}) {
  return hierarchy({section,parts:[section,...parts],labels:{tasks:"整改任务",recheck:"整改复查",runs:"运行记录",
    "intake-compare":"批次复测",adjudication:"双人仲裁"},caseLink,libraryLink,
    caseExists:id=>id==="RX-001",...extra}).map(node=>node.href);
}
test("home has three work areas and the primary workflow",()=>{
  assert.deepEqual(Object.keys(sections),["cases","batches","management"]);
  assert.deepEqual(path("cases"),[libraryLink()]);
});
test("source field and human decision share the same selected finding and case",()=>{
  const key="RX-001";
  const stem=[libraryLink(),caseLink(key),caseLink(key,"finding",leaf.id)];
  assert.deepEqual(path("case",[key],{caseStep:"evidence",finding:leaf,sourcePath:"procedure.side"}),[...stem,caseLink(key,"finding",leaf.id,"evidence","procedure.side")]);
  assert.deepEqual(path("case",[key],{caseStep:"review",finding:leaf}),[...stem,caseLink(key,"finding",leaf.id,"review")]);
});
test("documents have an index and document-level location",()=>{
  const detail={documents:{admission:"入院记录"}};
  assert.deepEqual(path("case",["RX-001"],{caseStep:"document",detail,documentId:"admission"}),[libraryLink(),caseLink("RX-001"),caseLink("RX-001","documents"),caseLink("RX-001","documents","admission")]);
});
test("paired intake and adjudication point back to the same archives",()=>{
  assert.deepEqual(path("adjudication",["I-4","I-9"]),["#batches","#intake","#intake-compare","#intake-compare/I-4/I-9","#adjudication/I-4/I-9"]);
});
test("task list filters survive a child task and its action",()=>{
  assert.deepEqual(path("tasks",["T-1","action"],{query:"?status=blocked"}),["#management","#management/work","#tasks?status=blocked","#tasks/T-1?status=blocked","#tasks/T-1/action?status=blocked"]);
});
test("a task opened from a frozen case run returns to that import and run",()=>{
  const id="RX-001",run="Q-1",scope=["runs",run,"tasks"];
  assert.deepEqual(path("case",[id,"runs",run,"tasks","T-3","evidence"],{caseStep:"snapshot-task"}),[libraryLink(),caseLink(id),caseLink(id,"runs",run),caseLink(id,...scope),caseLink(id,...scope,"T-3"),caseLink(id,...scope,"T-3","evidence")]);
});
test("advanced directory exposes child folders before low-level tools",()=>{
  const dir=directory("management","",{icon:()=>"",esc:String});
  assert(dir.includes('#management/records'));
  assert(!dir.includes('href="#audit"'));
  assert(directory("management","records",{icon:()=>"",esc:String}).includes('href="#audit"'));
  assert.deepEqual(path("run",["Q-10"]),["#management","#management/records","#runs","#run/Q-10"]);
});
