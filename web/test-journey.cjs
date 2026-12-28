// 浏览示例不消耗 Codex 额度。任何意外生成请求即使在本机也会被拦住并使测试失败。
const assert = require('node:assert/strict')
const { readFile } = require('node:fs/promises')
const sizes = [320, 360, 390, 480, 504, 600, 704, 768, 820, 881, 920, 1024, 1280, 1440, 1800]

module.exports = async function inspection(browser, host, { uploads = false } = {}) {
  const ctx = await browser.newContext({ locale: 'zh-CN', reducedMotion: 'reduce' })
  const p = await ctx.newPage()
  const errors = [],
    writes = []
  const illegal = /^\/api\/(?:generate|paint|job|painting|adopt|save|archive|share)$/
  const click = (q) => p.locator(q).first().click()
  const act = (a) => click('[data-act="' + a + '"]:visible')
  const open = (q) => p.locator(q).first().waitFor()
  const closed = () => p.locator('#panel[open]').waitFor({ state: 'detached' })
  const size = async (w) => p.setViewportSize({ width: w, height: w < 480 ? 766 : 910 })
  p.setDefaultTimeout(8600)
  p.on('pageerror', (e) => errors.push(String(e)))
  p.on('response', (r) => {
    if (r.status() >= 400) errors.push([r.status(), r.url()])
  })
  await p.route('**/*', async (route) => {
    const r = route.request()
    const path = new URL(r.url())
    if (r.method() === 'POST') writes.push(path.pathname)
    if (
      path.origin !== host ||
      (r.method() === 'POST' &&
        (illegal.test(path.pathname) || (path.pathname === '/api/material' && !uploads)))
    ) {
      errors.push(path.pathname)
      return route.abort()
    }
    return route.continue()
  })
  const dimensions = async (label, widths = sizes) => {
    for (const w of widths) {
      await size(w)
      const bad = await p.evaluate(async () => {
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
        const list = document.querySelectorAll(
          'html,.bar,.journey-panel,.journey-title,.pending-facts,.brief-strip,.directions,.journey-toolbar,.node-walk,.case-wrap,.case-origin b,.diagram,.net-post,.net-posts,.inspect-controls,.art-compare,.result-sheet,.art-caption,.node-detail,.process-head,dialog[open],dialog[open] .idea-column,.proposal-paper,.proposal-tools,.paper-notes',
        )
        const issues = [...list]
          .filter((x) => x.clientWidth > 0 && x.scrollWidth > x.clientWidth + 2)
          .map((x) => [x.tagName, x.className, x.scrollWidth - x.clientWidth])
        const nodes = document.querySelectorAll('.net-post')
        if (nodes.length) {
          const svg = document.querySelector('.net-lines')
          if (svg.childElementCount < 6 || svg.innerHTML.includes('NaN')) issues.push(['连线无效'])
        }
        const poster = document.querySelector('.case-print')
        const tag = document.querySelector('.case-switch')
        if (poster && tag) {
          const a = poster.getBoundingClientRect(),
            b = tag.getBoundingClientRect()
          if (b.right - 7 > a.left && b.left + 7 < a.right && b.bottom - 7 > a.top && b.top + 7 < a.bottom)
            issues.push(['按钮遮挡示例海报'])
        }
        return issues
      })
      assert.deepEqual(bad, [], label + ' ' + w + 'px ' + JSON.stringify(bad))
    }
  }
  try {
    await p.goto(host + '/')
    await open('#start-form')
    const data = await p.evaluate(async () => (await fetch('/api/info')).json())
    if (uploads) assert.equal(data.codex, false)
    await p.fill('#request', '带着这一句进入手稿')
    await click('.add-intro')
    await p.fill('#description', '保留原来的介绍')
    await p.selectOption('#start-form [name=ratio]', '4:5')
    await p.reload()
    await open('#start-form')
    await click('.manual-link')
    await open('#editor')
    assert.equal(await p.inputValue('#editor [name=topic]'), '带着这一句进入手稿')
    assert.equal(await p.inputValue('#description'), '保留原来的介绍')
    assert.equal(await p.inputValue('#editor [name=ratio]'), '4:5')
    await click('[data-tab=create]')
    await open('#start-form')
    assert.equal(await p.inputValue('#request'), '')
    if (!data.example) {
      if (!data.bookExample && !data.priceExample) await open('.alt-demo')
      assert.deepEqual(errors, [])
      console.log('未安装示例，创作入口、手动编辑和图库替代入口通过')
      return
    }
    await dimensions('首页')
    await size(390)
    if (data.bookExample) {
      await act('start-switch')
      await open('.book-case')
      await dimensions('一句话示例')
      await click('.showcase')
      await open('.diagram')
      assert.match(p.url(), /#example\/book$/)
      await click('[data-node=D5]')
      await click('.method-proof summary')
      await open('.method-evidence .evidence-photos button')
      assert.match(await p.innerText('.method-evidence'), /方法例证/)
      await dimensions('方法例证', [320, 390, 560, 768, 1024])
      await act('journey-brief')
      assert.match(await p.innerText('.brief-summary'), /具体日期/)
      await dimensions('需求与待确认事项', [320, 390, 768])
      await click('.brief-summary [data-act=journey-supplement]')
      await open('#start-form .pending-facts')
      assert.match(await p.inputValue('#request'), /旧书交换会/)
      assert.equal(await p.inputValue('#description'), '')
      assert.equal(await p.evaluate(() => document.activeElement.id), 'description')
      assert.equal(await p.getAttribute('#description', 'aria-describedby'), 'pending-facts')
      await dimensions('按清单补充资料', [320, 390, 768, 1280])
      await p.fill('#description', '周六下午两点，在图书馆')
      await p.fill('#request', '这次换个题目')
      assert.equal(await p.locator('.pending-facts').count(), 0)
      assert.equal(await p.getAttribute('#description', 'aria-describedby'), null)
      await click('.manual-link')
      await open('#editor')
      assert.equal(await p.inputValue('#description'), '周六下午两点，在图书馆')
      await p.goto(host + '/#example/book')
      await open('.diagram')
      await p.selectOption('#example-picker', '#example')
      await p.waitForFunction(
        () =>
          location.hash === '#example' &&
          document.querySelector('.journey-title h1')?.textContent.includes('咖啡'),
      )
    } else {
      await click('.showcase')
    }
    await open('.diagram')
    if (data.priceExample) {
      await p.selectOption('#example-picker', '#example/price')
      await open('.input-summary .ref-file:nth-child(3)')
      assert.match(await p.innerText('.journey-title'), /价签/)
      assert.equal(await p.locator('.net-column[data-layer="1"]').count(), 0)
      assert.equal(await p.locator('[data-node="E5"]').count(), 1)
      await dimensions('直接说明的创作过程')
      await click('[data-node=sources]')
      await open('.evidence-photos a')
      assert.match(await p.innerText('.evidence-photos a'), /印墨质感/)
      assert.equal(await p.getAttribute('.evidence-photos a', 'href'), '/api/example/price-texture.webp')
      await click('[data-node=E5]')
      await act('journey-log')
      await open('.run-inside')
      assert.match(await p.textContent('.run-inside'), /程序整理后/)
      assert((await p.textContent('.run-inside')).includes('NIVO 冷萃咖啡\n单瓶 18 元'))
      await p.keyboard.press('Escape')
      await closed()
      await p.selectOption('#example-picker', '#example')
      await p.waitForFunction(
        () =>
          location.hash === '#example' &&
          document.querySelector('.journey-title h1')?.textContent.includes('咖啡') &&
          !document.querySelector('.journey-title h1')?.textContent.includes('价签'),
      )
    }
    await dimensions('创作过程')
    assert.equal(
      await p.locator('[data-act=journey-paint],[data-act=journey-adopt],[data-act=journey-stop]').count(),
      0,
    )
    await act('journey-all')
    await dimensions('全部岗位')
    assert.equal(
      await p.locator('.net-column:is([data-layer="1"],[data-layer="3"],[data-layer="4"]) .net-post').count(),
      data.posts.length,
    )
    await click('.net-post.unused')
    await open('.node-copy')
    assert.match(await p.innerText('#role-detail'), /岗位职责|本次分工/)
    await act('journey-all')
    await click('.from-start')
    const sequence = []
    while (true) {
      await open('#role-detail .node-walk')
      sequence.push(await p.innerText('#role-name'))
      assert(sequence.length < 23)
      if (await p.locator('[data-act=journey-result]').count()) break
      await click('.node-pager button:last-child')
    }
    assert.deepEqual(sequence.slice(0, 3), ['资料整理', '检索案例', '需求分析'])
    assert.deepEqual(sequence.slice(-4), ['方案评选', '制图统稿', '生成图片', '成图校对'])
    await act('journey-map')
    await click('[data-node=sources]')
    await open('.evidence-photos button')
    assert.match(await p.innerText('#role-detail'), /标题相关 · 冷萃/)
    assert.match(await p.innerText('#role-detail'), /实际用到的方法/)
    assert.match(await p.innerText('.evidence-photos button:first-child'), /冷萃|咖啡|玻璃/)
    assert.match(await p.innerText('.role-methods'), /用它自己的样子铺满画面/)
    assert.equal(await p.locator('.evidence-photos strong').count(), 0)
    await click('.evidence-photos button')
    await open('#panel[open]')
    assert.match(p.url(), /#photo\//)
    await p.goBack()
    await closed()
    assert.equal(await p.innerText('#role-name'), '检索案例')
    await click('[data-node=D4]')
    await open('#role-detail .used-method')
    assert.match(await p.innerText('#role-detail'), /用它自己的样子铺满画面/)
    await click('#role-detail .used-method')
    await open('#panel[open]')
    assert.match(p.url(), /#method\//)
    await p.keyboard.press('Escape')
    await closed()
    await p.waitForFunction(() => location.hash === '#example')
    await p.reload()
    await open('#role-detail .used-method')
    assert.equal(await p.getAttribute('.net-post[aria-pressed=true]', 'data-node'), 'D4')
    await act('journey-compare-ideas')
    await open('.idea-column')
    assert.equal(await p.locator('.idea-column').count(), 2)
    await dimensions('对比思路', [320, 390, 560, 701, 850, 1280])
    await click('[data-act=journey-choose][data-key="1"]')
    await closed()
    assert.equal(await p.getAttribute('.directions [aria-pressed=true]', 'data-key'), '1')
    assert.equal(await p.locator('.painting').count(), 0)
    const viewTitle = await p.title()
    await act('journey-export')
    await open('.proposal-paper')
    assert.equal(await p.locator('.proposal-paper img').count(), 0)
    assert.equal(await p.title(), '图片提案')
    await act('close')
    await closed()
    await p.waitForFunction((t) => document.title === t, viewTitle)
    await click('[data-node=paint]')
    await open('.painting')
    await act('journey-export')
    await open('.proposal-tools .plain:enabled')
    assert.match(await p.innerText('.proposal-paper'), /用它自己的样子铺满画面/)
    assert.equal(await p.locator('.proposal-paper img').count(), 1)
    await dimensions('提案预览', [320, 375, 560, 700, 701, 768, 1280])
    const saving = p.waitForEvent('download')
    await click('.proposal-tools .plain')
    const file = await saving
    assert.equal(file.suggestedFilename(), '图片提案.html')
    const html = await readFile(await file.path(), 'utf8')
    assert(html.includes('NIVO 冷萃咖啡') && html.includes('data:image/png;base64,'))
    assert(!/\/api\/|blob:|<script|src="http|#journey|\/assets\//i.test(html))
    await p.evaluate(() => window.dispatchEvent(new Event('beforeprint')))
    assert.equal(await p.locator('#print-document .paper-hero img').count(), 1)
    await p.evaluate(() => window.dispatchEvent(new Event('afterprint')))
    assert.equal(await p.locator('#print-document').count(), 0)
    await act('close')
    await closed()
    console.log('当前方向的文字提案、图文提案和打印版通过，未含站内路径或脚本')
    await act('journey-compare')
    await open('.art-compare.paired img')
    await p.evaluate(() =>
      Promise.all([...document.querySelectorAll('.art-compare img')].map((im) => im.decode())),
    )
    const sources = p.locator('.compare-source select')
    assert.equal(await sources.locator('option').count(), 2)
    await sources.selectOption('1')
    await p.waitForFunction(
      () =>
        document.querySelector('.art-port img')?.src.endsWith('product-full.webp') &&
        document.querySelector('.art-port img').naturalWidth > 0,
    )
    await dimensions('成图对照', [320, 390, 505, 546, 650, 768, 1024, 1440])
    assert.match(await p.innerText('.paired'), /原始素材/)
    await size(390)
    await click('.art-port img')
    await open('.magnified')
    assert.equal(await p.innerText('.inspect-zoom .fit'), '2×')
    await click('.inspect-zoom .grow')
    assert.equal(await p.innerText('.inspect-zoom .fit'), '3×')
    const offset = () => p.evaluate(() => [...document.querySelectorAll('.art-port')].map((el) => el.scrollTop))
    const before = await offset()
    assert(before.every((v) => v > 0))
    const viewport = await p.locator('.art-port').first().boundingBox()
    const pointer = [viewport.x + viewport.width / 2, viewport.y + viewport.height / 2]
    await p.mouse.move(...pointer)
    await p.mouse.down()
    await p.mouse.move(pointer[0], pointer[1] + 50, { steps: 4 })
    await p.mouse.up()
    const moved = await offset()
    assert(moved[0] < before[0] && Math.abs(moved[1] - before[1]) < 2, '拖动左图不应移动另一张')
    await p.locator('.art-port').first().press('0')
    assert.equal(await p.innerText('.inspect-zoom .fit'), '全图')
    await p.keyboard.press('Escape')
    await closed()
    await act('journey-enlarge')
    await open('.art-compare:not(.paired) img')
    await p.locator('.art-port').first().press('+')
    assert.equal(await p.innerText('.inspect-zoom .fit'), '1.5×')
    await click('.inspect-zoom .shrink')
    await dimensions('成图预览', [320, 390, 650, 980, 1320])
    await p.keyboard.press('Escape')
    await closed()
    assert.equal(await p.locator('.art-versions button').count(), 2)
    assert(!writes.includes('/api/material'))
    if (uploads) {
      await size(390)
      await act('journey-use')
      await open('.inspect-product')
      assert.match(await p.inputValue('#description'), /NIVO/)
      assert.match(await p.inputValue('#request'), /咖啡/)
      await p.reload()
      await open('.inspect-product')
      await click('.manual-link')
      await open('#editor .inspect-product')
      assert.match(await p.inputValue('#editor [name=topic]'), /咖啡/)
      assert.equal(writes.filter((x) => x === '/api/material').length, 1)
      if (data.priceExample) {
        await p.goto(host + '/#create')
        await open('.case-switch')
        await act('start-switch')
        if (data.bookExample) {
          await open('.book-case')
          await act('start-switch')
        }
        await open('.price-case')
        await dimensions('价签示例')
        await click('.showcase')
        await open('.input-summary .ref-file:nth-child(3)')
        await act('journey-use')
        await open('.inspect-product')
        assert.equal(await p.inputValue('#request'), '给这款咖啡做一张店内价签海报')
        assert.equal(await p.inputValue('#description'), 'NIVO 冷萃咖啡\n单瓶 18 元')
        assert.equal(await p.inputValue('#start-form [name=ratio]'), '4:5')
        assert.equal(await p.inputValue('#start-form [name=n]'), '1')
        assert.equal(writes.filter((x) => x === '/api/material').length, 2)
      }
    }
    assert.deepEqual(errors, [])
    assert(!writes.some((t) => illegal.test(t)))
    console.log(
      '创作入口、示例、分层浏览、查看图库和方法后返回、方案比较和成图对照通过',
      sizes.length,
      '种宽度，回看未提交任务',
    )
  } catch (err) {
    console.error(errors.slice(0, 6), (await p.innerText('body')).slice(-280))
    throw err
  } finally {
    await ctx.close()
  }
}
