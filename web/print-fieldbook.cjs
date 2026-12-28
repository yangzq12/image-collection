/* 将本仓库打包出的受信 HTML 导出为五页图册。排版离线完成，保留矢量可选文字。 */
'use strict';
const {chromium}=require('playwright');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const [input,output]=process.argv.slice(2);
if(!output?.endsWith('.pdf')||fs.existsSync(output))throw Error('请选择尚不存在的 PDF 输出路径');
const file=pathToFileURL(input).href;
const style=`
@page {size:1440px 1100px;margin:0}
html,body {display:block;margin:0;background:#f7f6f0;width:1440px;font-size:18px}
body {print-color-adjust:exact;-webkit-print-color-adjust:exact}
.page {width:1440px;height:1100px;page-break-after:always;margin:0;padding:0 65px;display:flex;flex-direction:column}
.page:last-child {break-after:auto}
.topline,.folio {display:flex;align-items:center;justify-content:space-between;gap:12px}
.topline {border-bottom:1px solid var(--line);height:89px;margin-bottom:36px}
.brand {font-size:23px}
.topline>small,.folio>small {font-size:15px}
.page .project {grid-template-columns:360px 1fr;gap:52px}
.page .side {padding-top:4px}
.side small {font-size:16px}
h1 {font-size:48px}
.note {font-size:16px}
.poster img{width:100%;aspect-ratio:2/3;height:auto}
.single .poster img{aspect-ratio:3/2}
.zoom,.next,.get,details,nav {display:none}
.side .brief{margin-bottom:24px;padding-bottom:24px}
.caption {font-size:16px}
.links {gap:6px;margin-top:10px}
.tag {font-size:14px;padding:4px 9px}
.folio {margin-top:auto;padding:16px 0 23px;border-top:1px solid var(--line)}
.intro {margin-top:8px;max-width:1100px}
.outcomes {gap:24px;margin:12px 0}
.result {padding:27px 31px}
.result p,.result small {font-size:17px}
.result h2 {font-size:50px}
.footnote {margin-top:18px;max-width:1060px}
.footnote p {font-size:17px}
`;
(async()=>{
  const b=await chromium.launch({args:['--no-sandbox','--no-proxy-server']});
  try{
    const ctx=await b.newContext({viewport:{width:1440,height:1100},offline:true});
    const p=await ctx.newPage();
    const problems=[];
    p.on('pageerror',e=>problems.push(e.message));
    await p.route('**/*',r=>r.request().url()===file||r.request().url().startsWith('data:')?r.continue():r.abort());
    await p.goto(file);
    await p.emulateMedia({media:'print'});
    await p.addStyleTag({content:style});
    await p.evaluate(async()=>{
      const pages=[];
      for(let i=0;i<5;i++){
        if(i===4)results();else project(i);
        const head=block('topline',document.querySelector('.brand').cloneNode(true),
          small(i===4?'试验与证据　/　不同评审分开读':'四题七图　/　'+cases[i].name));
        const footer=block('folio',small(i<4?'图片知识库　　内置工具生成的样稿，投放前请核实实际资料。':'图片知识库　　冻结结果与第六版改动的完整说明见独立仓库 docs 目录。'),
          small('2026.12.28　　'+pad(i+1)+' / 05'));
        const children=[...main.children].filter(n=>!n.classList.contains('chapters'));
        const page=block('page',head,children,footer);
        for(const el of page.querySelectorAll('.get,.next,.zoom,details'))el.remove();
        for(const el of page.querySelectorAll('a'))el.removeAttribute('href');
        pages.push(page);
      }
      document.body.replaceChildren(...pages);
      document.title='图片知识库 · 四题七图与试验结果';
      await Promise.all([...document.images].map(v=>v.decode()));
      await document.fonts.ready;
    });
    const checks=await p.evaluate(()=>Array.from(document.querySelectorAll('.page'),node=>({
      w:node.scrollWidth,h:node.scrollHeight,body:node.offsetHeight,
      gap:Math.round(node.lastChild.getBoundingClientRect().top-node.lastChild.previousSibling.getBoundingClientRect().bottom)
    })));
    console.log(JSON.stringify(checks));
    assert.ok(checks.length===5&&checks.every(v=>v.w<=1440&&v.h<=1100&&v.gap>=0));
    assert.deepEqual(problems,[]);
    const pdf=await p.pdf({preferCSSPageSize:true,printBackground:true,tagged:true});
    fs.writeFileSync(output,pdf,{flag:'wx'});
    console.log('PDF',pdf.length,'bytes');
  }finally{await b.close();}
})().catch(e=>{console.error(e.message.slice(0,370));process.exitCode=1;});
