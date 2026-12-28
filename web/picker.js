import { $, escape as e, icon, media, api, panelClose, show, toast, saved } from './ui.js'

// 方案引用与提炼方法共享选图。搜索、收藏或翻页都不会丢掉已经选中的图片。
export function pickImages({ title, limit, initial = [], onChange, onFinish }) {
  const selected = new Set(initial)
  let favorites = false,
    request = 0,
    timer,
    offset = 0
  show(
    `<section id="picker">
    <div class="dialog-bar"><h2 id="panel-name">${e(title)}</h2>${panelClose}</div>
    <div class="pick-head"><div class="search-box">${icon('search')}<input id="select-q" placeholder="按文字找图" maxlength="800" aria-label="按文字找图"></div>
      <button type="button" class="subtle" id="pick-fav" aria-pressed="false">${icon('heart')} 收藏</button></div>
    <div id="select-results"></div>
    <button id="pick-more" class="text-link" type="button" hidden>加载更多 ${icon('down', 15)}</button>
    <footer class="dialog-foot"><small id="pick-count"></small>
      <button class="btn accent" id="pick-done" ${onFinish ? '' : 'data-act="close"'}>${onFinish ? '下一步' : '完成'}</button></footer>
  </section>`,
    'method-detail',
  )
  const root = $('#picker'),
    input = $('#select-q'),
    list = $('#select-results'),
    more = $('#pick-more'),
    done = $('#pick-done')
  const count = () => {
    $('#pick-count', root).textContent = `已选 ${selected.size} / ${limit}`
    done.disabled = !!onFinish && selected.size !== limit
  }
  count()
  async function search(append = false) {
    if (!root.isConnected) return
    clearTimeout(timer)
    const seq = ++request
    if (!append) {
      list.innerHTML = ''
      offset = 0
    }
    more.hidden = true
    try {
      const data = await api('search', {
        query: input.value.trim(),
        limit: 48,
        offset,
        ...(favorites ? { favorite: saved('image') } : {}),
      })
      if (seq !== request || !root.isConnected) return
      list.insertAdjacentHTML(
        'beforeend',
        data.pictures.length
          ? data.pictures
              .map(
                (
                  p,
                ) => `<button type="button" class="pick-photo" title="${e(p.title)}" data-key="${e(p.id)}" aria-pressed="${selected.has(p.id)}">
        ${media(p)}<i>${icon('check', 15)}</i><span>${e(p.title)}</span></button>`,
              )
              .join('')
          : '<p class="muted">没有找到图片。</p>',
      )
      offset += data.pictures.length
      more.hidden = !data.more
    } catch (error) {
      if (root.isConnected) toast(error.message)
    }
  }
  input.oninput = () => {
    clearTimeout(timer)
    request++
    timer = setTimeout(() => search(), 200)
  }
  more.onclick = () => search(true)
  $('#pick-fav').onclick = (event) => {
    favorites = !favorites
    event.currentTarget.setAttribute('aria-pressed', String(favorites))
    search()
  }
  list.onclick = async (event) => {
    const btn = event.target.closest('[data-key]')
    if (!btn || btn.disabled) return
    const key = btn.dataset.key
    if (selected.has(key)) selected.delete(key)
    else if (selected.size >= limit) {
      toast(`最多选择 ${limit} 张图片`)
      return
    } else selected.add(key)
    btn.setAttribute('aria-pressed', String(selected.has(key)))
    count()
    if (onChange) {
      try {
        await onChange([...selected])
      } catch (err) {
        toast(err.message)
      }
    }
  }
  if (onFinish)
    done.onclick = async () => {
      done.disabled = true
      try {
        await onFinish([...selected])
      } catch (err) {
        toast(err.message)
      } finally {
        count()
      }
    }
  return search()
}
