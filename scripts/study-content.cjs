const fs=require("node:fs"),assert=require("node:assert/strict"),path=require("node:path");
const root=path.resolve(__dirname,"..");
const config=JSON.parse(fs.readFileSync(path.join(root,"study-content.json"),"utf8"));
assert.deepEqual(Object.keys(config.tasks),["creation","advice"]);
for(const group of Object.values(config.tasks))assert.equal(group.length,3);
assert.equal(config.scales.length,10);
assert.equal(new Set(config.scales.map(s=>s.id)).size,10);
const tasks="const tasks="+JSON.stringify(config.tasks)+";";
const scales="const qids="+JSON.stringify(config.scales.map(s=>s.id))+",qlabs="+JSON.stringify(config.scales.map(s=>s.label))+";";
const check=process.argv.includes("--check");
for(const name of ["index.html","demo/index.html"]){
 const file=path.join(root,name),old=fs.readFileSync(file,"utf8").replace(/\r\n/g,"\n");
 let updated=old;
 for(const [key,generated] of [["TASKS",tasks],["SCALES",scales]]){
   const start="// BEGIN GENERATED "+key,end="// END GENERATED "+key;
   assert.equal(updated.split(start).length,2);assert.equal(updated.split(end).length,2);
   updated=updated.replace(new RegExp(start+"[^]*?"+end),()=>start+"\n"+generated+"\n"+end);
 }
 if(check)assert.equal(updated,old,name+" content differs; run node scripts/study-content.cjs");
 else fs.writeFileSync(file,updated);
}
const py=fs.readFileSync(path.join(root,"backend/main.py"),"utf8").match(/SCALES = \(([^]*?)\)/)[1];
assert.deepEqual([...py.matchAll(/"([^"]+)"/g)].map(x=>x[1]),config.scales.map(s=>s.id));
console.log("Study tasks and scale keys agree across both pages and backend.");
