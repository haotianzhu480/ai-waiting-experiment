const vm=require('node:vm'), assert=require('node:assert/strict'),fs=require('node:fs');
const html=fs.readFileSync('index.html','utf8');
const els={}, node=()=>({style:{},classList:{toggle(){}},append(){},value:""});
let clock=0, chunks=[], requests=[];
const c=vm.createContext({
  window:{API_BASE:"https://example.invalid",scrollTo(){}},
  document:{getElementById:id=>els[id]??=node(),createElement:node,hidden:false},
  performance:{now:()=>clock},TextDecoder,crypto:require('node:crypto').webcrypto,
  fetch:async(_url,opt)=>{requests.push(JSON.parse(opt.body));return {ok:true,body:{getReader:()=>({read:async()=>{
    if(!chunks.length)return {done:true};
    const [ms,obj]=chunks.shift();clock=ms;
    return {value:Buffer.from(JSON.stringify(obj)+"\n")};
  }})}}}
});
const run=src=>vm.runInContext(src,c);
run(html.split("<script>")[1].split("</script>")[0]);
(async()=>{
  for(const type of ["creation","advice"])for(const delay of [2,9,20]){
    clock=0;
    run('s.type="'+type+'";s.delay='+delay+';render()');
    assert.doesNotMatch(els.cond.textContent,/秒|creation|advice/);
    const events=[[10,{type:"first_token",server_ms:9}],[50,{type:"delta",delta:"正文"}]];
    chunks=events.slice();await els.send.onclick();
    assert.equal(run("s.turns.length"),0);assert(els.finish.disabled);
    clock=0;chunks=[...events,[70,{type:"done"}]];await els.send.onclick();
    assert.equal(run("s.turns[0].first_token_client_ms"),null);assert.equal(requests.at(-1).request_id,requests.at(-2).request_id);
    assert(!els.finish.disabled);
    els.prompt.value="追问";chunks=[[90,{type:"error",message:"offline"}]];
    await els.send.onclick();assert(els.finish.disabled);assert.equal(run("s.turns.length"),1);
    clock=0;chunks=[...events,[70,{type:"done"}]];await els.send.onclick();
    assert(!els.finish.disabled);assert.equal(run("s.turns.length"),2);assert.equal(requests.at(-1).request_id,requests.at(-2).request_id);
  }
  console.log("Six client conditions passed: masking, timing, truncation, follow-up failure");
})().catch(e=>{console.error(e);process.exitCode=1});
