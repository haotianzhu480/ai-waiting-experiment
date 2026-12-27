const fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const root=path.resolve(__dirname,"..");
const output=path.resolve(process.argv[2]||path.join(root,".pages-build"));
assert.notEqual(output,root);
fs.mkdirSync(output,{recursive:true});
// Require a fresh output directory so unlisted files cannot survive from older builds.
assert.equal(fs.readdirSync(output).length,0,"Use an empty output directory");
const publicFiles=["index.html","config.js","demo/index.html","pilot/index.html","pilot/style.css","pilot/design.js","pilot/app.js","conversation/index.html","conversation/style.css","conversation/design.js","conversation/app.js"];
for(const name of publicFiles){
 const dest=path.join(output,name);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,name),dest);
}
fs.writeFileSync(path.join(output,".nojekyll"),"");
console.log("Public Pages files:",publicFiles.join(", "));
