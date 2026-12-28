// 用户确认使用服务器上的 Codex。保存、检索、预览和回看不发送生成请求。
import { escape as e, panelClose, show, state, read, persist, options, icon } from './ui.js'

const normalized = (value) => (value || '').trim().replace(/\s+/g, ' ')
const sameList = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || [])
export const active = (job) => ['running', 'queued', 'stopping'].includes(job?.state)
export function sameBrief(draft, job) {
  const materials = job?.materials || job
  return (
    !!job &&
    normalized(draft.topic) === normalized(job.topic) &&
    draft.ratio === (job.ratio || '') &&
    sameList(draft.methods, job.focus) &&
    normalized(draft.intro) === normalized(materials.intro) &&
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

export function confirmCreation(draft, retry) {
  const ready = state.info.codex
  const context = [
    draft.ratio,
    draft.products?.length ? draft.products.length + ' 张素材' : '',
    draft.intro ? '已附介绍' : '',
    ...(draft.methods || []).map((id) => state.named.get(id)?.name || id),
  ].filter(Boolean)
  const ask = !retry && Object.keys(read('choices', {})).length > 0
  show(`<div class="dialog-bar"><h2 id="panel-name">${!ready ? 'Codex 暂不可用' : retry ? '继续生成' : '生成图片思路'}</h2>${panelClose}</div>
    <form id="generate-form" class="form-pad">
      <div class="writing-topic"><p>${e(draft.topic)}</p>${context.length ? `<small>${e(context.join(' · '))}</small>` : ''}</div>
      ${
        ready
          ? `<p class="prose">${retry ? '从上次停止的步骤继续。' : '将保存当前方案。'}${generationNotice}图库参考仅使用文字观察。</p>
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
      ${ready ? `<button class="btn accent" type="submit">${icon('spark', 16)}${retry ? '继续生成' : '开始创作'}</button>` : ''}</div>
    </form>`)
}
