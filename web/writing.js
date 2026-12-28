// 用户确认使用服务器上的 Codex。保存、检索、预览和回看不发送生成请求。
import { escape as e, panelClose, show, state, read, persist, options, icon, api, unique, cut } from './ui.js'
import { entry, displayTopic } from './drafts.js'

const normalized = (value) => (value || '').trim().replace(/\s+/g, ' ')
const sameList = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || [])
export const active = (job) => ['running', 'queued', 'stopping'].includes(job?.state)
export const working = (p) => active(p) || active({ state: p.painting })
export const labels = {
  done: '已交稿',
  failed: '未完成',
  queued: '排队中',
  running: '创作中',
  stopped: '已停止',
  stopping: '正在停止',
}
const taskLabels = {
  资料: '整理资料',
  审题: '理解需求',
  创意: '提出思路',
  信息: '整理信息',
  盲读: '独立盲读',
  核对: '核对表达',
  修改: '修正误读',
  元素: '设计元素',
  表现: '设计版式',
  优选: '比较方案',
  统稿: '编写生图提示词',
}
export function projectFacts(p) {
  const count = (key) => (Array.isArray(p[key]) ? p[key].length : p[key])
  const works = [p.directions && p.directions + ' 个方向', p.finishedImages && p.finishedImages + ' 张成图']
  const inputs = [
    count('images') && count('images') + ' 张参考',
    count('methods') && count('methods') + ' 种方法',
  ]
  return (
    works.filter(Boolean).join(' · ') ||
    inputs.filter(Boolean).join(' · ') ||
    (p.products?.length || p.product ? '已附照片' : p.ratio ? '画幅 ' + p.ratio : '文字方案')
  )
}
export function projectStatus(p, home = false) {
  if (active(p)) {
    const phase = (p.state === 'running' && taskLabels[p.phase]) || labels[p.state]
    return home ? phase + ' · 看进度' : phase
  }
  if (active({ state: p.painting })) {
    const phase =
      p.painting === 'queued'
        ? '生图排队中'
        : p.painting === 'stopping'
          ? '正在停止'
          : p.paintPhase === 'reviewing'
            ? '校对成图'
            : '生图中'
    return home ? phase + ' · 看进度' : phase
  }
  if (p.painted && p.painting === 'failed') return '生图未完成'
  if (p.painted && p.painting === 'stopped') return '已停止生图'
  if (p.painted && p.art) return home ? '查看成图' : '已出图'
  if (home) return p.state === 'done' ? '查看创作过程' : p.state ? '继续任务' : '继续编辑'
  return labels[p.state] || (p.picture ? '已写画面' : '待完善')
}

// 页面上有任务时才按编号更新，不重排列表或重建表单和键盘焦点。
export function followProgress(projects, region, home = false) {
  const pending = new Map(projects.filter(working).map((p) => [p.id, p]))
  if (!pending.size) return
  const owner = new AbortController()
  let timer
  const schedule = (ms = 2800) => {
    if (pending.size && !owner.signal.aborted && region.isConnected)
      timer = setTimeout(readProgress, document.hidden ? 10000 : ms)
  }
  async function readProgress() {
    if (!region.isConnected || owner.signal.aborted) return
    try {
      const result = await api('progress', { ids: [...pending.keys()] }, owner.signal)
      if (owner.signal.aborted || !region.isConnected) return
      for (const [id, p] of pending) {
        const row = result.projects.find((item) => item.id === id)
        if (!row || row.revision !== p.revision) {
          pending.delete(id)
          continue
        }
        const label = region.querySelector(`[data-progress="${id}"]`)
        const next = projectStatus(row, home)
        if (label && label.textContent !== next) label.textContent = next
        const cover = region.querySelector(`[data-progress-cover="${id}"]`)
        if (cover && row.art && row.art !== p.art) {
          const image = document.createElement('img')
          image.src = '/api/art/' + row.art
          image.alt = ''
          cover.replaceChildren(image)
        }
        Object.assign(p, row)
        const facts = region.querySelector(`[data-project-facts="${id}"]`)
        if (facts) facts.textContent = projectFacts(p)
        if (!working(row)) pending.delete(id)
      }
      schedule()
    } catch {
      schedule(6200)
    }
  }
  schedule(1800)
  return () => {
    clearTimeout(timer)
    owner.abort()
  }
}
export function sameBrief(draft, job) {
  if (typeof job?.matches === 'boolean') return job.matches
  const materials = job?.materials || job
  return (
    !!job &&
    normalized(draft.topic) === normalized(job.topic) &&
    draft.ratio === (job.ratio || '') &&
    sameList(draft.methods, job.focus) &&
    (draft.intro || '') === (materials.intro || '') &&
    sameList(draft.products, materials.products) &&
    sameList(draft.images, materials.images)
  )
}

export function preference(form) {
  if (form?.elements.adapt) persist('adapt', form.elements.adapt.checked)
  const counts = { steady: 0, fresh: 0 }
  if (!read('adapt', true)) return counts
  for (const value of Object.values(read('choices', {}))) {
    if (value === '稳') counts.steady++
    if (value === '奇') counts.fresh++
  }
  return counts
}

export function rememberChoice(token, choice) {
  const pref = read('choices', {})
  if (choice.preference) pref[token] = choice.preference
  else delete pref[token]
  persist('choices', pref)
}

export const quantities = (current = '2') =>
  options(
    [
      ['1', '1 个方向'],
      ['2', '2 个方向'],
      ['3', '3 个方向'],
    ],
    current,
  )
export const generationNotice = '生成时将需求、介绍、素材照片与相关方法交给 Codex，使用本站的 ChatGPT 额度。'
export const noClient = '本站暂未连接 Codex。你可以先整理资料、保存方案或浏览案例。'

export function requestRun(form, record) {
  const data = new FormData(form)
  if (!form.dataset.token) form.dataset.token = unique()
  const basedOn = form.dataset.source
  const extra = basedOn
    ? {
        basedOn,
        number: Number(form.dataset.number),
        adjustment: data.get('adjustment').trim(),
      }
    : {}
  return api('generate', {
    ...entry(record),
    confirmed: true,
    token: form.dataset.token,
    n: Number(data.get('n')),
    draw: data.has('draw'),
    profile: preference(form),
    previous: record.runs[0]?.token,
    ...extra,
  })
}

export function confirmCreation(draft, retry, again) {
  const ready = state.info.codex
  const context = [
    draft.ratio,
    draft.products?.length ? draft.products.length + ' 张素材' : '',
    draft.intro ? '已附介绍' : '',
    ...(draft.methods || []).map((id) => state.named.get(id)?.name || id),
  ].filter(Boolean)
  const ask = !retry && Object.keys(read('choices', {})).length > 0
  const heading = !ready ? 'Codex 暂不可用' : retry ? '继续生成' : again ? '换个思路' : '生成图片思路'
  const note = retry ? '从上次停止的步骤继续。' : again ? '沿用现有资料，原稿会保留。' : '将保存当前方案。'
  const title = again ? displayTopic(draft.topic, again.job.network.intake?.subject) : draft.topic
  const feedback =
    again && ready
      ? `<label>想保留或改变什么？<span class="muted">（选填）</span>
    <textarea name="adjustment" rows="3" maxlength="400" placeholder="比如，保留主角，换个轻松的场景，不用口号">${e(again.job.materials.iteration?.adjustment || '')}</textarea>
    <small>留空也会尝试新画面。要改价格、日期等信息，请先编辑方案里的介绍。</small></label>`
      : ''
  const source = again ? `data-source="${e(again.job.token)}" data-number="${again.number}"` : ''
  show(`<div class="dialog-bar"><h2 id="panel-name">${heading}</h2>${panelClose}</div>
    <form id="generate-form" class="form-pad" ${source}>
      <div class="writing-topic"><p>${e(cut(title, again ? 85 : 800))}</p>${context.length ? `<small>${e(context.join(' · '))}</small>` : ''}
      ${again ? `<small>参考方向 ${again.number} · ${e(cut(again.picture, 72))}</small>` : ''}</div>
      ${feedback}
      ${
        ready
          ? `<p class="prose">${note}${again ? '本轮要求和相关资料将交给 Codex，使用本站的 ChatGPT 额度。' : generationNotice + '图库参考仅使用文字观察。'}</p>
        ${
          retry
            ? retry.draw
              ? '<p class="muted">完成后将为推荐稿生图并校对。</p>'
              : ''
            : `<label>想看几个方向<select name="n">${quantities()}</select></label>
          <label class="pref"><input type="checkbox" name="draw">同时为推荐稿生图并校对</label>`
        }
        ${ask ? `<label class="pref"><input type="checkbox" name="adapt" ${read('adapt', true) ? 'checked' : ''}>参考这个浏览器的采纳偏好</label>` : ''}
        <input type="hidden" name="token" value="${e(retry?.token || '')}">`
          : `<p class="prose">${noClient}</p>`
      }
      <div class="dialog-foot"><button type="button" data-act="close" class="btn plain">返回</button>
      ${ready ? `<button class="btn accent" type="submit">${icon('spark', 16)}${retry ? '继续生成' : again ? '生成新思路' : '开始创作'}</button>` : ''}</div>
    </form>`)
}
