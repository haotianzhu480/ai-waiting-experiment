const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(__dirname,".."),design=JSON.parse(fs.readFileSync(path.join(root,"backend/pilot_design.json"),"utf8").replace(/^\uFEFF/,""));
assert.deepEqual(design.delays,[5,20,45]);
assert.equal(design.sequences.length,4);
for(const seq of design.sequences){assert.equal(seq.length,2);assert.notEqual(design.tasks[seq[0]].type,design.tasks[seq[1]].type);assert.notEqual(design.tasks[seq[0]].scenario,design.tasks[seq[1]].scenario)}
assert.equal(new Set(design.scales.map(s=>s[0])).size,12);
const target=path.join(root,"pilot/design.js"),generated="window.STUDY_DESIGN="+JSON.stringify(design)+";\n";
if(process.argv.includes("--check"))assert.equal(fs.readFileSync(target,"utf8").replace(/^\uFEFF/,"").replace(/\r\n/g,"\n"),generated);
else fs.writeFileSync(target,generated);
console.log("2.0 materials and counterbalanced task sequences checked.");
