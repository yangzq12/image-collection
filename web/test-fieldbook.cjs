/* file:// 打开，阻断任何有效网络，验证四题七图和方法检索。 */
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const fs=require('node:fs');
const file=pathToFileURL(process.argv[2]).href;
const issues=[];
(async()=>{
  const browser=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
  try{
    for(const width of [350,820,1366]){
      const c=await browser.newContext({viewport:{width,height:895},offline:true,acceptDownloads:true});
      const p=await c.newPage();
      p.setDefaultTimeout(6000);
      await p.route('**/*',route=>{
        const u=route.request().url();
        if(u===file||u.startsWith('data:'))return route.continue();
        issues.push('unexpected request');return route.abort();
      });
      p.on('pageerror',e=>issues.push(e.message));
      const layout=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await p.goto(file);
      await p.locator('.poster img').first().waitFor();
      let n=0;
      for(let i=0;i<4;i++){
        await p.locator('.chapters a').nth(i).click();
        await p.locator('.chapters [aria-current=step]').getAttribute('href');
        await p.waitForFunction(k=>document.querySelector('.chapters [aria-current=step]').getAttribute('href')===k,'#case-'+(i+1));
        n+=await p.locator('.poster img').count();
        await p.locator('.poster img').evaluateAll(ims=>Promise.all(ims.map(im=>im.decode())));
        await p.locator('figure details summary').first().click();
        await layout();
        if(!i){
          await p.locator('.poster').first().click();
          await p.locator('#viewer').evaluate(im=>im.decode());
          await p.keyboard.press('Escape');
          const [download]=await Promise.all([p.waitForEvent('download'),p.locator('.get').first().click()]);
          assert.equal(download.suggestedFilename(),'breakfast-before.png');
          assert.ok(fs.readFileSync(await download.path()).equals(fs.readFileSync(__dirname+'/examples/breakfast-before.png')));
          if(width===1366&&process.argv[3]){
            await p.locator('figure details summary').first().click();
            await p.evaluate(()=>scrollTo(0,0));
            await p.screenshot({path:process.argv[3]});
          }
        }
      }
      assert.equal(n,7);
      await p.locator('.tag').first().click();
      await p.locator('.entry').waitFor();await layout();
      assert.ok((await p.locator('.entry').innerText()).includes('箭头'));
      await p.getByRole('link',{name:'查方法'}).click();
      await p.locator('.method').first().waitFor();
      assert.equal(await p.locator('.method').count(),96);
      await p.getByRole('button',{name:'试用新增'}).click();
      assert.equal(await p.locator('.method').count(),6);
      await p.getByRole('searchbox').fill('E5-target');
      assert.equal(await p.locator('.method').count(),1);
      await p.locator('.method summary').click();
      await layout();
      await p.getByRole('link',{name:'看结果'}).click();
      await p.locator('.result').first().waitFor();await layout();
      await c.close();
    }
    assert.deepEqual(issues,[]);
    console.log('独立文件断网通过，四题七张原图、实际指令、原图下载、96 条检索、6 条试用筛选，350/820/1366 三档宽度。');
  }finally{await browser.close();}
})().catch(e=>{console.error(e.message.slice(0,450));process.exitCode=1;});
