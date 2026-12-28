// 只画本次派工的连接。展示岗位对用户的交付与依据，输入提示和模型内部事件不上屏。
import { $, $$, icon, state, escape as e, media, cut } from './ui.js'
import { productUrl } from './materials.js'

const layers = ['理解需求', '创意', '盲读核对', '元素', '表现', '交付']
const labels = {
  idle: '未启用',
  pending: '待分配',
  queued: '等待中',
  running: '进行中',
  done: '已完成',
  failed: '未完成',
  interrupted: '已暂停',
  stopped: '已停止',
  stopping: '正在停止',
  dropped: '未入选',
}
const post = (id) => state.info.posts.find((p) => p.id === id)
export const position = (id) => post(id)?.name || (id === 'X' ? '信息设计' : '设计')
const last = (values, fn) => values.filter(fn).at(-1)
const word = (name, text) => (text ? `<div class="detail-point"><b>${e(name)}</b><p>${e(text)}</p></div>` : '')
const list = (title, entries) =>
  entries?.length
    ? `<div class="detail-point"><b>${e(title)}</b>
  <ul>${entries.map((x) => `<li>${e(x)}</li>`).join('')}</ul></div>`
    : ''
function cases(rows, shared = '') {
  if (!rows?.length) return ''
  return `<div class="evidence-photos">${rows
    .map((row) => {
      const words = row.matched
        ?.filter((t) => t.length < 20)
        .slice(0, 3)
        .join('、')
      const label = shared
        ? shared
        : row.selected
          ? '你选的参考'
          : words
            ? (row.link === '画面' ? '画面线索 ' : '匹配 ') + words
            : '图库匹配'
      const note = row.excerpt || row.clue
      return `<button type="button" data-act="photo" data-key="${e(row.id)}">${media(row, { decorative: true })}
      <span><em>${e(label)}</em><b>${e(row.title)}</b>${note ? `<small>${e(cut(note, 75))}</small>` : ''}</span></button>`
    })
    .join('')}</div>`
}
function linkedCases(net, methodId) {
  if (!methodId) return ''
  return cases(
    net.sources.filter((row) => row.methods?.includes(methodId)),
    '同一方法的案例',
  )
}

const method = (id, label) => {
  const item = state.named.get(id)
  if (!item) return ''
  return `<button type="button" data-act="method" data-key="${e(id)}" class="used-method">${icon('book', 17)}
    <span>${label ? e(label) + ' · ' : ''}${e(item.name)}</span>${icon('right', 14)}</button>`
}
const methods = (keys = [], used = '') => {
  const rest = keys.filter((k) => k !== used && state.named.has(k))
  return (
    (used ? method(used, '用到的方法') : '') +
    (rest.length
      ? `<details class="considered"><summary>也考虑过 ${rest.length} 个方法 ${icon('down', 14)}</summary>
    <div>${rest.map((id) => method(id)).join('')}</div></details>`
      : '')
  )
}

export function originalPhotos(ids) {
  if (!ids?.length) return ''
  return `<div class="input-photos">${ids.map((id, i) => `<button type="button" data-act="journey-original" data-key="${e(id)}" aria-label="查看第 ${i + 1} 张素材"><img src="${productUrl(id)}" alt="素材 ${i + 1}"></button>`).join('')}</div>`
}

function branch(node, selected) {
  return node.routes.includes(selected) ? selected : node.routes[0] || selected
}
const routeId = (p) => p.no
function build(model) {
  const { job, selected, art } = model
  const net = job.network,
    calls = net.calls
  const assigned = net.assigned?.length ? net.assigned : net.paths
  const all = assigned.map(routeId)
  const paths = new Map(net.paths.map((p) => [p.no, p]))
  const columns = layers.map(() => []),
    edges = []
  const byId = new Map()
  const finished = job.state === 'done'
  const call = (stage, no = 0, code = '') =>
    last(calls, (c) => c.stage === stage && (!no || c.path === no) && (!code || c.post === code))
  const add = (col, id, name, routes, info = {}) => {
    const item = { id, col, name, routes, status: 'pending', ...info }
    columns[col].push(item)
    byId.set(id, item)
    return item
  }
  const link = (from, to, path) => {
    if (byId.has(from) && byId.has(to)) edges.push({ from, to, path })
  }
  const intake = call('资料'),
    read = call('审题')
  add(0, 'intake', '资料整理', all, { status: net.intake ? 'done' : intake?.state, call: intake })
  add(0, 'sources', '检索案例', all, {
    status: net.sources?.length || job.read || read ? 'done' : net.intake ? 'running' : 'pending',
  })
  add(0, 'read', '需求分析', all, { status: job.read ? 'done' : read?.state, call: read })
  const underReview = job.read?.plain
  const team = underReview
    ? [{ id: 'X', name: '信息设计' }]
    : state.info.posts.filter((p) => p.layer === '创意')
  for (const p of team) {
    const routes = assigned.filter((a) => a.post === p.id).map(routeId)
    const no = routes.includes(selected) ? selected : routes[0]
    const work = call(underReview ? '信息' : '创意', no)
    const data = paths.get(no)
    const status = !no
      ? job.read
        ? 'idle'
        : 'pending'
      : data?.idea
        ? 'done'
        : work?.state || (!data ? 'dropped' : 'queued')
    add(1, p.id, p.name, routes, { status, call: no ? work : null })
  }
  for (const a of assigned) {
    const path = paths.get(a.no)
    const decision = last(net.readings, (r) => r.no === a.no)
    const review = call('盲读', a.no),
      fix = call('修改', a.no)
    let name = '独立盲读',
      status = review?.state
    if (path?.passed) {
      name = decision?.revision ? '复核通过' : '核对通过'
      status = 'done'
    } else if (!path) {
      name = '未通过'
      status = 'dropped'
    } else if (fix && (!review || review.pass < 2)) {
      name = '修改画面'
      status = fix.state
    } else if (review?.state === 'done' || path.reader) {
      name = '核对题意'
      status = call('核对')?.state || 'running'
    } else if (review?.pass === 2) {
      name = '再次盲读'
    }
    add(2, 'blind-' + a.no, name, [a.no], { status, call: review })
  }
  if (!assigned.length) add(2, 'check', '独立盲读', all, { status: finished ? 'idle' : 'pending' })
  for (const [col, layer] of [
    [3, '元素'],
    [4, '表现'],
  ]) {
    for (const p of state.info.posts.filter((p) => p.layer === layer)) {
      const routes = net.paths
        .filter((b) => b[layer]?.some((t) => t.post === p.id) || b.idea?.needs.some((t) => t.post === p.id))
        .map(routeId)
      const no = routes.includes(selected) ? selected : routes[0]
      const data = paths.get(no)
      const work = no && call(underReview && p.id === 'E5' ? '信息' : layer, no, p.id)
      const slot = data?.[layer].find((t) => t.post === p.id)?.slot
      const status = !no
        ? net.paths.some((r) => r.idea) || finished
          ? 'idle'
          : 'pending'
        : slot
          ? 'done'
          : work?.state || 'queued'
      add(col, p.id, p.name, routes, { status, call: work })
    }
  }
  const delivered = net.paths.map(routeId)
  add(5, 'rank', '方案优选', delivered, {
    status: net.order.length ? 'done' : finished ? 'idle' : call('优选')?.state,
    call: call('优选'),
  })
  // 成图属于具体方向。切换到另一稿时仍显示真正生成过的方向，不给未出图的稿件标记进行中。
  const pictures = model.record.art.filter((a) => a.source === job.token)
  const work = art || pictures[0]
  if (work || (job.draw && !finished)) {
    const picks = work ? [...new Set(pictures.map((p) => p.number))] : []
    add(5, 'paint', '生成图片', picks, { status: work?.ready ? 'done' : work?.state || 'pending', art: work })
    add(5, 'proof', '成图校对', picks, {
      status: work?.review
        ? 'done'
        : work?.phase === 'reviewing'
          ? 'running'
          : work?.error
            ? 'interrupted'
            : 'pending',
      art: work,
    })
  }
  link('intake', 'sources', model.selected)
  link('sources', 'read', model.selected)
  if (work) {
    link('rank', 'paint', work.number)
    if (work.ready) link('paint', 'proof', work.number)
  }
  for (const a of assigned) {
    const no = a.no,
      id = a.post,
      gate = 'blind-' + no,
      p = paths.get(no)
    link('read', id, no)
    link('sources', id, no)
    link(id, gate, no)
    if (!p) continue
    let before = [gate]
    for (const col of [3, 4]) {
      const layer = columns[col].filter((t) => t.routes.includes(no))
      if (!layer.length) continue
      for (const cur of layer) for (const prev of before) link(prev, cur.id, no)
      before = layer.map((t) => t.id)
    }
    if (p.passed) for (const cur of before) link(cur, 'rank', no)
  }
  for (const node of byId.values()) {
    node.status ||= 'pending'
    if (['stopped', 'failed'].includes(job.state) && ['running', 'queued'].includes(node.status))
      node.status = 'interrupted'
    if (finished && node.col < 5 && node.status === 'pending') node.status = 'idle'
  }
  return { columns, edges, byId, assigned, paths }
}

function detail(model, data, node) {
  const { job, selected } = model
  const art = node.art || model.art
  const net = job.network
  const no = branch(node, selected)
  const choice = data.assigned.find((p) => p.no === no)
  const path = data.paths.get(no)
  const read = job.read
  const q = net.intake
  const role = post(node.id)
  const ideas = path?.idea
  if (node.id === 'intake') {
    const photos = originalPhotos(job.materials?.products)
    return (
      photos +
      word('你的需求', job.topic) +
      word('手头的介绍', job.materials?.intro) +
      (q
        ? list('从照片中认出', q.visible) +
          list('你提供的信息', q.facts) +
          list('仍待确认', q.unknown) +
          word('可先尝试', q.direction)
        : word('这一步', '把已有信息、照片中能看到的细节和暂时不能确认的内容分开。'))
    )
  }
  if (node.id === 'sources') {
    return (
      word('检索线索', q?.search?.join('、') || '整理资料后，会在图库里查找相关案例。') +
      (net.sources.length
        ? word('如何使用', '案例中对应的方法会优先参与选岗。案例里的商品和宣传内容不会当成你的资料。')
        : '') +
      (net.sources.length
        ? cases(net.sources)
        : read
          ? word('匹配结果', '没有直接匹配的案例，仍可从岗位方法中选用。')
          : '') +
      (net.suggested.length
        ? `<div class="detail-point"><b>优先考虑的方法</b><div class="role-methods">${net.suggested.map((id) => method(id)).join('')}</div></div>`
        : '')
    )
  }
  if (node.id === 'read') {
    if (!read) return word('这一步', '确认画面的主体和最重要的一件事，再选择能为这个题目提供不同角度的岗位。')
    return (
      word('要传达什么', read.message) +
      word('给谁看', read.audience) +
      word('场合', read.use) +
      word('难在哪里', read.hard) +
      (read.plain
        ? word('怎么分工', '这道题以信息查找为主，直接交给图形标注和版式岗位。')
        : list(
            '为什么选这些岗位',
            data.assigned.map((p) => position(p.post) + ' · ' + p.why[0]),
          ))
    )
  }
  if (node.id === 'check' || node.col === 2) {
    const records = net.readings.filter((r) => r.no === no)
    return (
      (records
        .map(
          (r) => `<section class="judgement">
        <b>${r.revision ? '修改后' : '初稿'} · ${r.pass ? '通过' : '需要调整'}</b>
        ${records.length > 1 ? word('当时的画面', r['画面']) + word('图上文字', r['图上文字']) : ''}
        ${word('读者理解', r.reader.message)}${word('看到的依据', r.reader.evidence)}${word('核对结果', r.check.why)}
        ${!r.revision && path?.edit ? word('改动', path.edit) : ''}
      </section>`,
        )
        .join('') ||
        (path?.reader ? word('读者理解', path.reader.message) + word('画面依据', path.reader.evidence) : '')) +
      word('如何盲读', '读者只看画面描述和上图文字。核对者再拿原需求比对，检查主题、事实和可读性。')
    )
  }
  if (node.id === 'rank') {
    const rank = net.order.find((r) => r.no === no)
    return rank
      ? word('专业处理', rank.craft) + word('吸引力', rank.interest) + word('与常见做法的差别', rank.difference)
      : word('这一步', '隐藏岗位和方法名称，只看每稿的画面决定，比较完成度、吸引力和区别。')
  }
  if (node.id === 'paint')
    return (
      word(
        '交给生图的内容',
        '按所选方案的主画面、文案、设计决定和画幅制作成图。有商品照片时用它核对产品外观。',
      ) + word('本次调整', art?.note)
    )
  if (node.id === 'proof')
    return art?.review
      ? list('保留的特点', art.review.kept) +
          list('值得复查', art.review.concerns) +
          word('建议', art.review.next)
      : word('这一步', '比对原始素材、制图说明和最终图像，核对包装、文案和构图。')
  if (!node.routes.length) {
    const fit = read?.fit.find((f) => f.post === node.id)
    return (
      word('岗位职责', role?.owns || role?.job || position(node.id)) +
      word(
        '本次分工',
        fit
          ? fit.why
          : node.status === 'idle'
            ? '本次方案没有给这个岗位分配额外任务。'
            : '还没有分配具体任务。',
      )
    )
  }
  if (node.col === 1) {
    const item = ideas?.item
    return (
      word('审题时的判断', choice?.why?.[0]) +
      word('创意切入点', ideas?.truth) +
      word('主画面', ideas?.picture) +
      word('图上文字', ideas?.line) +
      word('方法依据', ideas?.basis) +
      methods(choice?.items, item) +
      list(
        '交给下一个岗位',
        ideas?.needs.map((n) => position(n.post) + ' · ' + n.why),
      ) +
      word('未交付的原因', !path ? net.dropped.find((v) => v.post === node.id)?.reason : '') +
      linkedCases(net, item)
    )
  }
  const step = path?.[role.layer]?.find((a) => a.post === node.id)
  const target = ideas?.needs.find((t) => t.post === node.id)
  return (
    word('需要解决', target?.why || step?.why?.[0]) +
    word('制作决定', step?.slot?.design) +
    word('为什么', step?.slot?.why) +
    word('方法依据', step?.slot?.basis) +
    methods(step?.items, step?.slot?.item) +
    linkedCases(net, step?.slot?.item)
  )
}
function defaultNode(model, data) {
  const list = Array.from(data.byId.values())
  const current =
    list.find((t) => t.status === 'running' && (!t.routes.length || t.routes.includes(model.selected))) ||
    list.find((t) => t.status === 'running')
  if (current) return current
  const active = data.assigned.find((a) => a.no === model.selected)
  if (model.job.state === 'done' && active) return data.byId.get(active.post)
  return list.filter((t) => t.status === 'done').at(-1) || list[0]
}

function status(node) {
  if (node.status === 'done') return icon('check', 12)
  if (node.status === 'dropped' || node.status === 'failed') return icon('close', 12)
  return '<i></i>'
}

// 只串起当前方向已完成的交付。并行岗位在同一层并列，切换方向后重新计算。
function walkthrough(model, data, node) {
  const path = data.columns.flat().filter((t) => t.routes.includes(model.selected) && t.status === 'done')
  const i = path.indexOf(node)
  if (i < 0 || path.length < 2 || model.job.state !== 'done') return ''
  const prev = path[i - 1],
    next = path[i + 1]
  const step = (
    target,
    back,
  ) => `<button class="step-link" type="button" data-act="journey-step" data-key="${e(target.id)}"
     aria-label="${back ? '上一步' : '下一步'}，${e(target.name)}">${back ? icon('left', 15) + '上一步' : e(target.name) + icon('right', 15)}</button>`
  return `<div class="node-walk">
    <button class="text-link" type="button" data-act="journey-map">${icon('grid', 15)}分工图</button>
    <div class="node-pager">
      ${prev ? step(prev, true) : ''}
      <span aria-label="第 ${i + 1} 步，共 ${path.length} 步">${i + 1} / ${path.length}</span>
      ${next ? step(next, false) : `<button class="step-link" type="button" data-act="journey-result">看方案 ${icon('right', 15)}</button>`}
    </div>
  </div>`
}

export function network(model) {
  const data = build(model)
  const selected = data.byId.get(model.focus) || defaultNode(model, data)
  const route = branch(selected, model.selected)
  const detailed = model.all
  const used = new Set(
    Array.from(data.byId.values())
      .filter((t) => t.routes.length && post(t.id))
      .map((t) => t.id),
  ).size
  const count = state.info.posts.length
  const layout = data.columns
    .map((column, i) => {
      let shown = column
      if (!detailed && [1, 3, 4].includes(i)) {
        shown = column.filter((t) => t.routes.length)
      }
      const cards = shown
        .map((t) => {
          const on = !t.routes.length || t.routes.includes(model.selected)
          const disabled = ['idle', 'pending'].includes(t.status) && !t.routes.length && post(t.id)
          return `<button type="button" data-node="${e(t.id)}" data-route="${t.routes.length ? branch(t, model.selected) : ''}" data-act="journey-node" data-key="${e(t.id)}"
        data-status="${t.status}" class="net-post ${on ? 'on-route' : ''} ${disabled ? 'unused' : ''}" aria-pressed="${selected === t}"
        aria-controls="role-detail">
        <span class="net-mark">${status(t)}</span><span>${e(t.name)}</span>${t.routes.length === 1 && [1, 2].includes(i) ? `<small aria-hidden="true">${t.routes[0]}</small>` : ''}
        <span class="sr-only">${labels[t.status] || '等待'}${t.routes.length ? '，方向 ' + t.routes.join('、') : ''}</span></button>`
        })
        .join('')
      return `<div class="net-column" data-layer="${i}">
       <h3>${layers[i]}${[1, 3, 4].includes(i) ? '<small>层</small>' : ''}</h3>
       <div class="net-posts">${cards || `<span class="net-placeholder">${model.job.state === 'done' ? '无需分工' : '待分配'}</span>`}</div>
      </div>`
    })
    .join('')
  const call = selected.call
  const elapsed =
    call?.finished && call.started ? Math.max(1, Math.round((call.finished - call.started) / 1000)) : 0
  const remaining = selected.col === 1 || selected.col === 3 || selected.col === 4
  const explanation = detail(model, data, selected)
  const finished = model.job.state === 'done' && model.job.result?.ideas.length
  const peek = finished && !model.focus && selected.col === 1 && data.paths.get(route)?.idea
  const tour = finished && data.byId.get('intake')?.status === 'done'
  return `<section class="process" aria-labelledby="process-title">
    <div class="process-head"><div><h2 id="process-title">创作过程</h2><p>${used ? '已分配 ' + used + ' 个设计岗位。' : ''}点选岗位看交付和依据。</p></div>
      <div class="process-tools">
      ${tour ? `<button type="button" class="net-switch from-start" data-act="journey-step" data-key="intake">从头看 ${icon('next', 15)}</button>` : ''}
      <button type="button" class="net-switch" aria-pressed="${detailed}" data-act="journey-all">${icon('grid', 15)}${detailed ? '只看已分配' : '全部 ' + count + ' 岗'}</button>
      </div>
    </div>
    <div class="diagram" aria-label="从整理资料到交付的岗位协作图">
      <svg class="net-lines" aria-hidden="true"></svg>${layout}
    </div>
    <div class="node-detail ${peek ? 'role-preview' : ''}" id="role-detail" tabindex="-1" aria-labelledby="role-name">
      <div class="detail-head"><h3 id="role-name">${e(selected.name)}</h3>
        ${route && selected.routes.length && [1, 2, 3, 4, 5].includes(selected.col) ? `<span>方向 ${route}</span>` : ''}
        <span>${e(labels[selected.status] || '等待中')}${elapsed ? ' · ' + elapsed + ' 秒' : ''}</span>
        ${model.focus && model.job.state === 'running' ? '<button type="button" class="text-link" data-act="journey-follow">跟随进度</button>' : ''}
      </div>
      ${
        peek
          ? `<p>${e(peek.truth)}</p>${peek.item ? method(peek.item) : ''}<button type="button" class="text-link" data-act="journey-node" data-key="${e(selected.id)}">看交付依据 ${icon('down', 15)}</button>`
          : `<div class="node-copy">${explanation || (remaining ? '正在等待这一层的制作决定。' : '等待前一步完成。')}</div>${walkthrough(model, data, selected)}`
      }
    </div>
  </section>`
}

let observe
export function disconnect() {
  observe?.disconnect()
  observe = null
}
export function connect(model) {
  disconnect()
  const diagram = $('.diagram')
  if (!diagram) return
  const svg = $('.net-lines', diagram)
  const data = build(model)
  function plot() {
    if (!diagram.isConnected) return
    const bounds = diagram.getBoundingClientRect()
    const vertical = getComputedStyle(diagram).flexDirection === 'column'
    const nodes = new Map($$('[data-node]', diagram).map((el) => [el.dataset.node, el.getBoundingClientRect()]))
    const middle = (a, axis) =>
      axis === 'x' ? a.left - bounds.x + a.width / 2 : a.top - bounds.y + a.height / 2
    const paths = []
    for (const edge of data.edges) {
      const a = nodes.get(edge.from),
        b = nodes.get(edge.to)
      if (!a || !b) continue
      if (data.byId.get(edge.from).col === data.byId.get(edge.to).col) {
        const sameRow = vertical && Math.abs(a.y - b.y) < 4
        const x = sameRow ? a.right - bounds.x : middle(a, 'x')
        const y = sameRow ? middle(a, 'y') : a.bottom - bounds.y
        const xx = sameRow ? b.left - bounds.x : middle(b, 'x')
        const yy = sameRow ? middle(b, 'y') : b.top - bounds.y
        paths.push({
          level: edge.path === model.selected ? 2 : 1,
          d: `M${x} ${y}L${xx} ${yy}`,
          moving: data.byId.get(edge.to).status === 'running',
        })
        continue
      }
      const x = vertical ? middle(a, 'x') : a.right - bounds.x
      const y = vertical ? a.bottom - bounds.y : middle(a, 'y')
      const xx = vertical ? middle(b, 'x') : b.left - bounds.x
      const yy = vertical ? b.top - bounds.y : middle(b, 'y')
      const cx = vertical ? x : (xx + x) / 2,
        cy = vertical ? (yy + y) / 2 : y
      const dx = vertical ? xx : cx,
        dy = vertical ? cy : yy
      const dest = data.byId.get(edge.to)
      const level = edge.path === model.selected ? 2 : 1
      paths.push({
        level,
        d: `M${x} ${y}C${cx} ${cy} ${dx} ${dy} ${xx} ${yy}`,
        moving: dest.status === 'running',
      })
    }
    svg.setAttribute('viewBox', `0 0 ${bounds.width} ${bounds.height}`)
    svg.innerHTML = paths
      .sort((a, b) => a.level - b.level)
      .map(
        (p) => `<path d="${p.d}" class="wire ${p.level === 2 ? 'selected' : ''} ${p.moving ? 'moving' : ''}"/>`,
      )
      .join('')
  }
  plot()
  observe = new ResizeObserver(plot)
  observe.observe(diagram)
  for (const node of $$('.net-posts', diagram)) observe.observe(node)
}
