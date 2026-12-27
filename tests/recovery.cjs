const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const html=fs.readFileSync("index.html","utf8");
const src=html.split("<script>")[1].split("</script>")[0];
const memory=new Map(),calls=[],server=[];
let lost=false, failSubmit=false, done=false;
const auth={session_id:"fixture",session_token:"test-only"};
function mount(){
 const nodes={},answers={};
 const element=()=>({style:{},classList:{toggle(_,v){this.hidden=v}},value:"",append(){},focus(){},checkValidity(){return true},reportValidity(){return true}});
 const el=id=>nodes[id]??=element();
 function query(sel){
   let m=sel.match(/name="([^"]+)"/),v=sel.match(/value="([^"]+)"/);
   if(!m)return null;
   if(v)return {set checked(x){if(x)answers[m[1]]=v[1]},value:v[1]};
   if(sel.includes(":checked"))return answers[m[1]]?{value:answers[m[1]]}:null;
   return element();
 }
 const storage={getItem:k=>memory.get(k),setItem:(k,v)=>memory.set(k,v),removeItem:k=>memory.delete(k)};
 const c=vm.createContext({window:{API_BASE:"https://example.invalid",scrollTo(){}},document:{getElementById:el,createElement:element,querySelector:query,hidden:false},
 location:{reload(){}},sessionStorage:storage,performance:{now:()=>5},TextDecoder,crypto:require('node:crypto').webcrypto,fetch:async(url,opt)=>{
   const route=url.split("/").pop(), body=JSON.parse(opt.body);calls.push(route);
   if(route==="start")return {ok:true,json:async()=>({...auth,task_type:"creation",delay_seconds:2})};
   if(route==="resume")return {ok:true,json:async()=>({status:done?"completed":"started",task_type:"creation",delay_seconds:2,turns:server})};
   if(route==="chat"){
     server.push({request_id:body.request_id,task_index:body.task_index,user_prompt:body.prompt,assistant_response:"回复"});
     const events=[{type:"first_token",server_ms:2000},{type:"delta",delta:"回复"},...(lost?[]:[{type:"done"}])];
     let i=0;return {ok:true,body:{getReader:()=>({read:async()=>i<events.length?{value:Buffer.from(JSON.stringify(events[i++])+"\n")}:{done:true}})}};
   }
   if(route==="complete"){
     assert.equal(body.task_records.length,3);assert.equal(Object.keys(body.survey).filter(k=>typeof body.survey[k]==="number"&&k!=="age").length,10);
     done=true;if(failSubmit)throw Error("response lost");
     return {ok:true,json:async()=>({ok:true,session_id:auth.session_id})};
   }
   throw Error(route);
 }});
 const run=src=>vm.runInContext(src,c);run(src);return {el,run,answers};
}
(async()=>{
 let p=mount();p.el("ageok").checked=p.el("consent").checked=true;await p.el("start").onclick();
 lost=true;await p.el("send").onclick();assert.equal(p.run("s.turns.length"),0);
 p.el("answer").value="draft";p.el("answer").oninput();
 p=mount();assert(!p.el("resume-box").hidden);await p.el("resume").onclick();
 assert.equal(p.run("s.turns.length"),1);assert.equal(p.el("answer").value,"draft");assert.equal(p.run("s.turns[0].first_token_client_ms"),null);
 p.el("finish").onclick();lost=false;
 for(let i=1;i<3;i++){await p.el("send").onclick();p.el("answer").value="answer";p.el("finish").onclick()}
 assert.equal(p.run("phase"),"survey");p.run("qids").forEach(k=>p.answers[k]="4");p.el("comment").value="draft comment";p.el("survey").onchange();
 p=mount();await p.el("resume").onclick();assert.equal(p.run("phase"),"survey");assert.equal(p.el("comment").value,"draft comment");assert.equal(Object.keys(p.answers).length,10);
 failSubmit=true;await p.el("submit").onclick();assert.equal(p.run("phase"),"survey");
 p=mount();await p.el("resume").onclick();assert.equal(p.run("phase"),"done");assert.equal(memory.size,0);
 assert.equal(calls.filter(x=>x==="start").length,1);assert.equal(calls.filter(x=>x==="chat").length,3);
 console.log("Recovery: lost chat confirmation recovered, drafts and survey restored, committed submission recovered without extra model calls.");
})().catch(e=>{console.error(e);process.exitCode=1});
