const {chromium}=require("playwright"),assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
(async()=>{
 const root=path.resolve(__dirname,".."),browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{})});
 try{for(const viewport of [{width:1280,height:900},{width:390,height:844}]){
  const ctx=await browser.newContext({viewport}),page=await ctx.newPage(),errors=[];page.on("pageerror",e=>errors.push(e.message));
  await page.route("http://conversation.test/**",async route=>{
    const u=new URL(route.request().url()),p=u.pathname==="/conversation/"?"conversation/index.html":u.pathname.slice(1);
    if(!["config.js","conversation/index.html","conversation/style.css","conversation/design.js","conversation/app.js"].includes(p))return route.fulfill({status:404});
    const type=p.endsWith(".js")?"application/javascript":p.endsWith(".css")?"text/css":"text/html";
    await route.fulfill({contentType:type+"; charset=utf-8",body:fs.readFileSync(path.join(root,p))});
  });
  await page.clock.install();await page.goto("http://conversation.test/conversation/?demo=1");
  await page.locator("#age-confirm").check();await page.locator("#consent").check();await page.locator("#start").click();
  assert.equal(await page.locator("#header-title").textContent(),"AI 助手");
  for(let i=0;i<3;i++){
   await page.locator("#prompt").fill("我的第 "+(i+1)+" 个问题");await page.locator("#send").click();
   await page.locator(".thinking").waitFor({state:"visible"});assert.equal(await page.locator(".ai-name").last().textContent(),"AI 助手");assert((await page.locator(".thinking").textContent()).includes("正在思考"));
   if(i===0&&process.env.CONVERSATION_SCREENSHOTS)await page.screenshot({path:path.join(process.env.CONVERSATION_SCREENSHOTS,"thinking-"+viewport.width+".png")});
   await page.clock.fastForward(46000);
   await page.locator(".thinking").waitFor({state:"hidden"});await page.waitForFunction(()=>!document.querySelector("#prompt").disabled);
   assert.equal(await page.locator(".message-user").count(),i+1);assert.equal(await page.locator(".message-ai").count(),i+1);
   assert(await page.locator(".message-ai").last().textContent().then(x=>x.length>20));
   if(i<2)assert(!(await page.locator("#finish").isVisible()));
  }
  assert(await page.locator("#finish").isVisible());
  const width=await page.evaluate(()=>({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));assert(width.scroll<=width.client+1);
  if(process.env.CONVERSATION_SCREENSHOTS)await page.screenshot({path:path.join(process.env.CONVERSATION_SCREENSHOTS,"chat-"+viewport.width+".png")});
  await page.locator("#finish").click();
  for(let i=0;i<3;i++){
   await page.locator('[name="activities"][value="watch"]').check();await page.locator('[name="primary"]').selectOption("watch");await page.locator('[name="engagement"][value="none"]').check();await page.locator('[name="estimate"]').fill("10");
   for(const el of await page.locator(".scale-row").all())await el.locator('input[value="4"]').check();
   await page.locator("#survey-next").click();
  }
  await page.locator('[name="reasons"][value="short"]').check();for(const el of await page.locator(".scale-row").all())await el.locator('input[value="4"]').check();
  for(const [k,v] of Object.entries({age:"18-20",device:"phone",frequency:"weekly",context:"campus"}))await page.locator('[name="'+k+'"]').selectOption(v);
  await page.locator("#survey-next").click();await page.locator("#done-screen").waitFor({state:"visible"});assert.deepEqual(errors,[]);await ctx.close();
 }
 console.log("3.1 desktop/mobile free-input multi-turn browser workflow passed.");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
