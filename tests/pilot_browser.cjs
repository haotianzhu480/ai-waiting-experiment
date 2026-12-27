const {chromium}=require("playwright"), assert=require("node:assert/strict"), path=require("node:path"),fs=require("node:fs");
(async()=>{
 const root=path.resolve(__dirname,".."), browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_EXECUTABLE}:{})});
 try{
 for(const viewport of [{width:1280,height:900},{width:390,height:844}]){
  const context=await browser.newContext({viewport}),page=await context.newPage();
  const errors=[];page.on("pageerror",e=>errors.push(e.message));
  await page.route("http://pilot.test/**",async route=>{
    const u=new URL(route.request().url()), p=u.pathname==="/pilot/"?"pilot/index.html":u.pathname.slice(1);
    const file=path.join(root,p);
    if(!["config.js","pilot/index.html","pilot/style.css","pilot/design.js","pilot/app.js"].includes(p))return route.fulfill({status:404});
    const type=p.endsWith(".js")?"application/javascript":p.endsWith(".css")?"text/css":"text/html";
    await route.fulfill({contentType:type+"; charset=utf-8",body:fs.readFileSync(file)});
  });
  await page.clock.install();
  await page.goto("http://pilot.test/pilot/?demo=1");
  assert(await page.locator("#mode-note").textContent().then(s=>s.includes("不上传")));
  await page.locator("#age-confirm").check();await page.locator("#consent").check();await page.locator("#start").click();
  for(let i=0;i<2;i++){
    await page.locator("#send").click();
    await page.locator(".waiting").waitFor({state:"visible"});
    assert(!(await page.locator("#result-form").isVisible()));
    await page.clock.fastForward(46000);
    await page.locator("#result-form").waitFor({state:"visible"});
    assert((await page.locator(".ai-text").textContent()).includes("建议"));
    const width=await page.evaluate(()=>({client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth}));
    assert(width.scroll<=width.client+1);
    if(i===0&&process.env.PILOT_SCREENSHOTS)await page.screenshot({path:path.join(process.env.PILOT_SCREENSHOTS,"pilot-"+viewport.width+".png")});
    await page.locator("#answer").fill("我会选择建议里的方案，因为可以实施。");await page.locator("#next").click();
  }
  for(let i=0;i<2;i++){
    await page.locator('[name="activities"][value="watch"]').check();await page.locator('[name="primary"]').selectOption("watch");
    await page.locator('[name="engagement"][value="none"]').check();await page.locator('[name="reasons"][value="short"]').check();
    await page.locator('[name="estimate"]').fill("10");
    for(const el of await page.locator('.scale-row').all())await el.locator('input[value="4"]').check();
    await page.locator("#survey-next").click();
  }
  for(const [key,v] of Object.entries({age:"18-20",device:"computer",frequency:"weekly",context:"campus"}))await page.locator('[name="'+key+'"]').selectOption(v);
  await page.locator("#survey-next").click();await page.locator("#done-screen").waitFor({state:"visible"});
  assert((await page.locator("#done-text").textContent()).includes("没有向服务器上传"));
  assert.deepEqual(errors,[]);await context.close();
 }
 console.log("2.0 desktop/mobile Chromium end-to-end simulation passed.");
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
