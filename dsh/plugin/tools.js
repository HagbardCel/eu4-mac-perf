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
  'JAVA_HOME', 'GHIDRA_INSTALL'])
const OPERATIONS = ['resolve', 'function', 'decompile', 'disassemble', 'callers',
  'callees', 'address', 'xrefs', 'pcode']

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
  const path = resolve(config.workspace, required(value, name))
  const refused = () => new Error(`${name} must be a candidate-relative path inside the workspace`)
  if (isAbsolute(value) || !inside(config.workspace, path)) throw refused()
  try {
    let ancestor = path
    while (ancestor !== config.workspace && !lstatSync(ancestor, { throwIfNoEntry: false })) {
      ancestor = dirname(ancestor)
    }
    if (!inside(realpathSync(config.workspace), realpathSync(ancestor))) throw refused()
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
    `${name} must name an admitted diagnostic reference under evidence:research/`)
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
    description: 'One read-only static query against the pinned EU4 Ghidra project. Result '
      + 'status distinguishes present, absent, ambiguous, unmapped, unavailable and timeout. '
      + 'Write disposable output under .build/diagnostics/ or .build/experiments/.',
    parameters: {
      operation: { type: 'string', enum: OPERATIONS, required: true },
      target: { type: 'string', required: true, description: 'Symbol name or 0x-prefixed RVA.' },
      offset: { type: 'integer' }, limit: { type: 'integer' },
      timeout: { type: 'number' }, out: { type: 'string' },
    },
    module: 'tools.research',
    root: config => config.infra,
    argv: (args, config) => {
      const argv = [present(args.operation, 'operation'), required(args.target, 'target')]
      for (const key of ['offset', 'limit', 'timeout']) {
        if (args[key] !== undefined) argv.push(`--${key}`, String(args[key]))
      }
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
    root: config => config.workspace,
    argv: (args, config) => {
      const argv = [
        '--backend', present(args.backend, 'backend'),
        '--input', source(args.input, 'input', config, 'directory'),
        '--out', candidate(args.out, 'out', config),
        ...(args.program === undefined ? [] : ['--program', candidate(args.program, 'program', config)]),
      ]
      if (args.observations !== undefined) {
        for (const observation of args.observations) {
          argv.push('--observe', required(observation, 'observations'))
        }
      }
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
    root: config => config.infra,
    argv: (args, config) => {
      const argv = []
      for (const name of ['reference', 'reference_manifest']) {
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, source(args[name], name, config))
      }
      for (const name of ['actual', 'actual_manifest']) {
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, candidate(args[name], name, config))
      }
      for (const name of ['width', 'height', 'first_operation', 'operation_count']) {
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, present(args[name], name))
      }
      for (const name of ['reference_layout', 'reference_origin', 'actual_layout', 'actual_origin']) {
        if (args[name] !== undefined) argv.push(`--${name.replaceAll('_', '-')}`, required(args[name], name))
      }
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
    root: config => config.infra,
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
      observation: { type: 'string' },
      invocation: { type: 'integer' },
      host: { type: 'string' },
      out: { type: 'string', required: true },
    },
    module: 'tools.function_differential',
    root: config => config.workspace,
    argv: (args, config) => {
      const argv = ['--function', required(args.function, 'function'),
        '--experiment', candidate(args.experiment, 'experiment', config),
        '--out', candidate(args.out, 'out', config)]
      if (args.observation !== undefined) {
        argv.push('--observation', candidate(args.observation, 'observation', config))
      }
      if (args.host !== undefined) argv.push('--host', candidate(args.host, 'host', config))
      if (args.invocation !== undefined) {
        argv.push('--invocation', String(args.invocation))
      }
      return argv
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
    root: config => config.infra,
    argv: (args, config) => {
      const retained = (value, name) => {
        if (typeof value !== 'string' || !value.startsWith('evidence:')) {
          throw new Error(`${name} must name a retained acquisition under evidence:research/`)
        }
        return source(value, name, config, 'directory')
      }
      return ['--reference', retained(args.reference, 'reference'),
        '--candidate', retained(args.candidate, 'candidate'),
        '--out', candidate(args.out, 'out', config)]
    },
  },
  {
    name: 'eu4_capture',
    description: 'Acquire a prepared original-OpenGL, reconstructed-GL or candidate-Metal '
      + 'rendering request using the operator-bound display and launch lease. Candidate '
      + 'resources come only from the separate operator bindings.',
    parameters: { request: { type: 'string', required: true } },
    module: 'tools.capture',
    root: config => config.infra,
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
    root: config => config.infra,
    privileged: true,
    argv: (args, config) => {
      const live = config.live
      if (!live || !live.capture) {
        throw new Error('the operator-bound live launch envelope is absent')
      }
      // The trace envelope is constructed explicitly: a rendering candidate
      // binding inherited from the capture configuration never selects the
      // library this observation executes.
      const operator = { ...live.capture }
      delete operator.candidate
      if (args.mode === 'gl-live') {
        if (!live.candidateGl) {
          throw new Error('no operator-authorized reconstructed-GL candidate is bound')
        }
        if (args.replacement === undefined) throw new Error('replacement is required')
        operator.candidate = live.candidateGl
        operator.candidateRole = 'gl'
      } else if (args.mode === 'metal-live') {
        if (!live.capture.candidate) {
          throw new Error('no operator-authorized Metal candidate is bound')
        }
        if (args.replacement === undefined) throw new Error('replacement is required')
        operator.candidate = live.capture.candidate
        operator.candidateRole = 'metal'
      }
      const argv = ['--operator', JSON.stringify(operator),
        '--function', required(args.function, 'function'),
        '--rva', required(args.rva, 'rva'), '--mode', required(args.mode, 'mode')]
      if (args.replacement !== undefined) {
        argv.push('--replacement-symbol', required(args.replacement, 'replacement'))
      }
      if (args.site !== undefined) {
        if (typeof args.site !== 'string' || !/^[A-Za-z0-9_.-]{1,64}$/.test(args.site)) {
          throw new Error('site must be a bounded installation selector')
        }
        if (args.mode !== 'gl-live') throw new Error('site applies only to gl-live execution')
        argv.push('--site', args.site)
      }
      if (args.invocation !== undefined &&
          (!Number.isInteger(args.invocation) || args.invocation < 1 || args.invocation > 1000000)) {
        throw new Error('invocation is outside its bounds')
      }
      if (args.count !== undefined &&
          (!Number.isInteger(args.count) || args.count < 1 || args.count > 64)) {
        throw new Error('count is outside its bounds')
      }
      for (const register of args.registers === undefined
        ? [] : strings(args.registers, 'registers')) {
        argv.push('--observe-register', register)
      }
      for (const memory of args.memory === undefined
        ? [] : strings(args.memory, 'memory')) {
        argv.push('--observe-memory', memory)
      }
      if (args.prepared_association !== undefined) {
        argv.push('--prepared-association',
          source(args.prepared_association, 'prepared_association', config, 'directory'))
      }
      if (args.invocation !== undefined) argv.push('--invocation', String(args.invocation))
      if (args.count !== undefined) argv.push('--count', String(args.count))
      return argv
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
    root: config => config.infra,
    argv: (args, config) => {
      if (args.input === undefined) {
        if (args.operation !== undefined || args.resource !== undefined || args.program !== undefined) {
          throw new Error('inspection selectors require input')
        }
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
    root: config => config.workspace,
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
    root: config => config.validator,
    privileged: true,
    argv: async (args, config) => {
      const out = freshOutput(config)
      const argv = ['--candidate', config.workspace,
        '--commit', await config.session.qualificationTarget(),
        '--validator-commit', config.validatorCommit, '--out', out, '--json-summary']
      if (args.case !== undefined) argv.push('--case', required(args.case, 'case'))
      return argv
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
  const roots = config.roots ?? {
    candidate: config.workspace, integration: config.infra, validator: config.validator,
  }
  const bound = { ...config, workspace: roots.candidate, infra: roots.integration,
    validator: roots.validator, roots }
  for (const definition of DEFINITIONS) {
    ctx.effect(() => ctx.tools.register({
      name: definition.name, description: definition.description,
      parameters: definition.parameters,
      output: { schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }] },
      execute: (args, exec) => invoke(ctx, bound, definition, args ?? {}, exec),
    }))
  }
  ctx.logger.info(`Mounted ${DEFINITIONS.length} EU4 scientific tools with ${bound.python}`)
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
    if (!confined(policy, config.workspace)) {
      throw new Error('scientific tools require confined workspace writes')
    }
    spawned = (await ctx.get('sandbox').confine(command, policy, signal)).argv
  }
  signal.throwIfAborted()
  const worker = ctx.get('subprocess').spawn({
    argv: spawned, cwd: definition.root(config), env: environment(definition, config), signal,
    graceMs: 12_000,
    stdio: { stdin: 'ignore', stdout: { maxBytes: 512_000 }, stderr: { maxBytes: 8_000 } },
  })
  const outcome = await worker.done
  signal.throwIfAborted()
  if (outcome.signal) throw new Error(`${definition.name} was interrupted by ${outcome.signal}`)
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
