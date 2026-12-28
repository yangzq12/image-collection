// 商品实拍与图库参考分开。浏览器草稿只保存素材编号，不写原图或文件名。
import { $, icon, panelClose, show, toast, escape as e, api } from './ui.js'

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
      <div class="material-buttons">
        <input type="file" class="products-input" accept="image/png,image/webp,image/jpeg" multiple hidden>
        <button type="button" class="attach-product" aria-label="添加照片" title="JPG、PNG 或 WebP，最多 3 张">${icon('photo', 18)}添加照片</button>
        <button type="button" class="add-intro" aria-controls="intro" aria-expanded="${open}">${icon('plan', 17)}补充介绍</button>
        <span class="material-state" role="status"></span>
      </div>
      <div id="intro" ${open ? '' : 'hidden'}>
        <div class="intro-label"><label for="description">已有介绍</label>
        <input type="file" class="notes-input" accept=".txt,.md,text/plain,text/markdown" hidden>
        <button type="button" class="insert-notes text-link">导入文字</button></div>
        <textarea rows="3" id="description" name="intro" maxlength="6000" placeholder="粘贴已有介绍、包装上的字或需要保留的信息。">${e(data.intro || '')}</textarea>
      </div>
    </div>`
}

function thumbnail(id, i, count) {
  return `<div class="product-thumb">
    <button type="button" class="inspect-product" data-product="${id}" title="放大照片" aria-label="查看第 ${i + 1} 张素材">
      <img src="${productUrl(id)}" alt="素材 ${i + 1}">
    </button>
    ${count > 1 ? (i === 0 ? '<span>主图</span>' : `<button type="button" class="prioritize" data-primary="${id}" aria-label="将第 ${i + 1} 张设为主图">设为主图</button>`) : ''}
    <button type="button" class="remove-photo" data-remove="${id}" aria-label="移除第 ${i + 1} 张素材">${icon('close', 14)}</button>
  </div>`
}

export function bindMaterials(container, data, commit) {
  const holder = $('.materials', container),
    files = $('.products-input', holder),
    intro = $('#intro', holder),
    field = $('textarea', intro),
    strip = $('.product-strip', holder),
    add = $('.attach-product', holder),
    expand = $('.add-intro', holder),
    message = $('.material-state', holder),
    notes = $('.notes-input', holder)
  let pending = false
  let ids = (data.products || []).filter(safe).slice(0, max)
  function render(save = false) {
    strip.hidden = !ids.length
    strip.innerHTML = ids.map((id, i) => thumbnail(id, i, ids.length)).join('')
    add.disabled = pending || ids.length === max
    add.title = ids.length === max ? '最多 3 张，移除后可更换' : 'JPG、PNG 或 WebP，支持拖放和粘贴'
    if (save) commit([...ids])
  }
  function toggleIntro(open) {
    intro.hidden = !open
    expand.setAttribute('aria-expanded', String(open))
    if (open) field.focus({ preventScroll: true })
  }
  async function insert(file) {
    if (file.size > 64 * 1024) throw new Error('请导入不超过 64 KB 的 UTF-8 文字文件')
    const text = await file.text()
    if (text.includes('\ufffd') || text.includes('\0')) throw new Error('请将文字保存为 UTF-8，或直接粘贴介绍')
    const newText = [field.value.trim(), text.trim()].filter(Boolean).join('\n')
    if (newText.length > field.maxLength) throw new Error('介绍最多 6000 字，请精简后再试')
    if (!holder.isConnected) return
    toggleIntro(true)
    field.value = newText
    field.dispatchEvent(new Event('input', { bubbles: true }))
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
  add.onclick = () => files.click()
  expand.onclick = () => toggleIntro(intro.hidden)
  $('.insert-notes', holder).onclick = () => notes.click()
  strip.onclick = (ev) => {
    const btn = ev.target.closest('button')
    if (!btn) return
    const { remove, primary, product } = btn.dataset
    if (product) return inspectPhoto(product)
    ids = ids.filter((id) => id !== (remove || primary))
    if (primary) ids.unshift(primary)
    render(true)
    ;(primary ? $('.inspect-product', strip) : add).focus({ preventScroll: true })
  }
  container.addEventListener('paste', (ev) => {
    if (!ev.clipboardData?.files?.length) return
    ev.preventDefault()
    input(ev.clipboardData.files)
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
