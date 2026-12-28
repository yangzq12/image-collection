import { $, $$, escape as e, icon, media, api, panelClose, show, close, toast, saved } from './ui.js'

export const limits = { images: 8, methods: 3 }

// 先在副本中检查两类引用的容量，避免只加进去一部分。
export function combine(target, additions) {
  const next = {}
  for (const kind of Object.keys(limits)) {
    next[kind] = [...new Set([...(target[kind] || []), ...(additions[kind] || [])])]
    if (next[kind].length > limits[kind])
      throw new Error(kind === 'images' ? '最多选择 8 张参考图' : '最多选择 3 种方法')
  }
  return next
}

// 两种用途使用同一个选图框。所有增删先留在这里，确认后一次提交。
export async function pickImages({
  title,
  limit,
  initial = [],
  query = '',
  confirm = '完成',
  min = 0,
  onFinish,
}) {
  const selection = new Map(initial.map((item) => [item.id, item]))
  const photos = new Map(selection)
  let favorites = false,
    request,
    timer,
    offset = 0
  show(
    `<section id="picker">
    <div class="dialog-bar"><h2 id="panel-name">${e(title)}</h2>${panelClose}</div>
    <div class="pick-head"><div class="search-box">${icon('search')}<input id="select-q" type="search"
      placeholder="搜图片或描述需求" value="${e(query)}" maxlength="800" aria-label="搜索参考图"></div>
      <button type="button" class="subtle" id="pick-fav" aria-pressed="false">${icon('heart')} 我的收藏</button>
    </div>
    <div class="pick-scroll"><div id="select-results"></div>
      <button id="pick-more" class="text-link" type="button" hidden>加载更多 ${icon('down', 15)}</button>
    </div>
    <div id="picked"></div>
    <footer class="dialog-foot"><small aria-live="polite" id="pick-count"></small>
      <button class="subtle" data-act="close">取消</button>
      <button class="btn accent" id="pick-done">${e(confirm)}</button>
    </footer></section>`,
    'method-detail picker-panel',
  )
  const root = $('#picker'),
    input = $('#select-q'),
    list = $('#select-results'),
    tray = $('#picked'),
    more = $('#pick-more'),
    done = $('#pick-done')
  const sync = () => {
    $('#pick-count', root).textContent = `已选 ${selection.size} / ${limit}`
    done.disabled = selection.size < min
    tray.hidden = !selection.size
    tray.innerHTML = [...selection.values()]
      .map(
        (p) =>
          `<button data-key="${e(p.id)}" type="button" title="移除 ${e(p.title)}" aria-label="移除 ${e(p.title)}">
        ${media(p)}<i>${icon('close', 13)}</i></button>`,
      )
      .join('')
    for (const item of $$('.pick-photo', list))
      item.setAttribute('aria-pressed', String(selection.has(item.dataset.key)))
  }
  sync()
  async function search(append = false) {
    if (!root.isConnected) return
    clearTimeout(timer)
    request?.abort()
    request = new AbortController()
    const { signal } = request
    if (!append) {
      list.replaceChildren()
      list.parentElement.scrollTop = 0
      offset = 0
    }
    list.setAttribute('aria-busy', 'true')
    more.hidden = true
    try {
      const data = await api(
        'search',
        {
          query: input.value.trim(),
          limit: 48,
          offset,
          ...(favorites ? { favorite: saved('image') } : {}),
        },
        signal,
      )
      if (signal.aborted || !root.isConnected) return
      for (const p of data.pictures) photos.set(p.id, p)
      list.insertAdjacentHTML(
        'beforeend',
        data.pictures.length
          ? data.pictures
              .map(
                (p) =>
                  `<button type="button" class="pick-photo" title="${e(p.title)}" data-key="${e(p.id)}" aria-pressed="${selection.has(p.id)}">
        ${media(p)}<i>${icon('check', 15)}</i><span>${e(p.title)}</span></button>`,
              )
              .join('')
          : `<p class="muted">${favorites ? '收藏中没有匹配的图片。' : '没有匹配的图片。'} <button class="text-link" id="pick-reset">浏览全部</button></p>`,
      )
      offset += data.pictures.length
      more.hidden = !data.more
    } catch (error) {
      if (signal.aborted || !root.isConnected) return
      if (append) more.hidden = false
      else list.innerHTML = '<p>加载失败，<button class="text-link" id="pick-retry">重试</button></p>'
      toast(error.message)
    } finally {
      if (!signal.aborted) list.removeAttribute('aria-busy')
    }
  }
  const type = () => {
    clearTimeout(timer)
    request?.abort()
    timer = setTimeout(() => search(), 200)
  }
  input.oninput = (ev) => {
    if (!ev.isComposing) type()
  }
  input.oncompositionend = type
  input.onkeydown = (ev) => {
    if (ev.isComposing) return
    if (ev.key === 'Enter') search()
    if (ev.key === 'Escape') {
      ev.preventDefault()
      close()
    }
  }
  more.onclick = () => search(true)
  const changeSource = (onlySaved) => {
    favorites = onlySaved
    $('#pick-fav', root).setAttribute('aria-pressed', String(onlySaved))
    return search()
  }
  $('#pick-fav').onclick = () => changeSource(!favorites)
  list.onclick = tray.onclick = (event) => {
    if (event.target.closest('#pick-reset')) {
      input.value = ''
      return changeSource(false)
    }
    if (event.target.closest('#pick-retry')) return search()
    const btn = event.target.closest('[data-key]')
    if (!btn || btn.disabled || root.dataset.busy) return
    const key = btn.dataset.key
    if (selection.has(key)) selection.delete(key)
    else if (selection.size >= limit) return toast(`最多选择 ${limit} 张图片`)
    else selection.set(key, photos.get(key))
    const fromTray = tray.contains(btn)
    sync()
    if (fromTray) (tray.firstElementChild || (done.disabled ? input : done)).focus()
    else tray.scrollLeft = tray.scrollWidth
  }
  done.onclick = async () => {
    if (done.disabled) return
    done.disabled = true
    root.dataset.busy = '1'
    try {
      await onFinish([...selection.values()])
    } catch (err) {
      if (root.isConnected) toast(err.message)
    } finally {
      delete root.dataset.busy
      if (root.isConnected) sync()
    }
  }
  return search()
}
