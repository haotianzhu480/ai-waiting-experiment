const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(__dirname,".."),d=JSON.parse(fs.readFileSync(path.join(root,"backend/conversation_design.json"),"utf8").replace(/^\uFEFF/,""));
assert.deepEqual(d.delays,[5,20,45]);assert.equal(d.min_turns,3);assert.equal(d.max_turns,5);
assert.equal(d.mock_replies.length,d.max_turns);
const target=path.join(root,"conversation/design.js"),expected="window.CONVERSATION_DESIGN="+JSON.stringify(d)+";\n";
if(process.argv.includes("--check"))assert.equal(fs.readFileSync(target,"utf8").replace(/^\uFEFF/,"").replace(/\r\n/g,"\n"),expected);else fs.writeFileSync(target,expected);
console.log("3.0 design and public simulation agree.");
