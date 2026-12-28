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
    assert.equal(list.length, catalog.agents + catalog.programs)
    assert.equal(catalog.agents, 25)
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
      if (design.links.some((edge) => edge.from === 'X')) {
        assert(text.includes('直接说明 → ' + role.name))
        assert(!text.includes('X → '))
      }
      if (role.id === 'D4') assert(text.includes('只提供候选方法的原理和提问'))
      if (role.id === 'D2') assert(text.includes('最多两个例子'))
      assert.equal(await page.locator('.role-cards details').count(), design.cards.length)
      for (const [i, v] of design.variants.entries()) {
        if (i) {
          await act('role-mode', i)
          await wait(button('role-mode', i) + '[aria-pressed=true]')
        }
        if (role.kind === 'program') {
          assert(text.includes('find_methods'))
          continue
        }
        const native = await raw('#role-template')
        assert.deepEqual(native, [v.request, v.policy])
        assert(!JSON.stringify(native).includes('/home/'))
        assert.equal(v.policy.tools.length, role.id === 'paint' ? 1 : 0)
      }
      if (['proof', 'E5', 'compose', 'D4'].includes(role.id)) {
        await click('#role-template .expander>summary')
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
      const price = prefix === 'price'
      const pages = price
        ? ['revision', 'poster', '1']
        : prefix === 'case'
          ? ['revision', '2', '1']
          : ['2', '1']
      const original = price ? 'price' : 'poster'
      const edited = price ? 'price-edit' : 'revision'
      const first = price ? inputs.poster : inputs['2']
      if (price)
        assert.deepEqual(
          inputs.revision.images.map((i) => i.kind),
          ['product', 'guide', 'parent'],
        )
      for (const key of pages) {
        if (key === '2' && prefix === 'case') await act('journey-image', 'poster')
        if (key === 'poster') await act('journey-image', original)
        if (key === '1' && !price) await act('journey-direction', '1')
        await wait('.input-summary .read-prompt')
        const p = inputs[key]
        const base = price && key === '1'
        if (!base) await act('journey-copy')
        await act('journey-input')
        await wait('.packet-content')
        if (base) {
          await click('.packet-links ' + button('journey-input', 'base'))
          await wait('.packet-links ' + button('journey-input') + ':not([data-key])')
          await click('[data-send=copy]')
        }
        assert.equal(await page.evaluate(() => window.recordedText), p.request['turn/start'].input[0].text)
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
        assert(file.includes(Buffer.from(p.request['turn/start'].input[0].text)))
        if (key === 'revision') {
          const goBack = '.packet-links ' + button('journey-input', original)
          await click(goBack)
          await wait('.packet-links [data-art=' + original + ']')
          assert.deepEqual((await raw('.packet-content'))[0].request, first.request)
          await page.getByRole('button', { name: '回到当前版' }).click()
          await wait('.packet-links [data-art=' + edited + ']')
          assert.deepEqual((await raw('.packet-content'))[0].request, p.request)
          await click(goBack)
          await click('.packet-links [data-art=' + original + ']')
          await wait('.sent-text')
          assert.equal(await page.textContent('.sent-text'), first.request['turn/start'].input[0].text)
          await dismiss()
          await click('.input-summary .read-prompt')
        }
        const prepared = key === '1'
        await click('.packet-links ' + button('journey-log', prepared ? 'compose' : 'paint'))
        await wait('.sent-text')
        const sent = await page.textContent('.sent-text')
        if (prepared) {
          const compose = receipts.calls.findLast((c) => c.role === 'compose' && c.path === 1)
          assert.equal(sent, compose.request['turn/start'].input[0].text)
        } else assert.equal(sent, p.request['turn/start'].input[0].text)
        await dismiss()
      }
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
        assert.equal(await page.textContent('#panel-name'), c.title)
        if (c.kind === 'codex') {
          assert.equal(await page.textContent('.sent-text'), c.request['turn/start'].input[0].text)
          assert.equal(await page.locator('.run-inside .ref-file').count(), c.images.length)
          for (const [pos, img] of c.images.entries()) {
            const link = await page.locator('.run-inside .ref-file').nth(pos).getAttribute('href')
            const attached = await fetch(host + link)
            assert.equal(hash(Buffer.from(await attached.arrayBuffer())), img.sha256)
          }
          if (c.adjusted) assert((await page.textContent('.run-inside')).includes('程序整理后'))
        }
        const values = await page.locator('.run-inside .read-fields dd').allTextContents()
        for (const row of c.response?.fit || c.response?.slots || c.response?.ideas || []) {
          const roleName = list.find((role) => role.id === row.post)?.name
          const method = c.methods.find((m) => m.id === row.item)
          if (roleName) assert(values.includes(roleName + ' ' + row.post))
          if (method) assert(values.includes(method.name + ' ' + row.item))
        }
        if (['paint', 'gate', 'read', 'D4', 'E1'].includes(c.role)) await fit(c.role, [320, 390, 950])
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
        await click('.back-team')
      }
      await dismiss()
      await click('[data-node=compose]')
      await act('journey-log', 'compose')
      if (price) {
        await wait('.sent-text')
        assert.equal(await page.locator('#run-picker').count(), 0)
        assert.equal(
          await page.textContent('.sent-text'),
          receipts.calls.find((c) => c.role === 'compose').request['turn/start'].input[0].text,
        )
      } else {
        await wait('#run-picker')
        const value = await page.inputValue('#run-picker')
        assert.equal(receipts.calls[Number(value)].path, 1)
        const next = receipts.calls.findIndex((c) => c.role === 'compose' && c.path === 2)
        await page.selectOption('#run-picker', String(next))
        assert.equal(
          await page.textContent('.sent-text'),
          receipts.calls[next].request['turn/start'].input[0].text,
        )
      }
      await dismiss()
      console.log(prefix, receipts.calls.length, '条岗位记录、版本图序、复制内容和输入包一致')
    }
    assert.deepEqual(problems, [])
  } finally {
    await page.close()
  }
}
