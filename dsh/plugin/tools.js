/** Native scientific tools over the repository's existing Python CLIs.
 *
 * Model-supplied paths are relative to the bound candidate workspace. Python
 * owns scientific validation and result classification; there is no Python
 * tool dispatcher.
 */
import { randomBytes } from 'node:crypto'
import { lstatSync, mkdirSync, readdirSync, realpathSync, statSync } from 'node:fs'
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'

import { confined, inside, ToolError } from './session.js'

const ENVIRONMENT = new Set(['PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM',
  'JAVA_HOME', 'GHIDRA_INSTALL', 'EU4_RESEARCH_CORPUS', 'EU4_GHIDRA_TMP'])
const OPERATIONS = ['resolve', 'search_text', 'function', 'decompile', 'callers',
  'callees']

const isRecord = value => value !== null && typeof value === 'object' && !Array.isArray(value)
const describeError = error => error instanceof Error ? error.message : String(error)
const problems = operational => Array.isArray(operational.problems)
  ? operational.problems.map(String).filter(Boolean).join('; ') : ''

const operationalResult = (failure, settlement = null, value = null) => ({ kind: 'operational',
  failure, settlement, acquisition: value?.acquisition ?? null, report: value?.report ?? null })

function classifyLive(value) {
  const operational = value?.operational
  if (!isRecord(value) || !isRecord(operational)
      || typeof operational.ok !== 'boolean' || typeof operational.settled !== 'boolean'
      || (operational.problems !== undefined && !Array.isArray(operational.problems))
      || (value.request_error !== undefined && typeof value.request_error !== 'boolean'))
    return operationalResult('live acquisition returned no explicit settlement or malformed operational fields')
  const acquisition = value.acquisition ?? null
  if (value.request_error === true) {
    const notStarted = operational.process_outcome === 'not_started'
      || operational.execution_outcome === 'not_started'
    return operational.ok === false && operational.settled === true && notStarted && acquisition === null
      ? { kind: 'request', acquisition, report: value.report ?? null }
      : operationalResult('live request refusal did not establish a settled pre-launch state')
  }
  if (operational.settled !== true)
    return operationalResult([problems(operational), 'live acquisition settlement was not established']
      .filter(Boolean).join('; '), operational, value)
  return operational.ok === true ? { kind: 'ok', acquisition, report: value.report ?? null }
    : operationalResult(problems(operational) || 'operational result was not admitted', operational, value)
}

const RESEARCH_STATUSES = 'present absent ambiguous not_decompiled invalid unavailable identity_mismatch'.split(' ')
const EMULATE_STATUSES = 'completed incomplete unsupported execution_error invalid unavailable identity_mismatch timeout'.split(' ')
const contracts = {
  eu4_research: value => OPERATIONS.includes(value.operation)
    && RESEARCH_STATUSES.includes(value.status),
  eu4_emulate: value => value.operation === 'emulate'
    && EMULATE_STATUSES.includes(value.status),
  eu4_replay: value => ['completed', 'unsupported', 'invalid_input', 'failed',
    'timeout'].includes(value.execution) && typeof value.ok === 'boolean',
  eu4_compare: value => typeof value.exact === 'boolean'
    && (value.status === undefined ? Number.isInteger(value.pixels)
      : ['exact', 'divergent', 'incomplete'].includes(value.status)),
  eu4_translate: value => value.format_version === 1 && Array.isArray(value.programs),
  eu4_function_compare: value => value.format === 'eu4-function-differential/v2'
    && ['agree', 'differ', 'incomplete', 'error'].includes(value.verdict)
    && typeof value.function === 'string',
  eu4_live_compare: value => ['exact', 'divergent', 'incomplete', 'incomparable',
    'unsupported'].includes(value.disposition),
  eu4_qualify: value => ['pass', 'fail', 'focused-exact', 'focused-fail']
    .includes(value.verdict) && Array.isArray(value.cases)
    && typeof value.candidate_commit === 'string' && typeof value.validator_commit === 'string',
  eu4_inspect: value => value.diagnostic === true
    && (isRecord(value.source) !== isRecord(value.inspector_source))
    && (typeof value.evidence_root === 'string'
      || (typeof value.input === 'string' && typeof value.sha256 === 'string')),
}

function validProofResult(value, expectedIds) {
  if (value.disposition !== 'exact' || !Array.isArray(value.applicable) || !isRecord(value.rejected))
    return false
  const seen = new Set()
  for (const id of value.applicable) {
    if (typeof id !== 'string' || !expectedIds.has(id) || seen.has(id)) return false
    seen.add(id)
  }
  for (const [id, reason] of Object.entries(value.rejected)) {
    if (typeof reason !== 'string' || !reason || !expectedIds.has(id) || seen.has(id)) return false
    seen.add(id)
  }
  return seen.size === expectedIds.size
}

function classifyStatic(definition, value) {
  if (value.operational !== undefined) {
    const operational = value.operational
    if (!isRecord(operational)
        || (operational.ok !== undefined && typeof operational.ok !== 'boolean')
        || (operational.settled !== undefined && typeof operational.settled !== 'boolean')
        || (operational.problems !== undefined && !Array.isArray(operational.problems)))
      return operationalResult('malformed operational fields')
    if (operational.ok === false || operational.settled === false)
      return operationalResult(problems(operational) || 'operational result was not admitted',
        operational, value)
  }
  if (['unavailable', 'identity_mismatch', 'timeout'].includes(value.status))
    return operationalResult(value.detail || `status ${value.status}`)
  const prerequisite = Array.isArray(value.cases) && value.cases.find(entry => isRecord(entry) && (
    ['missing_toolchain', 'missing_evidence', 'inapplicable_environment'].includes(entry.status)
    || (entry.status === 'invalid_provenance' && entry.id !== 'candidate')))
  if (prerequisite)
    return operationalResult(`qualification prerequisite failed: report=${value.report ?? 'unknown'}; `
      + `case=${prerequisite.id}; status=${prerequisite.status}; reason=${
        Array.isArray(prerequisite.problems) ? prerequisite.problems.map(String).join('; ') : ''}`,
    null, value)
  if (!contracts[definition.name]?.(value)
      || (definition.expectedProofIds && !validProofResult(value, definition.expectedProofIds)))
    return { ...operationalResult(`${definition.name} returned an unrecognized result`), candidateOutput: true }
  if (value.status === 'invalid') return { kind: 'request', message: value.detail ?? 'invalid request' }
  return value.request_error === true ? { kind: 'request' } : { kind: 'ok' }
}

function classify(definition, result) {
  if (!result.failure) return definition.live ? classifyLive(result.value) : classifyStatic(definition, result.value)
  const detail = describeError(result.failure)
  const request = result.failure instanceof ToolError && !result.failure.operational
  if (definition.live) return operationalResult(request
    ? `live acquisition settlement was not established: ${detail}` : detail)
  return request ? { kind: 'request', message: detail } : operationalResult(detail)
}

const required = (value, name) => {
  if (typeof value !== 'string' || !value || value.includes('\0')) {
    throw new ToolError(`${name} must be a non-empty string`)
  }
  return value
}
const present = (value, name) => {
  if (value === undefined || value === null) throw new ToolError(`${name} is required`)
  return String(value)
}
const invalidPath = error => ['ENOENT', 'ENOTDIR', 'ELOOP', 'ENAMETOOLONG', 'EINVAL']
  .includes(error?.code)
function candidate(value, name, config) {
  const path = resolve(config.roots.candidate, required(value, name))
  const refused = () => new ToolError(`${name} must be a candidate-relative path inside the workspace`)
  if (isAbsolute(value) || !inside(config.roots.candidate, path)) throw refused()
  try {
    let ancestor = path
    while (ancestor !== config.roots.candidate && !lstatSync(ancestor, { throwIfNoEntry: false })) {
      ancestor = dirname(ancestor)
    }
    if (!inside(realpathSync(config.roots.candidate), realpathSync(ancestor))) throw refused()
  } catch (error) {
    if (error instanceof ToolError) throw error
    if (invalidPath(error)) throw refused()
    throw error
  }
  return path
}

/** A model-supplied input may also name the one agent-readable diagnostic class. */
function source(value, name, config, kind = 'file') {
  const prefix = 'evidence:'
  if (!value.startsWith(prefix)) {
    try { return candidate(value, name, config) } catch (error) {
      if (error instanceof ToolError)
        throw new ToolError(`${name} must be a candidate-relative path inside the workspace or evidence:<path> (relative to research/)`)
      throw error
    }
  }
  const relativePath = value.slice(prefix.length)
  const base = resolve(config.evidenceRoot, 'research')
  const refused = () => new ToolError(
    `${name} must name an admitted diagnostic reference under evidence:<path> (relative to research/, e.g. evidence:dsh-trace-<id>; omit leading 'research/')`)
  if (!relativePath || isAbsolute(relativePath) ||
      relativePath.split(/[\\/]/).some(part => part === '..')) throw refused()
  const path = resolve(base, relativePath)
  if (!inside(base, path)) throw refused()
  let resolved, stats
  try {
    resolved = realpathSync(path)
    stats = statSync(resolved)
  } catch (error) {
    if (error instanceof ToolError) throw error
    if (invalidPath(error)) throw refused()
    throw error
  }
  const realBase = realpathSync(base)
  if (!inside(realBase, resolved)) throw refused()
  const member = relative(realBase, resolved)
  if (config.acquisition && !config.acquisition.test(member.split(sep)[0])
      && !config.diagnostics.some(root => inside(resolve(realBase, root), resolved))) throw refused()
  const admitted = kind === 'directory' ? stats.isDirectory() : stats.isFile()
  if (!admitted) {
    if (kind === 'directory' && stats.isFile())
      throw new ToolError(`${name} must name an admitted diagnostic reference directory, not a file (omit trailing filename like /workload.json)`)
    throw refused()
  }
  if (kind === 'directory') verifyEvidenceTree(resolved, realBase, refused)
  return path
}
function retained(value, name, config) {
  if (typeof value !== 'string' || !value.startsWith('evidence:')) {
    throw new ToolError(`${name} must name a retained acquisition under evidence:<path>`)
  }
  return source(value, name, config, 'directory')
}
/** Reject symlinks and entries resolving outside the admitted diagnostic class. */
function verifyEvidenceTree(root, base, refused) {
  const pending = [root]
  let entries = 0
  while (pending.length) {
    const current = pending.pop()
    for (const entry of readdirSync(current, { withFileTypes: true })) {
      if (++entries > 20000 || entry.isSymbolicLink() || entry.name.toLowerCase() === '.git') throw refused()
      const child = join(current, entry.name)
      const real = realpathSync(child)
      if (!inside(base, real)) throw refused()
      if (entry.isDirectory()) pending.push(child)
    }
  }
}

const optional = (argv, flag, value) => value === undefined ? argv : [...argv, flag, String(value)]

/** An array of strings, accepting a JSON-encoded array from the model. */
function strings(value, name) {
  let items = value
  if (typeof value === 'string') {
    try { items = JSON.parse(value) } catch {
      throw new ToolError(`${name} must be an array of strings`)
    }
  }
  if (!Array.isArray(items) || items.some(item => typeof item !== 'string' ||
      item.length === 0)) {
    throw new ToolError(`${name} must be an array of strings`)
  }
  return items
}

export const DEFINITIONS = [
  {
    name: 'eu4_research',
    description: 'Static research over retained Ghidra pseudocode: resolve (symbol or 0x RVA), search_text, '
      + 'function, decompile, callers, callees. Try {"operation":"decompile","target":"_GfxInit","limit":1200}. '
      + 'Only unavailable/identity_mismatch indicate corpus failure.',
    parameters: {
      operation: { type: 'string', enum: OPERATIONS, required: true,
        description: 'resolve/function/callers/callees: exact symbol or 0x RVA; '
          + 'decompile: exact symbol or 0x RVA; search_text: FTS5 query over pseudocode.' },
      target: { type: 'string', required: true,
        description: 'Exact symbol, 0x-prefixed function-entry RVA, or FTS5 search expression.' },
      offset: { type: 'integer', description: 'Zero-based page offset or pseudocode character offset.' },
      limit: { type: 'integer', description: 'Rows 1–256 (default 20 for resolve/search, otherwise 100), decompile characters 1–16384 (default 8000).' },
      out: { type: 'string', description: 'Fresh candidate-relative directory for retained result JSON.' },
    },
    module: 'tools.research',
    argv: (args, config) => {
      const argv = [present(args.operation, 'operation'), required(args.target, 'target')]
      for (const key of ['offset', 'limit'])
        if (args[key] !== undefined) argv.push(`--${key}`, String(args[key]))
      if (args.out !== undefined) argv.push('--out', candidate(args.out, 'out', config))
      return argv
    },
  },
  {
    name: 'eu4_replay',
    description: 'Replay one retained workload through the development host (backend gl|metal; input candidate-relative '
      + 'or evidence:<path>; optional fresh out, program, observations). Returns the output directory.',
    parameters: {
      backend: { type: 'string', enum: ['gl', 'metal'], required: true },
      input: { type: 'string', required: true,
        description: 'Candidate-relative or evidence:<path> workload directory (not workload.json).' },
      out: { type: 'string', description: 'Fresh candidate-relative directory. Defaults to a unique path under .build.' },
      program: { type: 'string', description: 'Derived Metal program.json file (e.g. .build/translated/program.json).' },
      observations: { type: 'array', items: { type: 'string' },
        description: 'Ordered operation:target, operation:texture:index:level or operation:destination observations (for multi-draw GL replay, pass e.g. ["<last-op>:0"] to avoid per-draw dumps).' },
      stop_after: { type: 'integer', description: 'Execute through this zero-based operation.' },
      timeout: { type: 'number' },
    },
    module: 'tools.replay',
    argv: (args, config) => {
      const argv = [
        '--backend', present(args.backend, 'backend'),
        '--input', source(args.input, 'input', config, 'directory'),
        '--out', candidate(args.out ?? freshOutput('.build'), 'out', config),
        ...(args.program === undefined ? [] : ['--program', candidate(args.program, 'program', config)]),
      ]
      for (const observation of args.observations ?? [])
        argv.push('--observe', required(observation, 'observations'))
      return optional(optional(argv, '--stop-after', args.stop_after), '--timeout', args.timeout)
    },
  },
  {
    name: 'eu4_compare',
    description: 'Diagnostically compare two images (reference/actual, width, height, layouts, origins) or ordered '
      + 'observation manifests (reference_manifest/actual_manifest, first_operation, operation_count). Retained frames and GPU destinations use the reviewed comparator.',
    parameters: {
      reference: { type: 'string' }, actual: { type: 'string' },
      width: { type: 'integer' }, height: { type: 'integer' },
      reference_layout: { type: 'string' }, reference_origin: { type: 'string' },
      actual_layout: { type: 'string' }, actual_origin: { type: 'string' },
      stability_references: { type: 'array', items: { type: 'string' },
        description: 'Additional retained original frames used with reference to build an O-only mask.' },
      held_out: { type: 'string', description: 'Independent retained original frame for stability validation.' },
      minimum_stable_percent: { type: 'number' },
      reference_manifest: { type: 'string' }, actual_manifest: { type: 'string' },
      first_operation: { type: 'integer' }, operation_count: { type: 'integer' },
      supersedes: { type: 'array', items: { type: 'string' } },
      reason: { type: 'string', description: 'Why this exact GPU comparison resolves a prior discrepancy.' },
    },
    module: 'tools.compare',
    argv: (args, config) => {
      const reviewed = typeof args.actual === 'string' && args.actual.startsWith('evidence:')
      const argv = reviewed ? ['--reviewed-frames', config.integrationCommit] : []
      for (const name of ['reference', 'reference_manifest'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, source(args[name], name, config))
      for (const name of ['actual', 'actual_manifest'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, (reviewed && name === 'actual' ? source : candidate)(args[name], name, config))
      for (const [flag, paths] of [['--stability-reference', args.stability_references ?? []],
        ['--held-out', args.held_out === undefined ? [] : [args.held_out]]]) {
        for (const path of paths) {
          if (typeof path !== 'string' || !path.startsWith('evidence:'))
            throw new ToolError(`${flag} requires a retained original frame.`)
          argv.push(flag, source(path, flag, config))
        }
      }
      if (args.minimum_stable_percent !== undefined)
        argv.push('--minimum-stable-percent', String(args.minimum_stable_percent))
      for (const name of ['width', 'height', 'first_operation', 'operation_count'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, present(args[name], name))
      for (const name of ['reference_layout', 'reference_origin', 'actual_layout', 'actual_origin'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, required(args[name], name))
      return argv
    },
  },
  {
    name: 'eu4_emulate',
    description: 'Run one bounded emulated-original experiment from a candidate-relative JSON request (entry_rva, '
      + 'end_rva, max_steps, optional scope/return_rva/registers/regions) into fresh out; invalid request, unsupported undeclared access, unavailable missing Ghidra/JAVA/project.',
    parameters: {
      request: { type: 'string', required: true },
      out: { type: 'string', required: true },
      timeout: { type: 'number' },
    },
    module: 'tools.emulate',
    argv: (args, config) => {
      const argv = ['--request', candidate(args.request, 'request', config)]
      if (args.out !== undefined) argv.push('--out', candidate(args.out, 'out', config))
      return optional(argv, '--timeout', args.timeout)
    },
  },
  {
    name: 'eu4_function_compare',
    description: 'Diagnostically compare a candidate function experiment (function, experiment JSON, out) with an '
      + 'authentic gl observation under evidence:<path> or the emulated original; verdict agree/differ/error/incomplete.',
    parameters: {
      function: { type: 'string', required: true },
      experiment: { type: 'string', required: true },
      observation: { type: 'string',
        description: 'Retained authentic trace acquisition under evidence:<id> in gl mode; '
          + 'omit to use the emulated original.' },
      invocation: { type: 'integer' },
      host: { type: 'string' },
      out: { type: 'string', required: true },
    },
    module: 'tools.function_differential',
    argv: (args, config) => {
      const argv = ['--function', required(args.function, 'function'),
        '--experiment', candidate(args.experiment, 'experiment', config),
        '--out', candidate(args.out, 'out', config)]
      if (args.observation !== undefined)
        argv.push('--observation', retained(args.observation, 'observation', config))
      if (args.host !== undefined) argv.push('--host', candidate(args.host, 'host', config))
      return optional(argv, '--invocation', args.invocation)
    },
  },
  {
    name: 'eu4_live_compare',
    description: 'Diagnostic O/G, G/M or O/M comparison. {"reference":"evidence:dsh-trace-<id>","candidate":"evidence:dsh-trace-<id>","out":".build/new-pair"}. '
      + 'Optional reference_invocation/candidate_invocation pair explicitly shifted post-init invocations with matching caller_rva. '
      + 'Check disposition before porting. input_differences are entry values [reference,candidate] to investigate upstream.',
    parameters: {
      reference: { type: 'string', required: true },
      candidate: { type: 'string', required: true },
      out: { type: 'string', description: 'Fresh candidate output directory. Required for candidate comparison.' },
      reviewed: { type: 'boolean', description: 'Use only the read-only integration comparator. Omit out.' },
      controls: { type: 'string', description: 'Recorded negative control ID for this comparator. The exact comparison is the positive control.' },
      control: { type: 'boolean', description: 'Run a candidate comparison with known incorrect observations and retain its divergent result as a negative control.' },
      supersedes: { type: 'array', items: { type: 'string' } },
      reason: { type: 'string', description: 'Why this exact result addresses the named prior discrepancies.' },
      reference_invocation: { type: 'integer', description: 'Optional 1-based invocation number (1–1000000) selected from reference.' },
      candidate_invocation: { type: 'integer', description: 'Optional 1-based invocation number (1–1000000) selected from candidate.' },
    },
    module: 'validation.function_compare',
    argv: (args, config) => {
      const argv = ['--reference', retained(args.reference, 'reference', config),
        '--candidate', retained(args.candidate, 'candidate', config)]
      if (args.reviewed) {
        if (args.out !== undefined) throw new ToolError('Reviewed comparisons return JSON only.')
        if (args.control) throw new ToolError('Run the negative control through the candidate comparator.')
      } else {
        argv.push('--out', candidate(args.out, 'out', config))
      }
      for (const [key, flag] of [['reference_invocation', '--reference-invocation'],
        ['candidate_invocation', '--candidate-invocation']]) {
        if (args[key] !== undefined) {
          if (!Number.isInteger(args[key]) || args[key] < 1 || args[key] > 1000000)
            throw new ToolError(`${key} must be a JSON integer from 1 to 1000000`)
          argv.push(flag, String(args[key]))
        }
      }
      return argv
    },
  },
  {
    name: 'eu4_capture',
    live: true,
    description: 'Acquire verified observations in the operator-bound display. With mode gl, gl-live, gl-shadow or metal-live, '
      + 'pass {"selection":{"present_indices":[1,302,613]}} for selected engine presentations, or '
      + '{"selection":{"present_indices":[1,2],"intent":"workload"}} for the bounded replayable startup stream. '
      + 'Select a resolve using function "_GfxResolve", caller_rva, occurrence, resource "destination" and phase "after". '
      + 'Select a direct clear with start_clear and an explicit caller_rva; use site clear or all for gl-live. With mode gl-shadow, selection is bounded by duration_ms and max_bytes (defaults 30 s / 256 MiB). '
      + 'For multi-submission or partial-clear metal-live captures past startup uploads, pass max_bytes: 2147483648 if needed. '
      + 'Reports operational settlement and scientific outcome separately.',
    parameters: {
      request: { type: 'string', description: 'Candidate-relative prepared directory from tools.capture prepare (omit when mode is supplied).' },
      explore: { type: 'string', description: 'Concrete exploratory question for experimental Metal execution.' },
      mode: { type: 'string', enum: ['metal-live', 'gl', 'gl-live', 'gl-shadow'], description: 'Run Metal, original GL, reconstructed GL or a reconstructed-GL/O shadow directly.' },
      prepared_association: { type: 'string', description: 'Admitted prepared association (evidence:<path> or candidate-relative) for direct metal-live.' },
      site: { type: 'string', description: 'Reconstructed GL installation selector, including all.' },
      selection: { type: 'object', additionalProperties: true,
        description: 'Shared presentation or logical resource selection, optionally bounded by duration_ms and max_bytes.' },
    },
    module: 'tools.capture',
    root: config => config.roots.integration,
    privileged: true,
    argv: (args, config) => {
      if (!config.live?.capture) throw new ToolError('the operator-bound rendering capture configuration is absent', true)
      const operator = { ...config.live.capture }
      if (config.session.science)
        operator.scientificMetal = config.scientificMetal
      if (config.live.candidateGl) operator.candidateGl = config.live.candidateGl
      if (args.mode !== undefined && !['metal-live', 'gl', 'gl-live', 'gl-shadow'].includes(args.mode))
        throw new ToolError('mode must be metal-live, gl, gl-live or gl-shadow when supplied')
      if (args.mode !== undefined && args.request !== undefined)
        throw new ToolError(`request cannot be combined with direct mode ${args.mode}`)
      if (args.prepared_association !== undefined && args.mode !== 'metal-live')
        throw new ToolError('prepared_association requires mode metal-live')
      if (args.selection !== undefined && (args.mode === undefined || !isRecord(args.selection)))
        throw new ToolError('selection requires mode gl, gl-live, gl-shadow or metal-live and a JSON object')
      if (args.site !== undefined && !['gl-live', 'gl-shadow'].includes(args.mode)) throw new ToolError('site requires mode gl-live or gl-shadow')
      const selection = args.selection === undefined ? [] : ['--selection', JSON.stringify(args.selection)]
      if (args.mode === 'metal-live')
        return ['acquire-metal', JSON.stringify(operator), ...selection, ...(args.prepared_association === undefined
          ? [] : ['--prepared-association', required(args.prepared_association, 'prepared_association')])]
      if (args.mode === 'gl' || args.mode === 'gl-live' || args.mode === 'gl-shadow')
        return ['acquire-gl', JSON.stringify(operator), ...(args.mode !== 'gl' ? ['--mode', args.mode] : []),
          ...optional([], '--site', args.site), ...selection]
      return ['acquire', candidate(args.request, 'request', config), JSON.stringify(operator)]
    },
  },
  {
    name: 'eu4_trace',
    live: true,
    description: 'Acquire one function observation in the operator-authorized session: mode gl|gl-live|metal-live; '
      + 'function and 0x function-entry rva. gl-live/metal-live need replacement. Memory name[@exit]=source:offset:size[:indirect] covers both phases unless @exit. '
      + 'Example fields {"registers":["rdi"],"memory":["handle=rdi:0:8"]}. Omit invocation and count for the first call.',
    parameters: {
      function: { type: 'string', required: true },
      rva: { type: 'string', required: true },
      mode: { type: 'string', enum: ['gl', 'gl-live', 'metal-live'], required: true },
      explore: { type: 'string', description: 'Concrete exploratory question for experimental Metal execution.' },
      replacement: { type: 'string' },
      registers: { type: 'array', items: { type: 'string' } },
      memory: { type: 'array', items: { type: 'string' } },
      site: { type: 'string', description: 'Bounded reconstructed-GL installation selector.' },
      prepared_association: { type: 'string',
        description: 'Admitted prepared association: evidence:<path>, candidate-relative or authorized absolute path.' },
      invocation: { type: 'integer', description: 'JSON integer 1–1000000, default 1.' },
      count: { type: 'integer', description: 'JSON integer 1–64, default 1.' },
      caller_rva: { type: 'string', description: 'Optional 0x-prefixed caller return RVA filter; invocation/count apply to matching hits.' },
    },
    module: 'tools.trace',
    root: config => config.roots.integration,
    privileged: true,
    argv: (args, config) => {
      const live = config.live
      if (!live?.capture) throw new ToolError('the operator-bound live launch envelope is absent', true)
      // The trace envelope is constructed explicitly: a rendering candidate
      // binding inherited from the capture configuration never selects the
      // library this observation executes.
      const operator = { ...live.capture }
      delete operator.candidate
      const mode = args.mode === 'gl-live' ? ['gl', live.candidateGl]
        : args.mode === 'metal-live' ? ['metal', live.capture.candidate] : undefined
      if (mode) {
        if (!mode[1]) {
          throw new ToolError(args.mode === 'gl-live'
            ? 'no operator-authorized reconstructed-GL candidate is bound'
            : 'no operator-authorized Metal candidate is bound')
        }
        if (args.replacement === undefined) throw new ToolError(
          'replacement is required for gl-live/metal-live (normalized export symbol from renderer/live/eu4_gl_live.cpp or eu4_metal_live.mm)')
        operator.candidate = mode[1]
        operator.candidateRole = mode[0]
      }
      const argv = ['--operator', JSON.stringify(operator),
        '--function', required(args.function, 'function'),
        '--rva', required(args.rva, 'rva'), '--mode', required(args.mode, 'mode')]
      if (args.replacement !== undefined) argv.push('--replacement-symbol',
        required(args.replacement, 'replacement'))
      if (args.site !== undefined) {
        if (typeof args.site !== 'string' || !/^[A-Za-z0-9_.-]{1,64}$/.test(args.site))
          throw new ToolError('site must be a bounded installation selector')
        if (args.mode !== 'gl-live') throw new ToolError('site applies only to gl-live execution')
        argv.push('--site', args.site)
      }
      for (const [key, maximum] of [['invocation', 1000000], ['count', 64]]) {
        if (args[key] !== undefined &&
            (!Number.isInteger(args[key]) || args[key] < 1 || args[key] > maximum)) {
          throw new ToolError(`${key} must be a JSON integer from 1 to ${maximum} (omit for default 1 or use an unquoted number)`)
        }
      }
      for (const [flag, key] of [['--observe-register', 'registers'], ['--observe-memory', 'memory']])
        for (const item of args[key] === undefined ? [] : strings(args[key], key)) argv.push(flag, item)
      if (args.caller_rva !== undefined) {
        if (typeof args.caller_rva !== 'string' || !/^0[xX][0-9a-fA-F]{1,12}$/.test(args.caller_rva))
          throw new ToolError('caller_rva must be a 0x-prefixed hexadecimal RVA')
        argv.push('--caller-rva', args.caller_rva)
      }
      if (args.prepared_association !== undefined) argv.push('--prepared-association',
        required(args.prepared_association, 'prepared_association'))
      return optional(optional(argv, '--invocation', args.invocation), '--count', args.count)
    },
  },
  {
    name: 'eu4_inspect',
    description: 'Inspect a retained workload (operation, resource or program), native-trace acquisition (dsh-trace-*), '
      + 'exclusive-Metal capture (dsh-metal-* or dsh-metal-*/metal-live; supports negative offset for tail events), '
      + 'GL capture (dsh-capture-* or dsh-gl-*), or prepared program association (e3b-*) from declared metadata; '
      + 'omit input to list evidence, e.g. {"limit":5,"offset":0}. Prefix retained research entries with evidence:.',
    parameters: {
      input: { type: 'string' },
      operation: { type: 'integer' },
      resource: { type: 'string' },
      program: { type: 'string' },
      kind: { type: 'string', enum: ['trace', 'gl-capture', 'metal-capture'],
        description: 'Filter discovery listing by acquisition kind.' },
      mode: { type: 'string', enum: ['gl', 'gl-live', 'metal-live'],
        description: 'Filter discovery listing by execution mode.' },
      function: { type: 'string', description: 'Filter discovery listing by requested function name.' },
      caller_rva: { type: 'string', description: 'Filter discovery listing by requested caller RVA (hex or decimal).' },
      limit: { type: 'integer' },
      offset: { type: 'integer' },
    },
    module: 'tools.evidence',
    argv: (args, config) => {
      if (args.input === undefined) {
        if (args.operation !== undefined || args.resource !== undefined || args.program !== undefined)
          throw new ToolError('inspection selectors require input')
        let argv = optional(optional([], '--limit', args.limit), '--offset', args.offset)
        for (const key of ['kind', 'mode', 'function', 'caller_rva'])
          argv = optional(argv, `--${key.replaceAll('_', '-')}`, args[key])
        return argv
      }
      if (['kind', 'mode', 'function', 'caller_rva'].some(key => args[key] !== undefined))
        throw new ToolError('discovery filters apply only when input is omitted')
      const argv = ['--input', source(args.input, 'input', config, 'directory')]
      if (args.operation !== undefined) argv.push('--operation', present(args.operation, 'operation'))
      if (args.resource !== undefined) argv.push('--resource', required(args.resource, 'resource'))
      if (args.program !== undefined) argv.push('--program', required(args.program, 'program'))
      return optional(optional(argv, '--limit', args.limit), '--offset', args.offset)
    },
  },
  {
    name: 'eu4_translate',
    description: 'Translate a retained workload GLSL program set into derived Metal artifacts. Returns the output directory.',
    parameters: {
      input: { type: 'string', required: true, description: 'Candidate-relative or evidence:<path> workload directory.' },
      out: { type: 'string', description: 'Fresh candidate-relative directory. Defaults to a unique path under .build.' },
    },
    module: 'tools.shader_translate',
    argv: (args, config) => [
      '--input', source(args.input, 'input', config, 'directory'),
      '--out', candidate(args.out ?? freshOutput('.build'), 'out', config),
    ],
  },
  {
    name: 'eu4_qualify',
    description: 'Submit the last settled clean candidate checkpoint to the approved independent validator '
      + '(offline ALLOWLIST against pinned TRUSTED_ABI; optional case id); host/validator prerequisites terminate, '
      + 'candidate provenance/scientific failures return fail.',
    parameters: { case: { type: 'string' } },
    module: 'validation.qualify',
    root: config => config.roots.validator,
    privileged: true,
    argv: async (args, config) => {
      let out
      try { out = freshOutput(join(config.evidenceRoot, 'qualification'), true) } catch (error) {
        throw new ToolError(`qualification output root is unavailable: ${describeError(error)}`, true)
      }
      const commit = await config.session.qualificationTarget()
      const argv = ['--candidate', config.roots.candidate, '--commit', commit,
        '--validator-commit', config.validatorCommit, '--out', out, '--json-summary']
      return optional(argv, '--case', args.case === undefined ? undefined : required(args.case, 'case'))
    },
  },
]

function freshOutput(base, create = false) {
  if (create) mkdirSync(base, { recursive: true })
  return join(base, `dsh-${Date.now()}-${randomBytes(4).toString('hex')}`)
}

function environment(definition, config) {
  const cleared = Object.fromEntries(Object.keys(process.env).map(key => [key, undefined]))
  const bound = definition.privileged ? config.qualifierEnvironment
    : Object.fromEntries(Object.entries(process.env).filter(([key]) => ENVIRONMENT.has(key)))
  return { ...cleared, ...bound, EU4_EVIDENCE_ROOT: config.evidenceRoot,
    ...(config.researchCorpus ? { EU4_RESEARCH_CORPUS: config.researchCorpus } : {}) }
}

function parameterSchema(spec) {
  const properties = {}, required = []
  for (const [key, field] of Object.entries(spec ?? {})) {
    const { required: isRequired, ...schema } = field
    properties[key] = schema
    if (isRequired) required.push(key)
  }
  return { type: 'object', properties, ...(required.length ? { required } : {}),
    additionalProperties: false }
}

const progressTool = {
  name: 'eu4_progress',
  description: 'Inspect status or open, expand, defer or settle the active scientific investigation. Use action "status" for read-only state (no proof check). Advance to Metal after O/G; once G/M and O/M pass, call settle directly (no second advance needed). Pass og_only: true on settle to close O/G correspondence while leaving Metal correspondence unestablished. Report changed and reason before collecting fresh comparisons, then advance without changed. Pass replace_effects: true with id, reason and non-empty effects on advance to replace unrecognized mistaken effect names without dropping established obligations or retained evidence. Pass id, reason and dossier to defer without credit.',
  parameters: {
    action: { type: 'string', enum: ['status', 'open', 'depend', 'advance', 'settle', 'defer'], required: true },
    id: { type: 'string' }, question: { type: 'string' }, reason: { type: 'string' },
    scope: { type: 'object', properties: {
      entry: { type: 'string' }, caller: { type: 'string' },
      invocations: { type: 'object', properties: Object.fromEntries(
        ['gl', 'gl-live', 'metal-live'].map(role => [role, { type: 'integer' }])) },
      effect_occurrences: { type: 'object', properties: Object.fromEntries(
        ['gl', 'gl-live', 'metal-live'].map(role => [role, { type: 'integer' }])) },
    } },
    effects: { type: 'array', items: { type: 'string' }, maxItems: 32 },
    replace_effects: { type: 'boolean' },
    og_only: { type: 'boolean', description: 'On settle: close an O/G-verified investigation (correspondence: "og") without Metal comparisons; Metal correspondence remains unestablished.' },
    /* clear-target-pixels requires effect_occurrences for the executed _GfxClear
       boundary; unqualified diagnostic observations cannot advance. */
    changed: { type: 'string', enum: ['gl', 'metal', 'contract'] }, dossier: { type: 'string' },
  },
}

export const activeDefinitions = config => [...DEFINITIONS.filter(definition =>
  (config?.emulateAvailable !== false || definition.name !== 'eu4_emulate') &&
  (Boolean(config?.live?.capture) || !definition.live)),
  ...(config?.integrationCommit ? [progressTool] : [])]

export function mountTools(ctx, config) {
  config.session?.setProofCheck?.((agent, records, signal) =>
    evaluateProof(ctx, config, records, { agent, signal }))
  const active = activeDefinitions(config)
  for (const definition of active) {
    ctx.effect(() => ctx.tools.register({
      name: definition.name, description: definition.description,
      parameters: parameterSchema(definition.parameters),
      output: { schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }] },
      execute: async (args, exec) => JSON.parse(JSON.stringify(await invoke(ctx, config, definition, args ?? {}, exec))),
    }))
  }
  ctx.logger.info(`Mounted ${active.length} EU4 scientific tools with ${config.python}`)
}

const SANDBOX_FAILURE = /eu4-seatbelt:|sandbox-exec:/

function candidateOutputError(message, stderr) {
  const error = new ToolError(message, true)
  error.candidateOutput = !SANDBOX_FAILURE.test(stderr)
  error.stderr = stderr
  return error
}

function tracebackPaths(stderr, workspace) {
  if (!stderr) return []
  const roots = new Set([workspace])
  try { roots.add(realpathSync(workspace)) } catch {}
  const found = []
  for (const match of stderr.matchAll(/File "([^"]+)"/g)) {
    const file = match[1]
    for (const root of roots) {
      if (inside(root, file)) found.push(relative(root, file).replaceAll('\\', '/'))
    }
  }
  return found
}

function decodeWorker(definition, worker, outcome) {
  const stdout = worker.collected.stdout.readFrom(0)
  const stderr = worker.collected.stderr.readFrom(0).text
  if (stdout.lossy) throw new ToolError('scientific tool output exceeded its response limit', true)
  if (outcome.exitCode === 2) {
    const diagnostic = stderr.trim() || stdout.text.trim().slice(0, 500) || 'no diagnostic'
    if (definition.name === 'eu4_qualify'
        && !stdout.text.trim().startsWith('qualification refused: execution_error: unknown case '))
      throw new ToolError(
        `${definition.name} failed before producing a qualification report (exit 2): ${diagnostic}`, true)
    throw new ToolError(`${definition.name} refused the request (exit 2): ${diagnostic}`)
  }
  if (!stdout.text.trim())
    throw candidateOutputError(`${definition.name} produced no result (exit ${outcome.exitCode}): ${stderr.trim()}`, stderr)
  let value
  try { value = JSON.parse(stdout.text) } catch {
    throw candidateOutputError(`${definition.name} produced malformed JSON (exit ${outcome.exitCode}): ${stderr.trim()}`, stderr)
  }
  if (value === null || typeof value !== 'object' || Array.isArray(value))
    throw candidateOutputError(`${definition.name} returned a non-object JSON result`, stderr)
  if (outcome.exitCode !== 0 && outcome.exitCode !== 1)
    throw candidateOutputError(`${definition.name} exited with unexpected status ${outcome.exitCode}: ${stderr.trim()}`, stderr)
  return value
}

async function evaluateProof(ctx, config, records, exec) {
  const exactRecords = records.filter(record => record.disposition === 'exact' && !record.stale)
  const expectedProofIds = new Set(exactRecords.map(record => record.id))
  const libraries = { 'gl-live': config.live?.candidateGl?.path, 'metal-live': config.live?.capture?.candidate?.path }
  const plan = { records: exactRecords, libraries, workspace: config.roots.candidate,
    revision: config.integrationCommit, reviewedContract: config.reviewedContract }
  const proofWorker = { name: 'eu4_live_compare', proof: true, expectedProofIds, privileged: true, module: 'validation.function_compare',
    root: () => config.roots.integration, argv: () => ['--progress', JSON.stringify(plan)] }
  const proofResult = exactRecords.length ? await invoke(ctx, config, proofWorker, {}, exec) : { applicable: [], rejected: {} }
  const applicable = new Set(proofResult.applicable)
  const rejected = proofResult.rejected
  const proof = record => applicable.has(record.id)
  proof.evaluated = new Set([...proofResult.applicable, ...Object.keys(rejected)])
  proof.reason = record => rejected[record.id]
  return proof
}

function metalAdmissionTarget(definition, args) {
  if (definition.name === 'eu4_trace') {
    return {
      ...(args.rva !== undefined ? { entry: args.rva } : {}),
      ...(args.caller_rva !== undefined ? { caller: args.caller_rva } : {}),
    }
  }
  const sel = args.selection
  if (!isRecord(sel)) return {}
  if (sel.function === '_GfxResolve')
    return { entry: '0x15ece13', ...(sel.caller_rva !== undefined ? { caller: sel.caller_rva } : {}) }
  if (Array.isArray(sel.present_indices)) return { entry: '0x15ea6cb' }
  if (sel.start_clear !== undefined)
    return { entry: '0x15ea552', ...(sel.caller_rva !== undefined ? { caller: sel.caller_rva } : {}) }
  return sel.caller_rva !== undefined ? { caller: sel.caller_rva } : {}
}

async function invoke(ctx, config, definition, args, exec) {
  const { session } = config
  if (!session.owns(exec.agent)) throw new Error('scientific tools are not available to this session')
  if (!session.open()) throw new Error('the bounded scientific session has closed admission')
  const signal = session.signal(exec.signal)
  signal.throwIfAborted()
  let terminated = false
  const fail = (failure, settlement = null, details = {}) => {
    if (!signal.aborted && session.failOperational(exec.agent, { tool: definition.name,
      request: args, failure, settlement, acquisition: details.acquisition ?? null,
      report: details.report ?? null }) === true) terminated = true
  }
  const science = session.science
  const current = science?.current()
  const exploration = args.explore?.trim()
  const comparison = definition.name === 'eu4_live_compare' && !definition.proof
  if (definition === progressTool && args.action === 'status') {
    const reconciled = session.reconcileSettlement
      ? await session.reconcileSettlement(exec.agent, signal) : true
    signal.throwIfAborted()
    if (!reconciled)
      throw new ToolError('operational failure in eu4_progress: settlement reconciliation failed', true)
    return science.progress(args, undefined, session.settlementApplicability?.() ?? null)
  }
  const normalMetal = science && !exploration &&
    (definition.name === 'eu4_trace' || definition.name === 'eu4_capture') && args.mode === 'metal-live'
  if (definition === progressTool || normalMetal) {
    const records = science.records(definition === progressTool ? args.action : 'admit')
    const proof = await evaluateProof(ctx, config, records, exec)
    signal.throwIfAborted()
    if (definition === progressTool) return science.progress(args, proof)
    const allowed = science.progress({ action: 'admit', ...metalAdmissionTarget(definition, args) }, proof)
    if (!allowed.ok && args.mode === 'metal-live')
      throw new ToolError(allowed.missing?.join('; ') || allowed.detail || 'Advance current O/G evidence or supply an exploratory question.')
    config = { ...config, scientificMetal: allowed.ok }
  }
  if (exploration) config = { ...config, scientificMetal: true }
  else if (science && definition.name === 'eu4_capture' && args.mode === undefined)
    config = { ...config, scientificMetal: false }
  const reviewedFrames = definition.name === 'eu4_compare' && typeof args.actual === 'string'
    && args.actual.startsWith('evidence:')
  if (definition.name === 'eu4_compare' && !reviewedFrames &&
      [args.stability_references, args.held_out, args.minimum_stable_percent].some(value => value !== undefined))
    throw new ToolError('Stability comparison requires retained original and candidate evidence.')
  if (reviewedFrames && (typeof args.reference !== 'string' || !args.reference.startsWith('evidence:')))
    throw new ToolError('Reviewed framebuffer comparison requires a retained reference and actual image.')
  if ((comparison && args.reviewed) || reviewedFrames) {
    if (!config.integrationCommit) throw new ToolError('No reviewed comparison revision is bound.')
    definition = { ...definition, privileged: true, root: config => config.roots.integration }
  }
  let argv
  try {
    argv = await definition.argv(args, config)
  } catch (error) {
    if (error instanceof ToolError) {
      if (error.operational) fail(error.message)
      throw error
    }
    const failure = `scientific tool argument construction failed: ${describeError(error)}`
    fail(failure)
    throw new ToolError(failure, true)
  }
  const moduleName = typeof definition.module === 'function' ? definition.module(args) : definition.module
  let spawned = [config.python, '-E', '-s', '-B', '-m', moduleName, ...argv]
  let worker
  try {
    if (!definition.privileged) {
      const policy = ctx.get('sandboxPolicy').resolve({ session: exec.agent.session })
      if (!confined(policy, config.roots.candidate))
        throw new ToolError('scientific tools require confined workspace writes')
      spawned = (await ctx.get('sandbox').confine(spawned, policy, signal)).argv
    }
    signal.throwIfAborted()
    worker = ctx.get('subprocess').spawn({
      argv: spawned, cwd: definition.root?.(config) ?? config.roots.candidate,
      env: environment(definition, config), signal, graceMs: 12_000,
      stdio: { stdin: 'ignore', stdout: { maxBytes: 512_000 }, stderr: { maxBytes: 8_000 } },
    })
  } catch (error) {
    if (signal.aborted || error instanceof ToolError) throw error
    fail(`scientific tool invocation failed: ${describeError(error)}`)
    throw error
  }
  const processed = worker.done.then(outcome => {
    try { return { value: decodeWorker(definition, worker, outcome), outcome } }
    catch (failure) { return { failure, outcome } }
  }, failure => ({ failure }))
  if (definition.live) session.trackLive(processed.then(result => {
    const classification = classify(definition, result)
    const settled = classification.kind === 'ok' || classification.kind === 'request'
      || classification.kind === 'operational' && classification.settlement?.settled === true
    if (signal.aborted) return settled
    if (classification.kind === 'operational')
      fail(classification.failure, classification.settlement, classification)
    return settled
  }))
  const result = await processed
  if (signal.aborted && !terminated) throw signal.reason ?? new Error('aborted')
  const classification = classify(definition, result)
  if (classification.kind === 'operational') {
    const candidateOutput = !definition.privileged
      && (result.failure?.candidateOutput === true || classification.candidateOutput === true)
    if (candidateOutput) {
      let modified
      try { modified = await session.modifiedPaths?.() } catch { modified = null }
      if (modified?.size) {
        const modulePath = `${moduleName.replaceAll('.', '/')}.py`
        const hit = modified.has(modulePath)
          || tracebackPaths(result.failure?.stderr ?? '', config.roots.candidate).some(file => modified.has(file))
        if (hit) {
          throw new ToolError(
            `candidate code error in ${definition.name}: ${classification.failure} — fix the candidate Python code and run unittest before retrying`)
        }
      }
    }
    if (!terminated) fail(classification.failure, classification.settlement, classification)
    const record = classification.settlement?.display_preflight ? ` Launch record: ${session.launchRecord}` : ''
    throw new ToolError(`operational failure in ${definition.name}: ${classification.failure}${record}`, true)
  }
  if (classification.kind === 'request' && !definition.live)
    throw new ToolError(classification.message)
  if (result.outcome?.signal)
    throw new Error(`${definition.name} was interrupted by ${result.outcome.signal}`)
  if (reviewedFrames && result.value.comparator_revision !== config.integrationCommit ||
      comparison && args.reviewed && (result.value.source?.head !== config.integrationCommit ||
      config.reviewedContract && result.value.identity &&
      result.value.identity.contract_sha256 !== config.reviewedContract)) {
    fail('reviewed comparator revision changed during the session')
    throw new ToolError('reviewed comparator revision changed during the session', true)
  }
  if (reviewedFrames && result.value.gpu_effect) {
    const evidence = result.value.gpu_effect
    if (config.reviewedContract && evidence.identity?.contract_sha256 !== config.reviewedContract) {
      fail('reviewed comparator revision changed during the session')
      throw new ToolError('reviewed comparator revision changed during the session', true)
    }
    if (!['exact', 'divergent'].includes(evidence.disposition)) {
      return { ...result.value, progression: evidence.disposition === 'incomparable'
        ? 'Diagnostic only: input correspondence is unestablished'
        : 'Unsupported GPU observation: ' + (evidence.findings?.[0] ?? evidence.disposition) }
    }
    if (science && current && current.id === science.current()?.id && current.stage === science.current().stage) {
      const id = science.observe(current.id, args, evidence, true)
      return id ? { ...result.value, id } : result.value
    }
  }
  if (comparison && current && current.id === science.current()?.id && current.stage === science.current().stage) {
    let evidence = args.control && !args.reviewed
      ? { ...result.value, artifact: join(candidate(args.out, 'control', config), 'live-differential.json') } : result.value
    if (!args.reviewed && !args.control) {
      const reviewed = await invoke(ctx, config, definition, { ...args, out: undefined, reviewed: true }, exec)
      const { identity } = reviewed
      if (!identity || !['exact', 'unsupported'].includes(reviewed.disposition) ||
          Object.keys(reviewed.input_differences ?? {}).length)
        return { ...result.value, reviewed, progression: 'Held by the reviewed comparison' }
      evidence = { ...result.value, identity: { ...identity,
        comparator_source: result.value.identity?.comparator_source, contract_sha256: result.value.identity?.contract_sha256 } }
      const id = science.observe(current.id, args, evidence, false)
      return { ...result.value, reviewed: { disposition: reviewed.disposition, effects: reviewed.effects }, id }
    }
    signal.throwIfAborted()
    return { ...result.value, id: science.observe(current.id, args, evidence, Boolean(args.reviewed)) }
  }
  if (science && definition.live && result.value.mode === 'metal-live')
    return { ...result.value, investigation: current?.id ?? null,
      ...(exploration ? { experimental_question: exploration } : {}) }
  if (definition.name === 'eu4_replay' || definition.name === 'eu4_translate')
    return { ...result.value, out: relative(config.roots.candidate, argv[argv.indexOf('--out') + 1]) }
  return result.value
}
