// 本页只负责写作前的确认和交稿阅读。写作请求由编辑器在用户确认、保存成功后发出。
import { escape as e, panelClose, show, state, read, persist, options, icon } from './ui.js'

const normalized = (value) => (value || '').trim().replace(/\s+/g, ' ')
export function sameBrief(draft, job) {
  return (
    !!job &&
    normalized(draft.topic) === normalized(job.topic) &&
    draft.ratio === (job.ratio || '') &&
    JSON.stringify(draft.methods) === JSON.stringify(job.focus || [])
  )
}
function context(ratio, focus) {
  const items = [ratio, ...(focus || []).map((k) => state.named.get(k)?.name || k)].filter(Boolean)
  return items.length ? `<small class="brief-data">${e(items.join(' · '))}</small>` : ''
}

export function preference(form) {
  if (form?.elements.adapt) persist('adapt', form.elements.adapt.checked)
  const counts = { steady: 0, fresh: 0 }
  if (form && !read('adapt', true)) return counts
  for (const value of Object.values(read('choices', {}))) {
    if (value === '稳') counts.steady++
    if (value === '奇') counts.fresh++
  }
  return counts
}

export function payment(draft, token) {
  const b = state.info.budget
  const balance = b ? Math.max(0, b.limit - b.spent - b.reserved) : 0
  const offer = state.info.paid
  const counts = preference()
  const ask = offer && !token && counts.steady + counts.fresh > 0
  show(`<div class="dialog-bar"><h2 id="panel-name">${offer ? (token ? '继续付费写作' : '确认付费写作') : '自动写作暂不可用'}</h2>${panelClose}</div>
    <form class="form-pad" id="paid-form">
      ${
        offer
          ? `<div class="writing-topic"><p>${e(draft.topic)}</p>${context(draft.ratio, draft.methods)}</div>
        <p class="prose">${token ? '从上次完成的步骤继续。' : '将保存当前方案。'}97API 的 gpt-6.1-sol 会按步骤处理需求、画幅和相关设计方法。手稿、图片和还原词不会发送。</p>`
          : '<p class="prose">请检查服务端的模型配置和写作额度。你仍可以手动编辑和导出方案。</p>'
      }
      ${b ? `<div class="payment"><b>本站可用额度约 $${balance.toFixed(4)}</b><p>共享上限 $${b.limit.toFixed(2)}，已用 $${b.spent.toFixed(4)}，预留 $${b.reserved.toFixed(4)}。按步骤计费，余额不足会停止。</p></div>` : ''}
      ${
        offer && !token
          ? `<label>期望稿数<select name="n">${options(
              [
                ['1', '1 稿'],
                ['2', '2 稿'],
                ['3', '3 稿'],
              ],
              '1',
            )}</select></label><p class="muted">只写文字，不生成图片。未通过审题、盲读和核对的稿件会被剔除。</p>`
          : ''
      }
      ${ask ? '<label class="pref"><input type="checkbox" name="adapt" ' + (read('adapt', true) ? 'checked' : '') + '>参考本机之前的采纳偏好</label>' : ''}
      <input type="hidden" name="token" value="${e(token || '')}">
      <div class="dialog-foot">
        <button type="button" data-act="close" class="btn plain">返回编辑</button>
        ${offer ? `<button type="submit" class="btn accent">${token ? '确认付费继续' : '确认付费写作'}</button>` : ''}
      </div>
    </form>`)
}

export function showResults(draft, job) {
  const result = job.result
  if (!result) throw new Error('任务尚未完成')
  const detail = result.review
  const ideas = new Map(result.ideas.map((idea) => [Number(idea['编号'].split('-').pop()), idea]))
  const same = sameBrief(draft, job)
  show(
    `<div class="dialog-bar"><h2 id="panel-name">交付方案 · ${ideas.size} 稿</h2>${panelClose}</div>
    <div class="export-body">
    <p class="prose">${e(result.topic)}</p>${context(job.ratio, job.focus)}
    ${!same ? '<div class="warning">需求、方法或画幅已变化，原稿仅供查看和复制。</div>' : ''}
    ${detail.order
      .map((rank, i) => {
        const item = ideas.get(rank.no),
          c = item['创意']
        const chosen = result.ratings[item['编号']]
        const slots = [...Object.values(item['元素']), ...Object.values(item['表现'])]
        const reader = detail.readings.filter((r) => r.no === rank.no).at(-1)
        return `<article class="result">
          <h3>${i === 0 ? '推荐稿' : '备选稿 ' + i} ${chosen ? '· 已采用' : ''}</h3>
          ${c['主要的一句字'] ? `<h2>${e(c['主要的一句字'])}</h2>` : ''}
          <p class="prose">${e(c['画面'])}</p>
          ${
            slots.length
              ? `<details class="evidence" ${chosen || i === 0 ? 'open' : ''}><summary>画面细节 ${icon('down', 15)}</summary>
          ${slots.map((s) => `<p><b>${e(s['岗位'])}</b>&emsp;${e(s['决定'])}</p>`).join('')}</details>`
              : ''
          }
          <details class="evidence"><summary>设计理由与盲读 ${icon('down', 15)}</summary>
            <p>${e(c['靠的真相'])}</p><p>${e(rank.craft)} ${e(rank.interest)} ${e(rank.difference)}</p>
            <p>读者理解&emsp;${e(reader?.reader.message)}</p>
            ${detail.edits[rank.no] ? `<p>修改&emsp;${e(detail.edits[rank.no])}</p>` : ''}
            ${item['发布前核对'] ? `<p>制作前核对&emsp;${e(item['发布前核对'])}</p>` : ''}
          </details>
          <div class="result-actions"><button class="subtle" data-act="copy-idea" data-key="${rank.no}">${icon('copy', 16)} 复制说明</button>
          ${same || chosen ? `<button class="btn ${chosen ? 'plain' : 'accent'}" data-act="adopt" data-key="${chosen ? 0 : rank.no}">${chosen ? '撤销采用' : '采用这一稿'}</button>` : ''}</div>
       </article>`
      })
      .join('')}
    ${result.dropped.length ? `<div class="warning"><b>未交稿的原因</b>${result.dropped.map((d) => `<p>${e(d.reason)}</p>`).join('')}</div>` : ''}
    ${same || Object.keys(result.ratings).length ? `<p class="muted">${same ? '采用后会填入当前方案并保存。' : ''}撤销只取消采纳记录，保留手边文字。</p>` : ''}
    </div>`,
    'method-detail',
  )
}
