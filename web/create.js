import { $, main, state, api, icon, escape as e, options, number, unique, media, toast, refresh } from './ui.js'
import { materialFields, bindMaterials, reloadProducts } from './materials.js'
import { preference, quantities, generationNotice, working, projectStatus, followProgress } from './writing.js'
import { content, entry, nameOf, implicitRequest, newId, writeDraft } from './drafts.js'

import { examplesFor } from './examples.js'

let desk = null
let samples
const key = 'ic.composer'
const seed = { topic: '', intro: '', products: [], ratio: '', n: '2' }
const examples = ['给这款咖啡做一张海报', '给周末旧书交换会做张招募海报', '给新到的背包做一张商品主图']
let localCopy
const loadInput = () => {
  try {
    const saved = JSON.parse(localCopy === undefined ? sessionStorage.getItem(key) : localCopy)
    if (saved && typeof saved === 'object')
      return { ...seed, ...content(saved), n: ['1', '2', '3'].includes(saved.n) ? saved.n : '2' }
  } catch {
    /* 浏览器可以关闭暂存。 */
  }
  return { ...seed }
}
function cache(input) {
  try {
    if (input) sessionStorage.setItem(key, JSON.stringify(input))
    else sessionStorage.removeItem(key)
    localCopy = undefined
  } catch {
    if (input && localCopy === undefined) toast('浏览器无法暂存。离开或刷新前请先保存。')
    localCopy = JSON.stringify(input)
  }
}

function preview(key) {
  const all = examplesFor(state.info)
  const item = all.find((s) => s.key === key) || all[0]
  if (!item)
    return `<a class="showcase alt-demo" href="#home">
    <div class="alt-photos">${(samples || [])
      .slice(0, 3)
      .map((p) => media(p, { eager: true }))
      .join('')}</div>
    <div class="case-foot"><span><b>从案例找切入点</b><small>看看画面如何表达一个想法</small></span>${icon('next', 22)}</div></a>`
  const book = item.key === 'book'
  const next = all[(all.indexOf(item) + 1) % all.length]
  return `<div class="case-wrap" data-example="${item.key}">
    <a class="showcase ${item.key}-case" href="${item.hash}">
    <div class="case-art" aria-hidden="true">
      <div class="case-origin">${book ? ' <b>给周末旧书<br>交换会做张<br>招募海报</b><span>一句需求</span>' : '<img src="/api/example/product.webp" alt=""><span>一张产品照</span>'}</div>
      <svg class="case-thread" viewBox="0 0 430 345" preserveAspectRatio="none" fill="none">
        <path d="M86 180C85 240 140 264 199 255C245 248 214 191 266 184" stroke="#6679de" stroke-width="1.7" stroke-dasharray="5 4"/>
        <path d="m251 178 14 6-11 11" stroke="#6679de" stroke-width="1.9"/>
      </svg>
      <div class="case-pill">${icon('spark', 15)}<span>${item.label}</span></div>
      <div class="case-print"><img src="/api/example/${item.cover}.webp" alt=""></div>
    </div>
    <div class="case-foot"><span><b>${item.title}</b><small>${item.key === 'price' ? '看商品照、参考图和底图如何配合' : '看每个岗位怎样接力完成'}</small></span>
       <span class="case-go">看过程 ${icon('next', 17)}</span></div>
  </a>
  <div class="case-tag"><i></i>创作示例
   ${
     all.length > 1
       ? `<button type="button" data-act="start-switch" class="case-switch"
     aria-label="换一个，切换到${next.name}示例" data-key="${next.key}">换一个 ${icon('shuffle', 14)}</button>`
       : ''
   }
  </div></div>`
}

function createForm(input) {
  const ratios = state.info.ratios.map((r) => [r, r || '自动画幅'])
  return `<div class="compose">
    <h1>你想做一张什么图<span>？</span></h1>
    <p class="create-lead">一句话或一张照片，看看创意如何变成画面。</p>
    <form id="start-form">
      <div class="start-input">
        <label for="request" class="sr-only">设计需求</label>
        <textarea id="request" name="topic" rows="3" maxlength="800" placeholder="例如，给这款咖啡做一张海报">${e(input.topic)}</textarea>
        ${materialFields(input)}
      </div>
      <div class="create-options">
        <label class="start-select">${icon('photo', 16)}<select name="ratio" aria-label="画幅">${options(ratios, input.ratio)}</select>${icon('down', 14)}</label>
        <label class="start-select"><select name="n" aria-label="方向数量">${quantities(input.n)}</select>${icon('down', 14)}</label>
        <label class="start-toggle"><input type="checkbox" name="draw">同时生成推荐图</label>
      </div>
      <button class="btn accent start-go" type="submit"></button>
      <small class="notice"></small>
      <div class="start-error" role="alert" hidden></div>
    </form>
    <div class="examples"><span>试一试</span>${['咖啡海报', '旧书交换会', '背包主图']
      .map((name, i) => `<button type="button" data-act="start-fill" data-key="${i}">${e(name)}</button>`)
      .join('')}</div>
  </div>`
}

function actionName(page) {
  if (!page.ready) return '保存为方案'
  return page.form.elements.draw.checked ? '生成思路和推荐图' : '生成图片思路'
}
function renderActions(page) {
  const { ready, form } = page
  for (const key of ['draw', 'n']) form.elements[key].closest('label').hidden = !ready
  $('.start-go', form).innerHTML =
    `${icon(ready ? 'spark' : 'save', 20)}<span>${actionName(page)}</span>${icon('next', 19)}`
  $('.notice', form).innerHTML = ready
    ? e(generationNotice)
    : '本站暂未连接 Codex，可以先保存资料，稍后再生成。<button type="button" class="text-link" data-act="start-connect">重新检查</button>'
}

function rail(rows) {
  if (!rows?.length) return ''
  state.images = rows
  return `<div class="start-shelf"><div class="rail-heading"><h2>从图库找灵感</h2>
      <a href="#home" class="subtle">查看 ${number(state.info.pictures)} 份案例与素材 ${icon('right', 16)}</a></div>
      <div class="start-gallery">${rows
        .map(
          (p) => `<button type="button" class="start-card" data-act="photo" data-key="${e(p.id)}">
        <span>${media(p, { decorative: true })}</span><b>${e(p.title)}</b></button>`,
        )
        .join('')}</div></div>`
}

function latest(rows) {
  const current = rows.find(working)
  const list = rows.filter((p) => p.id !== current?.id).slice(0, 3)
  const items = (current ? [current, ...list] : list).slice(0, 3)
  if (!items.length) return ''
  return `<div class="start-shelf latest"><div class="rail-heading"><h2>继续创作</h2>
    <a href="#plans" class="subtle">我的方案 ${icon('right', 16)}</a></div>
    <div class="recent-pieces">${items
      .map(
        (p) => `<a href="#${p.state || p.painting ? 'journey' : 'plan'}/${p.id}">
      <span data-progress-cover="${p.id}">${
        p.art
          ? `<img alt="" src="/api/art/${p.art}">`
          : p.product
            ? `<img alt="" src="/api/material/${p.product}">`
            : p.cover
              ? media(p.cover)
              : icon('plan', 22)
      }</span>
      <div><b>${e(nameOf(p))}</b><small data-progress="${p.id}">${projectStatus(p, true)}</small></div>
      ${icon('right', 17)}</a>`,
      )
      .join('')}</div></div>`
}

export async function startPage(firstPage) {
  if (firstPage?.pictures) samples = firstPage.pictures
  const input = loadInput()
  const page = (desk = { input, saved: null, ready: state.info.codex })
  main.innerHTML = `<div class="create-wrap">
    <section class="start-layout">${createForm(input)}${preview(input.topic === examples[1] ? 'book' : input.topic === '给这款咖啡做一张店内价签海报' ? 'price' : 'case')}</section>
    <section id="recent-projects" aria-label="最近创作"></section>
    <section id="library-picks" aria-label="图片案例"></section>
  </div>`
  const form = (page.form = $('#start-form'))
  renderActions(page)
  const take = () => {
    for (const field of ['topic', 'ratio', 'intro', 'n']) input[field] = form.elements[field].value
    $('.start-error', form).hidden = true
    if (!form.dataset.busy) $('.start-go span', form).textContent = actionName(page)
    cache(input)
  }
  bindMaterials(form, input, (products) => {
    input.products = products
    take()
  })
  form.addEventListener('input', take)
  form.addEventListener('keydown', (ev) => {
    if (!ev.isComposing && (ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
      ev.preventDefault()
      form.requestSubmit()
    }
  })
  const recent = api('plans', {}).catch(() => null)
  if (!samples) samples = (await api('search', { limit: 12 }).catch(() => null))?.pictures
  if (desk !== page) return
  if ($('.alt-demo') && !$('.alt-photos img') && samples?.length) $('.alt-demo').outerHTML = preview()
  const rows = [0, 2, 3, 1, 5, 7].map((i) => samples?.[i]).filter(Boolean)
  $('#library-picks').innerHTML = rail(rows)
  const projects = await recent
  if (desk === page && projects) {
    const region = $('#recent-projects')
    region.innerHTML = latest(projects.projects)
    page.stopProgress = followProgress(projects.projects, region, true)
  }
}

export function leaveStart() {
  desk?.stopProgress?.()
  desk = null
}

function errorOn(form, message, project) {
  const el = $('.start-error', form)
  el.innerHTML =
    e(message) + (project ? ` <a class="text-link" href="#plan/${project}">打开已保存的方案</a>` : '')
  el.hidden = false
}
function pending(form) {
  if (form.dataset.attaching) throw new Error('照片正在处理，请等它出现在输入区再提交')
}

export async function startSubmit(form) {
  const page = desk
  pending(form)
  const input = page.input
  const data = content(input)
  const text = data.topic.trim()
  if (!text && !data.intro.trim() && !data.products.length) {
    errorOn(form, '写一句需求，或添加一张照片或已有介绍即可。')
    form.elements.topic.focus()
    return
  }
  data.topic = text || implicitRequest(data)
  const saveOnly = !page.ready
  const config = { n: Number(input.n), draw: form.elements.draw.checked }
  const sign = JSON.stringify([data, config])
  const busy = $('.start-go span', form)
  busy.textContent = '正在保存需求…'
  form.setAttribute('aria-busy', 'true')
  try {
    if (!page.saved || page.saved.sign !== sign) {
      const p = await api('save', data)
      page.saved = { p, sign, token: unique() }
    }
    if (desk !== page) return
    const { p, token } = page.saved
    const changed = () =>
      input.topic.trim() !== text ||
      input.intro !== data.intro ||
      input.ratio !== data.ratio ||
      input.n !== String(config.n) ||
      config.draw !== form.elements.draw.checked ||
      JSON.stringify(data.products) !== JSON.stringify(input.products) ||
      form.dataset.attaching
    if (changed()) {
      errorOn(form, '刚才的内容已保存，输入有变化，请确认后再提交。', p.id)
      return
    }
    if (saveOnly) {
      cache(null)
      location.hash = 'plan/' + p.id
      toast('方案已保存')
      return
    }
    busy.textContent = '正在分配岗位…'
    const job = await api('generate', { ...entry(p), token, confirmed: true, ...config, profile: preference() })
    if (desk !== page) return
    const url = 'journey/' + p.id + '/' + job.token
    if (changed()) {
      const el = $('.start-error', form)
      el.innerHTML = `生成已开始，新输入已为你保留。 <a class="text-link" href="#${e(url)}">查看进度</a>`
      el.hidden = false
      return
    }
    cache(null)
    location.hash = url
  } catch (err) {
    if (desk === page) {
      if (err.code === 'material_missing') reloadProducts(form)
      errorOn(form, err.message, page.saved?.sign === sign ? page.saved.p.id : null)
    }
  } finally {
    busy.textContent = actionName(page)
    form.removeAttribute('aria-busy')
  }
}

export function editInput() {
  if (!desk) return
  pending(desk.form)
  const input = desk.input
  if (!input.topic.trim() && !input.intro.trim() && !input.products.length) {
    location.hash = 'plan/new'
    return
  }
  const id = newId()
  if (!writeDraft(id, input).safe) throw new Error('草稿暂存失败，请检查浏览器存储空间')
  cache(null)
  location.hash = 'plan/' + id
}

// 等候新示例的缩略图可见，避免慢连接下先出现一张空白卡片。
async function switchPreview(page, key) {
  const wrap = $('.case-wrap')
  if (!wrap) return
  if (wrap.dataset.example === key) {
    page.preview = null
    return
  }
  const buffer = document.createElement('div')
  buffer.innerHTML = preview(key)
  const pending = (page.preview = buffer)
  try {
    await Promise.all([...buffer.querySelectorAll('img')].map((im) => im.decode()))
  } catch {
    if (wrap.isConnected) toast('示例图片没有加载成功，请稍后重试')
    return
  }
  if (!wrap.isConnected || page.preview !== pending) return
  const restore = wrap.contains(document.activeElement)
  wrap.replaceWith(buffer.firstElementChild)
  if (restore) $('.case-switch')?.focus({ preventScroll: true })
}

export async function startAction(button) {
  const page = desk
  if (!page) return
  if (button.dataset.act === 'start-connect') {
    if (page.form.dataset.busy) return
    button.textContent = '检查中…'
    try {
      await refresh()
      if (desk !== page || page.form.dataset.busy) return
      if (!state.info.codex) {
        toast('暂时还未连接，可以先保存方案')
        return
      }
      page.ready = true
      renderActions(page)
      $('.start-go', page.form).focus({ preventScroll: true })
      toast('Codex 已连接，请确认后开始生成')
    } finally {
      button.textContent = '重新检查'
    }
    return
  }
  if (button.dataset.act === 'start-switch') {
    return switchPreview(page, button.dataset.key)
  }
  const index = Number(button.dataset.key)
  if (!examples[index]) return
  const { form, input } = page
  pending(form)
  if (input.topic.trim() && !examples.includes(input.topic.trim())) {
    toast('请先保留或清空正在编辑的需求，再试用示例')
    form.elements.topic.focus()
    return
  }
  if (index < 2) void switchPreview(page, index === 1 ? 'book' : 'case')
  form.elements.topic.value = examples[index]
  form.elements.topic.dispatchEvent(new Event('input', { bubbles: true }))
  form.elements.topic.focus({ preventScroll: true })
  form.scrollIntoView({ block: 'nearest' })
}

export async function useExample(job, isCurrent, openStart) {
  const { topic, materials, ratio, n } = job
  const fields = { topic, intro: materials.intro || '', ratio: ratio || '3:4', n: String(n) }
  if (materials.products.length) {
    const image = await fetch('/api/example/product-full.webp')
    if (!image.ok) throw new Error('暂时无法读取示例照片')
    if (!isCurrent()) return
    const upload = new FormData()
    upload.set('image', await image.blob(), 'NIVO.webp')
    if (!isCurrent()) return
    const { id } = await api('material', upload)
    fields.products = [id]
  }
  if (!isCurrent()) return
  const data = loadInput()
  if (data.topic || data.intro || data.products.length) {
    const draft = newId()
    if (!writeDraft(draft, data).safe) throw new Error('请先保存正在编辑的需求')
    toast('之前的输入已保留在「我的方案」的草稿中')
  }
  cache({ ...seed, ...fields })
  if (openStart) return openStart()
  location.hash = 'create'
}
