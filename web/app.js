"use strict";
const $ = id => document.getElementById(id);
const statuses = ["Backlog", "In progress", "Review", "Done"];
let snapshot = {revision:-1,tasks:[],activity:[]};
let currentId = null, stream = null;
const form = $("task-form"), editor = $("editor");
function el(tag, name, value) {
  const node = document.createElement(tag);
  if(name) node.className = name;
  if(value !== undefined) node.textContent = value;
  return node;
}
function date(value) {
  return new Date(value).toLocaleString([], {month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
}
function card(task) {
  const button = el("button","issue");
  button.type = "button";
  button.append(el("span","tag "+task.priority.toLowerCase(),task.priority));
  button.append(el("h3","",task.title));
  if(task.description) button.append(el("p","",task.description));
  const bottom = el("div","issue-bottom");
  bottom.append(el("span","",task.assignee || "Unassigned"));
  if(task.assignee) bottom.append(el("span","avatar",task.assignee.slice(0,2).toUpperCase()));
  button.append(bottom);
  button.addEventListener("click",()=>openEditor(task));
  return button;
}
function render() {
  const {tasks,activity}=snapshot;
  $("total").textContent=tasks.length;
  $("progress").textContent=tasks.filter(t=>t.status==="In progress").length;
  $("review").textContent=tasks.filter(t=>t.status==="Review").length;
  $("done").textContent=tasks.filter(t=>t.status==="Done").length;
  const q=$("search").value.trim().toLowerCase(), priority=$("filter").value;
  const filtered=tasks.filter(t=>(!priority||t.priority===priority)&&[t.title,t.description,t.assignee].join(" ").toLowerCase().includes(q));
  $("shown").textContent=filtered.length+" shown";
  $("board").replaceChildren();
  for(const status of statuses) {
    const lane=el("section","lane");lane.dataset.status=status;
    const head=el("h2","lane-head");
    const subset=filtered.filter(t=>t.status===status);
    head.append(el("span","dot"),el("span","",status),el("span","count",subset.length));
    lane.append(head);
    for(const task of subset) lane.append(card(task));
    if(!subset.length) lane.append(el("div","empty","No issues here"));
    $("board").append(lane);
  }
  $("activity").replaceChildren();
  if(!activity.length) $("activity").append(el("li","","No activity yet."));
  for(const item of activity.slice(0,8)){
    const li=el("li");const time=el("time","",date(item.created_at));time.dateTime=item.created_at;
    li.append(el("span","",item.message),time);$("activity").append(li);
  }
}
function apply(data, reset=false) {
  if(reset || data.revision>=snapshot.revision){snapshot=data;render();}
}
function connection(live){
  const node=$("connection");
  node.classList.toggle("live",live);
  node.replaceChildren(el("span"),document.createTextNode(live?"Live":"Reconnecting"));
}
async function request(url,method="GET",body){
  const opts={method,headers:body?{"Content-Type":"application/json"}:{}};
  if(body)opts.body=JSON.stringify(body);
  const response=await fetch(url,opts);
  const data=await response.json();
  if(!response.ok)throw new Error(data.error||"Request failed");
  return data;
}
function openEditor(task){
  currentId=task?task.id:null;
  form.reset();
  $("dialog-title").textContent=task?"Edit issue":"New issue";
  $("delete").hidden=!task;
  $("form-error").hidden=true;
  if(task)for(const field of ["title","description","status","priority","assignee"]) form.elements.namedItem(field).value=task[field];
  editor.showModal();form.elements.namedItem("title").focus();
}
function error(message){$("form-error").hidden=false;$("form-error").textContent=message;}
function busy(value){for(const button of form.querySelectorAll("button"))button.disabled=value;}
$("new-task").addEventListener("click",()=>openEditor(null));
$("close").addEventListener("click",()=>editor.close());
$("search").addEventListener("input",render);
$("filter").addEventListener("change",render);
form.addEventListener("submit",async e=>{
  e.preventDefault();busy(true);$("form-error").hidden=true;
  try {
    const data=Object.fromEntries(new FormData(form));
    apply(await request(currentId?"/api/tasks/"+currentId:"/api/tasks",currentId?"PATCH":"POST",data));
    editor.close();
  }catch(e){error(e.message);}finally{busy(false);}
});
$("delete").addEventListener("click",async()=>{
  if(!currentId||!confirm("Delete this issue?"))return;
  busy(true);
  try{apply(await request("/api/tasks/"+currentId,"DELETE"));editor.close();}
  catch(e){error(e.message);}finally{busy(false);}
});
function startLive(){
  stream=new EventSource("/api/events");
  let first=true;
  stream.onopen=()=>{first=true;connection(true);$("notice").hidden=true;};
  stream.onmessage=e=>{try{apply(JSON.parse(e.data),first);first=false;}catch{connection(false);}};
  stream.onerror=()=>connection(false);
}
render();startLive();
