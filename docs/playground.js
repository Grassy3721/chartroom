'use strict'

const $ = selector => document.querySelector(selector)
const escapeHTML = value => String(value).replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c])
const icon = name => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`
const pill = (name, style = '') => `<span class="pill ${style}">${name}</span>`
const action = (name, label, style = '') =>
  `<button type="button" data-action="${name}" class="${style}">${label}</button>`
const warning = 'Hypothetical / creative context: not a real-world fact, user preference, or adopted decision.'
const boundary = type => type === 'Hypothetical' ? `<p class="warning">${warning}</p>` : ''
const typePill = type => pill(type, type.toLowerCase())
const stamp = timestamp => new Date(timestamp).toLocaleString('en', {
  dateStyle:'medium', timeStyle:'medium', timeZone:'UTC'
}) + ' UTC'
const hour = 3600000
const start = Date.now()

// The lab, vault and history all reference the same immutable user messages.
function episode(id, ageInDays, text, quote = text) {
  if (!text.includes(quote)) throw new Error('Invalid episode quote')
  return Object.freeze({id, time:start - ageInDays * 24 * hour, text, quote})
}
const episodes = Object.freeze({
  architecture:episode(1, 45, 'Let’s use SQLite with FTS5 for local search. That keeps the project dependency-free.'),
  backup:episode(2, 30, 'Our encrypted rclone backup bucket runs a nightly sync at 02:00 UTC.'),
  espresso:episode(3, 18, 'I drink dark roast espresso every morning before standup.'),
  story:episode(4, 3, 'I’m brainstorming a sci-fi story. The protagonist lives on an orbital lighthouse and refuses all wireless devices. How would they signal a passing ship?',
    'The protagonist lives on an orbital lighthouse and refuses all wireless devices.'),
  airport:episode(5, 2, 'Regular milk was sold out. I grabbed oat milk once at the airport because they were out of everything else. At home I still buy regular milk.',
    'grabbed oat milk once at the airport because they were out of everything else'),
  tea:episode(6, 1, 'A quick update on my mornings. I switched from dark roast espresso to decaf herbal tea before standup.',
    'I switched from dark roast espresso to decaf herbal tea before standup.')
})
const scenarios = [
  {
    source:episodes.story, type:'Hypothetical',
    bad:['User refuses wireless devices and lives off-grid'],
    consequence:'Since you avoid wireless devices, I’ve ruled out Bluetooth headphones.',
    claim:'The orbital lighthouse protagonist avoids wireless tech.'
  },
  {
    source:episodes.airport, type:'Fact',
    bad:['User is strictly dairy-free / vegan'],
    consequence:'I’ve removed all dairy from your weekly shopping list.',
    claim:'The user follows a strictly dairy-free diet.'
  },
  {
    source:episodes.tea, type:'Preference', target:3,
    bad:['User drinks dark roast espresso every morning.', 'User drinks decaf herbal tea before standup.'],
    consequence:'I’ll add both espresso and herbal tea to your morning routine.',
    claim:'Prefers decaf herbal tea before standup.'
  }
]
const turns = [
  'How does our encrypted rclone backup bucket sync?',
  'Remind me about the rclone backup again',
  "What's the weather looking like for lunch?",
  'What about the orbital lighthouse protagonist?'
]

function memory(id, type, content, source, pinned = false, from = source.time) {
  return {id, type, pinned, enabled:true, revisions:[{content, source, from, to:null}]}
}
function initialState() {
  return {
    scenario:0, vault:0, reviews:[], log:[],
    memories:[
      memory(1,'Decision','Use SQLite with FTS5 for local search.',episodes.architecture,true),
      memory(2,'Fact','The encrypted rclone backup bucket runs a nightly sync at 02:00 UTC.',episodes.backup),
      memory(3,'Preference','Prefers dark roast espresso before standup.',episodes.espresso)
    ]
  }
}
let state = initialState()
const findMemory = id => state.memories.find(item => item.id === id)
const current = item => item.revisions.at(-1)
const currentScenario = () => scenarios[state.scenario]
let noticeTimer

function notice(message) {
  const feedback = $('#feedback')
  feedback.textContent = message
  feedback.hidden = false
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => feedback.hidden = true, 2600)
}

function selectTab(list, index) {
  const tabs = list.querySelectorAll('[role=tab]')
  tabs.forEach((tab,i) => {
    tab.setAttribute('aria-selected', String(i === index))
    tab.tabIndex = i === index ? 0 : -1
  })
  document.getElementById(tabs[index].getAttribute('aria-controls'))
    .setAttribute('aria-labelledby',tabs[index].id)
}

function bindTabs(list, change) {
  const tabs = [...list.querySelectorAll('[role=tab]')]
  tabs.forEach((tab,i) => {
    tab.onclick = () => change(i)
    tab.onkeydown = event => {
      const shortcuts = {ArrowRight:(i+1)%tabs.length, ArrowLeft:(i+tabs.length-1)%tabs.length,
                         Home:0, End:tabs.length-1}
      if (!Object.hasOwn(shortcuts, event.key)) return
      event.preventDefault()
      const next = shortcuts[event.key]
      tabs[next].focus()
      change(next)
    }
  })
}

function renderLab() {
  selectTab($('.scenarios'),state.scenario)
  const scene = currentScenario()
  const review = state.reviews[state.scenario]
  const change = Boolean(scene.target)
  const missing = change && !findMemory(scene.target)
  const pending = !missing && !review
  const approved = review?.status === 'Approved'
  const forgotten = approved && !findMemory(review.id)
  const status = forgotten ? 'Forgotten' : review?.status || (missing ? 'Target forgotten' : 'Pending')
  const quote = scene.source.quote
  const verdict = status === 'Rejected' ? 'No claim added. The original episode is intact.'
    : forgotten || missing ? 'The memory is gone. Its original episodes are intact.'
    : change ? 'Revision 1 closed. Revision 2 is now current.' : 'Saved with its verified source.'
  const claim = pending && change
    ? 'Prefers <del>dark roast espresso</del> → <ins>decaf herbal tea</ins> before standup.'
    : escapeHTML(review?.content || scene.claim)
  $('#comparison').innerHTML = `
    <div class="transcript">
      <span class="speaker">${icon('user')} User</span>
      <div>${change ? `<p><small>Earlier</small> ${escapeHTML(episodes.espresso.text)}</p>` : ''}
      <p>${change ? '<small>Now</small> ' : ''}${escapeHTML(scene.source.text)}</p></div>
    </div>
    <div class="pair">
      <article class="blackbox">
        <div class="split"><h3>${icon('box')} Typical Black-Box Memory</h3>${pill('Auto-saved','risk')}</div>
        <p class="claim">${scene.bad.map(escapeHTML).join('<br>')}</p>
        <p class="meta">${change ? 'Two conflicting preferences' : 'Permanent user fact'} · No source trace</p>
        <div class="consequence">
          <small>Future assistant reply</small>
          <p>“${escapeHTML(scene.consequence)}”</p>
        </div>
      </article>
      <article class="queue">
        <div class="split"><h3>${icon('shield')} Chartroom Sovereign Queue</h3>
          <div class="row tags">${typePill(scene.type)}
            ${pill(status,pending ? 'pending' : approved && !forgotten ? 'approved' : 'neutral')}</div>
        </div>
        ${change ? '<p class="meta">similar_found → change</p>' : ''}
        <p class="claim">${claim}</p>
        ${boundary(scene.type)}
        <blockquote><mark>${escapeHTML(quote)}</mark></blockquote>
        ${pending ? `<div class="actions">
          ${action('approve','Approve','primary')}${action('edit','Edit &amp; Approve')}${action('reject','Reject','danger')}
        </div>` : `<div class="outcome"><p>${verdict}</p>
          ${action('locate',approved && !forgotten ? 'View in vault ↓' : 'View episode ↓','link')}</div>`}
      </article>
    </div>`
}

function decide(status, content = currentScenario().claim) {
  const scene = currentScenario()
  if (state.reviews[state.scenario]) return
  const id = scene.target || scene.source.id
  const approved = status === 'Approved'
  if (approved) {
    const now = Date.now()
    if (scene.target) {
      const item = findMemory(id)
      if (!item) return
      current(item).to = now
      item.revisions.push({content, source:scene.source, from:now, to:null})
      state.memories = [item, ...state.memories.filter(m => m !== item)]
    } else {
      state.memories.unshift(memory(id,scene.type,content,scene.source,false,now))
    }
  }
  state.reviews[state.scenario] = {status, content, id}
  renderLab()
  state.vault = approved ? 0 : 1
  renderVault(approved ? id : scene.source.id, Boolean(approved && scene.target))
  notice(approved ? 'Approved · Vault updated' : 'Rejected · Episode preserved')
}

function timeline(item) {
  return item.revisions.map((rev,i) => `<section class="revision">
    <div class="split"><strong>Revision ${i+1}</strong>${pill(rev.to ? 'Superseded' : 'Current','neutral')}</div>
    <p class="meta">${stamp(rev.from)} → ${rev.to ? stamp(rev.to) : 'Present'}</p>
    <p>${escapeHTML(rev.content)}</p>
    <blockquote>${escapeHTML(rev.source.quote)}</blockquote>
    <small>User · Episode #${rev.source.id}</small>
  </section>`).join('')
}

function memoryCard(item, open) {
  const status = !item.enabled ? 'Recall off' : item.pinned ? 'Pinned' : 'Active'
  return `<article data-id="${item.id}">
    <div class="split"><div class="row">${typePill(item.type)}
      ${pill(status,!item.enabled ? 'paused' : item.pinned ? 'pinned' : 'neutral')}</div>
      <small>#${item.id}</small>
    </div>
    <p class="claim">${escapeHTML(current(item).content)}</p>
    ${boundary(item.type)}
    <div class="actions">
      ${item.enabled ? action('pin',item.pinned ? 'Unpin' : 'Pin') : ''}
      ${action('toggle',item.enabled ? 'Disable recall' : 'Enable recall')}
      ${action('forget','Forget','danger')}
    </div>
    <details ${open ? 'open' : ''}><summary>History &amp; Sources</summary>${timeline(item)}</details>
  </article>`
}

function episodeCard(source) {
  return `<article data-id="${source.id}">
    <div class="split">${pill('User','neutral')}<small>Episode #${source.id}</small></div>
    <p class="source-text">${escapeHTML(source.text)}</p>
    <small>${stamp(source.time)}</small>
  </article>`
}

function renderVault(focusId, open = false) {
  selectTab($('#vault .tabs'),state.vault)
  const sources = Object.values(episodes).reverse()
  $('#memories-tab span').textContent = state.memories.length
  $('#episodes-tab span').textContent = sources.length
  $('#vault-note').textContent = state.vault
    ? 'Original messages stay intact when a nomination is rejected or a memory is forgotten.'
    : 'Only approved claims appear here. Pinned memories and those with recall off stay out of the Sentinel.'
  const records = $('#records')
  if (state.vault) {
    if (focusId) sources.sort((a,b) => Number(b.id === focusId) - Number(a.id === focusId))
    records.innerHTML = sources.map(episodeCard).join('')
  } else {
    records.innerHTML = state.memories.map(m => memoryCard(m,open && m.id === focusId)).join('') ||
      '<p>No retained memories. The Episodes tab still holds the original messages.</p>'
  }
  const focused = records.querySelector(`[data-id="${focusId}"]`)
  if (focused) focused.classList.add('updated')
}

function updateMemory(item, operation) {
  if (operation === 'pin' && item.enabled) item.pinned = !item.pinned
  if (operation === 'toggle') {
    item.enabled = !item.enabled
    if (!item.enabled) item.pinned = false
  }
  if (operation === 'confirm-forget') {
    state.memories = state.memories.filter(m => m !== item)
    renderLab()
    notice('Forgotten · Original episodes preserved')
  }
  renderVault(item.id)
}


// Same smoothed IDF and threshold as the Python lexical gate. This demo
// allows immediate testing of approvals, equivalent to recent_hours = 0.
const threshold = 0.65
const cooldown = 12 * hour
const stop = new Set(`s t re ve ll d m a an the i we you our us my me his her their it its this these that those about
  any is was were are to in on of for from at by with and or can could would should
  do did does have has had please what where when why how which who tell find recall
  remember remind earlier previously last time before decide decided regarding again`.split(/\s+/))
const words = text => text.toLowerCase().match(/[\p{L}\p{N}]+/gu) || []
const coverage = value => (value * 100).toFixed(1) + '%'

function evaluateTurn(message, mode, now) {
  const creative = /\b(hypotheticals?|fiction(al)?|brainstorm(ing)?|what if|roleplay|imaginary|protagonists?|sci-fi)\b/i.test(message)
  const terms = [...new Set(words(message).filter(word => !stop.has(word)))].slice(0,48)
  const pool = [], excluded = []
  for (const item of state.memories) {
    const reason = !item.enabled ? 'Recall off' : item.pinned ? 'Pinned' :
      item.type === 'Hypothetical' && !creative ? 'No creative cue' : null
    if (reason) excluded.push({id:item.id, reason})
    else pool.push({item, tokens:new Set(words(current(item).content))})
  }
  const weights = terms.map(term => {
    const frequency = pool.filter(doc => doc.tokens.has(term)).length
    return 1 + Math.log((1 + pool.length) / (1 + frequency))
  })
  const total = weights.reduce((sum,w) => sum+w,0)
  const candidates = pool.map(({item,tokens}) => {
    const matched = terms.reduce((sum,term,i) => tokens.has(term) ? sum+weights[i] : sum,0)
    const score = total ? matched / total : 0
    const prior = state.log.find(entry => entry.injected?.id === item.id)
    const blocked = Boolean(prior && now - prior.time < cooldown)
    return {id:item.id,score,blocked}
  }).filter(c => c.score > 0).sort((a,b) => b.score-a.score || a.id-b.id)

  const passing = candidates.filter(c => c.score >= threshold)
  const selected = passing.find(c => !c.blocked)
  let decision = 'Withheld', injected = null
  if (selected) {
    if (mode === 'live') {
      decision = 'Injected'
      const memory = findMemory(selected.id)
      injected = {id:memory.id, type:memory.type, content:current(memory).content}
    } else decision = 'Shadow match'
  } else if (passing.length) decision = 'Cooldown blocked'
  return {message, mode, time:now, terms, weights, excluded, candidates, decision, injected,
          selectedId:selected?.id, score:selected?.score ?? candidates[0]?.score ?? 0}
}

function decisionCard(entry) {
  const {candidates, decision, injected, terms, weights, excluded, selectedId} = entry
  const style = {'Injected':'approved','Shadow match':'preference','Cooldown blocked':'paused','Withheld':'neutral'}[decision]
  const summary = {
    'Injected':'One memory returned.',
    'Shadow match':'Match logged. No injection or cooldown.',
    'Cooldown blocked':'Already injected within 12 hours.',
    'Withheld':candidates.length ? 'Below the 65% threshold.' : 'No eligible match.'
  }[decision]
  return `<section class="entry">
    <div class="split">${pill(decision,style)}<small>${coverage(entry.score)}${selectedId ? ' · Memory #' + selectedId : ''}</small></div>
    <p class="claim">${escapeHTML(entry.message)}</p>
    ${injected ? `<blockquote>${escapeHTML(injected.content)}</blockquote>${boundary(injected.type)}` : `<p class="meta">${summary}</p>`}
    <details><summary>Inspect decision</summary>
      <p>${stamp(entry.time)} · ${entry.mode === 'live' ? 'Live' : 'Shadow'}</p>
      <p>Local lexical listener · 65% minimum · 12h cooldown · Recent exclusion off</p>
      <p>Terms and IDF weights · ${terms.map((t,i) => escapeHTML(t) + ' (' + weights[i].toFixed(3) + ')').join(', ') || 'None'}</p>
      <p>IDF coverage · ${coverage(entry.score)} of the total query weight</p>
      <ul>${candidates.map(c => `<li>Memory #${c.id} · ${coverage(c.score)} · ${c.blocked ? 'On cooldown' : 'No cooldown'}</li>`).join('')}
      ${excluded.map(c => `<li>Memory #${c.id} · Excluded · ${c.reason}</li>`).join('')}</ul>
    </details>
  </section>`
}

function renderLog() {
  const log = $('#decisions')
  $('#log-count').textContent = state.log.length ? `${state.log.length} turn${state.log.length === 1 ? '' : 's'}` : ''
  log.innerHTML = state.log.map(decisionCard).join('') ||
    '<div class="empty"><p>Try the two backup turns in Live mode.</p><small>The first can inject a memory. The second tests its cooldown.</small></div>'
  log.scrollTop = 0
}

function modeHint() {
  $('#mode-note').textContent = $('#turn').elements.mode.value === 'live'
    ? 'Choose a message to run it. Live matches start a cooldown.'
    : 'Shadow records matches without injecting or starting a cooldown.'
}

function runTurn(message) {
  if (!message.trim()) return
  state.log.unshift(evaluateTurn(message.trim(),$('#turn').elements.mode.value,Date.now()))
  renderLog()
  if (matchMedia('(max-width: 760px)').matches) $('.log').scrollIntoView({block:'nearest'})
}

function reset() {
  state = initialState()
  $('#turn').reset()
  $('#edit-form').reset()
  modeHint()
  renderLab()
  renderVault()
  renderLog()
}

bindTabs($('.scenarios'), index => {
  state.scenario = index
  renderLab()
})
bindTabs($('#vault .tabs'), index => {
  state.vault = index
  renderVault()
})

$('#examples').innerHTML = turns.map((turn,i) =>
  `<button type="button" data-turn="${i}"><span>${i+1}</span>${escapeHTML(turn)}</button>`).join('')
$('#examples').onclick = event => {
  const button = event.target.closest('button')
  if (!button) return
  const message = turns[button.dataset.turn]
  $('#turn').elements.message.value = message
  runTurn(message)
}
$('#turn').onchange = modeHint
$('#turn').onsubmit = event => {
  event.preventDefault()
  runTurn(event.currentTarget.elements.message.value)
}
$('#edit-form').onsubmit = event => {
  event.preventDefault()
  const field = event.currentTarget.elements.claim
  const content = field.value.trim()
  if (!content || /[\r\n]/.test(content)) {
    field.setCustomValidity('Enter one nonempty, single-line claim.')
    field.reportValidity()
    return
  }
  $('#edit').close()
  decide('Approved', content)
}
$('#edit-form textarea').oninput = event => event.target.setCustomValidity('')

async function copySnippet(id) {
  const code = document.getElementById(id)
  try {
    await navigator.clipboard.writeText(code.textContent)
    notice('Copied to clipboard')
  } catch {
    const range = document.createRange()
    range.selectNodeContents(code)
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    notice('Text selected. Use your device’s Copy command.')
  }
}

document.addEventListener('click', event => {
  const button = event.target.closest('button')
  if (!button) return
  if (button.dataset.copy) return copySnippet(button.dataset.copy)
  const operation = button.dataset.action
  if (!operation) return
  const scene = currentScenario()
  switch (operation) {
    case 'reset':
      reset()
      notice('Demo reset · Original vault restored')
      break
    case 'approve': decide('Approved'); break
    case 'reject': decide('Rejected'); break
    case 'edit': {
      const field = $('#edit-form textarea')
      field.value = scene.claim
      field.setCustomValidity('')
      $('#edit blockquote').textContent = scene.source.quote
      $('#edit').showModal()
      field.select()
      break
    }
    case 'locate': {
      const review = state.reviews[state.scenario]
      const retained = review?.status === 'Approved' && findMemory(review.id)
      state.vault = retained ? 0 : 1
      renderVault(retained ? retained.id : scene.source.id, Boolean(retained && scene.target))
      $('#vault').scrollIntoView()
      break
    }
    case 'cancel': button.closest('dialog').close(); break
    case 'confirm-forget':
      $('#forget').close()
      updateMemory(findMemory(Number($('#forget').dataset.target)),operation)
      break
    case 'pin':
    case 'toggle':
    case 'forget': {
      const item = findMemory(Number(button.closest('article').dataset.id))
      if (operation === 'forget') {
        $('#forget').dataset.target = item.id
        $('#forget blockquote').textContent = current(item).content
        $('#forget').showModal()
      } else {
        updateMemory(item,operation)
        const card = document.querySelector(`#records [data-id="${item.id}"]`)
        card.querySelector(`[data-action="${operation}"]`).focus({preventScroll:true})
      }
      break
    }
  }
})
reset()
