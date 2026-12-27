(()=>{"use strict";
const D=window.STUDY_DESIGN,$=id=>document.getElementById(id);
const demo=new URLSearchParams(location.search).get("demo")==="1",base=(window.API_BASE||"").replace(/\/$/,""),local=!!window.PILOT;
const KEY="waiting-pilot:"+D.version+":"+base,blankSurvey=()=>({activities:[],primary:"",reasons:[],engagement:"",estimate_seconds:"",estimate_unknown:false,ratings:{},note:""});
let state={startId:null,auth:null,taskIds:[],index:0,trial:null,surveys:[blankSurvey(),blankSurvey()],background:{},surveyPage:0,phase:"intro"};
let draft=null,busy=false,waitOrigin=null,demoDelay=null;
function uid(){return crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("").replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/,"$1-$2-$3-$4-$5")}
function save(){
 if(demo)return;
 try{sessionStorage.setItem(KEY,JSON.stringify({...state,savedAt:Date.now()}))}catch(e){$("intro-error").textContent="该浏览器无法暂存进度，请避免刷新页面。"}
}
function clear(){if(!demo)try{sessionStorage.removeItem(KEY)}catch{}}
function getDraft(){try{const x=JSON.parse(sessionStorage.getItem(KEY)||"null");return x&&Date.now()-x.savedAt<12*60*60*1000?x:null}catch{return null}}
function auth(){return {session_id:state.auth?.session_id,session_token:state.auth?.session_token}}
function task(){return D.tasks[state.taskIds[state.index]]}
function show(phase){
 state.phase=phase;for(const [name,id] of [["intro","intro"],["chat","chat-screen"],["survey","survey-screen"],["done","done-screen"]])$(id).hidden=name!==phase;
 $("exit").hidden=phase==="intro"||phase==="done";document.querySelector(".old-link").hidden=phase!=="intro"&&phase!=="done";$("chat-nav").hidden=phase==="intro";$("nav-intro").hidden=phase!=="intro";
 const titles={intro:["参与说明","预实验"],chat:["AI 助手","对话 "+(state.index+1)+" / 2"],survey:["体验反馈","步骤 "+(state.surveyPage+1)+" / 3"],done:["实验结束",""]};
 $("header-title").textContent=titles[phase][0];$("header-sub").textContent=titles[phase][1];
 for(let i=0;i<2;i++){
   const el=$("nav-"+(i===0?"one":"two")),completed=phase==="survey"||phase==="done"||(phase==="chat"&&state.index>i);
   el.classList.toggle("active",phase==="chat"&&state.index===i);$("nav-label-"+(i+1)).textContent=completed?"已完成":phase==="chat"&&state.index===i?"进行中":"未开始";
 }
 $("nav-survey").classList.toggle("active",phase==="survey");
}
async function post(route,data){
 const res=await fetch(base+"/pilot/"+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
 let json;try{json=await res.json()}catch{throw Error("服务暂不可用，请稍后重试。")}
 if(!res.ok)throw Error(json.error||"请求失败，请稍后重试。");
 return json;
}
function scroll(){const ai=$("messages").querySelector(".message-ai");if(ai)ai.scrollIntoView({block:"start",behavior:"auto"});else $("chat-scroll").scrollTop=$("chat-scroll").scrollHeight}
function message(role,text){
 const row=document.createElement("div");
 if(role==="user"){row.className="message-user";const bubble=document.createElement("div");bubble.className="bubble";bubble.textContent=text;row.append(bubble)}
 else{row.className="message-ai";const mark=document.createElement("span");mark.className="ai-mark";mark.textContent="✳";mark.setAttribute("aria-hidden","true");const content=document.createElement("div"),name=document.createElement("div"),body=document.createElement("div");name.className="ai-name";name.textContent="AI 助手";body.className="ai-text";content.append(name,body);row.append(mark,content);
  if(text===null){const dots=document.createElement("span");dots.className="waiting";dots.setAttribute("role","status");for(let i=0;i<3;i++){const dot=document.createElement("i");dot.setAttribute("aria-hidden","true");dots.append(dot)}dots.append(document.createTextNode("等待回复"));body.append(dots)}
  else writeResponse(body,text);
 }
 $("messages").append(row);
}
function writeResponse(body,text){body.replaceChildren();for(const [i,line] of text.split("\n").entries()){if(i)body.append(document.createTextNode("\n"));for(const [j,part] of line.split("**").entries()){if(j%2){const b=document.createElement("strong");b.textContent=part;body.append(b)}else body.append(document.createTextNode(part))}}}
function renderChat(){
 show("chat");const t=task();$("task-title").textContent=t.title;$("task-context").textContent=t.context;
 $("prompt").value=t.prompt;$("messages").replaceChildren();$("chat-error").textContent="";
 const trial=state.trial,hasReply=!!trial?.reply;
 $("compose-area").hidden=hasReply;$("result-form").hidden=!hasReply;
 $("send").disabled=busy;
 $("send").textContent=trial&&!hasReply?(busy?"…":"↻"):"↑";
 $("send").setAttribute("aria-label",trial&&!hasReply?(busy?"等待回复":"恢复回复"):"发送任务消息");
 $("composer-caption").textContent=trial&&!hasReply?(busy?"":"点击恢复原请求，不会重新开始任务"):"点击发送开始对话 · 本次使用统一任务消息";
 if(trial){message("user",t.prompt);if(hasReply)message("assistant",trial.reply);else if(busy)message("assistant",null)}
 $("answer").value=trial?.final||"";$("next").disabled=busy;
 if(hasReply||trial)scroll();else $("chat-scroll").scrollTop=0;
}
function initialTelemetry(){return {initial_hidden:document.hidden===true,hidden_first:false,client_ms:null,recovered:false,visibility_events:[]}}
document.addEventListener("visibilitychange",()=>{
 const t=state.trial?.telemetry;if(waitOrigin===null||!t)return;
 if(t.visibility_events.length>=200){t.recovered=true;return}
 t.visibility_events.push({ms:Math.max(0,Math.round(performance.now()-waitOrigin)),hidden:document.hidden===true});save();
});
window.addEventListener("pagehide",()=>save());
$("start-form").addEventListener("submit",async e=>{
 e.preventDefault();if(busy)return;busy=true;$("start").disabled=true;$("intro-error").textContent="";
 state.startId??=uid();save();
 try{
  let info;if(demo){demoDelay=D.delays[Math.floor(Math.random()*D.delays.length)];info={session_id:"demo",session_token:"demo",task_ids:D.sequences[Math.floor(Math.random()*D.sequences.length)],status:"started"}}
  else info=await post("start",{age_confirmed:true,consent:true,access_code:local?"local":$("code").value.trim(),study_version:D.version,start_id:state.startId});
  state.auth={session_id:info.session_id,session_token:info.session_token};state.taskIds=info.task_ids;state.index=0;state.trial=null;
  busy=false;renderChat();save();
 }catch(e){$("intro-error").textContent=e.message}finally{busy=false;$("start").disabled=false}
});
$("send").addEventListener("click",async()=>{
 if(busy||state.trial?.reply)return;
 const retry=!!state.trial;
 if(!state.trial)state.trial={id:uid(),reply:null,final:"",telemetry:initialTelemetry()};
 if(retry)state.trial.telemetry={...initialTelemetry(),recovered:true};
 busy=true;waitOrigin=retry?null:performance.now();renderChat();save();
 try{
   let result;
   if(demo){await new Promise(resolve=>setTimeout(resolve,demoDelay*1000));result={response:task().response,server_ms:demoDelay*1000,replayed:false}}
   else result=await post("response",{...auth(),request_id:state.trial.id,trial_index:state.index+1});
   const telemetry=state.trial.telemetry;telemetry.recovered=telemetry.recovered||retry||result.replayed===true;
   state.trial.reply=result.response;
   // Insert the actual visible reply first, then take the DOM-insertion timestamp.
   busy=false;renderChat();
   telemetry.hidden_first=document.hidden===true;
   telemetry.client_ms=telemetry.recovered||waitOrigin===null?null:Math.max(0,Math.round(performance.now()-waitOrigin));
   waitOrigin=null;save();
 }catch(e){
   waitOrigin=null;busy=false;state.trial.telemetry.recovered=true;renderChat();
   $("chat-error").textContent=e.message+" 请点击恢复按钮检查原回复。";save();
 }
});
$("answer").addEventListener("input",()=>{if(state.trial){state.trial.final=$("answer").value;save()}});
$("result-form").addEventListener("submit",async e=>{
 e.preventDefault();if(busy||!state.trial?.reply)return;const answer=$("answer").value.trim();
 if(!answer){$("chat-error").textContent="请简要填写你的选择与理由。";return}
 state.trial.final=answer;busy=true;$("next").disabled=true;save();
 try{
   if(!demo){const r=await post("record",{...auth(),trial_index:state.index+1,request_id:state.trial.id,final_answer:answer,telemetry:state.trial.telemetry});if(!r.ok)throw Error("保存尚未确认。")}
   state.index++;state.trial=null;busy=false;
   if(state.index===2){state.surveyPage=0;renderSurvey()}else renderChat();save();
 }catch(e){$("chat-error").textContent=e.message+" 请再次点击提交。"}finally{busy=false;$("next").disabled=false}
});
const esc=s=>String(s).replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
function select(name,label,items){return '<label class="field">'+esc(label)+'<select name="'+name+'" required><option value="">请选择</option>'+items.map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join("")+'</select></label>'}
function choice(name,items,type){return '<div class="choices">'+items.map(([k,v])=>'<label class="choice"><input type="'+type+'" name="'+name+'" value="'+esc(k)+'" '+(type==="radio"?"required":"")+'> '+esc(v)+'</label>').join("")+'</div>'}
function block(label,body){return '<fieldset class="survey-block"><legend>'+esc(label)+'</legend>'+body+'</fieldset>'}
const bgLabels={age:[["18-20","18–20岁"],["21-23","21–23岁"],["24+","24岁及以上"],["skip","不愿回答"]],device:[["phone","手机"],["computer","电脑"],["tablet","平板"],["other","其他"]],frequency:[["daily","每天或几乎每天"],["weekly","每周"],["monthly","每月"],["rare","很少"],["never","此前没有使用过"]],context:[["campus","学校或学习场所"],["home","家中或宿舍"],["transit","出行途中"],["other","其他"]]};
function renderSurvey(){
 show("survey");const n=state.surveyPage,container=$("survey-fields");
 $("survey-progress").replaceChildren();for(let i=0;i<3;i++){const span=document.createElement("span");span.classList.toggle("on",i<=n);$("survey-progress").append(span)}
 $("survey-back").hidden=n===0;$("survey-next").textContent=n===2?"提交实验记录":"继续 →";$("survey-error").textContent="";
 const isTask=n<2;
 $("survey-title").textContent=isTask?"回顾对话 "+(n+1):"基本情况";
 $("survey-context").textContent=isTask?D.tasks[state.taskIds[n]].title+" · 请仅回想这次点击发送到开始出现回复的等待过程。":"最后补充几项使用背景。";
 if(isTask){
  container.innerHTML=block("等待期间你做了哪些事情？（可多选）",choice("activities",D.activities,"checkbox"))+
   block("其中最主要的一项活动是？",select("primary","请选择最主要的一项",D.activities))+
   block("等待时你的投入方式更接近哪一种？",choice("engagement",D.engagement,"radio"))+
   block("为什么选择这样的等待方式？（可多选）",choice("reasons",D.reasons,"checkbox"))+
   block("你估计等待了多少秒？",'<label class="field">秒数（0–600）<input name="estimate" type="number" min="0" max="600" step="1" required></label><label class="check-label"><input type="checkbox" name="unknown">无法估计</label>')+
   D.scales.map(([key,label,left,right])=>block(label,'<div class="scale-row">'+Array.from({length:7},(_,i)=>'<label><input type="radio" name="rating_'+esc(key)+'" value="'+(i+1)+'" aria-label="'+esc(label)+' '+(i+1)+'分" required>'+(i+1)+'</label>').join("")+'</div><div class="endpoints"><span>'+esc(left)+'</span><span>'+esc(right)+'</span></div>')).join("")+
   '<label class="field">还有什么具体感受或活动想补充？（选填）<textarea name="note" maxlength="500" rows="3"></textarea></label>';
  const x=state.surveys[n],form=$("survey-form");function setChecks(name,values){for(const el of form.querySelectorAll('[name="'+name+'"]'))el.checked=values.includes(el.value)}
  setChecks("activities",x.activities);setChecks("reasons",x.reasons);setChecks("engagement",[x.engagement]);form.elements.primary.value=x.primary;
  form.elements.estimate.value=x.estimate_seconds??"";form.elements.unknown.checked=x.estimate_unknown;
  form.elements.estimate.disabled=x.estimate_unknown;form.elements.estimate.required=!x.estimate_unknown;
  for(const [key,value] of Object.entries(x.ratings))setChecks("rating_"+key,[String(value)]);
  form.elements.note.value=x.note||"";
 }else{
  container.innerHTML=select("age","年龄",bgLabels.age)+select("device","本次使用的设备",bgLabels.device)+select("frequency","你平时使用生成式 AI 的频率",bgLabels.frequency)+select("context","本次参与实验的场所",bgLabels.context)+'<label class="field">其他补充（选填）<textarea name="note" maxlength="1000" rows="4"></textarea></label>';
  const form=$("survey-form");for(const k of Object.keys(bgLabels))form.elements[k].value=state.background[k]||"";form.elements.note.value=state.background.note||"";
 }
 $("survey-screen").scrollTop=0;save();
}
function collect(){
 const n=state.surveyPage,form=$("survey-form"),data=new FormData(form);
 if(n<2){const s=state.surveys[n];s.activities=data.getAll("activities");s.reasons=data.getAll("reasons");s.primary=data.get("primary")||"";s.engagement=data.get("engagement")||"";
  s.estimate_unknown=form.elements.unknown.checked;form.elements.estimate.disabled=s.estimate_unknown;form.elements.estimate.required=!s.estimate_unknown;s.estimate_seconds=s.estimate_unknown?"":form.elements.estimate.value;
  s.ratings={};for(const [key] of D.scales){const value=data.get("rating_"+key);if(value)s.ratings[key]=Number(value)}s.note=data.get("note")||"";
 }else{for(const k of Object.keys(bgLabels))state.background[k]=data.get(k)||"";state.background.note=data.get("note")||""}
 save();
}
$("survey-form").addEventListener("input",collect);$("survey-form").addEventListener("change",collect);
$("survey-back").addEventListener("click",()=>{collect();state.surveyPage--;renderSurvey()});
$("survey-form").addEventListener("submit",async e=>{
 e.preventDefault();if(busy)return;collect();
 const n=state.surveyPage;
 if(n<2){
   const s=state.surveys[n];if(!s.activities.length||!s.reasons.length||!s.activities.includes(s.primary)){$("survey-error").textContent="请至少选择一项活动和原因，并从已选活动中指定主要的一项。";return}
   state.surveyPage++;renderSurvey();return;
 }
 busy=true;$("survey-next").disabled=true;
 try{
  if(!demo){
   const surveys=state.surveys.map(s=>({...s,estimate_seconds:s.estimate_unknown?null:Number(s.estimate_seconds)}));
   const r=await post("complete",{...auth(),surveys,background:state.background});if(!r.ok)throw Error("尚未收到提交确认。");
  }
  receipt();
 }catch(e){$("survey-error").textContent=e.message+" 请再次提交。"}finally{busy=false;$("survey-next").disabled=false}
});
function receipt(){
 show("done");$("done-text").textContent=demo?"演示完成。没有向服务器上传或集中保存任何作答。":"你的两次任务与反馈已成功保存。";
 $("receipt").textContent=demo?"":"记录编号："+state.auth.session_id;$("again").hidden=!demo;clear();
}
$("exit").addEventListener("click",()=>{if(confirm("退出并清除本标签页暂存？数据库中已经保存的记录会保留。")){clear();location.reload()}});
$("discard").addEventListener("click",()=>{if(confirm("清除本标签页进度？已经保存的数据库记录会保留。")){clear();location.reload()}});
$("resume").addEventListener("click",async()=>{
 if(!draft||busy)return;busy=true;$("resume").disabled=true;
 try{
  const info=await post("resume",{session_id:draft.auth.session_id,session_token:draft.auth.session_token});
  if(info.study_version!==D.version)throw Error("记录版本不一致。");
  state=draft;state.taskIds=info.task_ids;if(info.status==="completed"){receipt();return}
  const recorded=info.trials.filter(t=>t.recorded).length;
  if(recorded===2){state.index=2;state.trial=null;state.surveyPage=Math.min(2,state.surveyPage||0);renderSurvey()}
  else{
   const previousIndex=state.index;state.index=recorded;
   const trial=info.trials.find(t=>t.index===recorded+1);
   if(trial){
    if(previousIndex!==recorded||state.trial?.id!==trial.request_id)state.trial={id:trial.request_id,reply:null,final:"",telemetry:{...initialTelemetry(),recovered:true}};
    else if(!state.trial.reply||!trial.released)state.trial={...state.trial,reply:null,telemetry:{...initialTelemetry(),recovered:true}};
   }else if(previousIndex!==recorded){state.trial=null}
   else if(state.trial?.reply)state.trial=null;
   else if(state.trial)state.trial.telemetry={...initialTelemetry(),recovered:true};
   busy=false;renderChat();
  }
  save();
 }catch(e){$("intro-error").textContent=e.message}finally{busy=false;$("resume").disabled=false}
});
$("mode-note").textContent=demo?"公开演示：不上传、不集中保存答案，刷新即重新开始。":local?"本机标准化预实验：记录仅保存到本机数据库，不调用 DeepSeek。":"在线标准化预实验：记录将保存到研究数据库，不使用实时模型。";
if(demo||local){$("code-wrap").hidden=true;$("code").required=false}
if(!demo&&!base){$("unconfigured").hidden=false;$("start-form").hidden=true}
if(!demo&&base){
 draft=getDraft();
 if(draft?.auth){$("resume-box").hidden=false;$("start-form").hidden=true}
 else if(draft?.startId)state.startId=draft.startId;
}
show("intro");
})();
