const assert = require('node:assert/strict')

module.exports = async function notes(browser, host, tag) {
  assert.equal(host, 'http://127.0.0.1:13395')
  const owner = await browser.newPage()
  const guest = await browser.newContext({
    viewport: { width: 375, height: 720 },
    isMobile: true,
    hasTouch: true,
  })
  const page = await guest.newPage()
  const open = (p, s) => p.locator(s).first().waitFor()
  const act = (p, name) =>
    p
      .locator('[data-act="' + name + '"]:visible')
      .first()
      .click()
  const errors = []
  for (const p of [owner, page]) {
    p.setDefaultTimeout(7500)
    p.on('pageerror', (err) => errors.push(err.message))
  }
  const save = (p) => p.click('#note-form footer [type=submit]')
  const note = '#note-form [name=insight]'
  const original = '已有图片资料'
  const addition = '同一张图的另一条观察'
  try {
    await owner.goto(host + '/#home')
    await open(owner, '.photo-open')
    const sample = await owner.evaluate((text) => {
      const canvas = document.createElement('canvas')
      canvas.width = 400
      canvas.height = 160
      const ctx = canvas.getContext('2d')
      ctx.fillStyle = '#563a67'
      ctx.fillRect(0, 0, 400, 160)
      ctx.fillStyle = '#fff'
      ctx.font = '14px sans-serif'
      ctx.fillText(text, 12, 40)
      return canvas.toDataURL('image/png').split(',')[1]
    }, '唯一图像 · ' + tag)
    const upload = async (p, value) => {
      await act(p, 'upload')
      await p.setInputFiles('#upload-file', {
        name: '记录.png',
        mimeType: 'image/png',
        buffer: Buffer.from(sample, 'base64'),
      })
      await p.fill(note, value)
      await save(p)
    }
    await upload(owner, original)
    await open(owner, '.photo-detail')
    const source = owner.url()
    await page.goto(host + '/#home')
    await open(page, '.photo-open')
    await upload(page, addition)
    await open(page, '.duplicate-note')
    assert.equal(page.url(), source)
    assert.equal(await page.inputValue(note), addition)
    assert.equal(await page.locator('#note-form [name=title]').count(), 0)
    await page.reload()
    await open(page, '.detail-scroll')
    assert(!(await page.innerText('.detail-scroll')).includes(addition))
    await act(page, 'edit-note')
    assert.equal(await page.inputValue(note), addition)
    await save(page)
    await open(page, '.observation')
    assert.match(await page.innerText('.observation'), /我写的/)
    await owner.reload()
    await open(owner, '.observation')
    assert((await owner.innerText('.detail-scroll')).includes(original))
    assert(!(await owner.innerText('.observation')).includes('我写的'))
    await act(page, 'edit-note')
    await page.fill(note, '这个窗口的草稿')
    await act(page, 'cancel-note')
    await act(page, 'edit-note')
    assert.equal(await page.inputValue(note), '这个窗口的草稿')
    const other = await guest.newPage()
    other.setDefaultTimeout(7000)
    await other.goto(source)
    await act(other, 'edit-note')
    assert.equal(await other.inputValue(note), addition)
    await other.fill(note, '另外窗口的新记录')
    await save(other)
    await open(other, '.observation')
    await save(page)
    await open(page, '.stale-note')
    await page.reload()
    await act(page, 'edit-note')
    await open(page, '.stale-note')
    assert.equal(await page.inputValue(note), '另外窗口的新记录')
    assert.match(await page.innerText('.stale-note'), /这个窗口的草稿/)
    await page.click('#dismiss-note')
    await page.fill(note, '新修改')
    await page.click('.note-state button')
    assert.equal(await page.inputValue(note), '另外窗口的新记录')
    assert.deepEqual(errors, [])
    console.log('重复图片保留新观察，临时文字仅限本标签页，跨窗口冲突保护通过')
  } finally {
    await owner.close()
    await guest.close()
  }
}
