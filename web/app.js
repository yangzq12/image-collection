import { pickImages } from './picker.js'
import {
  $,
  $$,
  escape as e,
  icon,
  iconBtn,
  panelClose,
  main,
  panel,
  show,
  close,
  state,
  media,
  thumb,
  api,
  copy,
  cut,
  encode,
  refresh,
  saved,
  heart,
  toggleFavorite,
  number,
  read,
  persist,
  toast,
  empty,
  options,
} from './ui.js'
import { workspace, start, attach, planAction, leaveWorkspace, addMethods, planSubmit } from './studio.js'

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
let photoList = [],
  photoPointer = -1
const isMethods = () => state.view === 'methods' || (state.view === 'saved' && savedMethods)
const isGallery = () => ['home', 'methods', 'saved'].includes(state.view)
const visibleFilter = () =>
  [current.source, current.shape, current.method, current.order === 'newest'].filter(Boolean).length
const wayLabel = {
  巧思: '创意巧思',
  讲解: '信息讲解',
  展示: '产品展示',
  感染: '情绪感染',
  证明: '效果证明',
  素材: '素材',
}
const resetQuery = () => {
  current = { ...filters }
  layer = ''
}
const tabs = (names, selected, action) =>
  names
    .map(
      ([key, label]) =>
        `<button data-act="${action}" data-key="${e(key)}" aria-pressed="${selected === key}" class="chip">${e(label)}</button>`,
    )
    .join('')

function layoutControls() {
  return `<div class="layout" aria-label="图片排列">${['natural', 'square'].map((mode, i) => `<button class="icon" data-act="layout" data-key="${mode}" aria-pressed="${layout === mode}" title="${i ? '方形网格' : '瀑布流'}" aria-label="${i ? '方形网格' : '瀑布流'}">${icon(i ? 'grid' : 'columns', 17)}</button>`).join('')}</div>`
}
function heading() {
  const savedTab = state.view === 'saved',
    methods = isMethods()
  return `<section class="explore-head">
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
        placeholder="${methods ? '按需求、方法名称或关键词搜索' : '搜图片、关键词，或描述你的设计需求'}">
      <kbd ${current.query ? 'hidden' : ''}>/</kbd>
      <button class="icon" data-act="clear-query" aria-label="清除搜索" ${current.query ? '' : 'hidden'}>${icon('close', 16)}</button>
    </div>
  </section>
  <div class="toolbar">
    <div id="categories" class="chips">
    ${
      methods
        ? tabs(
            [
              ['', '全部'],
              ['创意', '创意'],
              ['元素', '元素'],
              ['表现', '表现'],
            ],
            layer,
            'layer',
          )
        : tabs([['', '全部'], ...state.info.ways.map((k) => [k, wayLabel[k] || k])], current.way, 'way')
    }
    </div>
    ${
      methods
        ? savedTab
          ? ''
          : `<button class="btn light learn-btn" data-act="learn">${icon('plus', 16)} 提炼方法</button>`
        : `<div class="tools"><button class="subtle shuffle" data-act="shuffle" aria-label="换一批">${icon('shuffle', 17)}<span>换一批</span></button>
      <button class="subtle" data-act="filter" aria-label="筛选图片">${icon('filter', 17)}<span>筛选</span><b id="filter-count" hidden></b></button>
      ${layoutControls()}</div>`
    }
  </div>
  ${!state.info.photos ? '<p class="no-media-alert">当前仅有文字资料。图片复制到本机后会显示在这里。</p>' : ''}
  <div id="summary"></div><div id="listing"><div class="loading">正在查找…</div></div>
  <div class="page-end" id="page-end"></div>`
}
function renderBrowser() {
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
      updateQuery(input.value, 0)
      input.blur()
    }
    if (evt.key === 'Escape') {
      evt.preventDefault()
      input.value = ''
      updateQuery('', 0)
    }
  })
  loadPage()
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
function summary(methods) {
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
  let refs = ''
  if (current.query && !isMethods() && state.view !== 'saved') {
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
  $('#summary').innerHTML = filtersHtml + refs
}
function imageCard(p, index) {
  const label = p.note?.tags || wayLabel[p.way] || p.way
  const ratio = p.width && p.height ? Math.min(1.65, Math.max(0.58, p.height / p.width)) : 1
  return `<article class="photo-card" data-ratio="${ratio}">
   <button class="photo-open" data-act="photo" data-key="${p.id}" aria-label="查看图片，${e(p.title)}">
     <span class="frame" style="--ratio:${ratio}">${media(p, { eager: index < 10 })}
       <span class="image-label">${e(label)}</span>
     </span>
     <span class="caption" title="${e(p.title)}">${e(p.title)}</span>
   </button>
   ${heart(p.id)}
   <button class="use-image" data-act="use-image" data-key="${p.id}" title="用作参考" aria-label="用作参考，${e(p.title)}">${icon('plus', 15)} 加入方案</button>
 </article>`
}
function methodCard(m) {
  return `<article class="method-card">
   <button data-act="method" data-key="${m.id}">
      <span class="method-cover">${media(m.cover)}<span class="cover-count">${icon('photo', 15)} ${m.count} 张案例</span></span>
      <span class="method-description">
       <small>${e(m.layer)} · ${e(m.post)}${m.status === '在用' ? '' : ' · 暂停使用'}</small>
       <b>${e(m.name)}</b><span>${e(m.why)}</span>
      </span>
   </button>
   ${heart(m.id, 'method')}
 </article>`
}
function arrange() {
  const wall = $('#wall')
  if (!wall) return
  wall.classList.toggle('square', layout === 'square')
  const style = getComputedStyle(wall)
  const n = +style.getPropertyValue('--columns')
  const w = (wall.clientWidth - (n - 1) * parseFloat(style.columnGap)) / n
  const footer = parseFloat(style.getPropertyValue('--card-rest'))
  for (const card of wall.children) {
    const r = layout === 'square' ? 1 : +card.dataset.ratio
    card.style.gridRowEnd = 'span ' + Math.ceil((w * r + footer) / 4)
  }
}
const resize = new ResizeObserver(() => arrange())
resize.observe(main)
async function loadPage(append = false) {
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
    const [page, related] = await Promise.all([
      methods
        ? api(
            'methods',
            { query: current.query, layer, ...(bookmarks ? { favorite: saved('method') } : {}) },
            signal,
          )
        : api(
            'search',
            { ...current, offset, limit: 36, ...(bookmarks ? { favorite: saved('image') } : {}) },
            signal,
          ),
      current.query && !methods && !bookmarks && !append
        ? api('methods', { query: current.query }, signal)
        : null,
    ])
    if (signal.aborted) return
    more = !!page.more
    let total = methods ? page.methods.length : page.total
    $('#count').textContent = number(total) + (methods ? ' 种方法' : ' 张图片')
    if (!append) summary(related?.methods || [])
    if (!total) {
      state.images = []
      const none = bookmarks && !saved(methods ? 'method' : 'image').length
      listing.innerHTML = empty(
        none ? 'heart' : 'search',
        none ? '还没有收藏' + (methods ? '的方法' : '的图片') : '没有匹配的结果',
        none ? '点击爱心，把喜欢的内容保存在当前浏览器。' : '试试更短的关键词，或清除筛选条件。',
        none
          ? `<a href="#${methods ? 'methods' : 'home'}" class="btn plain">去看看</a>`
          : '<button class="btn plain" data-act="clear-all">清除条件</button>',
      )
    } else if (methods) {
      listing.innerHTML = `<div class="method-grid">${page.methods.map(methodCard).join('')}</div>`
    } else {
      if (!append) {
        state.images = []
        listing.innerHTML = '<section id="wall" aria-label="图片列表"></section>'
      }
      state.images.push(...page.pictures)
      $('#wall').insertAdjacentHTML('beforeend', page.pictures.map((p, i) => imageCard(p, offset + i)).join(''))
      arrange()
    }
    end.innerHTML = more
      ? `<button class="btn plain" data-act="more">加载更多 ${icon('down', 16)}</button>`
      : total > 12
        ? '已经到底了'
        : ''
  } catch (err) {
    if (signal.aborted) return
    if (append) {
      end.innerHTML = '<button class="btn plain" data-act="more">重试</button>'
      toast(err.message)
    } else
      listing.innerHTML = empty(
        'search',
        '暂时无法加载',
        err.message,
        '<button class="btn plain" data-act="reload">重试</button>',
      )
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
    <label>关联方法<select name="method">${options([['', '全部方法'], ...state.info.methods.map((r) => [r.id, r.name])], current.method)}</select></label>
    <label>排列方式<select name="order">${options(
      [
        ['featured', '精选优先'],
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
    <span class="layer-icon">${icon('book', 17)}</span><span><b>${e(m.name)}</b><small>${e(m.why)}</small></span>${icon('right', 17)}</button>`
}
function sourceLink(kind, key) {
  const route = kind + '/' + encode(key)
  return `<div class="source-id"><span>${e(key)}</span>
    <button type="button" class="text-link" data-act="copy-link" data-key="${e(route)}">${icon('link', 15)} 复制链接</button></div>`
}
function photoDetail(p) {
  const r = p.record,
    n = p.note
  editing = p
  const tags = [...(r.tags || []), ...(n?.tags || '').split(/[\s,，、]+/)].filter(Boolean)
  const pageNav = photoPointer >= 0 && photoList.length > 1
  const frame = `<div class="detail-image">
   <button class="photo-main" data-act="expand" ${p.hasImage ? 'aria-label="放大图片"' : 'disabled'}>${media(p, { full: true, eager: true })}</button>
   ${pageNav ? `<div class="image-arrows">${iconBtn('left', '上一张', 'prev', photoPointer === 0 ? 'disabled' : '')}<span>${photoPointer + 1} / ${photoList.length}</span>${iconBtn('right', '下一张', 'next', photoPointer === photoList.length - 1 ? 'disabled' : '')}</div>` : ''}
   ${p.hasImage ? `<div class="zoom-action">${iconBtn('expand', '查看大图', 'expand')}</div>` : ''}
 </div>`
  const primary = `<button class="btn accent" data-act="use-image" data-key="${p.id}">${icon('plus')} 加入方案</button>`
  show(
    `${frame}
 <section class="detail-side">
  <div class="detail-top">${backBtn()}<div class="tiny-tags"><span>${e(wayLabel[p.way] || p.way)}</span><span>${e(state.info.sources[p.source] || p.source)}</span></div>${panelClose}</div>
  <div class="detail-scroll">
   <h2 id="panel-name">${e(p.title)}</h2>
   ${r.core && p.title !== r.core.replace(/。$/, '') ? `<p class="lead">${e(r.core)}</p>` : ''}
   ${n?.insight ? `<h3>观察笔记</h3><p>${e(n.insight)}</p>` : ''}
   ${r.idea ? `<h3>画面解析</h3><p>${e(r.idea)}</p>` : ''}
   ${r.purpose ? `<h3>表达目的</h3><p>${e(r.purpose)}</p>` : ''}
   ${tags.length ? `<div class="tiny-tags detail-tags">${tags.map((t) => `<span>${e(t)}</span>`).join('')}</div>` : ''}
   ${p.methods.length ? `<h3>关联方法</h3>${p.methods.map(methodLink).join('')}` : ''}
   ${
     r.keys?.length
       ? `<details class="evidence"><summary>画面细节与依据 · ${r.keys.length} 处 ${icon('down', 16)}</summary>
     ${r.keys.map((k) => `<div><b>${e(k.see)}</b><p>${e(k.why)}</p></div>`).join('')}
     ${r.unsure ? `<p>尚待确认&emsp;${e(r.unsure)}</p>` : ''}
   </details>`
       : ''
   }
   ${p.hasPrompt ? `<div class="local-prompt"><button class="text-link" data-act="prompt" data-key="${e(p.id)}">查看还原提示词 ${icon('down', 16)}</button></div>` : ''}
   ${p.similar.length ? `<h3>相关图片</h3>${inlinePics(p.similar)}` : ''}
   ${sourceLink('photo', p.id)}
  </div>
  <footer class="dialog-foot">${heart(p.id)}<button class="subtle" data-act="edit-note">${icon('edit', 16)} 编辑笔记</button>${primary}</footer>
 </section>`,
    'photo-detail',
  )
}
function learnMethod() {
  return pickImages({
    title: '选两张不同主体的图片',
    limit: 2,
    onFinish: async (ids) => {
      const picker = $('#picker')
      const response = await api('search', { favorite: ids, limit: 2 })
      if (!picker?.isConnected) return
      const photos = ids.map((id) => response.pictures.find((p) => p.id === id))
      if (photos.some((p) => !p)) throw new Error('图片不存在，请重新选择')
      const example = (p, i) => `<div class="learning-example" data-pic="${e(p.id)}">
       <div class="learning-image">${media(p, { full: true, eager: true })}</div>
       <div>
         <label>主体 ${i + 1}<input required name="subject" maxlength="50" placeholder="例如，热咖啡"></label>
         <label>想表达什么<textarea required name="say" rows="2" maxlength="160">${e(cut(p.title, 155))}</textarea></label>
         <label>画面证据<textarea required name="see" rows="3" maxlength="240" placeholder="写下图中能直接看到的细节"></textarea></label>
       </div></div>`
      show(
        `<div class="dialog-bar"><h2 id="panel-name">提炼设计方法</h2>${panelClose}</div>
    <form id="learn-form" class="form-pad">
      <p class="muted">对照两张图，找出换一个主体仍然成立的做法。可点击图片打开大图。</p>
      ${photos.map(example).join('')}
      <div class="form-row"><label>方法名称<input maxlength="40" name="name" required placeholder="用一句话说明做法"></label>
      <label>负责环节<select name="post" required>${options([['', '选择环节'], ...state.info.posts.map((p) => [p.id, p.layer + ' · ' + p.name])], '')}</select></label></div>
      <label>为什么有效<textarea name="why" rows="2" maxlength="220" required placeholder="这个做法能让观众明白什么？"></textarea></label>
      <label>使用前先问<input required maxlength="160" name="check" placeholder="写一个可以回答是或否的问题"></label>
      <label>怎么做<textarea name="how" rows="3" maxlength="350" required placeholder="换成另一个主题也能执行的步骤"></textarea></label>
      <div class="form-row"><label>适合<textarea name="when" required maxlength="120" rows="2"></textarea></label>
      <label>慎用<textarea name="not_when" required maxlength="120" rows="2"></textarea></label></div>
      <label>检索词<input name="terms" required maxlength="160" placeholder="用逗号分开，最多 12 个"></label>
      <label class="pref"><input type="checkbox" name="confirmed" required>
        我已核对两张图的依据，同意在站内使用此方法。方法和例证文字可用于智能体及经确认的付费写作。</label>
      <footer class="dialog-foot"><button type="button" class="btn plain" data-act="close">取消</button>
        <button class="btn accent" type="submit">收录方法</button></footer>
    </form>`,
        'method-detail',
      )
      for (const [i, el] of $$('.learning-image').entries()) {
        if (photos[i].hasImage) {
          const a = document.createElement('a')
          a.href = thumb(photos[i], true)
          a.target = '_blank'
          a.rel = 'noopener'
          a.append(el.firstElementChild)
          el.append(a)
        }
      }
    },
  })
}

async function saveMethod(form) {
  const data = new FormData(form)
  const examples = $$('.learning-example', form).map((el) => ({
    pic: el.dataset.pic,
    ...Object.fromEntries($$('[name]', el).map((field) => [field.name, field.value])),
  }))
  const body = Object.fromEntries(
    ['post', 'name', 'why', 'check', 'how', 'when', 'not_when', 'terms'].map((k) => [k, data.get(k)]),
  )
  const item = await api('learn', { ...body, examples, confirmed: data.has('confirmed') })
  await refresh()
  if (!form.isConnected) return
  resetQuery()
  renderBrowser()
  stack = []
  await openDetail('method', item.id)
  toast('已收录，可从来源图或方法库打开')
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
    `<div class="dialog-bar">${backBtn()}<span class="kicker">${e(m.layer)} / ${e(m.post)}</span>${panelClose}</div>
 <div class="method-body">
    <h2 id="panel-name">${e(m.name)}</h2>
    <p class="lead">${e(m.why)}</p>
    <div class="key-question"><b>先问自己</b><p>${e(m.check)}</p></div>
    <h3>怎么做</h3><p>${e(m.how)}</p>
    <div class="when"><div><h3>适合</h3><p>${e(m.when)}</p></div><div><h3>慎用</h3><p>${e(m.not_when)}</p></div></div>
    <div class="case-heading"><h3>图片案例 · ${m.count}</h3>
        <button class="text-link" data-act="related" data-key="${m.id}">查看全部 ${icon('next', 15)}</button>
    </div>
    <div class="examples">${m.cases
      .slice(0, 3)
      .map(
        (p) => `<button data-act="photo" data-key="${p.id}"><span>${media(p)}</span><b>${e(p.title)}</b>
        ${examples.has(p.id) ? `<small>${e(examples.get(p.id).see)}</small>` : ''}</button>`,
      )
      .join('')}</div>
    ${sourceLink('method', m.id)}
 </div>
 <footer class="dialog-foot">${heart(m.id, 'method')}
       ${m.local && ['在用', '停用·人工'].includes(m.status) ? `<button type="button" class="subtle" data-act="toggle-method" data-status="${e(m.status)}" data-key="${m.id}">${m.status === '在用' ? '暂停' : '恢复'}</button>` : ''}
       ${m.status === '在用' ? `<button class="btn accent" data-act="use-method" data-key="${m.id}">${icon('plus')} 使用这个方法</button>` : '<span>该方法已暂停使用</span>'}</footer>`,
    'method-detail',
  )
}
async function openDetail(kind, key, replace = false) {
  const seq = ++detailSerial
  if (!panel.open) stack = []
  if (replace) stack.pop()
  stack.push({ kind, key })
  if (kind === 'photo') {
    photoList = state.images.map((p) => p.id)
    photoPointer = photoList.indexOf(key)
  }
  if (!panel.open) show('<div class="loading" id="panel-name">正在打开…</div>')
  try {
    const data = await api(kind + '/' + encode(key))
    if (seq !== detailSerial || !panel.open) return
    if (kind === 'photo') photoDetail(data)
    else methodDetail(data)
  } catch (err) {
    if (seq === detailSerial) {
      stack.pop()
      if (!stack.length) close()
      toast(err.message)
    }
  }
}
function stepPhoto(delta) {
  const id = photoList[photoPointer + delta]
  if (id) return openDetail('photo', id, true)
}
function tagFields(p) {
  const note = p?.note || {}
  return `<label>标题<input name="title" required maxlength="120" value="${e(p?.title)}" placeholder="给图片起个名字"></label>
    <div class="form-row"><label>分类<select name="way">${options(
      state.info.ways.map((w) => [w, wayLabel[w]]),
      p?.way || '素材',
    )}</select></label>
    <label>标签<input name="tags" maxlength="200" value="${e(note.tags)}" placeholder="逗号分隔"></label></div>
    <label>观察笔记<textarea name="insight" maxlength="1500" rows="3" placeholder="画面里最有效的细节是什么？">${e(note.insight)}</textarea></label>
    <div><span class="label">关联方法</span>
    ${
      p?.methods
        ?.filter((m) => !note.methods?.includes(m.id))
        .map((m) => `<span class="fixed-link">${e(m.name)}</span>`)
        .join('') || ''
    }
    ${addMethods(note.methods || [], p?.methods?.map((m) => m.id).filter((k) => !note.methods?.includes(k)) || [])}</div>`
}
let pendingFile = null,
  previewUrl = null
function clearUpload() {
  if (previewUrl) URL.revokeObjectURL(previewUrl)
  previewUrl = null
  pendingFile = null
}
function filePreview(file) {
  if (!file) return
  if (file.size > 16 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    toast('请使用 16 MB 以内的 JPG、PNG 或 WebP 图片')
    return
  }
  clearUpload()
  pendingFile = file
  previewUrl = URL.createObjectURL(file)
  $('#dropzone .drop-inner').innerHTML =
    `<img alt="上传预览" src="${previewUrl}"><span>${e(file.name)} · 点击更换</span>`
  const title = $('#note-form [name=title]')
  if (!title.value.trim()) title.value = file.name.replace(/\.[^.]+$/, '').slice(0, 120)
}
function editNote(p = null) {
  editing = p
  clearUpload()
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${p ? '编辑笔记' : '上传图片'}</h2>${panelClose}</div>
 <form id="note-form" class="form-pad">
    ${
      p
        ? ''
        : `<label id="dropzone">
       <input type="file" id="upload-file" accept="image/jpeg,image/png,image/webp">
       <span class="drop-inner">${icon('upload', 23)}<b>点击或拖入图片</b><span>JPG、PNG、WebP · 单张 16 MB 以内</span></span>
    </label>`
    }
    ${tagFields(p)}
    <p class="muted">${p ? '笔记供站内成员查看，原始观察会保留。' : '图片仅保存在本机，不会上传到模型或 GitHub。'}</p>
    <div class="dialog-foot"><button type="button" class="btn plain" data-act="close">取消</button><button class="btn accent" type="submit">${p ? '保存笔记' : '添加到图库'}</button></div>
 </form>`,
    'note-dialog',
  )
  if (!p) {
    $('#upload-file').addEventListener('change', (ev) => filePreview(ev.target.files[0]))
    const drop = $('#dropzone')
    drop.ondragover = (ev) => {
      ev.preventDefault()
      drop.classList.add('drag')
    }
    drop.ondragleave = () => drop.classList.remove('drag')
    drop.ondrop = (ev) => {
      ev.preventDefault()
      drop.classList.remove('drag')
      filePreview(ev.dataTransfer.files[0])
    }
  }
}
async function writeNote(form) {
  const fields = new FormData(form)
  const note = { ...Object.fromEntries(fields), methods: fields.getAll('methods').filter(Boolean) }
  let result
  if (editing) {
    result = await api('note', { ...note, id: editing.id, revision: editing.note?.revision || 0 })
  } else {
    if (!pendingFile) throw new Error('请先选择一张图片')
    const photo = new FormData()
    photo.set('note', JSON.stringify(note))
    photo.set('image', pendingFile)
    result = await api('upload', photo)
  }
  clearUpload()
  await refresh()
  if (isGallery()) {
    if (!editing && state.view === 'home') {
      resetQuery()
      current.order = 'newest'
      renderBrowser()
    } else loadPage()
  }
  stack = []
  await openDetail('photo', result.id)
  toast(result.duplicate ? '图片已在库中，已打开原记录' : result.revision > 1 ? '已保存笔记' : '已收录')
}

async function runAction(btn) {
  const { act, key } = btn.dataset
  if (act === 'close') {
    close()
    return
  }
  if (act === 'copy-link') return copy(location.origin + location.pathname + '#' + key)
  if (act === 'new') return start()
  if (act === 'brief') return start({ topic: current.query })
  if (act === 'upload') return editNote()
  if (act === 'learn') return learnMethod()
  if (act === 'toggle-method') return updateUse(btn)
  if (act === 'edit-note') return editNote(editing)
  if (act === 'prompt') {
    const holder = btn.closest('.local-prompt')
    const data = await api('prompt/' + encode(key))
    if (!holder.isConnected) return
    holder.innerHTML = `<div><b>还原提示词</b><button class="text-link" data-act="copy-prompt">${icon('copy', 15)} 复制</button></div>
      <p>${e(data.prompt)}</p>`
    return
  }
  if (act === 'copy-prompt') return copy(btn.closest('.local-prompt').querySelector('p').textContent)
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
    if (state.view === 'saved') loadPage()
    return
  }
  if (act === 'photo' || act === 'method') return openDetail(act, key)
  if (act === 'prev' || act === 'next') return stepPhoto(act === 'prev' ? -1 : 1)
  if (act === 'detail-back') {
    stack.pop()
    const previous = stack.pop()
    return previous ? openDetail(previous.kind, previous.key) : close()
  }
  if (act === 'expand') {
    show(
      `<div class="zoom-top"><span id="panel-name">${e(editing.title)}</span>${iconBtn('close', '返回详情', 'collapse')}</div>
      <button data-act="collapse" class="zoom-full"><img src="${thumb(editing, true)}" alt="${e(editing.title)}"></button>`,
      'large-image',
    )
    return
  }
  if (act === 'collapse') return photoDetail(editing)
  if (act === 'use-image' || act === 'use-method')
    return attach(act === 'use-image' ? 'images' : 'methods', key)
  if (act === 'related') {
    close()
    resetQuery()
    current.method = key
    if (state.view !== 'home') {
      keepQuery = true
      location.hash = 'home'
    } else {
      renderBrowser()
      window.scrollTo(0, 0)
    }
    return
  }
  if (act === 'way' || act === 'layer') {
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
  return planAction(btn)
}
function report(error) {
  if (error.name !== 'AbortError') toast(error.message || '操作未完成，请重试')
}
document.addEventListener('click', (ev) => {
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
  const submit = $('[type=submit]', form)
  if (submit) submit.disabled = true
  try {
    if (form.id === 'filters') {
      Object.assign(current, Object.fromEntries(new FormData(form)))
      if (current.order === 'shuffle') current.seed = Math.floor(Math.random() * 2147483646)
      close()
      await loadPage()
    } else if (form.id === 'note-form') {
      await writeNote(form)
    } else if (form.id === 'learn-form') {
      await saveMethod(form)
    } else await planSubmit(form)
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
panel.addEventListener('cancel', (event) => {
  if (panel.classList.contains('large-image')) {
    event.preventDefault()
    photoDetail(editing)
  }
})
panel.addEventListener('close', () => {
  if (!panel.open) {
    detailSerial++
    stack = []
    clearUpload()
  }
})
document.addEventListener('keydown', (ev) => {
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ['INPUT', 'TEXTAREA', 'SELECT'].includes(ev.target.tagName))
    return
  if (ev.key === '/' && !panel.open && $('#query')) {
    ev.preventDefault()
    $('#query').focus()
  } else if (
    panel.open &&
    panel.classList.contains('photo-detail') &&
    ['ArrowLeft', 'ArrowRight'].includes(ev.key)
  ) {
    ev.preventDefault()
    stepPhoto(ev.key === 'ArrowLeft' ? -1 : 1).catch(report)
  }
})
document.addEventListener(
  'error',
  (event) => {
    const img = event.target
    if (img.tagName === 'IMG' && !img.src.startsWith('blob:')) {
      const fallback = document.createElement('span')
      fallback.className = 'no-photo'
      fallback.textContent = '暂无图片'
      img.replaceWith(fallback)
    }
  },
  true,
)
$('.skip').addEventListener('click', (e) => {
  e.preventDefault()
  main.focus()
})
let keepQuery = false
async function route() {
  clearTimeout(searchTimer)
  controller?.abort()
  if (panel.open) close()
  const raw = location.hash.slice(1)
  let [view, id] = raw.split('/')
  const detail = /^(photo|method)\/([A-Za-z0-9-]+(?:\/[a-f0-9]{8,64})?)$/.exec(raw)
  if (detail) {
    view = detail[1] === 'photo' ? 'home' : 'methods'
    history.replaceState(null, '', '#' + view)
  }
  if (!['home', 'methods', 'saved', 'plans', 'plan', 'share'].includes(view)) view = 'home'
  if (!keepQuery && state.view !== view) resetQuery()
  keepQuery = false
  leaveWorkspace()
  state.view = view
  state.images = []
  $$('.bar [data-tab]').forEach((el) => {
    if (el.dataset.tab === (['plan', 'share'].includes(view) ? 'plans' : view))
      el.setAttribute('aria-current', 'page')
    else el.removeAttribute('aria-current')
  })
  document.title =
    {
      home: '灵感图库',
      methods: '设计方法',
      plans: '创作空间',
      plan: '编辑方案',
      share: '查看方案',
      saved: '我的收藏',
    }[view] + ' · 图片知识库'
  if (isGallery()) {
    renderBrowser()
    if (detail) await openDetail(detail[1], detail[2])
  } else await workspace(view, id)
  window.scrollTo({ top: 0, behavior: 'instant' })
}
async function init() {
  try {
    await refresh()
    await route()
  } catch (err) {
    main.innerHTML = empty(
      'photo',
      '未能打开页面',
      err.message,
      '<button data-act="retry-page" class="btn plain">重新加载</button><a class="text-link" href="#home">返回首页</a>',
    )
  }
}
window.addEventListener('hashchange', () => {
  if (state.info) route().catch(report)
})
window.addEventListener('storage', (event) => {
  if (event.key?.startsWith('ic.saved.') && isGallery()) loadPage()
})
init()
