(()=>{"use strict";
const D=window.CONVERSATION_DESIGN,$=id=>document.getElementById(id),demo=new URLSearchParams(location.search).get("demo")==="1",base=(window.API_BASE||"").replace(/\/$/,""),local=!!window.PILOT,live=!demo&&(!local||window.PILOT==="deepseek");
const KEY="waiting-conversation:"+D.version+":"+base+":"+(window.PILOT||"online");
let state={startId:null,auth:null,phase:"intro",turns:[],pending:null,input:D.initial_prompt,surveys:{},overall:{reasons:[],ratings:{},background:{},note:""},surveyPage:0},draft=null,busy=false,origin=null,waiting=false,partial="",demoPlan=[];
function uid(){return crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,"0")).join("").replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/,"$1-$2-$3-$4-$5")}
function save(){if(!demo)try{sessionStorage.setItem(KEY,JSON.stringify({...state,savedAt:Date.now()}))}catch{}}
function clear(){if(!demo)try{sessionStorage.removeItem(KEY)}catch{}}
function load(){try{const x=JSON.parse(sessionStorage.getItem(KEY)||"null");return x&&Date.now()-x.savedAt<12*60*60*1000?x:null}catch{return null}}
const auth=()=>({session_id:state.auth?.session_id,session_token:state.auth?.session_token});
async function post(route,data,stream=false){
 const r=await fetch(base+"/conversation/"+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
 if(!r.ok){let body={};try{body=await r.json()}catch{}throw Object.assign(Error(body.error||"服务暂不可用，请稍后重试。"),{code:body.code})}
 return stream?r:await r.json();
}
function show(phase){
 state.phase=phase;for(const [k,id] of [["intro","intro"],["chat","chat-screen"],["survey","survey-screen"],["done","done-screen"]])$(id).hidden=k!==phase;
 $("exit").hidden=phase==="intro"||phase==="done";document.querySelector(".old-link").hidden=phase!=="intro"&&phase!=="done";
 $("header-title").textContent=phase==="chat"?"AI 助手":phase==="survey"?"体验反馈":phase==="done"?"实验结束":"参与说明";
 $("header-sub").textContent=phase==="chat"?"当前对话":phase==="survey"?(state.surveyPage+1)+" / "+(state.turns.length+1):phase==="intro"?"自然对话预实验":"";
 $("sidebar-status").textContent=phase==="intro"?"未开始":phase==="done"?"已完成":phase==="survey"?"填写反馈":"进行中";
}
function telemetry(recovered=false){return {recovered,initial_hidden:document.hidden===true,hidden_first:false,client_ms:null,visibility_events:[]}}
document.addEventListener("visibilitychange",()=>{
 if(!waiting||origin===null||!state.pending)return;const t=state.pending.telemetry;
 if(t.visibility_events.length>=200){t.recovered=true;return}
 t.visibility_events.push({ms:Math.max(0,Math.round(performance.now()-origin)),hidden:document.hidden===true});save();
});
window.addEventListener("pagehide",save);
function writeReply(node,text){node.replaceChildren();for(const [i,line] of text.split("\n").entries()){if(i)node.append(document.createTextNode("\n"));const clean=line.replace(/^#{1,4}\s+/,"");for(const [j,piece] of clean.split("**").entries()){if(j%2){const strong=document.createElement("strong");strong.textContent=piece;node.append(strong)}else node.append(document.createTextNode(piece))}}}
function followScroll(force=false){const el=$("chat-scroll");if(force||el.scrollHeight-el.scrollTop-el.clientHeight<180)el.scrollTop=el.scrollHeight}
function addUser(prompt){const row=document.createElement("div"),bubble=document.createElement("div");row.className="message-user";bubble.className="bubble";bubble.textContent=prompt;row.append(bubble);$("messages").append(row)}
function addAI(reply,isWaiting=false,copy=false){
 const row=document.createElement("div"),mark=document.createElement("span"),content=document.createElement("div"),name=document.createElement("div"),body=document.createElement("div");
 row.className="message-ai";mark.className="ai-mark";mark.textContent="✳";mark.setAttribute("aria-hidden","true");name.className="ai-name";name.textContent="AI 助手";body.className="ai-text";content.append(name,body);row.append(mark,content);
 if(isWaiting){const indicator=document.createElement("span");indicator.className="thinking";indicator.setAttribute("role","status");const dot=document.createElement("span");dot.className="thinking-dot";dot.setAttribute("aria-hidden","true");indicator.append(dot,document.createTextNode("正在思考…"));body.append(indicator)}
 else writeReply(body,reply);
 if(copy){const acts=document.createElement("div"),b=document.createElement("button");acts.className="assistant-actions";b.className="copy-button";b.type="button";b.textContent="复制回复";b.onclick=async()=>{try{await navigator.clipboard.writeText(reply);b.textContent="已复制"}catch{b.textContent="无法复制，请选择文本"}};acts.append(b);content.append(acts)}
 $("messages").append(row);return body;
}
function needsRecord(){return state.turns.some(t=>!t.recorded)}
function renderControls(){
 const n=state.turns.length,blocked=busy||!!state.pending||needsRecord(),canEnd=n>=D.min_turns&&!blocked;
 $("finish").hidden=state.phase!=="chat"||!canEnd;
 $("finish-bottom").hidden=!(canEnd&&n>=D.max_turns);
 $("compose").hidden=n>=D.max_turns&&!state.pending;
 $("record-box").hidden=!needsRecord();$("record").disabled=busy;
 $("prompt").disabled=blocked;$("send").disabled=busy||needsRecord()||(n>=D.max_turns&&!state.pending);
 $("send").textContent=state.pending?(busy?"…":"↻"):"↑";
 $("send").setAttribute("aria-label",state.pending?(busy?"等待回复":"查回原回复"):"发送消息");
 $("prompt").value=state.pending?"":state.input??"";
 $("prompt").placeholder=state.pending?(busy?"正在等待回复…":"点击右侧恢复原回复"):"给 AI 发送消息";
 $("composer-caption").textContent=state.pending?(busy?"":"查回原请求，不会自动重新调用模型"):needsRecord()?"请先确认上一轮记录":n>=D.max_turns?"":"Enter 发送 · Shift+Enter 换行";
 $("turn-count").textContent="已完成 "+n+" 轮"+(n<D.min_turns?" · 至少 "+D.min_turns+" 轮":"");
}
function renderChat(scroll=true){
 show("chat");$("task-title").textContent=D.title;$("task-context").textContent=D.scenario;$("task-instruction").textContent=D.instruction;$("scenario-box").open=state.turns.length===0&&!state.pending;$("messages").replaceChildren();
 for(const t of state.turns){addUser(t.prompt);addAI(t.reply,false,true)}
 if(state.pending){addUser(state.pending.prompt);if(busy)addAI(partial,waiting,false)}
 renderControls();if(scroll&&state.turns.length+!!state.pending>0)followScroll(true);
}
function failMessage(msg){$("chat-error").textContent=msg}
$("start-form").onsubmit=async e=>{
 e.preventDefault();if(busy)return;busy=true;$("start").disabled=true;$("intro-error").textContent="";state.startId??=uid();save();
 try{
  let info;if(demo){demoPlan=[...D.delays];for(let i=demoPlan.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[demoPlan[i],demoPlan[j]]=[demoPlan[j],demoPlan[i]]}while(demoPlan.length<D.max_turns)demoPlan.push(D.delays[Math.floor(Math.random()*D.delays.length)]);info={session_id:"demo",session_token:"demo",turns:[]}}
  else info=await post("start",{study_version:D.version,age_confirmed:true,consent:true,access_code:local?"local":$("code").value.trim(),start_id:state.startId});
  state.auth={session_id:info.session_id,session_token:info.session_token};state.turns=[];state.pending=null;state.input=D.initial_prompt;
  busy=false;renderChat(false);save();
 }catch(err){$("intro-error").textContent=err.message}finally{busy=false;$("start").disabled=false}
};
$("prompt").oninput=()=>{if(!state.pending){state.input=$("prompt").value;save()}};
$("prompt").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("compose").requestSubmit()}};
async function persistTurn(){
 const t=state.turns.find(t=>!t.recorded);
 if(!t)return;
 if(!demo){const r=await post("record",{...auth(),request_id:t.request_id,telemetry:t.telemetry});if(!r.ok)throw Error("保存未确认。")}
 t.recorded=true;save();
}
$("record").onclick=async()=>{if(busy)return;busy=true;renderControls();try{await persistTurn();failMessage("")}catch(e){failMessage(e.message+" 请再次保存记录。")}finally{busy=false;renderControls()}};
$("compose").onsubmit=async e=>{
 e.preventDefault();if(busy||needsRecord())return;
 const retry=!!state.pending,prompt=retry?state.pending.prompt:$("prompt").value.trim();
 if(!prompt||(!retry&&state.turns.length>=D.max_turns))return;
 if(!retry)state.pending={id:uid(),prompt,telemetry:telemetry()};else state.pending.telemetry=telemetry(true);
 state.input=prompt;busy=true;waiting=true;partial="";origin=retry?null:performance.now();failMessage("");renderChat();save();
 let node=$("messages").querySelector(".message-ai:last-child .ai-text"),done=false,recovered=retry,turnIndex=state.turns.length+1;
 function delta(text){
  const el=$("chat-scroll"),nearBottom=el.scrollHeight-el.scrollTop-el.clientHeight<200;
  partial+=text;writeReply(node,partial);
  if(waiting){const t=state.pending.telemetry;t.recovered=t.recovered||recovered;t.client_ms=t.recovered||origin===null?null:Math.max(0,Math.round(performance.now()-origin));t.hidden_first=document.hidden===true;waiting=false;origin=null;save()}
  if(nearBottom)followScroll(true);
 }
 try{
  if(demo){
   await new Promise(r=>setTimeout(r,demoPlan[turnIndex-1]*1000));const answer=D.mock_replies[turnIndex-1];for(let i=0;i<answer.length;i+=8){delta(answer.slice(i,i+8));await new Promise(r=>setTimeout(r,28))}done=true;
  }else{
   const response=await post("chat",{...auth(),request_id:state.pending.id,prompt},true);
   if(!response.body)throw Error("浏览器不支持流式回复。");
   const reader=response.body.getReader(),dec=new TextDecoder();let buf="";
   while(true){
    const x=await reader.read();if(x.done)break;buf+=dec.decode(x.value,{stream:true});
    const lines=buf.split("\n");buf=lines.pop();
    for(const line of lines){if(!line.trim())continue;const msg=JSON.parse(line);
     if(msg.type==="error")throw Error(msg.message);
     if(msg.type==="recovered"){recovered=true;state.pending.telemetry.recovered=true}
     if(msg.type==="delta"&&msg.delta)delta(msg.delta);
     if(msg.type==="done"&&msg.request_id===state.pending.id){done=true;turnIndex=msg.turn_index}
    }
   }
   if(buf.trim())throw Error("回复保存确认不完整。");
  }
  if(!done||!partial.trim())throw Error("回复尚未完整保存。");
  const t=state.pending;
  state.turns.push({request_id:t.id,turn_index:turnIndex,prompt:t.prompt,reply:partial,recorded:false,telemetry:t.telemetry});
  state.pending=null;state.input="";waiting=false;origin=null;partial="";save();
  try{await persistTurn()}catch(err){failMessage(err.message+" 请保存本轮记录后继续。")}
 }catch(err){
  waiting=false;origin=null;partial="";
  if(state.pending&&["attempt_failed","busy","daily_limit","session_limit","turn_limit","invalid","closed","mode_changed","record_required"].includes(err.code)){
   state.input=state.pending.prompt;state.pending=null;failMessage(err.message);
  }else if(state.pending){state.pending.telemetry.recovered=true;failMessage(err.message+"。请点击恢复按钮查回原回复。")}
 }finally{busy=false;waiting=false;origin=null;partial="";const msg=$("chat-error").textContent;renderChat(false);$("chat-error").textContent=msg;save()}
};
function finish(){if(busy||state.pending||needsRecord()||state.turns.length<D.min_turns)return;state.surveyPage=0;renderSurvey();save()}
$("finish").onclick=finish;$("finish-bottom").onclick=finish;
const esc=s=>String(s).replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
function select(name,label,items){return '<label class="field">'+esc(label)+'<select name="'+name+'" required><option value="">请选择</option>'+items.map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join("")+'</select></label>'}
function choice(name,items,type){return '<div class="choices">'+items.map(([k,v])=>'<label class="choice"><input type="'+type+'" name="'+name+'" value="'+esc(k)+'" '+(type==="radio"?"required":"")+'> '+esc(v)+'</label>').join("")+'</div>'}
function block(label,body){return '<fieldset class="survey-block"><legend>'+esc(label)+'</legend>'+body+'</fieldset>'}
function scales(items){return items.map(([k,label,left,right])=>block(label,'<div class="scale-row">'+Array.from({length:7},(_,i)=>'<label><input type="radio" name="rating_'+esc(k)+'" value="'+(i+1)+'" aria-label="'+esc(label)+' '+(i+1)+'分" required>'+(i+1)+'</label>').join("")+'</div><div class="endpoints"><span>'+esc(left)+'</span><span>'+esc(right)+'</span></div>')).join("")}
const bgLabels={age:[["18-20","18–20岁"],["21-23","21–23岁"],["24+","24岁及以上"],["skip","不愿回答"]],device:[["phone","手机"],["computer","电脑"],["tablet","平板"],["other","其他"]],frequency:[["daily","每天或几乎每天"],["weekly","每周"],["monthly","每月"],["rare","很少"],["never","此前没有使用过"]],context:[["campus","学校或学习场所"],["home","家中或宿舍"],["transit","出行途中"],["other","其他"]]};
function surveyFor(turn){return state.surveys[turn.request_id]??=( {request_id:turn.request_id,activities:[],primary:"",engagement:"",estimate_seconds:"",estimate_unknown:false,ratings:{}} )}
function renderSurvey(){
 show("survey");const n=state.surveyPage,turn=state.turns[n],form=$("survey-form"),area=$("survey-fields");
 $("survey-progress").replaceChildren();for(let i=0;i<=state.turns.length;i++){const bar=document.createElement("span");bar.classList.toggle("on",i<=n);$("survey-progress").append(bar)}
 $("survey-back").hidden=n===0;$("survey-next").textContent=turn?"继续 →":"提交反馈";$("survey-error").textContent="";
 function checks(name,values){for(const el of form.querySelectorAll('[name="'+name+'"]'))el.checked=values.includes(el.value)}
 if(turn){
  const q=surveyFor(turn);$("survey-title").textContent="回顾第 "+(n+1)+" 轮等待";$("survey-context").textContent="仅回想这一次点击发送到 AI 开始出现正文的过程。";
  area.innerHTML='<div class="turn-recall"></div>'+block("等待时你做了哪些事情？（可多选）",choice("activities",D.activities,"checkbox"))+block("最主要的一项活动是什么？",select("primary","请选择",D.activities))+block("你的投入方式更接近哪种？",choice("engagement",D.engagement,"radio"))+block("你估计等了多少秒？",'<label class="field">秒数（0–600）<input type="number" name="estimate" min="0" max="600" step="1" required></label><label class="check-label"><input type="checkbox" name="unknown">无法估计</label>')+scales(D.turn_scales);
  area.querySelector(".turn-recall").textContent=turn.prompt;checks("activities",q.activities);checks("engagement",[q.engagement]);form.elements.primary.value=q.primary;
  form.elements.estimate.value=q.estimate_seconds??"";form.elements.unknown.checked=q.estimate_unknown;form.elements.estimate.disabled=q.estimate_unknown;form.elements.estimate.required=!q.estimate_unknown;
  for(const [k,v] of Object.entries(q.ratings))checks("rating_"+k,[String(v)]);
 }else{
  $("survey-title").textContent="整体体验";$("survey-context").textContent="回想整段对话，补充你为什么会这样度过等待时间，以及整体感受。";
  area.innerHTML=block("你为什么选择刚才的等待方式？（可多选）",choice("reasons",D.reasons,"checkbox"))+scales(D.overall_scales)+select("age","年龄",bgLabels.age)+select("device","使用设备",bgLabels.device)+select("frequency","平时使用生成式 AI 的频率",bgLabels.frequency)+select("context","本次参与场所",bgLabels.context)+'<label class="field">其他感受（选填）<textarea name="note" maxlength="1000" rows="3"></textarea></label>';
  const q=state.overall;checks("reasons",q.reasons);for(const [k,v] of Object.entries(q.ratings))checks("rating_"+k,[String(v)]);for(const k of Object.keys(bgLabels))form.elements[k].value=q.background[k]||"";form.elements.note.value=q.note||"";
 }
 $("survey-screen").scrollTop=0;save();
}
function collect(){
 const form=$("survey-form"),data=new FormData(form),turn=state.turns[state.surveyPage];
 if(turn){const q=surveyFor(turn);q.activities=data.getAll("activities");q.primary=data.get("primary")||"";q.engagement=data.get("engagement")||"";q.estimate_unknown=form.elements.unknown.checked;form.elements.estimate.disabled=q.estimate_unknown;form.elements.estimate.required=!q.estimate_unknown;q.estimate_seconds=q.estimate_unknown?"":form.elements.estimate.value;q.ratings={};for(const [k] of D.turn_scales){const x=data.get("rating_"+k);if(x)q.ratings[k]=Number(x)}}
 else{const q=state.overall;q.reasons=data.getAll("reasons");q.ratings={};for(const [k] of D.overall_scales){const x=data.get("rating_"+k);if(x)q.ratings[k]=Number(x)}for(const k of Object.keys(bgLabels))q.background[k]=data.get(k)||"";q.note=data.get("note")||""}
 save();
}
$("survey-form").oninput=collect;$("survey-form").onchange=collect;
$("survey-back").onclick=()=>{collect();state.surveyPage--;renderSurvey()};
$("survey-form").onsubmit=async e=>{
 e.preventDefault();if(busy)return;collect();const turn=state.turns[state.surveyPage];
 if(turn){const q=surveyFor(turn);if(!q.activities.length||!q.activities.includes(q.primary)){$("survey-error").textContent="请选择等待活动，并从已选项中指定主要活动。";return}state.surveyPage++;renderSurvey();return}
 if(!state.overall.reasons.length){$("survey-error").textContent="请选择至少一项等待活动的原因。";return}
 busy=true;$("survey-next").disabled=true;
 try{if(!demo){const turn_surveys=state.turns.map(t=>{const q=surveyFor(t);return {...q,estimate_seconds:q.estimate_unknown?null:Number(q.estimate_seconds)}});const r=await post("complete",{...auth(),turn_surveys,overall:state.overall});if(!r.ok)throw Error("尚未确认提交。")}receipt()}
 catch(e){$("survey-error").textContent=e.message+" 请再次提交。"}finally{busy=false;$("survey-next").disabled=false}
};
function receipt(){show("done");$("done-text").textContent=demo?"演示已结束，没有向服务器上传作答。":"你的对话记录与反馈已成功保存。";$("receipt").textContent=demo?"":"记录编号："+state.auth.session_id;$("again").hidden=!demo;clear()}
$("resume").onclick=async()=>{
 if(!draft||busy)return;busy=true;$("resume").disabled=true;
 try{
  const info=await post("resume",draft.auth);
  if(info.study_version!==D.version)throw Error("实验版本不一致。");
  state=draft;if(info.status==="completed"){receipt();return}
  const known=new Map(state.turns.map(t=>[t.request_id,t]));
  const previous=state.pending;
  state.turns=info.turns.map(t=>({...t,telemetry:known.get(t.request_id)?.telemetry||telemetry(true)}));
  if(info.pending)state.pending={id:info.pending.request_id,prompt:info.pending.prompt,telemetry:telemetry(true)};
  else if(previous&&!state.turns.some(t=>t.request_id===previous.id))state.pending={...previous,telemetry:telemetry(true)};else state.pending=null;
  busy=false;
  if(state.phase==="survey"&&state.turns.length>=D.min_turns&&!state.pending&&!needsRecord()){state.surveyPage=Math.min(state.surveyPage,state.turns.length);renderSurvey()}else renderChat();
  save();
 }catch(e){$("intro-error").textContent=e.message}finally{busy=false;$("resume").disabled=false}
};
function abandon(){if(confirm("退出并清除本标签页暂存？已保存到数据库的记录会保留。")){clear();location.reload()}}
$("discard").onclick=abandon;$("exit").onclick=abandon;
$("privacy-mode").textContent=live?"当前使用真实 AI，消息和对话上下文会发送给模型服务商生成回复。模型调用可能产生费用。":"当前使用模拟回复，不调用外部 AI 服务；回复不一定针对你输入的具体问题。";
$("mode-note").textContent=demo?"公开模拟演示：不上传、不集中保存作答。":local&&live?"本机真实 AI · 对话数据保存于本机研究数据库。":local?"本机模拟模式 · 不消耗 API 额度。可在研究者后台切换到真实 AI。":"在线研究模式 · 数据保存在研究数据库。";
if(demo||local){$("code-wrap").hidden=true;$("code").required=false}
if(!demo&&!base){$("unconfigured").hidden=false;$("start-form").hidden=true}
if(!demo&&base){draft=load();if(draft?.auth){$("resume-box").hidden=false;$("start-form").hidden=true}else if(draft?.startId)state.startId=draft.startId}
show("intro");
})();
