// 只在本机预发布端口写入；--live 仅浏览已上线页面。
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const base = path.resolve(__dirname, '..')
const live = process.argv.includes('--live')
const port = live ? 3395 : 13395
const textOnly = process.argv.includes('--text')
const full = !live && !textOnly
const tag = '平台验收' + Date.now()
const host = 'http://127.0.0.1:' + port
const widths = [320, 360, 390, 480, 600, 704, 768, 820, 920, 1024, 1280, 1440, 1800]

async function sharedPlan(browser) {
  // 两个独立浏览器。作者可更新或撤销链接，接收者能保留单独的副本。
  const owner = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true })
  const reader = await browser.newPage({ viewport: { width: 320, height: 680 } })
  const act = (page, name) =>
    page
      .locator('[data-act="' + name + '"]')
      .first()
      .click()
  const open = (page, key) => page.locator(key).first().waitFor()
  for (const page of [owner, reader]) page.setDefaultTimeout(6000)
  try {
    await owner.goto(host + '/#plan/new')
    await owner.fill('#editor [name=topic]', tag)
    await owner.fill('#editor [name=picture]', '水面有一团阳光')
    await act(owner, 'export')
    await act(owner, 'share-options')
    await act(owner, 'publish')
    await open(owner, '#sharing input')
    const address = await owner.inputValue('#sharing input')
    assert.match(address, /#share\/[a-f0-9]{32}$/)
    await reader.goto(owner.url())
    await open(reader, '.empty')
    assert.ok(!(await reader.innerText('body')).includes(tag))
    await reader.goto(host + '/#plans')
    await open(reader, '#plan-list .empty')
    await reader.goto(address)
    await open(reader, '.read-plan')
    assert.ok((await reader.innerText('.read-plan')).includes(tag))
    assert.equal(await reader.locator('#editor').count(), 0)
    await act(owner, 'close')
    await owner.fill('#editor [name=topic]', tag + '已修改')
    await act(owner, 'save')
    await owner.waitForFunction(() => document.querySelector('#save-state')?.innerText.includes('已保存'))
    await reader.reload()
    await open(reader, '.read-plan')
    assert.ok(!(await reader.innerText('.read-plan')).includes('已修改'))
    await act(owner, 'export')
    await act(owner, 'share-options')
    await act(owner, 'publish')
    await owner.waitForFunction(
      () => document.querySelector('#sharing input') && !document.querySelector('[data-act=publish]'),
    )
    await reader.reload()
    await open(reader, '.read-plan')
    assert.ok((await reader.innerText('.read-plan')).includes('已修改'))
    await act(reader, 'save-shared')
    await open(reader, '#editor')
    const copy = reader.url()
    assert.notEqual(copy, owner.url())
    await act(owner, 'revoke')
    await owner.locator('#sharing[hidden]').waitFor({ state: 'attached' })
    await reader.goto(address)
    await open(reader, '.empty')
    await reader.goto(copy)
    await open(reader, '#editor')
    assert.equal(await reader.inputValue('#editor [name=topic]'), tag + '已修改')
    console.log('两个浏览器的方案隔离、分享、更新、另存与撤销通过')
  } finally {
    await owner.close()
    await reader.close()
  }
}
async function run() {
  const browser = await chromium.launch({ args: ['--no-sandbox'] })
  const errors = [],
    generated = []
  const page = await browser.newPage({
    viewport: { width: 1440, height: 920 },
    acceptDownloads: true,
  })
  const find = (sel) => page.locator(sel)
  const click = (sel) => find(sel).first().click()
  const act = (key) => click('[data-act="' + key + '"]')
  const visible = (sel) => find(sel).first().waitFor({ state: 'visible' })
  const waitForSel = (sel, test) =>
    page.waitForFunction(([s, str]) => document.querySelector(s)?.textContent.includes(str), [sel, test])
  page.setDefaultTimeout(7600)
  page.on('pageerror', (err) => errors.push(err.message))
  page.on('response', (res) => {
    if (res.status() >= 400) errors.push(res.status() + ' ' + new URL(res.url()).pathname)
  })
  page.on('request', (req) => {
    if (/\/api\/(generate|paint)$/.test(req.url())) generated.push(1)
  })
  async function checkSizes(what, sel) {
    await visible(sel)
    for (const w of widths) {
      await page.setViewportSize({ width: w, height: w < 480 ? 760 : 940 })
      await page.waitForTimeout(62)
      const issue = await page.evaluate(() => {
        const d = document.documentElement,
          modal = document.querySelector('dialog[open]')
        if (d.scrollWidth > d.clientWidth + 1) return 'document ' + d.scrollWidth + ' > ' + d.clientWidth
        if (modal && modal.scrollWidth > modal.clientWidth + 2)
          return 'dialog ' + modal.scrollWidth + ' > ' + modal.clientWidth
        const shown = [
          ...document.querySelectorAll(
            'dialog[open] .dialog-foot,dialog[open] .dialog-bar,.bar,.plan-toolbar,.toolbar,.explore-head',
          ),
        ].filter((el) => el.clientWidth)
        for (const el of shown) {
          if (el.scrollWidth > el.clientWidth + 2) return el.className + ' wider than screen'
        }
        const cards = [...document.querySelectorAll('#wall article')]
        for (let i = 0; i < Math.min(cards.length, 12); i++) {
          const a = cards[i].getBoundingClientRect()
          if (!a.width || !a.height) return 'empty card'
          for (const el of cards.slice(i + 1, i + 10)) {
            const b = el.getBoundingClientRect()
            if (a.left < b.right - 1 && a.right > b.left + 1 && a.bottom > b.top + 1 && a.top < b.bottom - 1)
              return 'cards overlap'
          }
        }
      })
      assert.equal(issue, undefined, what + ' width=' + w + ' ' + issue)
    }
    await page.setViewportSize({ width: 1400, height: 930 })
    console.log('布局通过', what, widths.length)
  }
  try {
    const response = await page.goto(host + '/')
    assert.equal(response.status(), 200)
    assert.ok(!response.headers()['www-authenticate'])
    await visible('#start-form')
    await checkSizes('开始创作', '#start-form')
    assert.equal(await find('[name=n], [name=draw]').count(), 0)
    assert.match(await page.innerText('#start-form'), /提示词/)
    await click('[data-tab=home]')
    await visible('#wall .photo-card')
    if (!live) {
      const facts = await page.evaluate(() => fetch('/api/info').then((r) => r.json()))
      assert.equal(facts.codex, false, '写入检查仅在禁用 Codex 的预发布环境运行')
      assert.deepEqual(
        facts.imageApi,
        { provider: '97API', model: 'gpt-image-2.6-ext', ready: false },
        '写入检查须关闭 97API',
      )
      assert.equal(facts.active, 0)
      assert.ok(facts.methods.length >= 96)
      await page.evaluate(() => localStorage.setItem('gallery.v2.saved', 'C07,wrong-method'))
      await page.reload()
      await visible('#wall')
      assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('ic.saved.method'))), ['C07'])
    }
    await checkSizes('图库', '#wall')
    if (!textOnly)
      await page.waitForFunction(() =>
        [...document.querySelectorAll('.frame img')].slice(0, 5).every((i) => i.naturalWidth > 0),
      )
    else await visible('.no-photo')
    await click('#wall .photo-card .heart')
    assert.equal(await find('#wall .heart').first().getAttribute('aria-pressed'), 'true')
    await click('#wall .photo-open')
    await checkSizes('图片详情', '.detail-scroll')
    if (!textOnly) {
      if (fs.existsSync(path.join(base, 'data/observe/restore-prompts.json'))) {
        await act('prompt')
        await visible('.local-prompt p')
        assert.ok((await find('.local-prompt p').innerText()).length > 10)
      }
      await click('[data-act=expand].icon')
      await visible('.zoom-full img')
      await page.keyboard.press('Escape')
      await visible('.detail-side')
    }
    const h1 = await find('#panel-name').innerText()
    await page.keyboard.press('ArrowRight')
    await page.waitForFunction((title) => document.querySelector('#panel-name').innerText !== title, h1)
    await page.keyboard.press('ArrowLeft')
    await waitForSel('#panel-name', h1)
    await click('#panel .method-link')
    await checkSizes('方法详情', '.method-body')
    await click('.method-detail .heart')
    await act('detail-back')
    await visible('.detail-scroll')
    await act('close')
    await click('[data-tab=saved]')
    await page.waitForFunction(
      () =>
        document.querySelector('#count')?.textContent === '1 张图片' &&
        document.querySelectorAll('#wall .photo-card').length === 1,
    )
    await visible('#wall')
    assert.equal(await find('#wall .photo-card').count(), 1)
    await click('[data-act=saved-tab][data-key=method]')
    await visible('.method-grid')
    await click('[data-tab=methods]')
    await page.waitForFunction(() => document.querySelectorAll('.method-card').length >= 96)
    await checkSizes('方法库', '.method-grid')
    await find('#query').fill('P1-scan')
    await page.waitForFunction(() => document.querySelector('#count')?.textContent === '1 种方法')
    await click('.method-card button')
    await act('related')
    await visible('.conditions')
    await visible('.photo-card')
    await act('reset-filters')
    await visible('[data-act=more]')
    await act('more')
    await page.waitForFunction(() => document.querySelectorAll('.photo-card').length === 72)
    await click('[data-act=layout][data-key=square]')
    await visible('#wall.square')
    await click('[data-act=layout][data-key=natural]')
    await act('filter')
    await visible('#filters')
    if (!textOnly) {
      await find('[name=source]').selectOption('jd')
      await find('[name=shape]').selectOption('portrait')
      await click('#filters [type=submit]')
      await visible('#listing .empty')
      await act('filter')
    }
    await find('[name=source]').selectOption('pitt')
    if (!textOnly) await find('[name=shape]').selectOption('portrait')
    await click('#filters [type=submit]')
    await waitForSel('.conditions', 'Pitt')
    await page.waitForFunction(() => document.querySelector('#listing[aria-busy]') === null)
    assert.ok((await find('#wall .photo-open').count()) > 0)
    const shown = await find('#wall .photo-open').evaluateAll((els) => els.map((el) => el.dataset.key))
    const sources = await page.evaluate(
      async (keys) =>
        Promise.all(
          keys.map((k) =>
            fetch('/api/photo/' + k)
              .then((r) => r.json())
              .then((r) => r.source),
          ),
        ),
      shown,
    )
    assert.deepEqual([...new Set(sources)], ['pitt'])
    await act('reset-filters')
    await find('#query').fill('ubxz998877notfound')
    await visible('.empty')
    await find('#query').fill('咖啡')
    await visible('.search-related')
    await visible('#wall .photo-card')
    await act('brief')
    await visible('#editor')
    assert.equal(await find('[name=topic]').inputValue(), '咖啡')
    await checkSizes('创作空间', '#editor')
    await find('[name=topic]').fill('给喜欢运动的人做一张热茶海报，拍出热气的活力。')
    await find('[name=title]').fill(tag)
    await act('selector')
    await checkSizes('选图', '.pick-photo')
    await click('.pick-photo')
    await waitForSel('#pick-count', '1 / 8')
    await click('#pick-done')
    await visible('#sidebar .chosen-image')
    await act('selector')
    await click('#picked button')
    await waitForSel('#pick-count', '0 / 8')
    await page.keyboard.press('Escape')
    await find('#picker').waitFor({ state: 'detached' })
    assert.equal(await find('#sidebar .chosen-image').count(), 1)
    await click('#sidebar .method-picker')
    await find('.method-query input').fill('让动作留下图案')
    await find('.method-query input').press('Enter')
    await visible('.method-tag')
    await find('[name=picture]').fill('一杯红茶浮起的蒸汽像运动员跃起的剪影。')
    await find('[name=line]').fill('醒过来，动起来')
    await click('#editor .spec summary')
    await find('[name=design]').fill('右下角写「限时 10 元」。')
    await find('[name=ratio]').selectOption('3:4')
    await act('export')
    await visible('.export-body .warning')
    await waitForSel('pre', '3:4')
    await waitForSel('pre', '运动员')
    const [file] = await Promise.all([page.waitForEvent('download'), act('download')])
    const downloaded = fs.readFileSync(await file.path(), 'utf8')
    assert.ok(downloaded.includes('让动作留下图案'))
    assert.ok(downloaded.startsWith(tag))
    assert.ok(downloaded.includes(host + '/#method/C09'))
    assert.ok(downloaded.includes(host + '/#photo/'))
    assert.equal(await find('.doc-sources .read-images a').count(), 1)
    assert.equal(await find('.doc-sources .doc-method').getAttribute('href'), '#method/C09')
    await page.evaluate(() =>
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: (s) => {
            window.lastCopy = s
          },
        },
        configurable: true,
      }),
    )
    await act('copy')
    const copied = await page.evaluate(() => window.lastCopy)
    assert.match(copied, /运动员/)
    assert.doesNotMatch(copied, /#photo\//)
    await page.evaluate(() => delete navigator.clipboard)
    const printable = await page.pdf({ format: 'A4' })
    assert.equal(printable.subarray(0, 5).toString(), '%PDF-')
    assert.equal(await find('#print-document').count(), 0)
    await click('.issue-fields button[data-key=design]')
    await page.waitForFunction(() => document.activeElement?.name === 'design')
    const quote = await page.evaluate(() => {
      const f = document.activeElement
      return f.value.slice(f.selectionStart, f.selectionEnd)
    })
    assert.match(quote, /10/)
    await page.reload()
    await visible('#editor')
    assert.equal(await find('[name=line]').inputValue(), '醒过来，动起来')
    assert.equal(await find('.chosen-image').count(), 1)
    if (full) {
      await act('generate')
      await waitForSel('#panel-name', '暂不可用')
      await act('close')
      await act('save')
      await page.waitForURL(/#plan\/[a-f0-9]{32}$/)
      await click('[data-tab=plans]')
      await visible('.plan-card')
      const filtered = page.waitForResponse(
        (r) => r.url().endsWith('/api/plans') && r.request().postDataJSON().query === tag,
      )
      await find('#plans-query').fill(tag)
      await filtered
      await waitForSel('.plan-card h3', tag)
      await act('archive')
      await visible('#plan-list .empty')
      await click('[data-key=archive]')
      await visible('.plan-card')
      await act('archive')
      await find('[data-key=archive]').waitFor({ state: 'hidden' })
      await visible('.plan-card')
      await click('.plan-card a')
      await visible('#editor')
      await waitForSel('#save-state', '已保存')
      await click('[data-tab=home]')
      await visible('#wall')
      assert.equal(await find('#categories [data-key=mine]').count(), 0)
      await act('upload')
      await checkSizes('图片录入', '#note-form')
      const sample = await page.evaluate((text) => {
        const canvas = document.createElement('canvas')
        canvas.width = 270
        canvas.height = 180
        const context = canvas.getContext('2d')
        context.fillStyle = '#1545a5'
        context.fillRect(0, 0, 270, 180)
        context.fillStyle = '#ffffff'
        context.font = '14px sans-serif'
        context.fillText(text, 12, 72)
        return canvas.toDataURL('image/png').split(',')[1]
      }, tag)
      const body = Buffer.from(sample, 'base64')
      await find('#upload-file').setInputFiles({ name: 'note.png', mimeType: 'image/png', buffer: body })
      await find('#note-form [name=title]').fill(tag + '<h1>图片</h1>')
      await find('#note-form [name=insight]').fill('测试用的笔记')
      await click('#note-form .note-more summary')
      await click('#note-form .method-picker')
      await find('#note-form .method-query input').fill('C02')
      await click('#note-form [data-field=select][data-key=C02]')
      await click('#note-form footer [type=submit]')
      await waitForSel('#panel-name', tag)
      assert.equal(await find('#panel-name h1').count(), 0)
      await act('edit-note')
      await find('#note-form [name=title]').fill(tag + '改名')
      await click('#note-form footer [type=submit]')
      await waitForSel('#panel-name', '改名')
      await act('close')
      await click('#categories [data-key=mine]')
      await page.waitForFunction(() => document.querySelector('#count')?.textContent === '1 张图片')
      assert.equal(await find('.photo-open').count(), 1)
      await find('#query').fill(tag + '改名')
      await waitForSel('.caption', '改名')
      await click('.photo-open')
      await click('.photo-detail [data-act=use-image]')
      await visible('.add-list')
      await click('.add-list .choices button')
      await visible('#editor')
      assert.equal(await find('.chosen-image').count(), 2)
      await act('save')
      await waitForSel('#save-state', '已保存')
      await click('[data-tab=methods]')
      await visible('.method-grid')
      await act('learn')
      await waitForSel('#pick-count', '0 / 2')
      await click('#pick-more')
      await page.waitForFunction(() => document.querySelectorAll('.pick-photo').length === 96)
      await click('.pick-photo')
      await find('.pick-photo').nth(1).click()
      await click('#pick-done')
      await checkSizes('对照案例', '#learn-form')
      assert.ok((await find('#learn-form [name=see]').first().inputValue()).length > 0)
      await click('[data-rotate="0"]')
      for (let i = 0; i < 2; i++) {
        await find('#learn-form [name=subject]').nth(i).fill(['热饮', '运动鞋'][i])
        await find('#learn-form [name=see]').nth(i).fill(['热气的弧线', '跑道的曲线'][i])
      }
      await click('#learn-form [type=submit]')
      await checkSizes('提炼方法', '#principle')
      await find('#learn-form [name=post]').selectOption('P1')
      await act('close')
      await act('learn')
      await visible('#principle')
      assert.equal(await find('#learn-form [name=post]').inputValue(), 'P1')
      assert.equal(await find('#learn-form [name=subject]').first().inputValue(), '热饮')
      const sameName = await page.evaluate(async () => (await (await fetch('/api/info')).json()).methods[0])
      await find('#learn-form [name=name]').fill(sameName.name + '！')
      await visible('#name-match a')
      assert.equal(await find('#name-match a').getAttribute('href'), '#method/' + sameName.id)
      const answers = {
        name: tag + '让曲线引导视线',
        why: '弧线能把视线带回主角',
        how: '让线末端指向焦点',
        check: '能看出方向吗？',
        when: '有轨迹',
        not_when: '轨迹不清',
        terms: '特有轨迹,弯道',
      }
      for (const [name, val] of Object.entries(answers)) await find('#learn-form [name=' + name + ']').fill(val)
      await find('#name-match').waitFor({ state: 'hidden' })
      await find('#learn-form [name=confirmed]').check()
      await click('#learn-form [type=submit]')
      await waitForSel('#panel-name', tag)
      assert.equal(await find('.examples button').count(), 2)
      await act('toggle-method')
      await waitForSel('[data-act=toggle-method]', '恢复')
      await act('toggle-method')
      await waitForSel('[data-act=toggle-method]', '暂停')
      await click('.examples button')
      await visible('.photo-detail')
      await waitForSel('.detail-scroll .key-question', tag)
      await act('close')
      await click('#categories [data-key=mine]')
      await page.waitForFunction(() => document.querySelector('#count')?.textContent === '1 种方法')
      assert.equal(await find('.method-card').count(), 1)
      await find('#query').fill(answers.name)
      await waitForSel('.method-card', tag)
      await click('.method-card button')
      await act('use-method')
      await visible('.add-list')
      await click('.add-list .choices button')
      await page.waitForFunction(
        (str) => document.querySelector('.selected-methods')?.textContent.includes(str),
        tag,
      )
      await act('save')
      await waitForSel('#save-state', '已保存')
    }
    const direct = Object.keys(JSON.parse(fs.readFileSync(path.join(base, 'data/think/featured.json'))))[0]
    for (const [address, match] of [
      ['photo/' + direct, '.detail-scroll'],
      ['method/C02', '.method-body'],
    ]) {
      await page.goto(host + '/#' + address)
      await visible(match)
      assert.equal(await find('.source-id button').getAttribute('data-key'), address)
      await act('close')
    }
    if (full) {
      await act('new')
      await visible('#editor')
      await click('[data-tab=plans]')
      await visible('#plan-list')
      assert.equal(await find('.local-draft').count(), 0)
      await sharedPlan(browser)
      await require('./test-browse.cjs')(browser, host)
      await require('./test-favorites.cjs')(browser, host)
      await require('./test-viewer.cjs')(browser, host)
      await require('./test-knowledge.cjs')(browser, host, tag)
      await require('./test-notes.cjs')(browser, host, tag)
      await require('./test-drafts.cjs')(browser, host)
      await require('./test-creator.cjs')(browser, host)
      await require('./test-returning.cjs')(browser, host)
    }
    assert.deepEqual(errors, [])
    await require('./test-journey.cjs')(browser, host, { uploads: full })
    await require('./test-records.cjs')(browser, host)
    assert.deepEqual(generated, [])
    console.log('图、方法、收藏、创作、导出及刷新恢复通过', full ? '预发布写入通过' : '仅浏览，不写入服务端')
  } catch (err) {
    console.error(
      'page errors',
      errors,
      'notice',
      await find('#toast')
        .textContent()
        .catch(() => ''),
    )
    throw err
  } finally {
    await browser.close()
  }
}
run().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
