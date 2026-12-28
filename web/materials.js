// 商品实拍与图库参考分开。浏览器草稿只保存素材编号，不写原图或文件名。
import { $, $$, icon, panel, panelClose, show, close, state, toast, escape as e, api } from './ui.js'
import { localDrafts } from './drafts.js'

const formats = ['image/jpeg', 'image/png', 'image/webp']
const max = 3
const safe = (id) => /^[a-f0-9]{32}$/.test(id)

export function productUrl(id, full = false) {
  if (id === 'product') return '/api/example/product' + (full ? '-full' : '') + '.webp'
  return '/api/material/' + encodeURIComponent(id) + (full ? '?full=1' : '')
}

export function inspectPhoto(id) {
  show(
    `<div class="dialog-bar"><h2 id="panel-name">原始素材</h2>${panelClose}</div>
    <img class="material-full" src="${productUrl(id, true)}" alt="用户提供的素材照片">`,
    'material-view',
  )
}

export function materialFields(data) {
  const open = !!data.intro
  return `<div class="materials">
      <div class="product-strip" hidden></div>
      <p class="material-recovery" role="status">有照片未加载，点照片重试。若已更换浏览器或清除网站数据，请移除失效的照片后重新添加。</p>
      <div class="material-buttons">
        <input type="file" class="products-input" accept="image/png,image/webp,image/jpeg" multiple hidden>
        <button type="button" class="attach-product" aria-label="添加照片" title="JPG、PNG 或 WebP，最多 3 张">${icon('photo', 18)}添加照片</button>
        <button type="button" class="add-intro" aria-controls="intro" aria-expanded="${open}">${icon('plan', 17)}<span>${open ? '收起介绍' : '补充介绍'}</span></button>
        <button class="my-materials" type="button" hidden>已有照片</button>
        <span class="material-state" role="status"></span>
      </div>
      <p class="material-privacy" hidden>照片保存在这个浏览器对应的方案空间，不加入共享图库。</p>
      <div id="intro" ${open ? '' : 'hidden'}>
        <div class="intro-label"><label for="description">已有介绍 <small class="intro-count"></small></label>
        <input type="file" class="notes-input" accept=".txt,.md,text/plain,text/markdown" hidden>
        <button type="button" class="insert-notes text-link">导入文字</button></div>
        <textarea rows="3" id="description" name="intro" maxlength="6000" placeholder="粘贴已有介绍、包装上的字或需要保留的信息。">${e(data.intro || '')}</textarea>
        <p class="intro-hint" role="status" hidden></p>
      </div>
    </div>`
}

function thumbnail(id, i, count) {
  return `<div class="product-thumb">
    <button type="button" class="inspect-product" data-product="${id}" title="放大照片" aria-label="查看第 ${i + 1} 张素材">
      <img src="${productUrl(id)}" alt="素材 ${i + 1}">
    </button>
    ${count > 1 ? (i === 0 ? '<span>主图</span>' : `<button type="button" class="prioritize" data-primary="${id}" aria-label="设为主图，第 ${i + 1} 张素材">设为主图</button>`) : ''}
    <button type="button" class="remove-photo" data-remove="${id}" aria-label="移除第 ${i + 1} 张素材">${icon('close', 14)}</button>
  </div>`
}

// 浏览器能复用自己上传的照片。本机草稿、已保存方案和历史记录里仍被用到的照片都要保留。
async function openPhotos(holder, ids, apply) {
  const selected = new Set()
  const inDraft = () => new Set(localDrafts('', true).flatMap((item) => item.products))
  show(
    `<div class="dialog-bar"><h2 id="panel-name">已有照片</h2>${panelClose}</div>
    <div class="material-library">
      <p class="muted">来自当前浏览器。已保存的方案、历史记录和本机草稿用到的照片会保留。</p>
      <div class="my-photos" aria-label="我的照片"></div>
      <p class="photo-message" role="status">正在查看照片…</p>
      <button type="button" class="text-link more-photos" hidden>加载更多</button>
    </div>
    <div class="dialog-foot">
      <span class="selection-total" role="status"></span>
      <button type="button" class="btn plain" data-act="close">取消</button>
      <button type="button" class="btn accent use-photos" disabled>添加照片</button>
    </div>`,
    'personal-photos',
  )
  const list = $('.my-photos', panel)
  const more = $('.more-photos', panel)
  const message = $('.photo-message', panel)
  const choose = $('.use-photos', panel)
  const count = $('.selection-total', panel)
  let fetching = false
  const stillHere = () => list.isConnected && panel.open && holder.isConnected
  const redraw = () => {
    for (const btn of $$('[data-select-photo]', list)) {
      const key = btn.dataset.selectPhoto
      const added = selected.has(key)
      const attached = ids.includes(key)
      btn.disabled = attached || (!added && ids.length + selected.size >= max)
      btn.setAttribute('aria-pressed', String(attached || added))
      const remove = $('[data-discard]', btn.parentNode)
      if (remove) remove.disabled = added
    }
    count.textContent = '已选 ' + (ids.length + selected.size) + ' / ' + max + ' 张'
    choose.disabled = selected.size === 0
    if (!list.childElementCount && !fetching) message.textContent = '这里暂时还没有可选的照片。'
  }
  async function load() {
    if (fetching || !stillHere()) return
    fetching = true
    more.disabled = true
    try {
      const data = await api('materials', { offset: list.childElementCount })
      if (!stillHere()) return
      const drafts = inDraft()
      for (const item of data.pictures) {
        const id = item.id
        if (!safe(id) || $('[data-select-photo="' + id + '"]', list)) continue
        const pinned = ids.includes(id)
        const used = item.used || drafts.has(id)
        const dimensions = Number(item.width) + ' × ' + Number(item.height)
        const index = list.childElementCount + 1
        list.insertAdjacentHTML(
          'beforeend',
          `<div>
         <button type="button" data-select-photo="${id}" aria-label="选择第 ${index} 张照片，${dimensions}">
         <img src="${productUrl(id)}" loading="lazy" alt=""><span>${icon('check', 16)}</span>
         </button>
         <div class="personal-caption"><small>${dimensions}</small>
          ${pinned || used ? `<small>${pinned ? '已添加' : '使用中'}</small>` : `<button type="button" data-discard="${id}" aria-label="删除第 ${index} 张照片">删除</button>`}</div>
         </div>`,
        )
      }
      message.textContent = ''
      more.hidden = !data.more
      more.textContent = '加载更多'
      state.info.hasMaterials = !!list.childElementCount
      $('.my-materials', holder).hidden = !state.info.hasMaterials
    } catch (err) {
      message.textContent = err.message
      more.hidden = false
      more.textContent = '重新加载'
    } finally {
      more.disabled = false
      fetching = false
      if (stillHere()) redraw()
    }
  }
  list.onclick = async (ev) => {
    const btn = ev.target.closest('button')
    if (!btn || btn.disabled || fetching || !stillHere()) return
    const id = btn.dataset.selectPhoto
    if (id) {
      if (selected.has(id)) selected.delete(id)
      else if (!ids.includes(id) && selected.size + ids.length < max) selected.add(id)
      redraw()
      return
    }
    const key = btn.dataset.discard
    if (!key || ids.includes(key) || selected.has(key)) return
    if (inDraft().has(key)) {
      toast('这张照片仍用于本机草稿，需要保留')
      return
    }
    if (!confirm('从方案空间删除这张照片？其他标签页里还没保存的输入也将无法使用它。')) return
    fetching = true
    btn.disabled = true
    try {
      const result = await api('discard-material', { id: key, confirmed: true })
      state.info.hasMaterials = result.more
      if (holder.isConnected) $('.my-materials', holder).hidden = !result.more
      if (!stillHere()) return
      btn.closest('.my-photos > div').remove()
      message.textContent = '已删除这张照片'
      ;(
        $('[data-select-photo]:not(:disabled)', list) ||
        (more.hidden && $('[data-act=close]', panel)) ||
        more
      ).focus({ preventScroll: true })
    } catch (err) {
      if (stillHere()) {
        btn.disabled = false
        toast(err.message)
      }
    } finally {
      fetching = false
      if (stillHere()) redraw()
    }
  }
  more.onclick = load
  choose.onclick = () => {
    if (!stillHere() || selected.size + ids.length > max) return
    close()
    apply([...selected])
  }
  await load()
}

function retryPreview(button) {
  const image = new Image()
  image.alt = button.getAttribute('aria-label')
  image.src = productUrl(button.dataset.product) + '?retry=' + Date.now()
  button.replaceChildren(image)
}
export function reloadProducts(form) {
  for (const btn of $$('.inspect-product', form)) retryPreview(btn)
}

// 提醒与用户输入分开。清单只显示在当前页，不写入草稿，也不作为事实发送。
export function focusIntroduction(form, questions) {
  if (!form || !form.isConnected || panel.open || !questions.length) return
  const intro = $('#intro', form)
  const field = $('#description', intro)
  if (intro.hidden) $('.add-intro', form).click()
  const notice = document.createElement('aside')
  notice.className = 'pending-facts'
  notice.id = 'pending-facts'
  notice.innerHTML = `<b>上次提到的待确认项</b><ul>${questions.map((q) => `<li>${e(q)}</li>`).join('')}</ul>
    <span>在介绍里补充你能确认的信息即可。</span>`
  intro.prepend(notice)
  field.setAttribute('aria-describedby', notice.id)
  field.focus({ preventScroll: true })
  field.setSelectionRange(field.value.length, field.value.length)
  field.scrollIntoView({ block: 'center', behavior: 'instant' })
  form.elements.topic.addEventListener(
    'input',
    () => {
      notice.remove()
      field.removeAttribute('aria-describedby')
    },
    { once: true },
  )
}

export function bindMaterials(container, data, commit) {
  const holder = $('.materials', container),
    files = $('.products-input', holder),
    intro = $('#intro', holder),
    field = $('textarea', intro),
    strip = $('.product-strip', holder),
    add = $('.attach-product', holder),
    existing = $('.my-materials', holder),
    privacy = $('.material-privacy', holder),
    expand = $('.add-intro', holder),
    message = $('.material-state', holder),
    notes = $('.notes-input', holder),
    hint = $('.intro-hint', holder),
    topic = container.elements.topic
  let pending = false
  let ids = (data.products || []).filter(safe).slice(0, max)
  function render(save = false) {
    strip.hidden = !ids.length
    privacy.hidden = !ids.length
    existing.hidden = !state.info.hasMaterials && !ids.length
    existing.disabled = pending
    strip.innerHTML = ids.map((id, i) => thumbnail(id, i, ids.length)).join('')
    add.disabled = pending || ids.length === max
    add.title = ids.length === max ? '最多 3 张，移除后可更换' : 'JPG、PNG 或 WebP，支持拖放和粘贴'
    if (save) commit([...ids])
  }
  function introState() {
    const length = field.value.length
    $('.intro-count', holder).textContent = length ? `${length} / ${field.maxLength}` : ''
    $('span', expand).textContent = !intro.hidden ? '收起介绍' : field.value.trim() ? '已附介绍' : '补充介绍'
  }
  function toggleIntro(open) {
    intro.hidden = !open
    expand.setAttribute('aria-expanded', String(open))
    introState()
    if (open) field.focus({ preventScroll: true })
  }
  field.addEventListener('input', () => {
    hint.hidden = true
    introState()
  })
  introState()
  function inform(message) {
    hint.textContent = message
    hint.hidden = false
  }
  function appendText(text, auto = false) {
    if (!holder.isConnected) return
    const newText = [field.value, text].filter(Boolean).join('\n')
    if (newText.length > field.maxLength) throw new Error('介绍最多 6000 字。没有插入这段文字，请精简后再试。')
    toggleIntro(true)
    field.value = newText
    field.dispatchEvent(new Event('input', { bubbles: true }))
    field.setSelectionRange(newText.length, newText.length)
    if (auto) {
      inform('粘贴内容超过题目框上限，已全部放进介绍。原题目保留，也可以留空。')
      field.scrollIntoView({ block: 'nearest' })
    }
  }
  async function insert(file) {
    if (file.size > 64 * 1024) throw new Error('请导入不超过 64 KB 的 UTF-8 文字文件')
    const text = await file.text()
    if (text.includes('\ufffd') || text.includes('\0')) throw new Error('请将文字保存为 UTF-8，或直接粘贴介绍')
    appendText(text.trim())
  }
  async function attach(list) {
    if (pending) throw new Error('请等上一张照片处理完成')
    if (!list.length || !holder.isConnected || files.matches(':disabled')) return
    pending = true
    container.dataset.attaching = '1'
    render()
    const warnings = []
    for (const file of list) {
      if (!holder.isConnected) break
      try {
        if (/\.(txt|md)$/i.test(file.name)) {
          await insert(file)
          continue
        }
        if (ids.length >= max) throw new Error('最多放 3 张照片')
        if (!formats.includes(file.type)) throw new Error('请选择 JPG、PNG 或 WebP 文件')
        if (file.size > 16 * 1024 * 1024) throw new Error('单张照片请控制在 16 MB 以内')
        message.textContent = '正在处理照片…'
        const form = new FormData()
        form.set('image', file)
        const { id } = await api('material', form)
        state.info.hasMaterials = true
        if (!holder.isConnected) break
        if (!safe(id)) throw new Error('未能保存照片，请再试一次')
        if (ids.includes(id)) throw new Error('这张照片已经添加')
        ids.push(id)
        render(true)
      } catch (err) {
        warnings.push(err.message)
      }
    }
    message.textContent = ''
    pending = false
    delete container.dataset.attaching
    if (!holder.isConnected) return
    render()
    if (warnings.length) throw new Error([...new Set(warnings)].join(' · '))
  }
  const input = (list) => attach([...list]).catch((err) => toast(err.message))
  files.onchange = () => {
    input(files.files)
    files.value = ''
  }
  notes.onchange = () => {
    input(notes.files)
    notes.value = ''
  }
  existing.onclick = () => {
    if (!pending)
      openPhotos(holder, ids, (items) => {
        if (!holder.isConnected || pending) return
        ids = [...new Set([...ids, ...items])].slice(0, max)
        render(true)
      }).catch((err) => toast(err.message))
  }
  add.onclick = () => files.click()
  expand.onclick = () => toggleIntro(intro.hidden)
  $('.insert-notes', holder).onclick = () => notes.click()
  strip.onclick = (ev) => {
    const btn = ev.target.closest('button')
    if (!btn) return
    const { remove, primary, product } = btn.dataset
    if (product) return $('.no-photo', btn) ? retryPreview(btn) : inspectPhoto(product)
    ids = ids.filter((id) => id !== (remove || primary))
    if (primary) ids.unshift(primary)
    render(true)
    ;(primary ? $('.inspect-product', strip) : add).focus({ preventScroll: true })
  }
  container.addEventListener('paste', (ev) => {
    const data = ev.clipboardData
    const el = ev.target
    if (!data || files.matches(':disabled')) return
    if (data.files?.length) {
      ev.preventDefault()
      input(data.files)
      return
    }
    if (el !== topic && el !== field) return
    // 原生 maxlength 会静默截断粘贴，不能丢掉末尾的配料、价格或活动条件。
    const text = data.getData('text/plain').replace(/\r\n?/g, '\n')
    if (!text || text.length + el.value.length - (el.selectionEnd - el.selectionStart) <= el.maxLength) return
    ev.preventDefault()
    if (el === topic) {
      try {
        appendText(text, true)
      } catch (err) {
        toast(err.message)
      }
    } else {
      inform('介绍最多 6000 字。没有插入这段文字，请精简后再试。')
    }
  })
  container.addEventListener('dragover', (ev) => {
    if (!ev.dataTransfer?.types?.includes('Files')) return
    ev.preventDefault()
    container.classList.add('drag-active')
  })
  container.addEventListener('dragleave', (ev) => {
    if (!container.contains(ev.relatedTarget)) container.classList.remove('drag-active')
  })
  container.addEventListener('drop', (ev) => {
    container.classList.remove('drag-active')
    if (!ev.dataTransfer?.files?.length) return
    ev.preventDefault()
    input(ev.dataTransfer.files)
  })
  render()
  return { attach }
}
