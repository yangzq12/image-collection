export const $ = (s, root = document) => root.querySelector(s)
export const $$ = (s, root = document) => [...root.querySelectorAll(s)]
export const escape = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
export const number = (n) => Number(n).toLocaleString('zh-CN')
export const cut = (s, n = 60) => (s.length > n ? s.slice(0, n) + '…' : s)
export const main = $('#main')
export const panel = $('#panel')
export const state = { info: null, named: new Map(), view: '', images: [], selected: null }
export const close = () => panel.close()
export const encode = (key) => key.split('/').map(encodeURIComponent).join('/')
export const thumb = (p, full = false) => '/media/' + encode(p.id) + (full ? '?full=1' : '')
export const unique = () =>
  [...crypto.getRandomValues(new Uint8Array(16))].map((c) => c.toString(16).padStart(2, '0')).join('')

const paths = {
  team: 'M12 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 9v3m0 0H5v3m7-3h7v3',
  search: 'M21 21l-5-5 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0',
  down: 'M6 9l6 6 6-6',
  right: 'M9 6l6 6-6 6',
  left: 'M15 6l-6 6 6 6',
  next: 'M4 12h16m-6-6 6 6-6 6',
  back: 'M20 12H4m6-6-6 6 6 6',
  heart: 'M20.4 5.4a5.5 5.5 0 0 0-7.8 0L12 6l-.6-.6a5.5 5.5 0 1 0-7.8 7.8L12 21l8.4-7.8a5.5 5.5 0 0 0 0-7.8Z',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  close: 'M6 6l12 12M18 6 6 18',
  filter: 'M4 7h4m4 0h8M4 17h8m4 0h4 M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M16 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  grid: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
  columns: 'M4 4h6v9H4zM14 4h6v5h-6zM4 17h6v3H4zM14 13h6v7h-6z',
  upload: 'M12 15V3M7 8l5-5 5 5M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  print: 'M6 8V3h12v5M6 17H3V9a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v8h-3M6 14h12v7H6zM17 11h1',
  save: 'M5 3h12l4 4v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M7 3v6h9V3M7 21v-8h10v8',
  download: 'M12 3v12M7 10l5 5 5-5M4 16v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
  copy: 'M10 8h9q2 0 2 2v9q0 2-2 2h-9q-2 0-2-2v-9q0-2 2-2zM15 5V4q0-1-2-1H5Q3 3 3 5v8q0 2 2 2',
  check: 'M5 12l5 5L20 6',
  edit: 'M14 6l4 4M4 20l4.2-1 12-12a2.8 2.8 0 0 0-4-4l-12 12z',
  photo:
    'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2 M3.5 17l5-6 5 5 3-3 4 4 M17 8.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  book: 'M12 6C8 3 5 4 2 4v14c3-1 6-1 10 2 4-3 7-3 10-2V4c-3 0-6-1-10 2v14',
  expand: 'M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5',
  shuffle:
    'M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3c1.6 0 2.5-.7 3.5-2M14.5 8c1-1.3 2-2 3.5-2h3m-3-3 3 3-3 3',
  archive: 'M4 9v10q0 2 2 2h12q2 0 2-2V9M3 4h18v5H3zM10 13h4',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  plan: 'M6 3h9l5 5v11q0 2-2 2H6q-2 0-2-2V5q0-2 2-2M14 3v6h6M8 13h8M8 17h5',
  spark: 'M10 4q.4 8 8 8-7.6.4-8 8-.5-7.6-8-8 7.5-.5 8-8z M19 2v6m-3-3h6 M19 16v5m-2.5-2.5h5',
  link: 'M9 15l6-6M10 6l2-2a5.65 5.65 0 0 1 8 8l-2 2M14 18l-2 2a5.65 5.65 0 0 1-8-8l2-2',
}
export function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name] || paths.photo}"/></svg>`
}
export const iconBtn = (name, label, act, extra = '') =>
  `<button type="button" class="icon" data-act="${act}" aria-label="${escape(label)}" title="${escape(label)}" ${extra}>${icon(name)}</button>`
export const panelClose = iconBtn('close', '关闭', 'close')
export function media(p, { full = false, eager = false, decorative = false } = {}) {
  if (!p?.hasImage) return `<span class="no-photo">${icon('photo', 26)}<span>仅有文字</span></span>`
  return `<img src="${thumb(p, full)}" alt="${decorative ? '' : escape(p.title)}" ${eager ? '' : 'loading="lazy"'} decoding="async">`
}
export function empty(iconName, title, note, action = '') {
  return `<section class="empty"><span>${icon(iconName, 32)}</span><h2>${escape(title)}</h2><p>${escape(note)}</p>${action}</section>`
}
export function show(html, cls = 'compact') {
  panel.className = cls
  panel.innerHTML = html
  if (!panel.open) panel.showModal()
  panel.scrollTop = 0
  const first = $('[autofocus]', panel)
  if (first) first.focus({ preventScroll: true })
  else panel.focus({ preventScroll: true })
}
let toastTimer
export function toast(message) {
  let box = toastBox
  if (box.parentElement !== (panel.open ? panel : document.body))
    (panel.open ? panel : document.body).append(box)
  box.textContent = message
  box.classList.add('on')
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => box.classList.remove('on'), 3200)
}
const toastBox = $('#toast')
panel.addEventListener('close', () => {
  if (!panel.open) {
    document.body.append(toastBox)
    panel.replaceChildren()
  }
})
const volatile = new Map()
export function persist(k, v, warning = '此页无法暂存，刷新前请保存或导出方案') {
  const json = JSON.stringify(v)
  try {
    if (v == null) localStorage.removeItem('ic.' + k)
    else localStorage.setItem('ic.' + k, json)
    volatile.delete(k)
    return true
  } catch {
    volatile.set(k, json)
    toast(warning)
    return false
  }
}
export function read(k, fallback) {
  try {
    return JSON.parse(volatile.has(k) ? volatile.get(k) : localStorage.getItem('ic.' + k)) ?? fallback
  } catch {
    return fallback
  }
}
export function storageKeys(prefix) {
  const keys = new Set(volatile.keys())
  try {
    for (const key of Object.keys(localStorage)) if (key.startsWith('ic.')) keys.add(key.slice(3))
  } catch {
    /* 当前页面仍可保留临时数据 */
  }
  return [...keys].filter((key) => key.startsWith(prefix))
}
export function saved(kind) {
  const items = read('saved.' + kind, [])
  return Array.isArray(items)
    ? [...new Set(items.filter((id) => typeof id === 'string' && id && id.length <= 96))]
    : []
}
export function heart(k, kind = 'image', on = saved(kind).includes(k)) {
  const label = on ? '取消收藏' : '收藏'
  return `<button type="button" class="heart icon" title="${label}" aria-label="${label}" aria-pressed="${on}" data-act="favorite" data-kind="${kind}" data-key="${escape(k)}">${icon('heart', 18)}</button>`
}
export function syncHearts(kind) {
  const keys = new Set(saved(kind))
  for (const el of $$('[data-act=favorite]')) {
    if (el.dataset.kind !== kind) continue
    const on = keys.has(el.dataset.key)
    if (el.getAttribute('aria-pressed') === String(on)) continue
    el.setAttribute('aria-pressed', String(on))
    el.title = on ? '取消收藏' : '收藏'
    el.setAttribute('aria-label', el.title)
  }
}
export function toggleFavorite(btn) {
  const { key, kind } = btn.dataset,
    all = saved(kind),
    add = !all.includes(key)
  const next = add ? [key, ...all] : all.filter((v) => v !== key)
  const stored = persist('saved.' + kind, next, '浏览器空间不足或已禁用存储，收藏变更仅在此页有效')
  if (stored) toast(add ? '已收藏' : '已取消收藏')
}
export async function api(path, payload, signal) {
  const form = payload instanceof FormData
  const options = { signal, headers: { 'X-Image-Library': '1', 'X-Image-Browser': '1' } }
  if (payload !== undefined) {
    options.method = 'POST'
    if (!form) options.headers['Content-Type'] = 'application/json'
    options.body = form ? payload : JSON.stringify(payload)
  }
  let response
  try {
    response = await fetch('/api/' + path, options)
  } catch (err) {
    if (err.name === 'AbortError') throw err
    throw new Error('连接中断，请稍后重试')
  }
  if (response.ok && response.headers.get('content-type')?.startsWith('application/zip')) return response.blob()
  const result = await response.json().catch(() => null)
  if (!response.ok || !result) {
    const error = new Error(result?.error || '请求未完成，请刷新重试')
    error.status = response.status
    error.code = result?.code
    throw error
  }
  return result
}
export async function refresh(initial = false) {
  const { firstPage, ...summary } = await api(initial ? 'info?start=1' : 'info')
  state.info = summary
  state.named = new Map(state.info.methods.map((m) => [m.id, m]))
  // 只读取同源浏览器里仍能对应到当前知识的收藏和选择，保留原数据。
  try {
    if (!localStorage.getItem('ic.saved.method')) {
      const ids = (localStorage.getItem('gallery.v2.saved') || '').split(',').filter((k) => state.named.has(k))
      if (ids.length) persist('saved.method', [...new Set(ids)])
    }
    if (!localStorage.getItem('ic.choices')) {
      const votes = JSON.parse(localStorage.getItem('gallery.v2.six-picks') || '{}')
      const kept = Object.entries(votes).filter(
        ([key, v]) => /^[a-f0-9]{32}$/.test(key) && ['稳', '奇'].includes(v),
      )
      if (kept.length) persist('choices', Object.fromEntries(kept))
      if (localStorage.getItem('gallery.v2.six-use') === '0') persist('adapt', false)
    }
  } catch {
    /* 浏览器可关闭本机存储，其他读取不依赖它。 */
  }
  return firstPage
}
export function options(items, value) {
  return items
    .map((row) => {
      const [k, label] = Array.isArray(row) ? row : [row, row]
      return `<option value="${escape(k)}" ${k === value ? 'selected' : ''}>${escape(label)}</option>`
    })
    .join('')
}
export function download(text, name) {
  const a = document.createElement('a')
  a.download = name.replace(/[\\/:*?"<>|]/g, '-') + '.txt'
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  a.href = url
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}
const feedback = new WeakMap()
export async function copy(text, button) {
  try {
    if (!navigator.clipboard) throw new Error()
    await navigator.clipboard.writeText(text)
  } catch {
    const editor = document.createElement('textarea')
    editor.value = text
    editor.className = 'copy-source'
    ;(panel.open ? panel : document.body).append(editor)
    try {
      editor.focus()
      editor.select()
      if (!document.execCommand('copy')) throw new Error()
    } catch {
      throw new Error('浏览器未允许复制，请选中文字手动复制')
    } finally {
      editor.remove()
      button?.focus({ preventScroll: true })
    }
  }
  if (!button?.isConnected) return toast('已复制到剪贴板')
  const status = feedback.get(button) || { html: button.innerHTML, label: button.getAttribute('aria-label') }
  clearTimeout(status.timer)
  const iconOnly = button.classList.contains('icon')
  button.innerHTML = iconOnly ? icon('check') : `${icon('check', 15)} 已复制`
  button.setAttribute('aria-label', '已复制到剪贴板')
  status.timer = setTimeout(() => {
    button.innerHTML = status.html
    if (status.label) button.setAttribute('aria-label', status.label)
    else button.removeAttribute('aria-label')
    feedback.delete(button)
  }, 1900)
  feedback.set(button, status)
}
