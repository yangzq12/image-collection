import { wayLabel, noteLabel, observations, editNote, submitNote, oldNote, clearUpload } from './notes.js'
import { learnMethod, learningLabel, submitMethod } from './knowledge.js'
import { here, goTo, remember, visit, leaveDetails } from './navigation.js'
import {
  frame,
  neighbours,
  expanded,
  magnified,
  expandPhoto,
  collapsePhoto,
  scalePhoto,
  installViewer,
  retryOriginal,
} from './viewer.js'
import { startPage, leaveStart, startSubmit, startAction, editInput } from './create.js'
import { combine } from './picker.js'
import { methodField } from './methods.js'
import {
  $,
  $$,
  escape as e,
  cut,
  icon,
  iconBtn,
  panelClose,
  main,
  panel,
  show,
  close,
  state,
  media,
  api,
  copy,
  encode,
  refresh,
  saved,
  heart,
  toggleFavorite,
  syncHearts,
  number,
  read,
  persist,
  toast,
  empty,
  options,
} from './ui.js'

// 只有打开方案或调用创作动作时才载入编辑、写作和交付模块。
let studio, journey
async function loadStudio() {
  if (studio) return studio
  try {
    studio = await import('./studio.js')
    return studio
  } catch {
    throw new Error('创作工具加载失败，请检查网络并刷新页面')
  }
}
async function useStudio(button, action) {
  const page = routing
  const editor = await loadStudio()
  if (page === routing && button.isConnected && (!button.closest('dialog') || panel.open)) return action(editor)
}

$$('[data-icon]').forEach((el) => (el.innerHTML = icon(el.dataset.icon, 19)))
const filters = { query: '', way: '', source: '', shape: '', order: 'featured', seed: 0, method: '' }
let current = { ...filters },
  layer = '',
  savedMethods = false
let searchTimer,
  controller,
  detailSerial = 0,
  stack = [],
  more = false,
  loading = false,
  layout = read('layout', 'natural'),
  editing = null
let selection = null
let savedDirty = false,
  listedFavorites
let photoPointer = -1,
  totalPictures = 0
const siblings = () => stack.at(-1)?.group || state.images.map((p) => p.id)
const isMethods = () => state.view === 'methods' || (state.view === 'saved' && savedMethods)
const isGallery = () => ['home', 'methods', 'saved'].includes(state.view)
const visibleFilter = () =>
  [current.source, current.shape, current.method, current.order === 'newest'].filter(Boolean).length
const resetQuery = () => {
  current = { ...filters }
  layer = ''
}
const tabs = (names, selected, action) =>
  names
    .map(
      ([key, label]) =>
        `<button data-act="${action}" data-key="${e(key)}" aria-pressed="${selected === key}" class="chip" aria-label="${e(label)}">${action === 'way' && key !== 'mine' && label.length > 2 ? `<span class="long-label">${e(label)}</span><span class="short-label">${e(key === '感染' ? '情绪' : key)}</span>` : e(label)}</button>`,
    )
    .join('')

function categories() {
  const methods = isMethods(),
    savedTab = state.view === 'saved'
  const value = methods ? layer : current.way
  const own = state.info.mine?.[methods ? 'methods' : 'pictures']
  const choices = [['', '全部']]
  if (!savedTab && (own || value === 'mine')) choices.push(['mine', methods ? '我提炼的' : '我记录的'])
  const names = methods ? ['创意', '元素', '表现'] : state.info.ways
  return tabs([...choices, ...names.map((k) => [k, wayLabel[k] || k])], value, methods ? 'layer' : 'way')
}
function layoutControls() {
  return `<div class="layout" aria-label="图片排列">${['natural', 'square'].map((mode, i) => `<button class="icon" data-act="layout" data-key="${mode}" aria-pressed="${layout === mode}" title="${i ? '方形网格' : '瀑布流'}" aria-label="${i ? '方形网格' : '瀑布流'}">${icon(i ? 'grid' : 'columns', 17)}</button>`).join('')}</div>`
}
function heading() {
  const savedTab = state.view === 'saved',
    methods = isMethods()
  const placeholder = methods ? '搜索设计方法或描述需求' : '找图片，或描述设计需求'
  return `<div class="browser-controls"><section class="explore-head ${savedTab ? 'personal-head' : 'browse-head'}">
    <div class="explore-title"><h1>${savedTab ? '我的收藏' : methods ? '设计方法' : '探索灵感'}</h1>
      <span class="total" id="count" aria-live="polite"></span></div>
    ${
      savedTab
        ? `<div class="saved-switch">${tabs(
            [
              ['photo', '图片'],
              ['method', '方法'],
            ],
            savedMethods ? 'method' : 'photo',
            'saved-tab',
          )}</div>`
        : ''
    }
    <div class="search-box" role="search">
      ${icon('search', 21)}
      <input id="query" maxlength="800" inputmode="search" type="text" enterkeyhint="search" autocomplete="off"
        aria-label="搜索${methods ? '方法' : '图片'}" value="${e(current.query)}"
        placeholder="${savedTab ? '搜索我的收藏' : placeholder}">
      <kbd ${current.query ? 'hidden' : ''}>/</kbd>
      <button class="icon" data-act="clear-query" aria-label="清除搜索" ${current.query ? '' : 'hidden'}>${icon('close', 16)}</button>
    </div>
  </section>
  <div class="toolbar">
    <div id="categories" class="chips">${categories()}</div>
    ${
      methods
        ? savedTab
          ? ''
          : `<button class="btn light learn-btn" data-act="learn">${icon('plus', 16)} <span>${learningLabel()}</span></button>`
        : `<div class="tools"><button class="subtle shuffle" title="换一批" data-act="shuffle" aria-label="换一批">${icon('shuffle', 17)}<span>换一批</span></button>
      <button class="subtle" data-act="filter" aria-label="筛选图片" title="筛选图片">${icon('filter', 17)}<span>筛选</span><b id="filter-count" hidden></b></button>
      ${layoutControls()}</div>`
    }
  </div></div>
  ${!state.info.photos ? '<p class="no-media-alert">当前仅有文字资料。图片复制到本机后会显示在这里。</p>' : ''}
  <div id="summary"></div><div id="listing"><div class="loading">正在查找…</div></div>
  <div class="page-end" id="page-end"></div>
  ${savedTab ? '<div id="selection" hidden></div>' : ''}`
}

// 收藏直接在列表中选用，切换「图片 / 方法」时保留另一类的勾选。
function syncSelection() {
  const available = state.view === 'saved' && (saved('method').length || saved('image').length)
  $('#pick-saved').hidden = !available || !!selection
  $('.create').hidden = !!available
  main.classList.toggle('selecting', !!selection)
  const tray = $('#selection')
  if (!tray) return
  tray.hidden = !selection
  const cards = $$('#listing .photo-open,#listing .method-card > button:first-child')
  for (const btn of cards) {
    if (!selection) {
      btn.removeAttribute('aria-pressed')
      delete btn.dataset.order
      continue
    }
    const kind = btn.dataset.act === 'method' ? 'methods' : 'images'
    const pos = selection[kind].indexOf(btn.dataset.key)
    btn.setAttribute('aria-pressed', String(pos >= 0))
    btn.dataset.order = pos < 0 ? '' : String(pos + 1)
  }
  if (!selection) return
  const a = selection.images.length,
    b = selection.methods.length
  const summary = [a && `${a} 张图`, b && `${b} 种方法`].filter(Boolean).join(' · ')
  tray.innerHTML = `<button class="subtle" data-act="pick-saved">取消</button>
    <span role="status">${summary || '选择图片或方法'}</span>
    ${a === 2 && !b ? '<button class="text-link" data-act="learn-saved">提炼方法</button>' : ''}
    <button class="btn accent" data-act="batch" ${summary ? '' : 'disabled'}>加入方案</button>`
}
function toggleSelection(kind, key) {
  if (kind === 'methods' && state.named.get(key)?.status !== '在用' && !selection.methods.includes(key)) {
    toast('这条方法已暂停，可以打开查阅')
    return
  }
  if (selection[kind].includes(key)) selection[kind] = selection[kind].filter((item) => item !== key)
  else selection = combine(selection, { [kind]: [key] })
  syncSelection()
}
async function renderBrowser(restoreCount = 0, firstPage) {
  main.innerHTML = heading()
  const input = $('#query')
  input.addEventListener('input', (evt) => {
    if (evt.isComposing) return
    updateQuery(input.value)
  })
  input.addEventListener('compositionend', () => updateQuery(input.value))
  input.addEventListener('keydown', (evt) => {
    if (evt.isComposing) return
    if (evt.key === 'Enter') {
      evt.preventDefault()
      submitQuery(input).catch(report)
    }
    if (evt.key === 'Escape') {
      evt.preventDefault()
      input.value = ''
      updateQuery('', 0)
    }
  })
  await restoreListing(restoreCount, firstPage)
}
async function restoreListing(count, firstPage) {
  let loaded = await loadPage(false, firstPage)
  while (loaded && more && state.images.length < count) {
    const size = state.images.length
    loaded = await loadPage(true)
    if (size >= state.images.length) break
  }
  return loaded
}
// 在详情里取消收藏时，先保持翻页顺序。关闭详情后再更新收藏页。
async function refreshSaved() {
  if (!savedDirty || panel.open || state.view !== 'saved') return
  savedDirty = false
  const top = window.scrollY
  if (await restoreListing(state.images.length)) window.scrollTo({ top, behavior: 'instant' })
}
function favoritesChanged(kind) {
  syncHearts(kind)
  if (state.view !== 'saved') return
  if (selection) {
    const items = kind === 'image' ? 'images' : 'methods'
    const keep = new Set(saved(kind))
    selection[items] = selection[items].filter((id) => keep.has(id))
    if (!keep.size && !saved(kind === 'image' ? 'method' : 'image').length) selection = null
  }
  syncSelection()
  if (kind !== (isMethods() ? 'method' : 'image')) return
  savedDirty = true
  refreshSaved().catch(report)
}
function saveBrowse() {
  remember({ current, layer, savedMethods, count: state.images.length })
}
// 输入时保留光标。明确按回车后才跳到第一条结果，已经完成的查询不用重复请求。
async function submitQuery(input) {
  clearTimeout(searchTimer)
  const value = input.value.trim()
  const result = () => $('#listing .photo-open, #listing .method-card > button')
  if (loading || controller?.signal.aborted || value !== current.query || !result()) {
    current.query = value
    if (!(await loadPage())) return
  }
  if (input.isConnected && document.activeElement === input && !panel.open) result()?.focus()
}
function updateQuery(value, delay = 200) {
  clearTimeout(searchTimer)
  current.query = value.trim()
  controller?.abort()
  if (current.order === 'shuffle') current.order = 'featured'
  const q = $('#query')
  if (q) {
    $('kbd', q.parentNode).hidden = !!value
    $('[data-act=clear-query]', q.parentNode).hidden = !value
  }
  searchTimer = setTimeout(() => loadPage(), delay)
}
function summary(methods, total, { excluded = [], filterOnly }) {
  let filtersHtml = ''
  if (!isMethods()) {
    const count = visibleFilter()
    const badge = $('#filter-count')
    badge.hidden = !count
    badge.textContent = count
    if (count || current.order === 'shuffle') {
      const labels = [
        state.info.sources[current.source],
        { portrait: '竖图', landscape: '横图', square: '方图' }[current.shape],
        state.named.get(current.method)?.name,
        { newest: '最近编辑', shuffle: '随机排列' }[current.order],
      ].filter(Boolean)
      filtersHtml = `<div class="conditions"><span>${labels.map(e).join(' · ')}</span><button data-act="reset-filters">清除筛选 ${icon('close', 15)}</button></div>`
    }
  }
  if (excluded.length) {
    const label = e(cut(excluded.join('、'), 52))
    filtersHtml += `<div class="conditions excluded" role="status">按文字记录排除「${label}」</div>`
  }
  let refs = ''
  if (current.query && !filterOnly && (total || methods.length) && !isMethods() && state.view !== 'saved') {
    refs = `<div class="search-related">
      ${
        methods.length
          ? `<span>相关方法</span>${methods
              .slice(0, 3)
              .map(
                (m) =>
                  `<button class="related-method" data-act="method" data-key="${m.id}">${e(m.name)} ${icon('right', 13)}</button>`,
              )
              .join('')}`
          : ''
      }
      <button class="text-link" data-act="brief">用这个需求创作 ${icon('next', 16)}</button>
     </div>`
  }
  const searched = current.query || current.way || layer || visibleFilter()
  const count =
    searched && total > 0 && state.view !== 'saved'
      ? `<span class="mobile-total">${e($('#count').textContent)}</span>`
      : ''
  $('#summary').innerHTML = count + filtersHtml + refs
}
function highlight(text, terms) {
  const escaped = terms?.filter((t) => t.length <= 40).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!escaped?.length) return e(text)
  return text
    .split(new RegExp('(' + escaped.join('|') + ')', 'giu'))
    .map((part, i) => (i % 2 ? `<mark>${e(part)}</mark>` : e(part)))
    .join('')
}
function imageCard(p, index, favorites) {
  const label = p.note?.tags || wayLabel[p.way] || p.way
  const ratio = p.width && p.height ? Math.min(1.65, Math.max(0.58, p.height / p.width)) : 1
  return `<article class="photo-card${p.excerpt ? ' with-evidence' : ''}" data-ratio="${ratio}">
   <button class="photo-open" data-act="photo" data-key="${p.id}">
     <span aria-hidden="true" class="frame" style="--ratio:${ratio}">${media(p, { eager: index < 10 })}
       <span class="image-label">${e(label)}</span>
     </span>
     <span class="caption" title="${e(p.title)}">${highlight(p.title, p.matched)}</span>
     ${p.excerpt ? `<span class="snippet" title="${e(p.excerpt)}">${highlight(p.excerpt, p.matched)}</span>` : ''}
   </button>
   ${heart(p.id, 'image', favorites.has(p.id))}
   <button class="use-image" data-act="use-image" data-key="${p.id}" title="用作参考" aria-label="加入方案，${e(p.title)}">${icon('plus', 15)} 加入方案</button>
 </article>`
}
function methodCard(m, favorites) {
  return `<article class="method-card">
   <button data-act="method" data-key="${m.id}">
      <span class="method-cover">${media(m.cover)}<span class="cover-count">${icon('photo', 15)} ${m.count} 张案例</span></span>
      <span class="method-description">
       <small>${e(m.layer)} · ${e(m.post)}${m.status === '在用' ? '' : ' · 暂停使用'}</small>
       <b>${e(m.name)}</b><span>${e(m.why)}</span>
      </span>
   </button>
   ${heart(m.id, 'method', favorites.has(m.id))}
 </article>`
}
function arrange(start = 0) {
  const wall = $('#wall')
  if (!wall) return
  wall.classList.toggle('square', layout === 'square')
  const style = getComputedStyle(wall)
  const n = +style.getPropertyValue('--columns')
  const w = (wall.clientWidth - (n - 1) * parseFloat(style.columnGap)) / n
  const footer = parseFloat(style.getPropertyValue('--card-rest'))
  for (let i = start; i < wall.children.length; i++) {
    const card = wall.children[i]
    const r = layout === 'square' ? 1 : +card.dataset.ratio
    const extra = card.classList.contains('with-evidence') ? 22 : 0
    card.style.gridRowEnd = 'span ' + Math.ceil((w * r + footer + extra) / 4)
  }
}
// 新增图片只排新增部分，宽度变化时下一帧重排。高度由卡片决定，避免触发自身观察器。
let previousWidth, resizeFrame
const resize = new ResizeObserver(([entry]) => {
  if (entry.contentRect.width === previousWidth) return
  previousWidth = entry.contentRect.width
  cancelAnimationFrame(resizeFrame)
  resizeFrame = requestAnimationFrame(() => arrange())
})
function requestListing(methods, offset, related, signal) {
  const filter = listedFavorites ? { favorite: listedFavorites } : {}
  if (methods) {
    const category = layer === 'mine' ? { mine: true } : { layer }
    return api('methods', { query: current.query, ...category, ...filter }, signal)
  }
  const query = current.way === 'mine' ? { ...current, way: '', mine: true } : current
  return api('search', { ...query, offset, limit: 36, related, ...filter }, signal)
}
async function loadPage(append = false, firstPage) {
  if (!isGallery() || (append && (!more || loading))) return
  clearTimeout(searchTimer)
  if (controller) controller.abort()
  controller = new AbortController()
  const signal = controller.signal,
    methods = isMethods(),
    bookmarks = state.view === 'saved'
  const listing = $('#listing'),
    end = $('#page-end')
  if (!listing) return
  loading = true
  listing.setAttribute('aria-busy', 'true')
  if (append) end.innerHTML = '<span>加载中…</span>'
  try {
    const offset = append ? state.images.length : 0
    const related = !!(current.query && !methods && !bookmarks && !append)
    if (!append) {
      savedDirty = false
      listedFavorites = bookmarks ? saved(methods ? 'method' : 'image') : null
    }
    const page = firstPage || (await requestListing(methods, offset, related, signal))
    if (signal.aborted) return
    more = !!page.more
    const total = methods ? page.methods.length : page.total
    if (!methods) totalPictures = total
    $('#count').textContent = number(total) + (methods ? ' 种方法' : ' 张图片')
    // 每一批卡片只需解析一次收藏数据。
    const favorites = new Set(saved(methods ? 'method' : 'image'))
    if (bookmarks) {
      const size = favorites.size
      const filtered = !!(current.query || current.way || layer || visibleFilter())
      $('.explore-head .search-box').hidden = !filtered && size < 7
      $('.toolbar').hidden = !filtered && size < 7
    }
    if (!append) summary(related ? page.methods || [] : [], total, page)
    if (!total) {
      state.images = []
      const none = bookmarks && !favorites.size
      listing.innerHTML = empty(
        none ? 'heart' : 'search',
        none ? '还没有收藏' + (methods ? '的方法' : '的图片') : '没有匹配的结果',
        none ? '点图片或方法上的爱心，收藏会留在这个浏览器里。' : '试试更短的关键词，或清除筛选条件。',
        none
          ? `<a href="#${methods ? 'methods' : 'home'}" class="btn plain">${methods ? '去看设计方法' : '去找灵感'}</a>`
          : '<button class="btn plain" data-act="clear-all">清除条件</button>',
      )
    } else if (methods) {
      state.images = []
      listing.innerHTML = `<div class="method-grid">${page.methods.map((m) => methodCard(m, favorites)).join('')}</div>`
    } else {
      if (!append) {
        state.images = []
        listing.innerHTML = '<section id="wall" aria-label="图片列表"></section>'
      }
      state.images.push(...page.pictures)
      $('#wall').insertAdjacentHTML(
        'beforeend',
        page.pictures.map((p, i) => imageCard(p, offset + i, favorites)).join(''),
      )
      arrange(offset)
    }
    if (bookmarks) syncSelection()
    saveBrowse()
    end.innerHTML = more
      ? `<button class="btn plain" data-act="more">加载更多 ${icon('down', 16)}</button>`
      : total > 12
        ? '已经到底了'
        : ''
    return true
  } catch (err) {
    if (signal.aborted) return
    if (append) {
      end.innerHTML = '<button class="btn plain" data-act="more">重试</button>'
      toast(err.message)
    } else {
      more = false
      state.images = []
      end.replaceChildren()
      listing.innerHTML = empty(
        'search',
        '暂时无法加载',
        err.message,
        '<button class="btn plain" data-act="reload">重试</button>',
      )
    }
  } finally {
    if (!signal.aborted) {
      loading = false
      listing.removeAttribute('aria-busy')
    }
  }
}
function filterPanel() {
  show(`<div class="dialog-bar"><h2 id="panel-name">筛选图片</h2>${panelClose}</div>
  <form id="filters" class="form-pad">
    <label>图片来源<select name="source">${options([['', '全部来源'], ...Object.entries(state.info.sources)], current.source)}</select></label>
    <label>画幅<select name="shape">${options(
      [
        ['', '全部画幅'],
        ['portrait', '竖图'],
        ['landscape', '横图'],
        ['square', '方图'],
      ],
      current.shape,
    )}</select></label>
    ${methodField(current.method ? [current.method] : [], 'filter')}
    <label>排列方式<select name="order">${options(
      [
        ['featured', state.view === 'saved' ? '最近收藏' : '精选优先'],
        ['newest', '最近编辑'],
        ['shuffle', '随机排列'],
      ],
      current.order,
    )}</select></label>
    <div class="dialog-foot"><button type="button" class="btn plain" data-act="reset-filters">重置</button>
      <button class="btn accent" type="submit">应用筛选</button></div>
  </form>`)
}

const backBtn = () =>
  stack.length > 1 ? `<button class="subtle" data-act="detail-back">${icon('back', 17)} 返回</button>` : ''
function inlinePics(items) {
  return `<div class="mini-pics">${items.map((p) => `<button data-act="photo" data-key="${p.id}" title="${e(p.title)}" aria-label="查看图片，${e(p.title)}">${media(p)}</button>`).join('')}</div>`
}
function methodLink(m) {
  return `<button class="method-link" data-act="method" data-key="${m.id}">
    <span class="layer-icon">${icon('book', 17)}</span><span><b>${e(m.name)}${m.status !== '在用' ? ' · 已暂停' : ''}</b><small>${e(m.why)}</small></span>${icon('right', 17)}</button>`
}
function photoMethods(methods) {
  // 先显示少量在用方法，旧关联仍可回查。
  const active = methods.filter((m) => m.status === '在用')
  const top = active.slice(0, 3)
  const rest = methods.filter((m) => !top.includes(m))
  return (
    top.map(methodLink).join('') +
    (rest.length
      ? `<details class="evidence extra-methods">
   <summary>其他关联 · ${rest.length} ${icon('down', 16)}</summary>${rest.map(methodLink).join('')}</details>`
      : '')
  )
}
function sourceLink(kind, key) {
  const route = kind + '/' + encode(key)
  return `<span class="source-id">${iconBtn('link', '复制链接', 'copy-link', `data-key="${e(route)}"`)}</span>`
}
function applyAction(kind, key, label) {
  if (studio?.attached(kind, key))
    return `<button class="btn light" data-act="close">${icon('check')} 已在方案中</button>`
  return `<button class="btn accent" data-act="${kind === 'images' ? 'use-image' : 'use-method'}" data-key="${e(key)}">${icon('plus')} ${label}</button>`
}
function photoDetail(p) {
  const r = p.record,
    n = p.note
  editing = p
  const tags = [...new Set([...(r.tags || []), ...(n?.tags || '').split(/[\s,，、]+/)].filter(Boolean))]
  const count = stack.at(-1)?.group?.length ?? totalPictures
  const primary = applyAction('images', p.id, '加入方案')
  const previous = stack.at(-2)
  const example = p.methods.find((m) => previous?.kind === 'method' && previous.key === m.id && m.evidence)
  const seen = new Set()
  const distinct = (text) => {
    const label = (text || '').replace(/[\s。！!？?]+$/, '')
    if (!label || seen.has(label)) return false
    seen.add(label)
    return true
  }
  distinct(p.title)
  show(
    `${frame(p, photoPointer, count)}
 <section class="detail-side">
  <div class="detail-top">${backBtn()}<div class="tiny-tags"><span>${e(wayLabel[p.way] || p.way)}</span><span>${e(state.info.sources[p.source] || p.source)}</span></div>${sourceLink('photo', p.id)}</div>
  <div class="detail-scroll">
   <h2 id="panel-name">${e(p.title)}</h2>
   ${example && distinct(example.evidence) ? `<div class="key-question"><b>${e(example.name)}</b><p>${e(example.evidence)}</p></div>` : ''}
   ${distinct(r.core) ? `<p class="lead">${e(r.core)}</p>` : ''}
   ${distinct(n?.insight) ? `<h3>观察笔记</h3><p>${e(n.insight)}</p>` : ''}
   ${distinct(r.idea) ? `<h3>画面解析</h3><p>${e(r.idea)}</p>` : ''}
   ${distinct(r.purpose) ? `<h3>表达目的</h3><p>${e(r.purpose)}</p>` : ''}
   ${tags.length ? `<div class="tiny-tags detail-tags">${tags.map((t) => `<button data-act="tag" data-key="${e(t)}" title="搜索相关图片">${e(t)}</button>`).join('')}</div>` : ''}
   <div class="case-heading"><h3>设计方法</h3>
     <button class="text-link" data-act="learn-from">${icon('plus', 14)}用这张图提炼</button></div>
   ${photoMethods(p.methods)}
   ${
     r.keys?.length
       ? `<details class="evidence"><summary>画面细节与依据 · ${r.keys.length} 处 ${icon('down', 16)}</summary>
     ${r.keys.map((k) => `<div><b>${e(k.see)}</b><p>${e(k.why)}</p></div>`).join('')}
     ${r.unsure ? `<p>尚待确认&emsp;${e(r.unsure)}</p>` : ''}
   </details>`
       : ''
   }
   ${observations(p)}
   ${p.hasPrompt ? `<div class="local-prompt"><button class="text-link" data-act="prompt" data-key="${e(p.id)}">查看还原提示词 ${icon('down', 16)}</button></div>` : ''}
   ${p.similar.length ? `<h3>相关图片</h3>${inlinePics(p.similar)}` : ''}
  </div>
  <footer class="dialog-foot">${heart(p.id)}<button class="subtle" data-act="edit-note">${icon('edit', 16)} ${noteLabel(p)}</button>${primary}</footer>
 </section>`,
    'photo-detail',
  )
}
async function saveMethod(form) {
  const item = await submitMethod(form)
  if (!item) return
  await refresh()
  if (!form.isConnected) return
  selection = null
  syncSelection()
  if (isGallery()) {
    $('#categories').innerHTML = categories()
    await loadPage()
  }
  if (form.isConnected) await openDetail('method', item.id)
  toast('已收录，原图和方法已关联')
}

async function updateUse(btn) {
  const { key, status } = btn.dataset
  const item = await api('use-method', { id: key, status, active: status !== '在用' })
  await refresh()
  if (!btn.isConnected) return
  methodDetail(item)
  if (isGallery()) loadPage()
  toast('当前状态　' + item.status)
}

function methodDetail(m) {
  const examples = new Map(m.examples.map((v) => [v.pic, v]))
  show(
    `<div class="dialog-bar">${backBtn()}<span class="kicker">${e(m.layer)} / ${e(m.post)}</span>${sourceLink('method', m.id)}${panelClose}</div>
 <div class="method-body">
    <h2 id="panel-name">${e(m.name)}</h2>
    <p class="lead">${e(m.why)}</p>
    <div class="case-heading"><h3>图片案例 · ${m.count}</h3>
        <button class="text-link" data-act="related" data-key="${m.id}">查看全部 ${icon('next', 15)}</button>
    </div>
    <div class="examples">${m.cases
      .slice(0, Math.min(3, m.examples.length || 3))
      .map(
        (
          p,
        ) => `<button data-act="photo" data-key="${p.id}"><span>${media(p)}</span><b>${e(examples.get(p.id)?.subject || p.title)}</b>
        ${examples.has(p.id) ? `<small>${e(examples.get(p.id).see)}</small>` : ''}</button>`,
      )
      .join('')}</div>
    <div class="key-question"><b>先问自己</b><p>${e(m.check)}</p></div>
    <h3>怎么做</h3><p>${e(m.how)}</p>
    <div class="when"><div><h3>适合</h3><p>${e(m.when)}</p></div><div><h3>慎用</h3><p>${e(m.not_when)}</p></div></div>
 </div>
 <footer class="dialog-foot">${heart(m.id, 'method')}
       ${m.canManage && ['在用', '停用·人工'].includes(m.status) ? `<button type="button" class="subtle" data-act="toggle-method" data-status="${e(m.status)}" data-key="${m.id}">${m.status === '在用' ? '暂停' : '恢复'}</button>` : ''}
       ${m.status === '在用' ? applyAction('methods', m.id, '使用这个方法') : '<span>该方法已暂停使用</span>'}</footer>`,
    'method-detail',
  )
}
async function openDetail(kind, key, replace = false, restored = null, group = null) {
  const seq = ++detailSerial
  const scroll = $('.detail-scroll, .method-body', panel)?.scrollTop || panel.scrollTop
  const stayLarge = replace && expanded()
  const entry = restored || visit(kind, key, replace, scroll, group)
  stack = entry.trail
  if (kind === 'photo') photoPointer = siblings().indexOf(key)
  if (!panel.open) show('<div class="loading" id="panel-name">正在打开…</div>')
  try {
    const data = await api(kind + '/' + encode(key))
    if (seq !== detailSerial || !panel.open) return
    if (kind === 'photo') {
      photoDetail(data)
      if (stayLarge && data.hasImage) expandPhoto()
    } else methodDetail(data)
    const region = $('.detail-scroll, .method-body', panel)
    if (region) region.scrollTop = stack.at(-1).top
    if (panel.scrollHeight > panel.clientHeight) panel.scrollTop = stack.at(-1).top
    document.title = (data.title || data.name) + ' · 图片知识库'
  } catch (err) {
    if (seq === detailSerial && panel.open) {
      show(`<div class="dialog-bar">${backBtn()}<h2 id="panel-name">未能打开${kind === 'photo' ? '图片' : '方法'}</h2>${panelClose}</div>
      <div class="form-pad"><p>${e(err.message)}</p>${err.status === 404 ? '' : '<button type="button" class="btn plain" data-act="retry-detail">重新加载</button>'}</div>`)
    }
  }
}
async function stepPhoto(delta) {
  if (photoPointer < 0 || !panel.open) return
  const index = photoPointer + delta
  const group = stack.at(-1)?.group
  if (!group && index === state.images.length && more && !loading) {
    const seq = detailSerial
    await loadPage(true)
    if (seq !== detailSerial || !panel.open) return
  }
  const id = siblings()[index]
  if (id) return openDetail('photo', id, true, null, group)
}
installViewer((delta) => stepPhoto(delta).catch(report))

async function writeNote(form, remove) {
  let result
  try {
    result = await submitNote(form, remove)
  } catch (err) {
    if (err.status !== 409 || !form.dataset.image || !form.isConnected) throw err
    const current = await api('photo/' + encode(form.dataset.image))
    if (!form.isConnected) return
    editing = current
    editNote(current, null, oldNote(form))
    return
  }
  if (result.duplicate) {
    const current = await api('photo/' + encode(result.id))
    if (!form.isConnected) return
    clearUpload()
    stack = visit('photo', result.id).trail
    photoPointer = siblings().indexOf(current.id)
    editing = current
    document.title = current.title + ' · 图片知识库'
    if (result.addition) return editNote(current, result.addition)
    photoDetail(current)
    return toast('图片已在库中，已打开原记录')
  }
  if (form.isConnected) clearUpload()
  await refresh()
  if (!form.isConnected) return
  if (isGallery()) {
    $('#categories').innerHTML = categories()
    if (form.dataset.edit === 'upload' && state.view === 'home') {
      resetQuery()
      current.order = 'newest'
      await renderBrowser()
    } else await loadPage()
  }
  if (!form.isConnected) return
  await openDetail('photo', result.id, false, null, form.dataset.edit === 'upload' ? null : stack.at(-1)?.group)
  toast(result.removed ? '已删除自己的观察' : form.dataset.edit === 'upload' ? '已收录' : '已保存')
}

async function runAction(btn) {
  const { act, key } = btn.dataset
  if (act === 'close') {
    close()
    return
  }
  if (act.startsWith('role-')) return (await import('./roles.js')).roleAction(btn)
  if (act.startsWith('wire-')) return (await import('./exchange.js')).wireAction(btn)
  if (act.startsWith('start-')) return startAction(btn)
  if (act.startsWith('journey-')) return journey?.action(btn, navigate)
  if (act === 'copy-link') return copy(location.origin + location.pathname + '#' + key, btn)
  if (act === 'pick-saved') {
    selection = selection ? null : { images: [], methods: [] }
    return syncSelection()
  }
  if (act === 'batch') return useStudio(btn, (s) => s.attach(selection))
  if (act === 'learn-saved') {
    const ids = selection.images
    const page = (await api('search', { favorite: ids, limit: 2 })).pictures
    if (selection?.images === ids) return learnMethod(ids.map((id) => page.find((p) => p.id === id)))
    return
  }
  if (selection && btn.closest('#listing') && (act === 'photo' || act === 'method'))
    return toggleSelection(act === 'photo' ? 'images' : 'methods', key)
  if (act === 'new' || act === 'brief')
    return useStudio(btn, (s) => s.start(act === 'brief' ? { topic: current.query } : {}))
  if (act === 'upload') return editNote()
  if (act === 'learn') return learnMethod()
  if (act === 'learn-from') return learnMethod([editing])
  if (act === 'toggle-method') return updateUse(btn)
  if (act === 'edit-note') return editNote(editing)
  if (act === 'cancel-note') return photoDetail(editing)
  if (act === 'remove-observation') return writeNote(btn.form, true)
  if (act === 'prompt') {
    const holder = btn.closest('.local-prompt')
    const data = await api('prompt/' + encode(key))
    if (!holder.isConnected) return
    holder.innerHTML = `<div><b>还原提示词</b><button class="text-link" data-act="copy-prompt">${icon('copy', 15)} 复制</button></div>
      <p>${e(data.prompt)}</p>`
    return
  }
  if (act === 'copy-prompt') return copy(btn.closest('.local-prompt').querySelector('p').textContent, btn)
  if (act === 'reload') return loadPage()
  if (act === 'more') return loadPage(true)
  if (act === 'clear-all') {
    resetQuery()
    renderBrowser()
    return
  }
  if (act === 'clear-query') {
    $('#query').value = ''
    updateQuery('', 0)
    $('#query').focus()
    return
  }
  if (act === 'favorite') {
    toggleFavorite(btn)
    favoritesChanged(btn.dataset.kind)
    return
  }
  if (act === 'photo' || act === 'method')
    return openDetail(act, key, false, null, act === 'photo' ? neighbours(btn) : null)
  if (act === 'retry-detail') {
    const entry = here(),
      target = entry.trail.at(-1)
    if (target) return openDetail(target.kind, target.key, false, entry)
    return
  }
  if (act === 'retry-original') return retryOriginal(editing)
  if (act === 'prev' || act === 'next') return stepPhoto(act === 'prev' ? -1 : 1)
  if (act === 'detail-back') return history.back()
  if (act === 'expand') return expandPhoto(btn)
  if (act === 'collapse') return collapsePhoto()
  if (act === 'scale') return scalePhoto()
  if (act === 'use-image' || act === 'use-method')
    return useStudio(btn, (s) =>
      s.attach({ [act === 'use-image' ? 'images' : 'methods']: [key] }, isGallery() ? current.query : ''),
    )
  if (act === 'tag') {
    return navigate('home', { current: { ...filters, query: key } })
  }
  if (act === 'related') {
    return navigate('home', { current: { ...filters, method: key } })
  }
  if (act === 'way' || act === 'layer') {
    btn.scrollIntoView({ block: 'nearest', inline: 'center' })
    if (act === 'way') current.way = key
    else layer = key
    for (const b of $$('#categories .chip')) b.setAttribute('aria-pressed', String(b === btn))
    return loadPage()
  }
  if (act === 'saved-tab') {
    savedMethods = key === 'method'
    resetQuery()
    renderBrowser()
    return
  }
  if (act === 'layout') {
    layout = key
    persist('layout', layout)
    for (const b of $$('.layout .icon')) b.setAttribute('aria-pressed', String(btn === b))
    arrange()
    return
  }
  if (act === 'shuffle') {
    current.order = 'shuffle'
    current.seed = Math.floor(Math.random() * 2147483646)
    return loadPage()
  }
  if (act === 'filter') return filterPanel()
  if (act === 'reset-filters') {
    close()
    current = { ...filters, query: current.query, way: current.way }
    return loadPage()
  }
  if (act === 'retry-page') return init()
  if (act === 'retry-studio') return location.reload()
  return studio?.planAction(btn, navigate)
}
function navigate(path, options) {
  remember()
  goTo(path, options)
  return route()
}
function report(error) {
  if (error.name !== 'AbortError') toast(error.message || '操作未完成，请重试')
}
document.addEventListener('click', (ev) => {
  const link = ev.target.closest('a')
  if (link && !ev.metaKey && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && ev.button === 0) {
    if (state.view === 'create' && link.matches('.manual-link')) {
      ev.preventDefault()
      try {
        editInput()
      } catch (err) {
        report(err)
      }
      return
    }
    if (
      state.view === 'plans' &&
      link.closest('#scratch, .plan-card') &&
      /^#(plan|journey)\//.test(link.hash)
    ) {
      ev.preventDefault()
      navigate(link.hash.slice(1), { fromPlans: true }).catch(report)
      return
    }
    if (
      ['plan', 'journey'].includes(state.view) &&
      link.hash === '#plans' &&
      link.closest('.plan-toolbar,.journey-toolbar') &&
      here().browse?.fromPlans
    ) {
      ev.preventDefault()
      history.back()
      return
    }
  }
  if (ev.target.closest('.nav [aria-current]')?.dataset.tab === state.view) {
    ev.preventDefault()
    window.scrollTo({ top: 0, behavior: 'instant' })
    main.focus({ preventScroll: true })
    return
  }
  const btn = ev.target.closest('[data-act]')
  if (!btn || btn.disabled || btn.dataset.busy) return
  if (!state.info && btn.dataset.act !== 'retry-page') {
    toast('请等待图库加载')
    return
  }
  ev.preventDefault()
  btn.dataset.busy = '1'
  runAction(btn)
    .catch(report)
    .finally(() => delete btn.dataset.busy)
})
document.addEventListener('submit', async (ev) => {
  const form = ev.target
  ev.preventDefault()
  if (form.dataset.busy) return
  form.dataset.busy = '1'
  const submit = ev.submitter || $('[type=submit]', form)
  if (submit) submit.disabled = true
  try {
    if (form.id === 'start-form') {
      await startSubmit(form)
    } else if (state.view === 'journey' && form.id === 'generate-form') {
      await journey?.submit(form)
    } else if (form.id === 'filters') {
      Object.assign(current, Object.fromEntries(new FormData(form)))
      if (current.order === 'shuffle') current.seed = Math.floor(Math.random() * 2147483646)
      close()
      await loadPage()
    } else if (form.id === 'note-form') {
      await writeNote(form, false)
    } else if (form.id === 'learn-form') {
      await saveMethod(form)
    } else await studio?.planSubmit(form)
  } catch (err) {
    report(err)
  } finally {
    delete form.dataset.busy
    if (submit) submit.disabled = false
  }
})
panel.addEventListener('click', (event) => {
  if (event.target !== panel) return
  const box = panel.getBoundingClientRect()
  if (
    event.clientX < box.left ||
    event.clientX > box.right ||
    event.clientY < box.top ||
    event.clientY > box.bottom
  )
    close()
})
panel.addEventListener('close', () => {
  if (!panel.open) {
    detailSerial++
    if (stack.length) leaveDetails()
    stack = []
    clearUpload()
    refreshSaved().catch(report)
  }
})
document.addEventListener('keydown', (ev) => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ['INPUT', 'TEXTAREA', 'SELECT'].includes(ev.target.tagName))
    return
  if (ev.key === 'Escape' && selection && !panel.open) {
    selection = null
    return syncSelection()
  }
  if (panel.open && expanded() && ['+', '=', '-', '0'].includes(ev.key)) {
    ev.preventDefault()
    if (magnified() !== ['+', '='].includes(ev.key)) scalePhoto()
    return
  }
  if (ev.key === '/' && !panel.open && $('#query') && !$('#query').closest('[hidden]')) {
    ev.preventDefault()
    $('#query').focus()
  } else if (
    panel.open &&
    panel.classList.contains('photo-detail') &&
    !magnified() &&
    ['ArrowLeft', 'ArrowRight'].includes(ev.key)
  ) {
    ev.preventDefault()
    stepPhoto(ev.key === 'ArrowLeft' ? -1 : 1).catch(report)
  }
})
$('.skip').addEventListener('click', (e) => {
  e.preventDefault()
  main.focus()
})
let activePage,
  routing = 0
const titles = {
  create: '开始创作',
  roles: '岗位总览',
  example: '创作示例',
  journey: '创作过程',
  home: '灵感图库',
  methods: '设计方法',
  plans: '创作空间',
  plan: '编辑方案',
  share: '查看方案',
  saved: '我的收藏',
}
async function route(firstPage) {
  const seq = ++routing
  const entry = here()
  const target = entry.trail.at(-1)
  let anchor
  let [view, id, token, direction] = entry.base.split('/')
  if (!Object.hasOwn(titles, view)) view = 'home'
  document.title = titles[view] + ' · 图片知识库'
  // 从详情回到同一页不重建列表，也不打断正在编辑的表单。
  if (activePage !== entry.page) {
    activePage = entry.page
    // 旧弹窗的 close 事件可能晚于新链接，不能借它退出下一页的详情。
    stack = []
    clearTimeout(searchTimer)
    controller?.abort()
    if (panel.open) close()
    resetQuery()
    studio?.leaveWorkspace()
    leaveStart()
    journey?.leave()
    resize.disconnect()
    cancelAnimationFrame(resizeFrame)
    previousWidth = undefined
    state.view = view
    if (isGallery()) resize.observe(main)
    savedDirty = false
    listedFavorites = null
    state.images = []
    selection = null
    syncSelection()
    document.body.dataset.view = view
    $$('.bar [data-tab]').forEach((el) => {
      if (
        el.dataset.tab ===
        (['plan', 'share', 'journey'].includes(view) ? 'plans' : view === 'example' ? 'create' : view)
      )
        el.setAttribute('aria-current', 'page')
      else el.removeAttribute('aria-current')
    })
    if (view === 'create') {
      await startPage(firstPage)
    } else if (view === 'roles') {
      const team = await import('./roles.js')
      if (seq !== routing) return
      await team.rosterPage()
    } else if (view === 'journey' || view === 'example') {
      main.innerHTML = '<div class="loading">正在打开创作过程…</div>'
      try {
        journey = await import('./journey.js')
        if (seq !== routing) return
        anchor = await journey.open(view, id, token, direction)
      } catch (error) {
        if (seq !== routing) return
        main.innerHTML = empty(
          'plan',
          '无法打开创作过程',
          error.message,
          '<a href="#plans" class="btn plain">我的方案</a><a href="#create" class="btn accent">开始创作</a>',
        )
      }
    } else if (isGallery()) {
      const saved = entry.browse
      current = { ...filters, ...saved?.current }
      layer = saved?.layer || ''
      savedMethods = saved?.savedMethods || false
      const initial = view === 'home' && Object.entries(filters).every(([k, v]) => current[k] === v)
      await renderBrowser(saved?.count, initial ? firstPage : null)
    } else {
      if (!studio) main.innerHTML = '<div class="loading">正在打开创作空间…</div>'
      try {
        const editor = await loadStudio()
        if (seq !== routing) return
        await editor.workspace(view, id)
      } catch (error) {
        if (seq !== routing) return
        main.innerHTML = empty(
          'plan',
          '暂时无法打开创作空间',
          error.message,
          '<button class="btn plain" data-act="retry-studio">重新载入</button>',
        )
      }
    }
    if (seq !== routing) return
    if (anchor) anchor.scrollIntoView({ block: 'start', behavior: 'instant' })
    else window.scrollTo({ top: entry.top, behavior: 'instant' })
    remember()
  }
  if (view === 'roles' && id) return (await import('./roles.js')).openDesign(id)
  if (target) return openDetail(target.kind, target.key, false, entry)
  if (panel.open) close()
  if (isGallery() && state.images.length > (entry.browse?.count || 0)) saveBrowse()
}
async function init() {
  try {
    const firstPage = await refresh(true)
    await route(firstPage)
  } catch (err) {
    main.innerHTML = empty(
      'photo',
      '未能打开页面',
      err.message,
      '<button data-act="retry-page" class="btn plain">重新加载</button><a class="text-link" href="#create">返回首页</a>',
    )
  }
}
window.addEventListener('hashchange', () => {
  if (state.info) route().catch(report)
})
window.addEventListener('storage', (event) => {
  for (const kind of ['image', 'method']) {
    if (event.key === 'ic.saved.' + kind || event.key === null) favoritesChanged(kind)
  }
})
init()
