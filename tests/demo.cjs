const fs=require('fs'),vm=require('vm'),assert=require('assert/strict');
const html=fs.readFileSync("demo/index.html","utf8");
assert(!/fetch\(|localStorage|sessionStorage|XMLHttpRequest|sendBeacon|<script src/i.test(html));
(async()=>{
for(let g=0;g<6;g++){
 const els={}, delays=[];
 const node=()=>({style:{},classList:{toggle(k,b){this.hidden=b}},value:'',focus(){},append(){},replaceChildren(){},reportValidity(){return true}});
 for(let [,id] of html.matchAll(/ id="([^"]+)"/g))els[id]=node();
 const c=vm.createContext({document:{getElementById:id=>els[id],querySelector:()=>node(),createElement:node},window:{scrollTo(){}},setTimeout(fn,ms){delays.push(ms);fn()}});
 vm.runInContext('Math.random=()=>'+(g+.1)/6+';'+html.split('<script>')[1].split('</script>')[0],c);
 els.start.onclick();assert(els.err.textContent);
 els.ageok.checked=els.consent.checked=true;
 els.start.onclick();
 for(let i=0;i<3;i++){
   assert(els.prompt.value);assert(els.finish.disabled);
   delays.length=0;await els.send.onclick();
   assert.equal(delays[0],[2000,9000,20000][g%3]);assert(!els.finish.disabled);
   els.answer.value='test';els.finish.onclick();
 }
 assert(!els.survey.classList.hidden);els.submit.onclick();assert(!els.done.classList.hidden);
 console.log(els.receipt.textContent);
}
})().catch(e=>{console.error(e);process.exitCode=1})