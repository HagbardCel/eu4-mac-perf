/** Native scientific tools over the repository's existing Python CLIs.
 *
 * Model-supplied paths are relative to the bound candidate workspace. Python
 * owns scientific validation and result classification; there is no Python
 * tool dispatcher.
 */
import { randomBytes } from 'node:crypto'
import { lstatSync, mkdirSync, readdirSync, realpathSync, statSync } from 'node:fs'
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'

import { confined } from './session.js'

const ENVIRONMENT = new Set(['PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM',
  'JAVA_HOME', 'GHIDRA_INSTALL', 'EU4_RESEARCH_CORPUS'])
const OPERATIONS = ['resolve', 'search_text', 'function', 'decompile', 'callers',
  'callees']

const required = (value, name) => {
  if (typeof value !== 'string' || !value || value.includes('\0')) {
    throw new Error(`${name} must be a non-empty string`)
  }
  return value
}
const present = (value, name) => {
  if (value === undefined || value === null) throw new Error(`${name} is required`)
  return String(value)
}
function inside(root, path) {
  const location = relative(root, path)
  return !isAbsolute(location) && location !== '..' && !location.startsWith('..' + sep)
}
function candidate(value, name, config) {
  const path = resolve(config.roots.candidate, required(value, name))
  const refused = () => new Error(`${name} must be a candidate-relative path inside the workspace`)
  if (isAbsolute(value) || !inside(config.roots.candidate, path)) throw refused()
  try {
    let ancestor = path
    while (ancestor !== config.roots.candidate && !lstatSync(ancestor, { throwIfNoEntry: false })) {
      ancestor = dirname(ancestor)
    }
    if (!inside(realpathSync(config.roots.candidate), realpathSync(ancestor))) throw refused()
  } catch {
    throw refused()
  }
  return path
}
/** A model-supplied input may also name the one agent-readable diagnostic class. */
function source(value, name, config, kind = 'file') {
  const prefix = 'evidence:'
  if (!value.startsWith(prefix)) return candidate(value, name, config)
  const relativePath = value.slice(prefix.length)
  const base = resolve(config.evidenceRoot, 'research')
  const refused = () => new Error(
    `${name} must name an admitted diagnostic reference under evidence:<path>`)
  if (!relativePath || isAbsolute(relativePath) ||
      relativePath.split(/[\\/]/).some(part => part === '..')) throw refused()
  const path = resolve(base, relativePath)
  if (!inside(base, path)) throw refused()
  try {
    const resolved = realpathSync(path)
    const admitted = kind === 'directory' ? statSync(resolved).isDirectory() : statSync(resolved).isFile()
    if (!inside(realpathSync(base), resolved) || !admitted) throw refused()
    if (kind === 'directory') verifyEvidenceTree(resolved, realpathSync(base), refused)
  } catch {
    throw refused()
  }
  return path
}
function retained(value, name, config) {
  if (typeof value !== 'string' || !value.startsWith('evidence:')) {
    throw new Error(`${name} must name a retained acquisition under evidence:<path>`)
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
      if (++entries > 20000 || entry.isSymbolicLink()) throw refused()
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
      throw new Error(`${name} must be an array of strings`)
    }
  }
  if (!Array.isArray(items) || items.some(item => typeof item !== 'string' ||
      item.length === 0)) {
    throw new Error(`${name} must be an array of strings`)
  }
  return items
}

const DEFINITIONS = [
  {
    name: 'eu4_research',
    description: 'Search and retrieve retained static reverse-engineering information for the '
      + 'pinned original EU4 executable. Resolve exact names, partial-name candidates and RVAs, '
      + 'search the full decompiled corpus, retrieve pseudocode and inspect call relationships. '
      + 'Uses an indexed read-only corpus; no Ghidra launch is required. Results are '
      + 'static-analysis evidence, not verified native behavior. Write disposable output under '
      + '.build/diagnostics/ or .build/experiments/.',
    parameters: {
      operation: { type: 'string', enum: OPERATIONS, required: true,
        description: 'resolve/function/callers/callees: exact symbol or 0x RVA; '
          + 'decompile: exact symbol or 0x RVA; search_text: FTS5 query over pseudocode.' },
      target: { type: 'string', required: true,
        description: 'Exact symbol, 0x-prefixed function-entry RVA, or FTS5 search expression.' },
      offset: { type: 'integer', description: 'Zero-based page offset or pseudocode character offset.' },
      limit: { type: 'integer', description: 'Page rows (or pseudocode characters for decompile).' },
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
    description: 'Run one retained workload through the candidate development host. This is '
      + 'development execution, not independent qualification. Write disposable results under '
      + '.build/diagnostics/ or .build/experiments/.',
    parameters: {
      backend: { type: 'string', enum: ['gl', 'metal'], required: true },
      input: { type: 'string', required: true }, out: { type: 'string', required: true },
      program: { type: 'string', description: 'Derived Metal program artifact.' },
      observations: { type: 'array', items: { type: 'string' },
        description: 'Ordered <operation>:<target> observations.' },
      timeout: { type: 'number' },
    },
    module: 'tools.replay',
    argv: (args, config) => {
      const argv = [
        '--backend', present(args.backend, 'backend'),
        '--input', source(args.input, 'input', config, 'directory'),
        '--out', candidate(args.out, 'out', config),
        ...(args.program === undefined ? [] : ['--program', candidate(args.program, 'program', config)]),
      ]
      for (const observation of args.observations ?? [])
        argv.push('--observe', required(observation, 'observations'))
      return optional(argv, '--timeout', args.timeout)
    },
  },
  {
    name: 'eu4_compare',
    description: 'Diagnostically compare two retained images or two ordered observation manifests exactly. '
      + 'Differences are a scientific result, not a tool failure; Python decides which mode '
      + 'the supplied arguments select. Write disposable results under '
      + '.build/diagnostics/ or .build/experiments/.',
    parameters: {
      reference: { type: 'string' }, actual: { type: 'string' },
      width: { type: 'integer' }, height: { type: 'integer' },
      reference_layout: { type: 'string' }, reference_origin: { type: 'string' },
      actual_layout: { type: 'string' }, actual_origin: { type: 'string' },
      reference_manifest: { type: 'string' }, actual_manifest: { type: 'string' },
      first_operation: { type: 'integer' }, operation_count: { type: 'integer' },
    },
    module: 'tools.compare',
    argv: (args, config) => {
      const argv = []
      for (const name of ['reference', 'reference_manifest'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, source(args[name], name, config))
      for (const name of ['actual', 'actual_manifest'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, candidate(args[name], name, config))
      for (const name of ['width', 'height', 'first_operation', 'operation_count'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, present(args[name], name))
      for (const name of ['reference_layout', 'reference_origin', 'actual_layout', 'actual_origin'])
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, required(args[name], name))
      return argv
    },
  },
  {
    name: 'eu4_emulate',
    description: 'Run one bounded emulated-original function experiment through the pinned '
      + 'Ghidra project. The request describes the instruction window, initial registers and '
      + 'explicit memory regions; the result is emulated-original evidence, not native execution. '
      + 'Write disposable results under .build/diagnostics/ or .build/experiments/.',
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
    description: 'Diagnostically compare one reconstructed candidate function against an admitted authentic '
      + 'original-function observation, or against the emulated original when no observation '
      + 'is supplied. Runs from the candidate workspace so the candidate registry and '
      + 'implementation are loaded; the evidence tier is explicit in the result. Write '
      + 'disposable results under .build/diagnostics/ or .build/experiments/.',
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
    description: 'Diagnostically compare two retained authentic function observations under '
      + 'the correspondence and effect contract: original against reconstructed GL, original '
      + 'against exclusive Metal, or reconstructed GL against exclusive Metal. The comparison '
      + 'is not an independent qualification verdict. Write disposable results under '
      + '.build/diagnostics/ or .build/experiments/.',
    parameters: {
      reference: { type: 'string', required: true },
      candidate: { type: 'string', required: true },
      out: { type: 'string', required: true },
    },
    module: 'validation.function_compare',
    argv: (args, config) => ['--reference', retained(args.reference, 'reference', config),
      '--candidate', retained(args.candidate, 'candidate', config),
      '--out', candidate(args.out, 'out', config)],
  },
  {
    name: 'eu4_capture',
    live: true,
    description: 'Acquire a prepared original-OpenGL, reconstructed-GL or candidate-Metal '
      + 'rendering request using the operator-bound display and launch lease. Candidate '
      + 'resources come only from the separate operator bindings.',
    parameters: { request: { type: 'string', required: true } },
    module: 'tools.capture',
    root: config => config.roots.integration,
    privileged: true,
    argv: (args, config) => {
      if (!config.live?.capture) throw new Error('the operator-bound rendering capture configuration is absent')
      const operator = { ...config.live.capture }
      if (config.live.candidateGl) operator.candidateGl = config.live.candidateGl
      return ['acquire', candidate(args.request, 'request', config), JSON.stringify(operator)]
    },
  },
  {
    name: 'eu4_trace',
    live: true,
    description: 'Acquire one function observation within the operator-authorized bounded '
      + 'session, in the execution configuration the operator bound: `gl` observes the '
      + 'authentic original entry, `gl-live` observes the operator-bound reconstructed-GL '
      + 'library, and `metal-live` observes the operator-bound exclusive-Metal library. '
      + 'The acquisition is retained for diagnostic comparison; '
      + 'the model supplies only scientific selectors.',
    parameters: {
      function: { type: 'string', required: true },
      rva: { type: 'string', required: true },
      mode: { type: 'string', enum: ['gl', 'gl-live', 'metal-live'], required: true },
      replacement: { type: 'string' },
      registers: { type: 'array', items: { type: 'string' } },
      memory: { type: 'array', items: { type: 'string' } },
      site: { type: 'string', description: 'Bounded reconstructed-GL installation selector.' },
      prepared_association: { type: 'string' },
      invocation: { type: 'integer' },
      count: { type: 'integer' },
    },
    module: 'tools.trace',
    root: config => config.roots.integration,
    privileged: true,
    argv: (args, config) => {
      const live = config.live
      if (!live?.capture) throw new Error('the operator-bound live launch envelope is absent')
      // The trace envelope is constructed explicitly: a rendering candidate
      // binding inherited from the capture configuration never selects the
      // library this observation executes.
      const operator = { ...live.capture }
      delete operator.candidate
      const mode = args.mode === 'gl-live' ? ['gl', live.candidateGl]
        : args.mode === 'metal-live' ? ['metal', live.capture.candidate] : undefined
      if (mode) {
        if (!mode[1]) {
          throw new Error(args.mode === 'gl-live'
            ? 'no operator-authorized reconstructed-GL candidate is bound'
            : 'no operator-authorized Metal candidate is bound')
        }
        if (args.replacement === undefined) throw new Error('replacement is required')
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
          throw new Error('site must be a bounded installation selector')
        if (args.mode !== 'gl-live') throw new Error('site applies only to gl-live execution')
        argv.push('--site', args.site)
      }
      for (const [key, maximum] of [['invocation', 1000000], ['count', 64]]) {
        if (args[key] !== undefined &&
            (!Number.isInteger(args[key]) || args[key] < 1 || args[key] > maximum)) {
          throw new Error(`${key} is outside its bounds`)
        }
      }
      for (const [flag, key] of [['--observe-register', 'registers'], ['--observe-memory', 'memory']])
        for (const item of args[key] === undefined ? [] : strings(args[key], key)) argv.push(flag, item)
      if (args.prepared_association !== undefined) argv.push('--prepared-association',
        source(args.prepared_association, 'prepared_association', config, 'directory'))
      return optional(optional(argv, '--invocation', args.invocation), '--count', args.count)
    },
  },
  {
    name: 'eu4_inspect',
    description: 'Inspect one retained workload, operation, resource or program without reading '
      + 'payloads. With no input, enumerate admitted evidence from its existing records. '
      + 'Reference inputs may name the agent-readable diagnostic class as evidence:<path>.',
    parameters: {
      input: { type: 'string' },
      operation: { type: 'integer' },
      resource: { type: 'string' },
      program: { type: 'string' },
      limit: { type: 'integer' },
      offset: { type: 'integer' },
    },
    module: args => args.input === undefined ? 'tools.evidence' : 'tools.workload_view',
    argv: (args, config) => {
      if (args.input === undefined) {
        if (args.operation !== undefined || args.resource !== undefined || args.program !== undefined)
          throw new Error('inspection selectors require input')
        return optional(optional([], '--limit', args.limit), '--offset', args.offset)
      }
      const argv = ['--input', source(args.input, 'input', config, 'directory')]
      if (args.operation !== undefined) argv.push('--operation', present(args.operation, 'operation'))
      if (args.resource !== undefined) argv.push('--resource', required(args.resource, 'resource'))
      if (args.program !== undefined) argv.push('--program', required(args.program, 'program'))
      return optional(optional(argv, '--limit', args.limit), '--offset', args.offset)
    },
  },
  {
    name: 'eu4_translate',
    description: 'Translate the used GLSL programs of one retained workload into derived Metal '
      + 'program artifacts. Refusals name the unsupported construct. Write disposable results '
      + 'under .build/diagnostics/ or .build/experiments/.',
    parameters: {
      input: { type: 'string', required: true }, out: { type: 'string', required: true },
    },
    module: 'tools.shader_translate',
    argv: (args, config) => [
      '--input', source(args.input, 'input', config, 'directory'),
      '--out', candidate(args.out, 'out', config),
    ],
  },
  {
    name: 'eu4_qualify',
    description: 'Submit the last settled checkpoint to the approved independent validator. '
      + 'All identities are bound by the launcher; the model supplies only an optional case.',
    parameters: { case: { type: 'string' } },
    module: 'validation.qualify',
    root: config => config.roots.validator,
    privileged: true,
    argv: async (args, config) => {
      const out = freshOutput(config)
      const argv = ['--candidate', config.roots.candidate,
        '--commit', await config.session.qualificationTarget(),
        '--validator-commit', config.validatorCommit, '--out', out, '--json-summary']
      return optional(argv, '--case', args.case === undefined ? undefined : required(args.case, 'case'))
    },
  },
]

function freshOutput(config) {
  const base = join(config.evidenceRoot, 'qualification')
  mkdirSync(base, { recursive: true })
  return join(base, `dsh-${Date.now()}-${randomBytes(4).toString('hex')}`)
}

function environment(definition, config) {
  const cleared = Object.fromEntries(Object.keys(process.env).map(key => [key, undefined]))
  const bound = definition.privileged ? config.qualifierEnvironment
    : Object.fromEntries(Object.entries(process.env).filter(([key]) => ENVIRONMENT.has(key)))
  return { ...cleared, ...bound, EU4_EVIDENCE_ROOT: config.evidenceRoot }
}

export function mountTools(ctx, config) {
  for (const definition of DEFINITIONS) {
    ctx.effect(() => ctx.tools.register({
      name: definition.name, description: definition.description,
      parameters: definition.parameters,
      output: { schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }] },
      execute: (args, exec) => invoke(ctx, config, definition, args ?? {}, exec),
    }))
  }
  ctx.logger.info(`Mounted ${DEFINITIONS.length} EU4 scientific tools with ${config.python}`)
}

function decodeWorker(definition, worker, outcome) {
  const stdout = worker.collected.stdout.readFrom(0)
  const stderr = worker.collected.stderr.readFrom(0).text
  if (stdout.lossy) throw new Error('scientific tool output exceeded its response limit')
  if (!stdout.text.trim()) {
    throw new Error(`${definition.name} produced no result (exit ${outcome.exitCode}): ${stderr.trim()}`)
  }
  let value
  try { value = JSON.parse(stdout.text) } catch {
    throw new Error(`${definition.name} produced malformed JSON (exit ${outcome.exitCode}): ${stderr.trim()}`)
  }
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(`${definition.name} returned a non-object JSON result`)
  }
  if (outcome.exitCode !== 0 && outcome.exitCode !== 1) {
    throw new Error(`${definition.name} exited with unexpected status ${outcome.exitCode}: ${stderr.trim()}`)
  }
  return value
}

async function invoke(ctx, config, definition, args, exec) {
  const { session } = config
  if (!session.owns(exec.agent)) throw new Error('scientific tools are not available to this session')
  if (!session.open()) throw new Error('the bounded scientific session has closed admission')
  const signal = session.signal(exec.signal)
  signal.throwIfAborted()
  const argv = await definition.argv(args, config)
  const moduleName = typeof definition.module === 'function' ? definition.module(args) : definition.module
  const command = [config.python, '-E', '-s', '-B', '-m', moduleName, ...argv]
  let spawned = command
  if (!definition.privileged) {
    const policy = ctx.get('sandboxPolicy').resolve({ session: exec.agent.session })
    if (!confined(policy, config.roots.candidate)) {
      throw new Error('scientific tools require confined workspace writes')
    }
    spawned = (await ctx.get('sandbox').confine(command, policy, signal)).argv
  }
  signal.throwIfAborted()
  const worker = ctx.get('subprocess').spawn({
    argv: spawned, cwd: definition.root?.(config) ?? config.roots.candidate, env: environment(definition, config), signal,
    graceMs: 12_000,
    stdio: { stdin: 'ignore', stdout: { maxBytes: 512_000 }, stderr: { maxBytes: 8_000 } },
  })
  if (!definition.live) {
    const outcome = await worker.done
    signal.throwIfAborted()
    if (outcome.signal) throw new Error(`${definition.name} was interrupted by ${outcome.signal}`)
    return decodeWorker(definition, worker, outcome)
  }
  const processed = (async () => {
    try {
      const outcome = await worker.done
      try {
        return { value: decodeWorker(definition, worker, outcome), outcome }
      } catch (failure) {
        return { failure, outcome }
      }
    } catch (failure) {
      return { failure }
    }
  })()
  session.trackLive(processed.then(result =>
    !result.failure && result.value?.operational?.settled === true))
  const result = await processed
  signal.throwIfAborted()
  if (result.outcome?.signal) {
    throw new Error(`${definition.name} was interrupted by ${result.outcome.signal}`)
  }
  if (result.failure) throw result.failure
  return result.value
}
