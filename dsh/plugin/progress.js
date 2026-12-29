import { randomUUID } from 'node:crypto'

const [OG, GM, OM] = ['gl/gl-live', 'gl-live/metal-live', 'gl/metal-live']
const pairs = [OG, GM, OM]
const roles = ['gl', 'gl-live', 'metal-live']
const label = value => typeof value === 'string' && value.trim() && value.length <= 2048
const listed = value => Array.isArray(value) ? value.filter(label) : []
const exact = record => record.disposition === 'exact' && !Object.keys(record.input_differences ?? {}).length
const gpu = record => Array.isArray(record.observations) && record.observations.some(item => item.kind === 'gpu')
const diagnosticOnly = record => gpu(record) &&
  ['incomparable', 'unsupported'].includes(record.disposition)
const discrepancy = record => !record.control && !exact(record) &&
  record.disposition !== 'unsupported' && !diagnosticOnly(record)
const validCount = value => Number.isSafeInteger(value) && value > 0 && value <= 1000000
const matches = (scope, item) => {
  if (item.entry !== scope.entry || item.caller !== scope.caller) return false
  if (item.invocation_kind === 'effect') {
    const expected = scope.effect_occurrences?.[item.mode]
    return expected !== undefined && item.effect_occurrence === expected
  }
  return scope.invocations?.[item.mode] === undefined ||
    item.invocation === scope.invocations[item.mode]
}
const active = state => state.questions.at(-1)
const observationKey = item => JSON.stringify([item.acquisition, item.observation_sha256,
  item.invocation_kind === 'effect' ? ['effect', item.effect_occurrence] : item.invocation])
const briefResult = (r, proof) => ({ id: r.id, question: r.question, pair: r.pair, reviewed: r.reviewed,
  disposition: r.disposition, effects: r.effects,
  ...(r.control ? { control: r.control } : {}),
  ...(r.resolved ? { resolved: r.resolved } : {}),
  ...(r.findings?.length ? { findings: r.findings } : {}),
  ...(proof?.reason?.(r) ? { inapplicable: proof.reason(r) } : {}) })
const normHex = value => {
  if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0)
    return '0x' + value.toString(16)
  if (typeof value === 'string' && /^0x[0-9a-f]+$/i.test(value.trim()))
    return '0x' + BigInt(value.trim()).toString(16)
  return null
}
// Compact status bounds are serialized byte limits, keeping even a maximally
// populated projection within the 6 KiB response budget without touching the
// stored state.
const statusLimit = { id: 40, scope: 24, pair: 24, kind: 24, effect: 36,
  dossier: 64, reason: 72, question: 96 }
const clipText = (value, limit) => {
  if (typeof value !== 'string') return value
  const encoded = JSON.stringify(value)
  if (Buffer.byteLength(encoded, 'utf8') <= limit) return value
  let text = '', bytes = 5
  for (const char of value) {
    const size = Buffer.byteLength(JSON.stringify(char), 'utf8') - 2
    if (bytes + size > limit) break
    text += char; bytes += size
  }
  return text + '…'
}
const boundedStrings = (items, maximum, limit) => {
  const values = Array.isArray(items) ? items.filter(item => typeof item === 'string') : []
  return { shown: values.slice(0, maximum).map(item => clipText(item, limit)),
    omitted: Math.max(0, values.length - maximum) }
}
const boundedConcerns = s => {
  const invalidated = boundedStrings(s.invalidated, 3, statusLimit.reason)
  const reasons = boundedStrings(s.rejection_reasons, 3, statusLimit.reason)
  return {
    ...(invalidated.shown.length ? { invalidated: invalidated.shown } : {}),
    ...(invalidated.omitted ? { invalidated_omitted: invalidated.omitted } : {}),
    ...(reasons.shown.length ? { rejection_reasons: reasons.shown } : {}),
    ...(reasons.omitted ? { rejection_reasons_omitted: reasons.omitted } : {}),
  }
}
const statusCounts = counts => {
  const entries = roles.flatMap(role =>
    Number.isSafeInteger(counts?.[role]) ? [[role, counts[role]]] : [])
  return entries.length ? Object.fromEntries(entries) : undefined
}
const statusScope = (scope, counts = false) => scope ? {
  entry: clipText(scope.entry, statusLimit.scope),
  caller: clipText(scope.caller, statusLimit.scope),
  ...(counts && statusCounts(scope.invocations) ? { invocations: statusCounts(scope.invocations) } : {}),
  ...(counts && statusCounts(scope.effect_occurrences)
    ? { effect_occurrences: statusCounts(scope.effect_occurrences) } : {}),
} : undefined
const statusActive = q => q ? (() => {
  const rows = q.results.filter(r => !r.stale)
  const shownRows = rows.slice(-6)
  const effects = boundedStrings(q.effects, 4, statusLimit.effect)
  const dependencies = Array.isArray(q.dependencies) ? q.dependencies : []
  const shownDependencies = dependencies.slice(0, 3).map(d => {
    const depEffects = boundedStrings(d.effects, 2, statusLimit.effect)
    return { id: clipText(d.id, statusLimit.id), scope: statusScope(d.scope),
      effects: depEffects.shown,
      ...(depEffects.omitted ? { effects_omitted: depEffects.omitted } : {}) }
  })
  return { id: clipText(q.id, statusLimit.id),
    question: clipText(q.question, statusLimit.question),
    scope: statusScope(q.scope, true), stage: clipText(q.stage, statusLimit.kind),
    effects: effects.shown,
    ...(effects.omitted ? { effects_omitted: effects.omitted } : {}),
    ...(shownDependencies.length ? { dependencies: shownDependencies } : {}),
    ...(dependencies.length > shownDependencies.length
      ? { dependencies_omitted: dependencies.length - shownDependencies.length } : {}),
    result_count: rows.length,
    ...(rows.length > shownRows.length ? { results_omitted: rows.length - shownRows.length } : {}),
    results: shownRows.map(r => {
      const resultEffects = boundedStrings(r.effects, 2, statusLimit.effect)
      return { id: clipText(r.id, statusLimit.id), pair: clipText(r.pair, statusLimit.pair),
        reviewed: clipText(r.reviewed, statusLimit.kind),
        disposition: clipText(r.disposition, statusLimit.kind),
        effects: resultEffects.shown,
        ...(resultEffects.omitted ? { effects_omitted: resultEffects.omitted } : {}),
        ...(r.control ? { control: true } : {}), ...(r.resolved ? { resolved: true } : {}) }
    }) }
})() : null
const statusSettlement = (s, applicable = null) => s ? (() => {
  const effects = boundedStrings(s.effects, 4, statusLimit.effect)
  return { id: clipText(s.id, statusLimit.id),
    correspondence: clipText(s.correspondence ?? 'ogm', statusLimit.kind),
    ...(s.correspondence === 'og' ? { metal_correspondence: 'unestablished' } : {}),
    applicable,
    ...boundedConcerns(s),
    dossier: clipText(s.dossier, statusLimit.dossier),
    scope: statusScope(s.scope, true), effects: effects.shown,
    ...(effects.omitted ? { effects_omitted: effects.omitted } : {}),
    result_count: s.results.filter(r => !r.stale).length }
})() : null

const brief = (q, proof) => q ? { id: q.id, question: q.question, scope: q.scope, stage: q.stage,
  effects: q.effects, ...(q.dependencies?.length ? { dependencies: q.dependencies } : {}),
  results: q.results.filter(r => !r.stale).map(r => briefResult(r, proof)) } : null
function covered(question, proof, settled) {
  const valid = question.results.filter(record => !record.stale && !record.control && exact(record) && proof(record))
  const og = valid.filter(record => record.pair === OG)
  const triangles = settled ? og.flatMap(a => valid.filter(b => b.pair === GM && b.keys[0] === a.keys[1])
    .flatMap(b => valid.filter(c => c.pair === OM && c.keys[0] === a.keys[0] && c.keys[1] === b.keys[1])
      .map(c => [a, b, c]))) : []
  const obligations = [question, ...(question.dependencies ?? [])]
  const supports = (item, effect, id) => item.question === id && item.effects.includes(effect)
  const missing = obligations.flatMap(({ id, effects }) => effects.flatMap(effect => {
    if (!og.some(item => supports(item, effect, id))) return [`O/G needs ${effect}`]
    if (settled && !triangles.some(triple => triple.every(item => supports(item, effect, id))))
      return [`Corresponding O/G, G/M and O/M observations needed for ${effect}`]
    return []
  }))
  for (const result of question.results.filter(discrepancy))
    if ((settled || result.pair === OG) && !valid.some(item => item.id === result.resolved?.by &&
        item.question === result.question && item.pair === result.pair && item.reviewed === result.reviewed && item.effects.length))
      missing.push(`${result.pair} discrepancy ${result.id}`)
  const reviewed = obligations.every(({ id, effects }) => effects.every(effect => settled
    ? triangles.some(triple => triple.every(item => item.reviewed && supports(item, effect, id)))
    : og.some(item => item.reviewed && supports(item, effect, id))))
  return { missing, reviewed }
}

export function scientificProgress(saved, persist, reviewedEffects = null) {
  // Single settlement slot holds only the latest settled root investigation;
  // settling a new root investigation overwrites any prior slot.
  let state = saved?.version === 2 ? structuredClone(saved) : { version: 2, questions: [] }
  const recognizedEffects = new Set(Object.values(reviewedEffects ?? {}).flat())
  function publish(next) {
    persist(next)
    state = next
  }
  function reconcileSettlement(next, proof) {
    if (active(next) || !next.settlement) return false
    if (proof?.evaluated instanceof Set) {
      const unevaluated = next.settlement.results.some(record =>
        !record.stale && exact(record) && !proof.evaluated.has(record.id))
      if (unevaluated) throw new Error('settlement proof check omitted retained records')
    }
    const { missing } = covered(next.settlement, proof, next.settlement.correspondence !== 'og')
    const reasons = missing.length ? [...new Set(next.settlement.results
      .filter(r => !r.stale && !r.control && exact(r)).map(r => proof?.reason?.(r)).filter(Boolean))] : []
    if (JSON.stringify([next.settlement.invalidated ?? [], next.settlement.rejection_reasons ?? []]) ===
        JSON.stringify([missing, reasons])) return false
    if (missing.length) {
      next.settlement.invalidated = missing
      if (reasons.length) next.settlement.rejection_reasons = reasons
      else delete next.settlement.rejection_reasons
    } else { delete next.settlement.invalidated; delete next.settlement.rejection_reasons }
    return true
  }

  return {
    current: () => active(state),
    settlement: () => state.settlement
      ? { id: state.settlement.id, results: state.settlement.results.length,
          correspondence: state.settlement.correspondence ?? 'ogm',
          ...(state.settlement.invalidated?.length ? { invalidated: state.settlement.invalidated } : {}),
          ...(state.settlement.rejection_reasons?.length ? { rejection_reasons: state.settlement.rejection_reasons } : {}) } : null,
    records(action) {
      if (action === 'status' || action === 'defer') return []
      if (action === 'reconcile')
        return !active(state) && state.settlement ? state.settlement.results : []
      return active(state)?.results ?? []
    },
    reconcile(proof = () => false) {
      const next = structuredClone(state)
      if (reconcileSettlement(next, proof)) publish(next)
      return active(state)
    },
    progress(args, proof = () => false, applicable = null) {
      if (args.action === 'status') {
        const deferred = state.deferred ?? []
        const shownDeferred = deferred.slice(-5).map(({ id, scope, effects, dossier }) => {
          const bounded = boundedStrings(effects, 1, statusLimit.effect)
          return { id: clipText(id, statusLimit.id), scope: statusScope(scope),
            effects: bounded.shown,
            ...(bounded.omitted ? { effects_omitted: bounded.omitted } : {}),
            dossier: clipText(dossier, statusLimit.dossier) }
        })
        return { ok: true, active: statusActive(active(state)),
          settlement: statusSettlement(state.settlement, applicable),
          deferred_count: deferred.length,
          ...(deferred.length > shownDeferred.length
            ? { deferred_omitted: deferred.length - shownDeferred.length } : {}),
          deferred: shownDeferred }
      }
      const next = structuredClone(state)
      let question = active(next)
      const answer = (ok, detail, extra) => ({ ok, detail, active: brief(active(state), proof), ...extra })
      if (args.og_only !== undefined && args.action !== 'settle')
        return answer(false, 'og_only applies only to settle.')
      if (args.action === 'open' || args.action === 'depend') {
        if (args.action === 'open' && question) {
          if (!active(state)) publish(next)
          return answer(false, 'Settle the active investigation first.')
        }
        if (args.action === 'depend' && (!question || question.id !== args.id || !label(args.reason)))
          return answer(false, 'Name the active parent and explain its causal dependency.')
        if (!label(args.question) || !args.scope || !args.effects?.length)
          return answer(false, 'Supply a question, scope and material effects.')
        const child = args.scope.invocations?.gl !== undefined
          ? { ...args.scope, mode: 'gl', invocation_kind: 'function', invocation: args.scope.invocations.gl }
          : { ...args.scope, mode: 'gl', invocation_kind: 'effect',
              effect_occurrence: args.scope.effect_occurrences?.gl }
        const renewed = question?.dependencies?.find(item => matches(item.scope, child))
        question = { id: renewed?.id ?? randomUUID(), question: args.question, effects: renewed?.effects ?? [],
          stage: 'og', results: question?.results.filter(item => item.question === renewed?.id) ?? [] }
        next.questions.push(question)
      } else if (!question || question.id !== args.id && args.action !== 'admit') {
        return answer(false, !question && args.action === 'admit'
          ? 'Advance current O/G evidence or supply an exploratory question.'
          : 'Use the current investigation ID.')
      }
      if (args.action === 'defer') {
        if (!label(args.reason) || !label(args.dossier))
          return answer(false, 'Explain why this investigation is deferred and name its dossier.')
        next.questions.pop()
        const parent = active(next)
        if (parent) parent.stage = 'og'
        const deferred = { id: question.id, question: question.question, scope: question.scope,
          effects: question.effects, reason: args.reason, dossier: args.dossier }
        next.deferred = [...(next.deferred ?? []).slice(-31), deferred]
        publish(next)
        return answer(true, 'Deferred without correspondence', { deferred })
      }

      if (args.scope) {
        const effectScope = question.scope?.effect_occurrences || args.scope.effect_occurrences
        const scope = { ...question.scope, ...args.scope,
          invocations: { ...question.scope?.invocations, ...args.scope.invocations },
          ...(effectScope ? { effect_occurrences: {
            ...question.scope?.effect_occurrences, ...args.scope.effect_occurrences } } : {}) }
        if (![scope.entry, scope.caller].every(value => /^0x[0-9a-f]+$/.test(value)) ||
            !roles.slice(0, 2).every(role => validCount(scope.invocations?.[role]) ||
              validCount(scope.effect_occurrences?.[role])) ||
            !Object.values(scope.invocations ?? {}).every(validCount) ||
            !Object.values(scope.effect_occurrences ?? {}).every(validCount) ||
            (effectScope && !roles.slice(0, 2).every(role =>
              validCount(scope.effect_occurrences?.[role]))))
          return answer(false, 'Supply entry, caller and O/G invocations or effect occurrences. M is optional.')
        if (question.scope && !label(args.reason)) return answer(false, 'Explain the correspondence correction.')
        if (next.questions.slice(0, -1).some(parent => parent.scope.entry === scope.entry &&
          parent.scope.caller === scope.caller &&
          JSON.stringify([parent.scope.invocations?.gl, parent.scope.effect_occurrences?.gl]) ===
          JSON.stringify([scope.invocations?.gl, scope.effect_occurrences?.gl])))
          return answer(false, 'This scope is already an ancestor.')
        question.scope = scope
        question.reason = args.reason
      }
      const knownEffects = reviewedEffects && question.scope?.entry ? reviewedEffects[question.scope.entry] : null
      if (args.replace_effects === true) {
        if (args.action !== 'advance' || !label(args.reason) || !Array.isArray(args.effects) || !args.effects.length)
          return answer(false, 'Replace effects on advance with a reason and non-empty effects.')
        const removed = question.effects.filter(effect => !args.effects.includes(effect))
        const represented = new Set(question.results.flatMap(record => record.effects ?? []))
        if (removed.length && (!Array.isArray(knownEffects) ||
            removed.some(effect => recognizedEffects.has(effect) || represented.has(effect))))
          return answer(false, 'Replace effects only to correct unrecognized names that are not represented in retained evidence; use explicit deferral for limiting scope.')
        question.effects = [...new Set(args.effects)]
        question.reason = args.reason
      } else {
        question.effects = [...new Set([...question.effects, ...(args.effects ?? [])])]
      }
      const warnings = Array.isArray(knownEffects) && Array.isArray(args.effects)
        ? args.effects.filter(effect => !knownEffects.includes(effect)).map(effect =>
          `effect '${effect}' is not in the reviewed comparator for ${question.scope.entry} (known: ${knownEffects.join(', ')}); verify before tracing unless using a candidate contract`)
        : []
      if (args.changed && !label(args.reason)) return answer(false, 'Explain the consequential change.')
      let invalidated = false
      for (const record of question.results) {
        if ((record.question === question.id && args.scope && !record.observations.every(item => matches(question.scope, item))) ||
            (args.changed && (args.changed === 'metal' ? record.pair !== OG : true))) {
          invalidated ||= !record.stale
          record.stale = true
        }
      }
      const closing = args.action === 'settle'
      const ogOnly = closing && args.og_only === true
      const { missing, reviewed } = covered(question, proof, closing && !ogOnly)
      if (missing.some(item => item.startsWith('O/G') || item.startsWith(OG))) question.stage = 'og'
      if (args.action === 'admit' && question.stage === 'metal' && !missing.length) {
        if (args.entry !== undefined && (!normHex(args.entry) || normHex(question.scope?.entry) !== normHex(args.entry)))
          return answer(false, 'Active metal-stage investigation entry does not match requested Metal target; verify O/G for that function first.')
        if (args.caller !== undefined && (!normHex(args.caller) || normHex(question.scope?.caller) !== normHex(args.caller)))
          return answer(false, 'Active metal-stage investigation caller does not match requested Metal target; verify O/G for that caller first.')
        return answer(true)
      }
      if (args.action === 'advance' && !missing.length) question.stage = 'metal'
      if (closing && !missing.length && (ogOnly || question.stage === 'metal') && label(args.dossier)) {
        question.dossier = args.dossier
        question.correspondence = ogOnly ? 'og' : 'ogm'
        next.questions.pop()
        const parent = active(next)
        let replaced
        if (parent) {
          const carried = [...(question.dependencies ?? []), { id: question.id, effects: question.effects, scope: question.scope }]
          const ids = new Set(carried.map(item => item.id))
          parent.dependencies = [...(parent.dependencies ?? []).filter(item => !ids.has(item.id)), ...carried]
          parent.results = [...parent.results.filter(item => !ids.has(item.question)), ...question.results]
        }
        else {
          replaced = next.settlement
          delete question.invalidated
          delete question.rejection_reasons
          next.settlement = question
        }
        publish(next)
        const evidence = question.results.filter(item =>
          !item.stale && exact(item) && proof(item) && (!ogOnly || item.pair === OG)).map(briefResult)
        const detail = ogOnly
          ? 'O/G correspondence for observed binaries; Metal correspondence remains unestablished'
          : 'Correspondence for observed binaries'
        let replacedSummary
        if (replaced) {
          const effects = boundedStrings(replaced.effects, 4, statusLimit.effect)
          replacedSummary = { id: clipText(replaced.id, statusLimit.id),
            correspondence: clipText(replaced.correspondence ?? 'ogm', statusLimit.kind),
            ...(replaced.correspondence === 'og' ? { metal_correspondence: 'unestablished' } : {}),
            scope: statusScope(replaced.scope, true),
            effects: effects.shown,
            ...(effects.omitted ? { effects_omitted: effects.omitted } : {}),
            dossier: clipText(replaced.dossier, statusLimit.dossier),
            ...boundedConcerns(replaced) }
        }
        return answer(true, replaced
          ? `${detail}. A previous settlement was replaced; preserve any material unresolved obligations in dossiers and docs/status.md.`
          : detail, {
          settlement: { id: question.id, correspondence: question.correspondence,
            ...(ogOnly ? { metal_correspondence: 'unestablished' } : {}),
            provenance: reviewed ? 'reviewed' : 'provisional', dossier: args.dossier,
            buildAssociation: 'unverified', evidence },
          ...(replacedSummary ? { replaced_settlement: replacedSummary } : {}),
        })
      }
      publish(next)
      const detail = args.changed && invalidated
        ? 'This call marked prior comparisons stale. Record fresh comparisons, then retry without changed.'
        : 'Investigate the outstanding evidence.'
      return answer(['open', 'depend'].includes(args.action) || args.action === 'advance' && !missing.length,
        missing.length ? detail : undefined, { missing, ...(warnings.length ? { warnings } : {}) })
    },
    observe(id, args, result, reviewed) {
      const question = active(state)
      if (!question || question.id !== id) return
      const identity = result.identity ?? {}
      const observations = [identity.reference, identity.candidate].filter(Boolean)
      const keys = observations.map(observationKey)
      const inputs = [args.reference, args.candidate, args.reference_invocation, args.candidate_invocation]
      const prior = question.results.find(record => record.question === id && record.reviewed === reviewed &&
        Boolean(record.control) === Boolean(args.control) && (keys.length
          ? JSON.stringify(keys) === JSON.stringify(record.keys) : JSON.stringify(inputs) === JSON.stringify(record.inputs)))
      const pair = observations.length ? observations.map(item => item.mode).join('/') : prior?.pair
      const findings = Array.isArray(result.findings) && result.findings.length
      if ((args.control && (reviewed || result.disposition !== 'divergent' || !result.artifact || !findings || !listed(result.failed_effects).length)) ||
          !pairs.includes(pair) || observations.some(item => (args.control ? !item.entry || item.entry !== observations[0].entry : !matches(question.scope, item)) ||
          item.executable_sha256 !== observations[0].executable_sha256) ||
          (exact(result) && (!keys.length || pair !== OG && question.stage !== 'metal'))) return
      const next = structuredClone(state)
      const target = active(next)
      const control = question.results.find(item => item.control && item.id === args.controls &&
        item.contract === identity.contract_sha256 && item.observations.every(obs => obs.entry === observations[0]?.entry))
      const record = { id: prior?.id ?? randomUUID(), question: id, pair, reviewed, inputs,
        keys: keys.length ? keys : prior.keys, observations: keys.length ? observations : prior.observations,
        disposition: result.disposition, input_differences: result.input_differences,
        effects: args.control ? listed(result.failed_effects) :
          listed(result.effects).filter(effect => reviewed || control?.effects.includes(effect)),
        controls: control?.control,
        control: args.control ? result.artifact : undefined,
        contract: identity.contract_sha256, revision: identity.comparator_source?.head,
        findings: result.findings, exclusions: result.excluded_offsets }
      if (prior && discrepancy(prior) && (result.disposition === 'unsupported' ||
          exact(record) && prior.contract !== record.contract && !label(args.reason))) return
      if (exact(record) && record.effects.length && label(args.reason)) {
        for (const old of target.results.filter(item => args.supersedes?.includes(item.id) && discrepancy(item)))
          if (old.question === id && old.pair === pair && old.reviewed === reviewed) old.resolved = { by: record.id, reason: args.reason }
      }
      if (prior) target.results.splice(question.results.indexOf(prior), 1, record)
      else target.results.push(record)
      publish(next)
      return record.id
    },
  }
}
