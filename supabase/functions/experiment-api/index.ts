import { createClient } from "npm:@supabase/supabase-js@2";

const cors={"Access-Control-Allow-Origin":"*","Access-Control-Allow-Headers":"authorization, x-client-info, apikey, content-type","Access-Control-Allow-Methods":"POST, OPTIONS"};
const url=Deno.env.get("SUPABASE_URL")||"";
const secretMap=Deno.env.get("SUPABASE_SECRET_KEYS")?JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS")!):{};
const serviceKey=secretMap.default||Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")||"";
const openaiKey=Deno.env.get("OPENAI_API_KEY")||"";
const model=Deno.env.get("OPENAI_MODEL")||"gpt-4o";
const studyCode=Deno.env.get("STUDY_ACCESS_CODE")||"";
const db=createClient(url,serviceKey,{auth:{persistSession:false}});
const json=(x:unknown,status=200)=>new Response(JSON.stringify(x),{status,headers:{...cors,"Content-Type":"application/json"}});
const sleep=(n:number)=>new Promise(r=>setTimeout(r,n));
const validUuid=(x:unknown):x is string=>typeof x==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(x);
const conditions=[
{condition:"creation-2",task_type:"creation",delay_seconds:2},{condition:"creation-9",task_type:"creation",delay_seconds:9},{condition:"creation-20",task_type:"creation",delay_seconds:20},
{condition:"advice-2",task_type:"advice",delay_seconds:2},{condition:"advice-9",task_type:"advice",delay_seconds:9},{condition:"advice-20",task_type:"advice",delay_seconds:20}];
async function getSession(b:any){if(!validUuid(b.session_id)||!validUuid(b.session_token))return null;const {data}=await db.from("experiment_sessions").select("*").eq("id",b.session_id).eq("session_token",b.session_token).maybeSingle();return data}
Deno.serve(async(req:Request)=>{
 if(req.method==="OPTIONS")return new Response("ok",{headers:cors});
 if(req.method!=="POST")return json({error:"Method not allowed"},405);
 if(!url||!serviceKey||!openaiKey)return json({error:"服务器尚未完成密钥配置。"},503);
 const route=new URL(req.url).pathname.split("/").filter(Boolean).pop();let b:any;
 try{b=await req.json()}catch{return json({error:"Invalid JSON"},400)}
 if(route==="start"){
  if(b.consent!==true||b.age_confirmed!==true)return json({error:"Consent and age confirmation are required."},400);
  if(studyCode&&b.access_code!==studyCode)return json({error:"参与码不正确。"},403);
  const {data:rows,error}=await db.from("experiment_sessions").select("condition").limit(10000);
  if(error)return json({error:"无法分配实验条件，请联系研究者。"},500);
  const counts:Record<string,number>=Object.fromEntries(conditions.map(c=>[c.condition,0]));
  for(const row of rows||[])if(row.condition in counts)counts[row.condition]++;
  const min=Math.min(...Object.values(counts)),choices=conditions.filter(c=>counts[c.condition]===min),chosen=choices[Math.floor(Math.random()*choices.length)],token=crypto.randomUUID();
  const {data,error:insertError}=await db.from("experiment_sessions").insert({session_token:token,condition:chosen.condition,task_type:chosen.task_type,delay_seconds:chosen.delay_seconds,experiment_version:String(b.experiment_version||"unknown"),consented_at:new Date().toISOString(),status:"started"}).select("id").single();
  if(insertError)return json({error:"无法创建实验记录，请稍后重试。"},500);
  return json({session_id:data.id,session_token:token,condition:chosen.condition,task_type:chosen.task_type,delay_seconds:chosen.delay_seconds});
 }
 if(route==="chat"){
  const session=await getSession(b);if(!session||session.status!=="started")return json({error:"实验会话无效或已结束。"},403);
  const prompt=typeof b.prompt==="string"?b.prompt.trim():"";if(!prompt||prompt.length>4000)return json({error:"提示词不能为空且不能超过4000字符。"},400);
  const taskIndex=Number(b.task_index);if(![1,2,3].includes(taskIndex))return json({error:"Invalid task index"},400);
  const {count,error:countError}=await db.from("experiment_chat_turns").select("id",{count:"exact",head:true}).eq("session_id",session.id);
  if(countError)return json({error:"无法验证对话次数。"},500);if((count||0)>=30)return json({error:"本次实验已达到30轮上限。"},429);
  const history=Array.isArray(b.history)?b.history.slice(-12):[];
  const safe=history.filter((m:any)=>["user","assistant"].includes(m?.role)&&typeof m?.content==="string").map((m:any)=>({role:m.role,content:m.content.slice(0,4000)}));
  const instructions=session.task_type==="creation"?"你是一名友好、认真、富有创造力的中文 AI 助手。请帮助参与者完成创作类任务，回答具体、清晰、自然。":"你是一名审慎、友好、实用的中文 AI 助手。请帮助参与者分析问题并提出可执行建议，必要时说明权衡因素。";
  const started=Date.now();
  let upstream:Response;
  try{upstream=await fetch("https://api.openai.com/v1/responses",{method:"POST",headers:{"Authorization":"Bearer "+openaiKey,"Content-Type":"application/json"},body:JSON.stringify({model,instructions,input:[...safe,{role:"user",content:prompt}],stream:true,max_output_tokens:1200})})}
  catch{return json({error:"无法连接 AI 服务。"},502)}
  if(!upstream.ok||!upstream.body){const detail=await upstream.text().catch(()=>"");console.error("OpenAI error",upstream.status,detail.slice(0,400));return json({error:"AI 服务暂时不可用，请稍后重试。"},502)}
  const encoder=new TextEncoder();
  const stream=new ReadableStream<Uint8Array>({async start(controller){
   const reader=upstream.body!.getReader(),decoder=new TextDecoder();let buffer="",answer="",firstMs:number|null=null,firstSent=false;
   const send=(o:unknown)=>controller.enqueue(encoder.encode(JSON.stringify(o)+"\n"));
   const eventHandler=async(raw:string)=>{const lines=raw.split("\n").filter(x=>x.startsWith("data:")).map(x=>x.slice(5).trim());if(!lines.length)return;let e:any;try{e=JSON.parse(lines.join("\n"))}catch{return}
    if(e.type==="response.output_text.delta"&&typeof e.delta==="string"){
     if(!firstSent){const wait=Math.max(0,session.delay_seconds*1000-(Date.now()-started));if(wait)await sleep(wait);firstMs=Date.now()-started;firstSent=true;send({type:"first_token",server_ms:firstMs,assigned_delay_seconds:session.delay_seconds})}
     if(answer.length)await sleep(40);answer+=e.delta;send({type:"delta",delta:e.delta});
    }else if(e.type==="error"||e.type==="response.failed")send({type:"error",message:"AI 生成过程中出现错误。"});
   };
   try{
    while(true){const {value,done}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});const chunks=buffer.split(/\r?\n\r?\n/);buffer=chunks.pop()||"";for(const chunk of chunks)await eventHandler(chunk)}
    if(buffer.trim())await eventHandler(buffer);
    const total=Date.now()-started;
    if(!answer.trim())send({type:"error",message:"模型未返回可显示文本，请重试。"});
    else{const {error}=await db.from("experiment_chat_turns").insert({session_id:session.id,task_index:taskIndex,user_prompt:prompt,assistant_response:answer,first_token_server_ms:firstMs,total_server_ms:total});if(error)console.error("chat save failed",error.message);send({type:"done",server_total_ms:total,first_token_server_ms:firstMs})}
    controller.close();
   }catch(e){console.error("stream error",e);try{send({type:"error",message:"连接中断，请重试。"});controller.close()}catch{}}
   finally{try{reader.releaseLock()}catch{}}
  }});
  return new Response(stream,{headers:{...cors,"Content-Type":"application/x-ndjson; charset=utf-8","Cache-Control":"no-cache, no-transform","X-Accel-Buffering":"no"}});
 }
 if(route==="complete"){
  const session=await getSession(b);if(!session||session.status!=="started")return json({error:"实验会话无效或已提交。"},403);
  if(!b.survey||!Array.isArray(b.task_records)||b.task_records.length!==3)return json({error:"问卷或任务记录不完整。"},400);
  const {error}=await db.from("experiment_sessions").update({survey:b.survey,task_records:b.task_records,event_log:Array.isArray(b.event_log)?b.event_log:[],completed_at:b.completed_at||new Date().toISOString(),status:"completed"}).eq("id",session.id).eq("session_token",session.session_token);
  if(error)return json({error:"保存实验数据失败，请稍后重试。"},500);return json({ok:true,session_id:session.id});
 }
 return json({error:"Unknown route"},404);
});
