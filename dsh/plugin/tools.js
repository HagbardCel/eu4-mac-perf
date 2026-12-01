/** Four native scientific tools over the repository's existing Python CLIs.
 *
 * Each definition maps validated model arguments to an argument array; the
 * Python module still owns validation, evidence admission and result
 * classification. There is deliberately no Python tool dispatcher.
 */
import { randomBytes } from 'node:crypto'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

const ENVIRONMENT = new Set([
  'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM', 'JAVA_HOME', 'GHIDRA_INSTALL',
  'EU4_EVIDENCE_ROOT', 'EU4_GL_HOST', 'EU4_METAL_HOST',
])
const QUALIFY_ENVIRONMENT = new Set(['PATH', 'HOME', 'TMPDIR', 'LC_ALL', 'EU4_EVIDENCE_ROOT'])
const OPERATIONS = ['resolve', 'function', 'decompile', 'disassemble', 'callers',
  'callees', 'address', 'xrefs', 'pcode']

const text = (value, name) => {
  if (typeof value !== 'string' || value.length === 0 || value.includes('\0')) {
    throw new Error(`${name} must be a non-empty string`)
  }
  return value
}
const integer = (value, name, minimum) => {
  if (!Number.isInteger(value) || value < minimum) {
    throw new Error(`${name} must be an integer of at least ${minimum}`)
  }
  return String(value)
}
const numeric = (value, name) => {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
    throw new Error(`${name} must be a positive number`)
  }
  return String(value)
}

const DEFINITIONS = [
  {
    name: 'eu4_research',
    description: 'Answer one read-only static query against the pinned EU4 Ghidra project. '
      + 'The result status distinguishes present, absent, ambiguous, unmapped, unavailable, '
      + 'identity_mismatch and timeout; exit status alone does not establish availability.',
    parameters: {
      operation: { type: 'string', enum: OPERATIONS, required: true,
        description: 'Query operation; address, xrefs and pcode require an RVA.' },
      target: { type: 'string', required: true,
        description: 'Exact symbol name, or a 0x-prefixed RVA for address queries.' },
      offset: { type: 'integer', description: 'Result or character offset. Defaults to 0.' },
      limit: { type: 'integer', description: 'Page size. Defaults to 100.' },
      timeout: { type: 'number', description: 'Ghidra query deadline in seconds. Defaults to 180.' },
      out: { type: 'string', description: 'Fresh retained-output directory.' },
    },
    module: 'tools.research',
    root: config => config.infra,
    argv: args => {
      const operation = text(args.operation, 'operation')
      if (!OPERATIONS.includes(operation)) throw new Error(`unsupported research operation: ${operation}`)
      const argv = [operation, text(args.target, 'target')]
      if (args.offset !== undefined) argv.push('--offset', integer(args.offset, 'offset', 0))
      if (args.limit !== undefined) argv.push('--limit', integer(args.limit, 'limit', 1))
      if (args.timeout !== undefined) argv.push('--timeout', numeric(args.timeout, 'timeout'))
      if (args.out !== undefined) argv.push('--out', text(args.out, 'out'))
      return argv
    },
  },
  {
    name: 'eu4_replay',
    description: 'Run one retained workload through the candidate checkout\'s development '
      + 'host and return the execution report. This exercises the implementation being '
      + 'developed; it is not independent qualification.',
    parameters: {
      backend: { type: 'string', enum: ['gl', 'metal'], required: true },
      input: { type: 'string', required: true, description: 'Workload input directory.' },
      out: { type: 'string', required: true, description: 'Fresh output directory.' },
      timeout: { type: 'number', description: 'Execution deadline in seconds. Defaults to 120.' },
    },
    module: 'tools.replay',
    root: config => config.workspace,
    argv: args => {
      const backend = text(args.backend, 'backend')
      if (backend !== 'gl' && backend !== 'metal') throw new Error(`unsupported backend: ${backend}`)
      const argv = ['--backend', backend, '--input', text(args.input, 'input'),
        '--out', text(args.out, 'out')]
      if (args.timeout !== undefined) argv.push('--timeout', numeric(args.timeout, 'timeout'))
      return argv
    },
  },
  {
    name: 'eu4_compare',
    description: 'Compare two retained images exactly and return the existing mismatch '
      + 'counts. Differences are a scientific result, not a tool failure.',
    parameters: {
      reference: { type: 'string', required: true },
      actual: { type: 'string', required: true },
      width: { type: 'integer', required: true },
      height: { type: 'integer', required: true },
      reference_layout: { type: 'string', required: true, description: 'RGBA8 or BGRA8.' },
      reference_origin: { type: 'string', required: true, description: 'top_left or lower_left.' },
      actual_layout: { type: 'string', required: true },
      actual_origin: { type: 'string', required: true },
    },
    module: 'tools.compare',
    root: config => config.infra,
    argv: args => [
      '--reference', text(args.reference, 'reference'),
      '--actual', text(args.actual, 'actual'),
      '--width', integer(args.width, 'width', 1),
      '--height', integer(args.height, 'height', 1),
      '--reference-layout', text(args.reference_layout, 'reference_layout'),
      '--reference-origin', text(args.reference_origin, 'reference_origin'),
      '--actual-layout', text(args.actual_layout, 'actual_layout'),
      '--actual-origin', text(args.actual_origin, 'actual_origin'),
    ],
  },
  {
    name: 'eu4_qualify',
    description: 'Submit the current clean checkpoint to the approved independent '
      + 'validator. All candidate, validator, commit and output identities are bound by '
      + 'the launcher; the model supplies only an optional focused case.',
    parameters: {
      case: { type: 'string', description: 'Optional focused diagnostic case.' },
    },
    module: 'validation.qualify',
    root: config => config.validator,
    privileged: true,
    argv: async (args, config) => {
      const commit = await config.session.checkpoint('independent qualification')
      const out = freshOutput()
      const argv = ['--candidate', config.workspace, '--commit', commit,
        '--validator-commit', config.validatorCommit, '--out', out, '--json-summary']
      if (args.case !== undefined) argv.push('--case', text(args.case, 'case'))
      return argv
    },
  },
]

function freshOutput() {
  const base = join(process.env.EU4_EVIDENCE_ROOT, 'qualification')
  mkdirSync(base, { recursive: true })
  return join(base, `dsh-${Date.now()}-${randomBytes(4).toString('hex')}`)
}

export function mountTools(ctx, config) {
  for (const definition of DEFINITIONS) {
    ctx.effect(() => ctx.tools.register({
      name: definition.name,
      description: definition.description,
      parameters: definition.parameters,
      output: {
        schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args, exec) {
        return invoke(ctx, config, definition, args ?? {}, exec)
      },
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
  const argv = [config.python, '-E', '-s', '-B', '-m', definition.module,
    ...await definition.argv(args, config)]
  const cwd = definition.root(config)
  let spawned = argv
  if (!definition.privileged) {
    const policy = ctx.get('sandboxPolicy').resolve({ session: exec.agent.session })
    if (policy.mode !== 'workspace-write' || policy.workspaceRoot !== config.workspace
        || policy.additionalWritableRoots?.length) {
      throw new Error('scientific tools require confined workspace writes')
    }
    spawned = (await ctx.get('sandbox').confine(argv, policy, signal)).argv
  }
  const allow = definition.privileged ? QUALIFY_ENVIRONMENT : ENVIRONMENT
  const env = Object.fromEntries(Object.entries(process.env)
    .map(([key, value]) => [key, allow.has(key) ? value : undefined]))
  signal.throwIfAborted()
  const worker = ctx.get('subprocess').spawn({
    argv: spawned,
    cwd,
    env,
    signal,
    graceMs: 12_000,
    stdio: {
      stdin: 'ignore',
      stdout: { maxBytes: 512_000 },
      stderr: { maxBytes: 8_000 },
    },
  })
  const outcome = await worker.done
  signal.throwIfAborted()
  const stdout = worker.collected.stdout.readFrom(0)
  const stderr = worker.collected.stderr.readFrom(0).text
  if (stdout.lossy) {
    throw new Error('scientific tool output exceeded its response limit; inspect the retained report')
  }
  if (!stdout.text.trim()) {
    throw new Error(`${definition.name} produced no JSON (exit ${outcome.exitCode}): ${stderr.trim()}`)
  }
  try {
    return JSON.parse(stdout.text)
  } catch {
    throw new Error(`${definition.name} produced malformed JSON (exit ${outcome.exitCode}): ${stderr.trim()}`)
  }
}
