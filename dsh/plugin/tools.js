/** Four native scientific tools over the repository's existing Python CLIs.
 *
 * Model-supplied paths are relative to the bound candidate workspace. Python
 * owns scientific validation and result classification; there is no Python
 * tool dispatcher.
 */
import { randomBytes } from 'node:crypto'
import { mkdirSync } from 'node:fs'
import { join, resolve } from 'node:path'

const ENVIRONMENT = new Set(['PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM',
  'JAVA_HOME', 'GHIDRA_INSTALL', 'EU4_EVIDENCE_ROOT', 'EU4_GL_HOST', 'EU4_METAL_HOST'])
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
const candidate = (value, name, config) => resolve(config.workspace, required(value, name))
const optional = (argv, flag, value) => value === undefined ? argv : [...argv, flag, String(value)]

const DEFINITIONS = [
  {
    name: 'eu4_research',
    description: 'One read-only static query against the pinned EU4 Ghidra project. Result '
      + 'status distinguishes present, absent, ambiguous, unmapped, unavailable and timeout.',
    parameters: {
      operation: { type: 'string', enum: OPERATIONS, required: true },
      target: { type: 'string', required: true, description: 'Symbol name or 0x-prefixed RVA.' },
      offset: { type: 'integer' }, limit: { type: 'integer' },
      timeout: { type: 'number' }, out: { type: 'string' },
    },
    module: 'tools.research',
    root: config => config.infra,
    argv: (args, config) => optional(optional(optional(optional(
      [present(args.operation, 'operation'), required(args.target, 'target')],
      '--offset', args.offset), '--limit', args.limit), '--timeout', args.timeout),
    '--out', args.out === undefined ? undefined : candidate(args.out, 'out', config)),
  },
  {
    name: 'eu4_replay',
    description: 'Run one retained workload through the candidate development host. This is '
      + 'development execution, not independent qualification.',
    parameters: {
      backend: { type: 'string', enum: ['gl', 'metal'], required: true },
      input: { type: 'string', required: true }, out: { type: 'string', required: true },
      program: { type: 'string', description: 'Derived Metal program artifact.' },
      timeout: { type: 'number' },
    },
    module: 'tools.replay',
    root: config => config.workspace,
    argv: (args, config) => optional([
      '--backend', present(args.backend, 'backend'),
      '--input', candidate(args.input, 'input', config),
      '--out', candidate(args.out, 'out', config),
      ...(args.program === undefined ? [] : ['--program', candidate(args.program, 'program', config)]),
    ], '--timeout', args.timeout),
  },
  {
    name: 'eu4_compare',
    description: 'Compare two retained images exactly. Differences are a scientific result, '
      + 'not a tool failure.',
    parameters: {
      reference: { type: 'string', required: true }, actual: { type: 'string', required: true },
      width: { type: 'integer', required: true }, height: { type: 'integer', required: true },
      reference_layout: { type: 'string', required: true },
      reference_origin: { type: 'string', required: true },
      actual_layout: { type: 'string', required: true },
      actual_origin: { type: 'string', required: true },
    },
    module: 'tools.compare',
    root: config => config.infra,
    argv: (args, config) => [
      '--reference', candidate(args.reference, 'reference', config),
      '--actual', candidate(args.actual, 'actual', config),
      '--width', present(args.width, 'width'), '--height', present(args.height, 'height'),
      '--reference-layout', required(args.reference_layout, 'reference_layout'),
      '--reference-origin', required(args.reference_origin, 'reference_origin'),
      '--actual-layout', required(args.actual_layout, 'actual_layout'),
      '--actual-origin', required(args.actual_origin, 'actual_origin'),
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
      const out = freshOutput()
      const argv = ['--candidate', config.workspace,
        '--commit', await config.session.qualificationTarget(),
        '--validator-commit', config.validatorCommit, '--out', out, '--json-summary']
      if (args.case !== undefined) argv.push('--case', required(args.case, 'case'))
      return { argv, extra: { report: join(out, 'qualification.json') } }
    },
  },
]

function freshOutput() {
  const base = join(process.env.EU4_EVIDENCE_ROOT, 'qualification')
  mkdirSync(base, { recursive: true })
  return join(base, `dsh-${Date.now()}-${randomBytes(4).toString('hex')}`)
}

function environment(definition) {
  if (definition.privileged) {
    return { PATH: process.env.EU4_QUALIFY_PATH, HOME: process.env.EU4_QUALIFY_HOME,
      TMPDIR: process.env.EU4_QUALIFY_TMPDIR, LC_ALL: 'C',
      EU4_EVIDENCE_ROOT: process.env.EU4_EVIDENCE_ROOT }
  }
  return Object.fromEntries(Object.entries(process.env)
    .map(([key, value]) => [key, ENVIRONMENT.has(key) ? value : undefined]))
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

async function invoke(ctx, config, definition, args, exec) {
  const { session } = config
  if (!session.owns(exec.agent)) throw new Error('scientific tools are not available to this session')
  if (!session.open()) throw new Error('the bounded scientific session has closed admission')
  const signal = session.signal(exec.signal)
  signal.throwIfAborted()
  const built = await definition.argv(args, config)
  const argv = Array.isArray(built) ? built : built.argv
  const command = [config.python, '-E', '-s', '-B', '-m', definition.module, ...argv]
  let spawned = command
  if (!definition.privileged) {
    const policy = ctx.get('sandboxPolicy').resolve({ session: exec.agent.session })
    if (policy.mode !== 'workspace-write' || policy.workspaceRoot !== config.workspace
        || policy.additionalWritableRoots?.length) {
      throw new Error('scientific tools require confined workspace writes')
    }
    spawned = (await ctx.get('sandbox').confine(command, policy, signal)).argv
  }
  signal.throwIfAborted()
  const worker = ctx.get('subprocess').spawn({
    argv: spawned, cwd: definition.root(config), env: environment(definition), signal,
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
  const extra = Array.isArray(built) ? undefined : built.extra
  return extra ? { ...value, ...extra } : value
}
