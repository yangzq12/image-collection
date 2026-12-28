// 总览、每个岗位的派工参数、归档记录和下载输入必须相互对应。只访问只读入口。
const assert = require('node:assert/strict')
const { readFile } = require('node:fs/promises')
const { createHash } = require('node:crypto')
const hash = (b) => createHash('sha256').update(b).digest('hex')
module.exports = async function records(browser, host) {
  const page = await browser.newPage({
    locale: 'zh-CN',
    viewport: { width: 1280, height: 900 },
    reducedMotion: 'reduce',
  })
  const problems = []
  page.setDefaultTimeout(7000)
  page.on('pageerror', (err) => problems.push(err.message))
  page.on('response', (r) => {
    if (r.status() >= 400) problems.push(r.url())
  })
  await page.route('**/*', (route) => {
    const req = route.request()
    const list = req.method() === 'POST' && req.url() === host + '/api/plans'
    if ((req.method() !== 'GET' && !list) || new URL(req.url()).origin !== host) {
      problems.push(req.method() + ' ' + req.url())
      return route.abort()
    }
    return route.continue()
  })
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (t) => {
          window.recordedText = t
        },
      },
    }),
  )
  const read = async (name) => {
    const r = await fetch(host + '/api/' + name)
    assert(r.ok, name)
    return r.json()
  }
  const click = (q) => page.locator(q).first().click()
  const wait = (q) => page.locator(q).first().waitFor()
  const button = (a, k) => `[data-act="${a}"]` + (k == null ? '' : `[data-key="${k}"]`)
  const act = (a, k) => click(button(a, k))
  const dismiss = async () => {
    await page.keyboard.press('Escape')
    await page.locator('dialog[open]').waitFor({ state: 'detached' })
  }
  const raw = (q) =>
    page.locator(q + ' pre').evaluateAll((items) => items.map((el) => JSON.parse(el.textContent)))
  const fit = async (label, widths = [320, 390, 728, 980, 1440]) => {
    for (const width of widths) {
      await page.setViewportSize({ width, height: width < 600 ? 760 : 910 })
      const errors = await page.evaluate(async () => {
        await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
        const els = document.querySelectorAll(
          'html,.bar,.team-sheet,.role-menu,.role-tabs,.inspector-bar,.role-band,.role-cell,.run-choices,.run-picker,.team-contents,.role-board,.read-fields,.request-words,.packet-content,.input-dialog,.ref-file,.render-line,.wire-block,.wire-block pre,.input-summary,.node-records,.run-list',
        )
        return [...els]
          .filter((el) => el.clientWidth && el.scrollWidth > el.clientWidth + 2)
          .map((el) => [el.className, el.scrollWidth - el.clientWidth])
          .slice(0, 4)
      })
      assert.deepEqual(errors, [], label + ' ' + width + ' ' + JSON.stringify(errors))
    }
  }
  const save = async (action) => {
    const file = page.waitForEvent('download')
    await action()
    const artifact = await file
    assert(!(await artifact.failure()))
    return readFile(await artifact.path())
  }
  try {
    const info = await read('info')
    const catalog = await read('roles')
    const list = catalog.groups.flatMap((g) => g.roles)
    assert.equal(list.length, catalog.positions + 1)
    assert.equal(catalog.positions, 18)
    const posts = list.filter((r) => r.kind === 'codex' && r.id !== 'paint')
    assert.equal(posts.length, 17)
    assert(posts.every((p) => p.agents.length > 1))
    assert.equal(
      catalog.agents,
      posts.reduce((n, r) => n + r.agents.length, 0),
    )
    assert.deepEqual(
      list.find((p) => p.id === 'concept').agents.map((a) => a.id),
      ['D1', 'D2', 'D3', 'D4', 'D5', 'X'],
    )
    assert.equal(catalog.programs, 1)
    await page.goto(host + '/#create')
    await wait('#start-form')
    await click('.team-link')
    await wait('.roster-page')
    assert.equal(await page.locator('.role-cell').count(), list.length)
    await fit('岗位总览', [320, 360, 390, 520, 700, 701, 755, 768, 810, 920, 1041, 1190, 1191, 1280, 1440])
    for (const role of list) {
      await act('role-design', role.id)
      await wait('.role-design')
      const design = await read('role/' + role.id)
      const text = await page.locator('.role-design').textContent()
      assert(text.includes(role.input) && text.includes(role.output))
      assert(text.includes('工具与技能'))
      assert(text.includes('外部 Skills'))
      assert.equal(design.variants.length, role.agents.length)
      assert.equal(await page.locator('.role-cards details').count(), design.cards.length)
      for (const [i, v] of design.variants.entries()) {
        if (i) {
          await act('role-mode', i)
          await wait(button('role-mode', i) + '[aria-pressed=true]')
        }
        if (role.kind === 'api97') {
          assert.equal(role.id, 'paint')
          assert(text.includes('97API') && text.includes('gpt-image-2.6-ext'))
          assert(!text.includes('Codex 客户端'))
          assert.deepEqual(await raw('#role-template'), [v.request, v.editRequest, v.sizes, v.policy])
          assert.equal(v.editRequest.files[0].field, 'image[]')
          assert.equal(v.request.fields.n, 1)
          continue
        }
        assert((await page.textContent('.agent-method')).includes(v.label))
        if (role.kind === 'program') {
          assert(v.policy.tools.includes('references'))
          continue
        }
        const native = await raw('#role-template')
        assert.deepEqual(native, [v.request, v.policy])
        assert(!JSON.stringify(native).includes('/home/'))
        assert.equal(v.policy.tools.length, 0)
      }
      if (['sources', 'E5', 'compose', 'concept', 'paint'].includes(role.id)) {
        if (role.kind !== 'program') await click('#role-template .expander>summary')
        if (design.cards.length) await click('.role-cards summary')
        await fit('设计 ' + role.id)
        const file = await save(() => act('role-download'))
        assert.deepEqual(JSON.parse(file.toString()), design)
        await act('copy-link', 'roles/' + role.id)
        await page.waitForFunction(
          (role) => window.recordedText === location.origin + '/#roles/' + role,
          role.id,
        )
      }
      await dismiss()
    }
    await page.goto(host + '/#roles/compose')
    await wait('.role-design')
    assert.equal(await page.textContent('#panel-name'), list.find((r) => r.id === 'compose').name)
    await page.reload()
    await wait('.role-design')
    await dismiss()
    await page.waitForURL(host + '/#roles')
    console.log('岗位总览与全部岗位的输入、输出、工具、方法和提示词模板逐一对应')
    for (const [prefix, url, enabled] of [
      ['case', '#example', info.example],
      ['book', '#example/book', info.bookExample],
      ['price', '#example/price', info.priceExample],
    ]) {
      if (!enabled) continue
      const receipts = await read('example/' + prefix + '-log.json')
      const inputs = await read('example/' + prefix + '-inputs.json')
      await page.goto(host + '/' + url)
      await wait('.input-summary .read-prompt')
      assert.equal(await page.locator('.optional-demo').getAttribute('href'), '#roles/paint')
      assert.equal(await page.locator('[data-act=journey-paint]').count(), 0)
      const key = '1'
      assert.deepEqual(Object.keys(inputs), ['1'])
      const p = inputs[key]
      assert.equal(p.images.length, prefix === 'book' ? 0 : 1)
      assert.equal(p.kind, 'api97')
      assert.equal(p.request.fields.model, 'gpt-image-2.6-ext')
      assert.equal(p.request.files.length, p.images.length)
      assert(p.request.url.endsWith(p.images.length ? '/images/edits' : '/images/generations'))
      assert(p.images.every((i) => i.kind === 'product'))
      const example = await read('example/' + prefix + '.json')
      assert.equal(example.record.art.length, 0)
      const story = example.job.network.story
      assert.deepEqual(
        receipts.calls.map((c) => c.role),
        story.steps.filter((s) => s.status === 'done').map((s) => s.role),
      )
      assert.equal(receipts.calls.filter((c) => c.role === 'compose').length, 1)
      await act('journey-copy')
      await act('journey-input')
      await wait('.packet-content')
      assert.equal(await page.evaluate(() => window.recordedText), p.request.fields.prompt)
      assert.deepEqual(
        await page.locator('.render-line p').allTextContents(),
        p.sections.map((r) => r.text),
      )
      assert.equal(await page.locator('.packet-content .ref-file').count(), p.images.length)
      for (const [i, image] of p.images.entries()) {
        const url = await page.locator('.packet-content .ref-file').nth(i).getAttribute('href')
        const photo = await fetch(host + url)
        assert.equal(hash(Buffer.from(await photo.arrayBuffer())), image.sha256)
      }
      await click('.packet-content .expander summary')
      await fit('生图输入 ' + key)
      const [request] = await raw('.packet-content')
      assert.deepEqual(request.request, p.request)
      assert.deepEqual(request.policy, p.policy)
      assert.deepEqual(request.images, p.images)
      assert.equal(request.digest, p.digest)
      const file = await save(() => click('[data-send=download]'))
      const source = Buffer.from(await (await fetch(host + '/api/example/' + p.archive)).arrayBuffer())
      assert.equal(hash(file), hash(source))
      assert(file.includes(Buffer.from('prompt.txt')) && file.includes(Buffer.from('request.json')))
      assert(file.includes(Buffer.from(p.request.fields.prompt)))
      await click('.packet-links ' + button('journey-log', 'compose'))
      await page.locator('.sent-text').waitFor({ state: 'attached' })
      const sent = await page.textContent('.sent-text')
      const compose = receipts.calls.find((c) => c.role === 'compose')
      assert.equal(sent, compose.request['turn/start'].input[0].text)
      await dismiss()
      await act('journey-team')
      await wait('.team-overview .role-cell')
      await fit('本次参与情况')
      await act('role-logs')
      await wait('.run-list')
      await fit('本次记录')
      assert.equal(await page.locator('.run-list button').count(), receipts.calls.length)
      const all = await save(() => act('role-export'))
      assert.deepEqual(JSON.parse(all.toString()), receipts)
      const bundle = await save(() => act('role-archive'))
      const actual = Buffer.from(
        await (await fetch(host + '/api/example/' + prefix + '-records.zip')).arrayBuffer(),
      )
      assert.equal(hash(bundle), hash(actual))
      assert(['records.json', 'files.json', 'index.html'].every((k) => bundle.includes(Buffer.from(k))))
      for (const [i, c] of receipts.calls.entries()) {
        await act('role-log', i)
        await wait('.run-inside')
        assert.equal(await page.textContent('#panel-name'), list.find((r) => r.id === c.role).name)
        if (c.kind === 'codex') {
          const text = c.request['turn/start'].input[0].text
          assert.equal(await page.textContent('.sent-text'), text)
          if (c.role !== 'intake') {
            const incoming = JSON.parse(text.split('\n')[0])['画面稿']
            assert.deepEqual(
              await page.locator('.received-fields .read-fields dd').allTextContents(),
              Object.values(incoming),
            )
            await click('.received-request>summary')
            await wait('.sent-text')
          }
          assert.equal(await page.locator('.run-inside .ref-file').count(), c.images.length)
          for (const [pos, img] of c.images.entries()) {
            const link = await page.locator('.run-inside .ref-file').nth(pos).getAttribute('href')
            const attached = await fetch(host + link)
            assert.equal(hash(Buffer.from(await attached.arrayBuffer())), img.sha256)
          }
          if (c.adjusted) assert((await page.textContent('.run-inside')).includes('程序整理后'))
        }
        if (['elements', 'expression', 'read', 'concept', 'E1'].includes(c.role))
          await fit(c.role, [320, 390, 950])
        if (['compose', 'read', 'sources'].includes(c.role)) {
          await act('role-jump', 'output')
          await page.waitForFunction(() => document.activeElement.id === 'run-output')
          await act('role-jump', 'input')
          await page.waitForFunction(() => document.activeElement.id === 'run-input')
        }
        await act('role-tab', 'raw')
        await wait('.raw-message')
        const [request, response, metadata] = await raw('.raw-message')
        assert.deepEqual({ request, response, ...metadata }, c)
        if (i === 0) {
          await fit('请求原文')
          const file = await save(() => click('.raw-message [data-act=wire-save]'))
          assert.deepEqual(JSON.parse(file.toString()), c.request)
        }
        await act('role-tab', 'design')
        await wait('.role-design')
        const sel = story.steps.find((t) => t.role === c.role).selection.agent
        assert(
          (await page.textContent('.agent-method b')).includes(sel.name),
          c.role + ' 应展示本次选用的 Agent',
        )
        await click('.back-team')
      }
      await dismiss()
      await page.setViewportSize({ width: 390, height: 800 })
      await page.selectOption('#story-picker', 'compose')
      await act('journey-log', 'compose')
      await page.locator('.sent-text').waitFor({ state: 'attached' })
      assert.equal(await page.locator('#run-picker').count(), 0)
      assert.equal(await page.textContent('.sent-text'), compose.request['turn/start'].input[0].text)
      await dismiss()
      console.log(prefix, receipts.calls.length, '条岗位记录、版本图序、复制内容和输入包一致')
    }
    assert.deepEqual(problems, [])
  } finally {
    await page.close()
  }
}
