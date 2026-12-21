import { randomUUID } from 'node:crypto'

const pairs = ['gl/gl-live', 'gl-live/metal-live', 'gl/metal-live']
const roles = ['gl', 'gl-live', 'metal-live']
const address = /^0x[0-9a-f]+$/
const label = value => typeof value === 'string' && value.trim() && value.length <= 2048
const comparable = result => result.disposition === 'exact' && !Object.keys(result.input_differences ?? {}).length
const active = state => state.questions.at(-1)

export function scientificProgress(saved, persist) {
  let state = saved?.version === 1 ? structuredClone(saved) : { version: 1, questions: [] }
  if (!active(state) && state.settlement) state.questions.push(state.settlement)
  for (const question of state.questions) {
    question.stage = 'og'
    for (const record of question.results) record.stale = true
  }
  delete state.settlement

  function publish(next) {
    persist(next)
    state = next
  }

  function progress(args, libraries, candidateContract) {
    const next = structuredClone(state)
    let question = active(next)
    const answer = (ok, detail, extra) => ({ ok, detail, active: active(state) ?? null, ...extra })
    if (!['open', 'depend', 'advance', 'settle'].includes(args.action))
      return answer(false, 'Choose open, depend, advance or settle.')
    if (args.action === 'open' || args.action === 'depend') {
      if (args.action === 'open' && question) return answer(false, 'Settle the active investigation first.')
      if (args.action === 'depend' && (!question || question.id !== args.id || !label(args.reason)))
        return answer(false, 'Name the active parent and explain the causal dependency with a research or evidence reference.')
      const { entry, caller, invocations } = args.scope ?? {}
      if (!address.test(entry) || !address.test(caller) || !roles.every(role =>
        Number.isSafeInteger(invocations?.[role]) && invocations[role] > 0 && invocations[role] <= 1000000)
        || !label(args.question) || !args.effects?.length)
        return answer(false, 'Supply a question, effects, and entry, caller and O/G/M invocations.')
      if (next.questions.some(item => item.entry === entry && item.caller === caller &&
          item.invocations.gl === invocations.gl))
        return answer(false, 'This scope is already an ancestor. Add obligations to the existing investigation.')
      if (next.questions.length >= 8) return answer(false, 'Consolidate the open dependencies before expanding further.')
      next.questions.push({ id: randomUUID(), question: args.question, reason: args.reason, entry, caller,
        invocations, effects: [], stage: 'og', results: [] })
      question = active(next)
    } else if (!question || question.id !== args.id) {
      return answer(false, 'Use the current investigation ID.')
    }

    if (args.effects !== undefined && (!Array.isArray(args.effects) || !args.effects.every(label)))
      return answer(false, 'Effects must be a list of contract effect identifiers.')
    question.effects = [...new Set([...question.effects, ...(args.effects ?? [])])]
    if (args.changed) {
      if (!label(args.reason)) return answer(false, 'Explain the consequential change.')
      for (const record of question.results) {
        if (args.changed !== 'metal' || record.pair !== pairs[0]) record.stale = true
      }
      if (args.changed !== 'metal') question.stage = 'og'
      question.reason = args.reason
      publish(next)
      return answer(false, 'Reevaluate affected comparisons using applicable observations.')
    }
    if (args.action === 'open' || args.action === 'depend') {
      publish(next)
      return answer(true)
    }

    const coverage = pair => question.results.filter(record => record.pair === pair && !record.stale &&
      comparable(record) && (record.reviewed || record.contract_sha256 === candidateContract) &&
      record.observations.every(([role, , digest]) => role === 'gl' || Boolean(digest && digest === libraries[role])))
    const missing = (args.action === 'advance' ? pairs.slice(0, 1) : pairs).flatMap(pair => {
      const exact = coverage(pair)
      const blocked = question.results.some(record => record.pair === pair &&
        !comparable(record) && record.disposition !== 'unsupported')
      return blocked ? [`${pair} has an unresolved comparison discrepancy`] :
        question.effects.filter(effect => !exact.some(record => record.effects.includes(effect)))
          .map(effect => `${pair} needs ${effect}`)
    })
    if (args.action === 'settle') {
      for (const role of roles) {
        const identities = new Set(pairs.flatMap(coverage).flatMap(record => record.observations
          .filter(item => item[0] === role).map(item => item[3])))
        if (identities.size > 1) missing.push(`Use the same ${role} observation across the three comparisons.`)
      }
    }
    if (missing.length || (args.action === 'settle' && (question.stage !== 'metal' || !label(args.dossier)))) {
      if (missing.some(item => item.startsWith(pairs[0]))) question.stage = 'og'
      publish(next)
      return answer(false, 'Complete O/G and advance before settling. Settlement also requires a dossier reference.', { missing })
    }
    if (args.action === 'advance') {
      question.stage = 'metal'
      publish(next)
      return answer(true)
    }
    const provenance = pairs.every(pair => question.effects.every(effect =>
      coverage(pair).some(record => record.reviewed && record.effects.includes(effect)))) ? 'reviewed' : 'provisional'
    question.dossier = args.dossier
    next.questions.pop()
    if (!active(next)) next.settlement = question
    publish(next)
    return answer(true, 'Scoped correspondence', { settlement: { id: question.id, provenance, dossier: question.dossier } })
  }

  return {
    current: () => active(state),
    progress,
    observe(id, args, result, reviewed) {
      const question = active(state)
      if (!question || question.id !== id) return
      const identity = result.identity ?? {}
      const observations = [identity.reference, identity.candidate]
      const inputs = [args.reference, args.candidate, args.reference_invocation, args.candidate_invocation]
      const prior = question.results.find(record => record.reviewed === reviewed &&
        JSON.stringify(record.inputs) === JSON.stringify(inputs))
      const pair = observations.every(Boolean) ? observations.map(item => item.mode).join('/') : prior?.pair
      if (!pairs.includes(pair) || (observations.every(Boolean) && !observations.every(item =>
        item.entry === question.entry && item.caller === question.caller &&
        item.invocation === question.invocations[item.mode] && item.executable_sha256 &&
        item.executable_sha256 === observations[0].executable_sha256)) ||
        (!observations.every(Boolean) && comparable(result)) ||
        (pair !== pairs[0] && question.stage !== 'metal' && comparable(result))) return
      const covered = reviewed || label(args.controls) && identity.comparator_source && identity.contract_sha256
      const next = structuredClone(state)
      const target = active(next)
      const record = { pair, reviewed, inputs, disposition: result.disposition, controls: args.controls,
        effects: covered && Array.isArray(result.effects) ? result.effects.filter(label) : [],
        input_differences: result.input_differences,
        observations: observations.filter(Boolean)
          .map(item => [item.mode, item.acquisition, item.library_sha256, item.observation_sha256]),
        comparator: identity.comparator_source, contract_sha256: identity.contract_sha256,
        findings: result.findings, exclusions: result.excluded_offsets }
      const index = target.results.findIndex(item => item.pair === pair && item.reviewed === reviewed)
      if (index >= 0 && result.disposition === 'unsupported' && !comparable(target.results[index]) &&
          target.results[index].disposition !== 'unsupported') return
      if (index >= 0) target.results.splice(index, 1, record)
      else target.results.push(record)
      if (pair === pairs[0] && result.disposition !== 'unsupported' && !comparable(result))
        target.stage = 'og'
      publish(next)
    },
  }
}
