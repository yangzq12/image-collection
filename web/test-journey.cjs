// 浏览示例不消耗 Codex 或 97API 额度。任何意外生成请求即使在本机也会被拦住并使测试失败。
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
          'html,.bar,.journey-panel,.journey-title,.pending-facts,.brief-strip,.journey-toolbar,.story-pager,.story-switch,.story-work,.story-controls,.story-track,.step-state,.step-identity,.structure,.story-field,.agent-options,.story-stops,.moment,.input-links,.input-summary,.input-title,.make-actions,.case-wrap,.case-origin b,.result-sheet,.agent-result,.step-assign,.process-head,dialog[open],dialog[open] .idea-column,.proposal-paper,.proposal-tools,.paper-notes',
        )
        const issues = [...list]
          .filter((x) => x.clientWidth > 0 && x.scrollWidth > x.clientWidth + 2)
          .map((x) => [x.tagName, x.className, x.scrollWidth - x.clientWidth])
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
    if (uploads) {
      assert.equal(data.codex, false)
      assert.equal(data.imageApi.ready, false)
    }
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
      await open('.story-controls')
      assert.match(p.url(), /#example\/book$/)
      await size(390)
      await p.selectOption('#story-picker', 'concept')
      assert.match(await p.innerText('.step-identity'), /情境叙事/)
      await open('.input-summary .input-links')
      assert.match(await p.innerText('.input-summary'), /纯文字/)
      assert.equal(await p.locator('.input-summary img').count(), 0)
      await act('journey-brief')
      assert.match(await p.innerText('.brief-summary'), /日期/)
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
      await open('.story-controls')
      await p.selectOption('#example-picker', '#example')
      await p.waitForFunction(
        () =>
          location.hash === '#example' &&
          document.querySelector('.journey-title h1')?.textContent.includes('咖啡'),
      )
    } else {
      await click('.showcase')
    }
    await open('.story-controls')
    if (data.priceExample) {
      await p.selectOption('#example-picker', '#example/price')
      await p.waitForFunction(() => document.querySelector('.journey-title h1')?.textContent.includes('价签'))
      await size(390)
      await p.selectOption('#story-picker', 'concept')
      assert.match(await p.innerText('.step-identity'), /直接呈现/)
      await p.selectOption('#story-picker', 'E4')
      const original = 'NIVO 冷萃咖啡\n单瓶 18 元'
      assert.equal(await p.textContent('.story-field[data-field=E4] dd'), original)
      await open('.input-summary .input-links')
      assert.equal(await p.locator('.input-summary img').count(), 1)
      await dimensions('直接呈现的原文与价签')
      await p.selectOption('#example-picker', '#example')
      await p.waitForFunction(
        () =>
          location.hash === '#example' &&
          document.querySelector('.journey-title h1')?.textContent === '给这款咖啡做一张海报',
      )
    }
    await open('.input-summary .input-links')
    const example = await p.evaluate(async () => (await (await fetch('/api/example/case.json')).json()).job)
    const story = example.network.story
    assert.equal(example.result.ideas.length, 1)
    assert.equal(story.steps.length, 18)
    assert.equal(await p.locator('.story-stops button').count(), story.plan.length)
    assert.equal(await p.locator('.input-summary img').count(), 1)
    assert.equal(
      await p
        .locator(
          '[data-act=journey-paint],[data-act=journey-adopt],[data-act=journey-stop],.directions,.painting',
        )
        .count(),
      0,
    )
    await dimensions('创作过程')
    await open('.structure')
    await click('.story-switch [data-key=frame]')
    await size(390)
    await p.selectOption('#story-picker', 'E1')
    await open('.structure')
    assert.equal(await p.locator('.story-field.updated [data-key=E1]').count(), 1)
    assert.equal(await p.locator('.story-field[data-field=P1].empty').count(), 1)
    await p.locator('#story-range').press('ArrowRight')
    assert.match(await p.innerText('.story-field[data-field=E2] dd'), /不启用/)
    assert.equal(await p.locator('.structure .updated').count(), 0)
    await p.reload()
    await open('.structure')
    assert.equal(await p.inputValue('#story-picker'), 'E2')
    await click('.structure [data-key=E1]')
    await open('.agent-result')
    assert.equal(await p.inputValue('#story-picker'), 'E1')
    await click('.story-track [data-act=journey-step]')
    const frame = { ...story.initial }
    for (const [i, step] of story.steps.entries()) {
      assert.equal(await p.inputValue('#story-picker'), step.role)
      assert.equal(await p.inputValue('#story-range'), String(i + 1))
      assert.equal(await p.getAttribute('.story-stops [aria-pressed=true]', 'data-key'), step.role)
      const before = frame.picture
      for (const delta of step.changes) {
        assert.equal(delta.before, frame[delta.field] || '')
        frame[delta.field] = delta.after
      }
      assert.equal(
        await p.textContent('.scene-now'),
        frame.picture || frame.message || frame.subject || frame.topic,
      )
      const fields = await p
        .locator('.structure [data-field]')
        .evaluateAll((els) =>
          els.map((el) => [
            el.dataset.field,
            el.classList.contains('updated'),
            el.classList.contains('empty'),
            el.querySelector('dd').textContent,
          ]),
        )
      assert(fields.length >= 12)
      for (const [key, updated, empty, value] of fields) {
        assert.equal(
          updated,
          step.changes.some((c) => c.field === key),
        )
        if (!empty) assert.equal(value, frame[key], key)
      }
      if (before && step.changes.some((c) => c.field === 'picture'))
        assert.equal(await p.textContent('.earlier p'), before)
      const skipped = step.status === 'skip'
      assert.equal(await p.locator('#role-detail [data-act=journey-log]').count(), Number(!skipped))
      if (skipped) {
        assert.match(await p.innerText('.agent-result'), /未启用原因/)
        assert.equal(frame.picture, before)
      } else {
        assert((await p.innerText('.step-identity')).includes(step.selection.agent.name))
        assert.equal(await p.locator('.agent-options li').count(), step.selection.options.length)
      }
      if (i === 3) {
        await click('.agent-options summary')
        assert.match(await p.innerText('.agent-options'), /实物特征 · 已选/)
        await dimensions('六种构思方式', [320, 390, 768, 1024])
      }
      if (i + 1 < story.steps.length) await click('.story-pager [aria-label=下一步]')
    }
    assert.deepEqual(frame, story.frame)
    await p.locator('#story-range').press('Home')
    assert.equal(await p.inputValue('#story-picker'), 'intake')
    await p.locator('#story-range').press('ArrowRight')
    assert.equal(await p.inputValue('#story-picker'), 'sources')
    await open('.clue-grid button')
    assert.match(await p.innerText('.clue-grid'), /仅供构思/)
    await click('.clue-grid button')
    await open('#panel[open]')
    assert.match(p.url(), /#photo\//)
    await p.goBack()
    await closed()
    assert.equal(await p.inputValue('#story-picker'), 'sources')
    await size(1280)
    await click('.story-stops [data-key=P1]')
    await click('.step-method')
    await open('#panel[open]')
    assert.match(p.url(), /#method\//)
    await p.keyboard.press('Escape')
    await closed()
    await p.waitForFunction(() => location.hash === '#example/case/P1/changes')
    await p.reload()
    await open('#role-detail .step-method')
    assert.equal(await p.inputValue('#story-picker'), 'P1')
    await act('journey-follow')
    assert.equal(await p.inputValue('#story-picker'), 'compose')
    await click('.input-summary .read-prompt')
    await open('.packet-content')
    await click('.source-step[data-key=P1]')
    await closed()
    assert.equal(await p.inputValue('#story-picker'), 'P1')
    await click('.jump-field')
    await open('.render-line.traced')
    assert.equal(await p.getAttribute('.render-line.traced', 'data-section'), 'layout')
    assert.equal(await p.textContent('.render-line.traced p'), story.frame.P1)
    await p.keyboard.press('Escape')
    await closed()
    await act('journey-follow')
    const viewTitle = await p.title()
    await act('journey-export')
    await open('.proposal-paper')
    assert.equal(await p.locator('.proposal-paper img').count(), 0)
    assert.equal(await p.title(), '图片提案')
    await dimensions('提案预览', [320, 375, 560, 700, 701, 768, 1280])
    const saving = p.waitForEvent('download')
    await click('.proposal-tools .plain')
    const file = await saving
    assert.equal(file.suggestedFilename(), '图片提案.html')
    const html = await readFile(await file.path(), 'utf8')
    assert(html.includes('NIVO 冷萃咖啡'))
    assert(!/\/api\/|blob:|<script|src="http|#journey|\/assets\//i.test(html))
    await p.evaluate(() => window.dispatchEvent(new Event('beforeprint')))
    assert.equal(await p.locator('#print-document').count(), 1)
    await p.evaluate(() => window.dispatchEvent(new Event('afterprint')))
    await act('close')
    await closed()
    await p.waitForFunction((t) => document.title === t, viewTitle)
    assert(!writes.includes('/api/material'))
    // 在没有浏览历史的新文档中打开公开示例步骤，核对当前画面和步骤对应。
    await size(390)
    await p.goto('about:blank')
    await p.goto(host + '/#example/case/concept')
    await open('.agent-result')
    assert.equal(await p.inputValue('#story-picker'), 'concept')
    assert.equal(
      await p.textContent('.scene-now'),
      story.steps[3].changes.find((c) => c.field === 'picture').after,
    )
    assert.equal(await p.locator('.story-field[data-field=P1].empty').count(), 1)
    await p.waitForFunction(() => {
      const scene = document.querySelector('.scene-now').getBoundingClientRect()
      return scene.top >= 0 && scene.top < innerHeight
    })
    await click('.story-switch [data-key=frame]')
    await p.selectOption('#story-picker', 'P1')
    const address = p.url()
    assert.equal(address, host + '/#example/case/P1/frame')
    await p.goto('about:blank')
    await p.goto(address)
    await open('.structure')
    assert.equal(await p.inputValue('#story-picker'), 'P1')
    assert.equal(await p.textContent('.story-field.updated[data-field=P1] dd'), story.frame.P1)
    assert.equal(await p.locator('.story-field[data-field=P4].empty').count(), 1)
    await act('journey-follow')
    assert.equal(p.url(), host + '/#example')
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
        await open('.input-summary .input-links')
        await act('journey-use')
        await open('.inspect-product')
        assert.match(await p.inputValue('#request'), /给这款咖啡做一张店内价签海报，逐行保留原文/)
        assert.equal(await p.inputValue('#description'), 'NIVO 冷萃咖啡\n单瓶 18 元')
        assert.equal(await p.inputValue('#start-form [name=ratio]'), '4:5')
        assert.equal(await p.locator('#start-form [name=n]').count(), 0)
        assert.equal(writes.filter((x) => x === '/api/material').length, 2)
      }
    }
    assert.deepEqual(errors, [])
    assert(!writes.some((t) => illegal.test(t)))
    console.log(
      '创作入口、逐步回放、整稿对照、案例与方法返回、提案和打印通过',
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
