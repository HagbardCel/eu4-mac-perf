/** Session ownership, deadline, cancellation and Git checkpointing.
 *
 * A changed round becomes one ordinary commit before the next round is
 * admitted. Qualification consumes the last settled commit; it never commits.
 */
import { execFile } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import { copyFileSync, existsSync, lstatSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from 'node:path'
import { promisify } from 'node:util'
import { setTimeout as delay } from 'node:timers/promises'
import { scientificProgress } from './progress.js'

const run = promisify(execFile)
const GIT = '/usr/bin/git'
const GIT_TIMEOUT = 15_000
const GIT_OPTIONS = ['-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
  '-c', 'commit.gpgSign=false']
const SHA = /^[0-9a-f]{40}$/
const ADMITTED_TREES = ['renderer/', 'tools/', 'validation/', 'dsh/', 'tests/', 'docs/']
const ADMITTED_FILES = new Set(['CMakeLists.txt', 'requirements.txt', '.gitignore',
  'README.md'])
const HARNESS_DOC_FILES = new Set(['agents.md', 'docs/budget.md'])
const HARNESS_DOC_TREES = ['docs/assessment/', 'docs/plans/']
const harnessDoc = path => {
  const norm = String(path ?? '').replaceAll('\\', '/').replace(/^\.\//, '').replace(/\/+$/, '').toLowerCase()
  return HARNESS_DOC_FILES.has(norm)
    || HARNESS_DOC_TREES.some(prefix => norm === prefix.slice(0, -1) || norm.startsWith(prefix))
}
const INSTRUCTION_FILES = new Set(['agents.md', 'agents.migration.md', 'claude.md',
  'agents.local.md', 'claude.local.md'])
const REQUIRED_PRESET = 'standard'
const ROUND_RESERVE_MS = 10 * 60 * 1000
const IDLE_RESERVE_MS = 13 * 60 * 1000
const MAX_IDLE_ROUNDS = 2
const instructionFile = name => typeof name === 'string' &&
  INSTRUCTION_FILES.has(name.toLowerCase())
const GENERATED_DIRECTORIES = new Set(['node_modules', '.build'])
const CONFLICTS = ['MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply']

export class ToolError extends Error {
  constructor(message, operational = false) { super(message); this.operational = operational }
}

const FOREGROUND_TOOLS = new Set([
  'bash', 'read', 'edit', 'write', 'apply_patch', 'glob', 'grep', 'read_image',
  'get_goal', 'create_goal', 'update_goal',
  'job_output', 'job_kill', 'job_list',
])

async function assertCandidateIdentity(config, expectedHead) {
  const { workspace, branch, gitDir } = config
  if ((await git(workspace, ['rev-parse', 'HEAD'])).trim() !== expectedHead) {
    throw new ToolError('checkpoint refuses an unexpected branch-history change')
  }
  if ((await git(workspace, ['symbolic-ref', '--quiet', 'HEAD'])).trim() !== `refs/heads/${branch}`) {
    throw new ToolError(`candidate is not on the bound branch refs/heads/${branch}`)
  }
  if ((await git(workspace, ['rev-parse', '--absolute-git-dir'])).trim() !== gitDir) {
    throw new ToolError('candidate Git metadata does not match the bound worktree')
  }
}

export async function checkpoint(config, reason, expectedHead) {
  const { workspace, branch, gitDir } = config
  const indexPath = join(gitDir, 'index'), indexLock = `${indexPath}.lock`
  try { writeFileSync(indexLock, '', { flag: 'wx', mode: 0o600 }) } catch (error) {
    throw error.code === 'EEXIST' ? new Error('checkpoint refuses active Git operation: index.lock') : error
  }
  let owned = true
  const temporaryIndex = join(gitDir, `.eu4-checkpoint-${process.pid}-${Date.now()}.index`)
  const env = { GIT_INDEX_FILE: temporaryIndex }
  const adopt = () => { renameSync(temporaryIndex, indexLock); renameSync(indexLock, indexPath); owned = false }
  try {
    await assertCandidateIdentity(config, expectedHead)
    for (const name of CONFLICTS) if (existsSync(join(gitDir, name))) throw new Error(`checkpoint refuses active Git operation: ${name}`)
    const entries = await status(workspace)
    if (!entries.length) { await assertCandidateIdentity(config, expectedHead); return expectedHead }
    const ignoredPaths = await ignored(workspace, entries.map(entry => entry.path.replace(/\/$/, '')))
    const paths = new Set()
    for (const entry of entries) {
      const path = entry.path.replace(/\/$/, '')
      if (!admitted(path)) throw new Error(`checkpoint refuses a path outside the admitted scope: ${path}`)
      if (!entry.code.includes('D') && ignoredPaths.has(path)) throw new Error(`checkpoint refuses a generated or ignored path: ${path}`)
      paths.add(path)
      if (entry.code.includes('D')) continue
      try { if (lstatSync(join(workspace, path)).isSymbolicLink()) throw new Error(`checkpoint refuses a symlink: ${path}`) }
      catch (error) { if (error.code !== 'ENOENT') throw error }
    }
    const pending = entries.filter(entry => entry.code[1] !== ' ').map(entry => entry.path.replace(/\/$/, '')).sort()
    copyFileSync(indexPath, temporaryIndex)
    if (pending.length) await git(workspace, ['add', '-A', '--', ...pending], undefined, env)
    const normalized = await status(workspace, env)
    if (!normalized.length) { await assertCandidateIdentity(config, expectedHead); adopt(); return expectedHead }
    if (!normalized.every(entry => entry.code[1] === ' ')) throw new Error('checkpoint refuses remaining unstaged or untracked changes')
    const changed = normalized.map(entry => entry.path)
    const unexpected = changed.find(path => !paths.has(path))
    if (unexpected) throw new Error(`checkpoint refuses a staged change outside the admitted change set: ${unexpected}`)
    const binary = (await git(workspace, ['diff', '--cached', '--numstat', '--diff-filter=AM',
      '--no-renames', 'HEAD'], undefined, env)).split('\n').find(line => line.startsWith('-\t-\t'))
    if (binary) throw new Error(`checkpoint refuses a staged binary artifact: ${binary.split('\t')[2]}`)
    const records = (await git(workspace, ['ls-files', '-s', '-z', '--', ...changed], undefined, env)).split('\0')
    const invalid = records.find(record => record && ['120000', '160000'].includes(record.slice(0, 6)))
    if (invalid) throw new Error(`checkpoint refuses a staged symlink or gitlink: ${invalid.slice(6)}`)
    let head
    try {
      const tree = (await git(workspace, ['write-tree'], undefined, env)).trim()
      head = (await git(workspace, ['-c', 'user.name=eu4-dsh', '-c', 'user.email=eu4-dsh@localhost',
        'commit-tree', tree, '-p', expectedHead, '-m', `Candidate checkpoint: ${reason}`], undefined, env)).trim()
      await git(workspace, ['update-ref', `refs/heads/${branch}`, head, expectedHead])
    } catch (error) {
      const actual = (await git(workspace, ['rev-parse', 'HEAD']).catch(() => '')).trim()
      throw new Error(`checkpoint publication failed (${actual && actual !== expectedHead ? `actual HEAD ${actual}; checkpoint is unconfirmed` : `last confirmed ${expectedHead}; actual HEAD ${actual || 'uncertain'}; candidate index preserved`}): ${error.message}`, { cause: error })
    }
    try { await assertCandidateIdentity(config, head); if ((await status(workspace, env)).length) throw new Error('candidate worktree is dirty') }
    catch (error) { throw new Error(`checkpoint publication at ${head} was not confirmed; last confirmed ${expectedHead}; checkpoint is unconfirmed: ${error.message}`, { cause: error }) }
    try { adopt() } catch (error) { throw new Error(`checkpoint commit ${head} succeeded but index update failed; last confirmed ${expectedHead}; checkpoint is unconfirmed: ${error.message}`, { cause: error }) }
    if ((await status(workspace)).length) throw new Error('checkpoint did not leave a clean worktree')
    return head
  } finally { rmSync(temporaryIndex, { force: true }); if (owned) rmSync(indexLock, { force: true }) }
}
async function git(workspace, args, input, extra = {}) {
  const job = run(GIT, ['-C', workspace, ...GIT_OPTIONS, ...args], {
    cwd: workspace, maxBuffer: 16 * 1024 * 1024, timeout: GIT_TIMEOUT,
    env: { PATH: '/usr/bin:/bin', LC_ALL: 'C', HOME: process.env.HOME ?? '/tmp', ...extra },
  })
  if (input !== undefined) job.child.stdin.end(input)
  return (await job).stdout
}

async function ignored(workspace, paths) {
  try {
    const output = await git(workspace, ['check-ignore', '--no-index', '--stdin', '-z'],
                             paths.map(path => `${path}\0`).join(''))
    return new Set(output.split('\0').filter(Boolean))
  } catch (error) {
    if (error.code === 1) return new Set()
    throw error
  }
}

async function status(workspace, extra = {}) {
  const raw = await git(workspace, ['status', '--porcelain=v1', '-z', '--no-renames',
    '--untracked-files=all', '--ignored=no'], undefined, extra)
  const entries = []
  for (const token of raw.split('\0')) {
    if (!token) continue
    const code = token.slice(0, 2)
    if (['DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'].includes(code)) {
      throw new Error(`checkpoint refuses an unmerged path: ${token.slice(3)}`)
    }
    entries.push({ code, path: token.slice(3) })
  }
  return entries
}

function admitted(path) {
  if (!path || path.startsWith('/') || path.split('/').includes('..')) return false
  if (harnessDoc(path)) return false
  const parts = path.split('/')
  if (instructionFile(parts.at(-1))) return false
  if (parts.some(part => GENERATED_DIRECTORIES.has(part))) return false
  return ADMITTED_FILES.has(path) || ADMITTED_TREES.some(item => path.startsWith(item))
}

function protectedWrite(exec, workspace) {
  const { file_path, input } = exec.arguments ?? {}
  const targets = exec.name === 'apply_patch' && typeof input === 'string'
    ? [...input.matchAll(/^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$/gm)].map(m => m[1])
    : ['write', 'edit'].includes(exec.name) && typeof file_path === 'string' ? [file_path] : []
  return targets.some(target => {
    const trimmed = target.trim()
    if (trimmed.split(/[\\/]/).some(part => part.toLowerCase() === '.git' || instructionFile(part))) return true
    const resolved = resolve(workspace, trimmed)
    return inside(workspace, resolved) && harnessDoc(relative(workspace, resolved))
  })
}

export function inside(root, path) {
  const location = relative(root, path)
  return !isAbsolute(location) && location !== '..' && !location.startsWith('..' + sep)
}

function realRoot(path) {
  try { return realpathSync(path) } catch { return resolve(path) }
}

function sessionSpillRoot(ctx, agent) {
  const root = ctx.get('spillStore')?.root
  const id = agent?.session?.header?.id ?? agent?.session?.id
  if (typeof root !== 'string' || !root || typeof id !== 'string' || !id) return undefined
  const digest = createHash('sha256').update(String(id)).digest('hex').slice(0, 12)
  return realRoot(join(realRoot(root), `session-${digest}`))
}

function readScopeViolation(exec, workspace, spillDir) {
  const key = exec.name === 'read' || exec.name === 'read_image' ? 'file_path'
    : exec.name === 'grep' || exec.name === 'glob' ? 'path' : null
  const raw = key && exec.arguments?.[key]
  if (typeof raw !== 'string' || !raw) return undefined
  if (raw.startsWith('~') || raw.includes('\0')) return 'outside'
  let resolved
  try {
    resolved = realpathSync(isAbsolute(raw) ? raw : `${workspace}${sep}${raw}`)
  } catch (error) {
    if (error?.code !== 'ENOENT' || raw.split(/[\\/]/).includes('..')) return 'outside'
    let ancestor = resolve(workspace, raw)
    while (ancestor !== dirname(ancestor) && !lstatSync(ancestor, { throwIfNoEntry: false })) ancestor = dirname(ancestor)
    try { resolved = realpathSync(ancestor) } catch { return 'outside' }
  }
  const root = realRoot(workspace)
  if (!inside(root, resolved)) {
    if ((exec.name === 'read' || exec.name === 'grep')
        && !raw.split(/[\\/]/).includes('..') && spillDir && inside(spillDir, resolved)) {
      return undefined
    }
    return 'outside'
  }
  const candidatePath = resolve(workspace, raw)
  if ((inside(workspace, candidatePath) && harnessDoc(relative(workspace, candidatePath)))
      || harnessDoc(relative(root, resolved))) return 'harness-doc'
  return undefined
}

export function confined(policy, workspace) {
  return policy.mode === 'workspace-write' && policy.workspaceRoot === workspace
    && !policy.additionalWritableRoots?.length
}

export function createSession(ctx, config, scientific = []) {
  const { workspace, head, deadline, stopPath } = config
  const scientificTools = new Set(scientific)
  for (const name of ['subprocess', 'sandbox', 'sandboxPolicy', 'jobs', 'agentPresets']) {
    if (!ctx.get(name)) throw new Error(`the bounded EU4 session requires the ${name} service`)
  }
  const remaining = Number(deadline) * 1000 - Date.now()
  const expires = performance.now() + remaining
  const stopController = new AbortController()
  const recordPath = join(dirname(stopPath),
    `launch-${basename(stopPath).replace(/^stopped-/, '')}.json`)
  const goalOf = agent => { const goal = ctx.goals.get(agent); return goal && { id: String(goal.id), revision: Number(goal.revision) } }
  const updateLaunch = changes => {
    const record = JSON.parse(readFileSync(recordPath, 'utf8'))
    for (const [key, value] of Object.entries(changes)) if (value !== undefined) record[key] = value
    const temporary = `${recordPath}.${process.pid}.tmp`
    writeFileSync(temporary, JSON.stringify(record, null, 2) + '\n', { mode: 0o600 })
    renameSync(temporary, recordPath)
  }
  const science = config.integrationCommit && scientificProgress(config.science, science => {
    try { updateLaunch({ science }) }
    catch (error) {
      failOperational(owner, { tool: 'scientific continuation', request: {}, failure: error.message })
      throw new ToolError('scientific continuation could not persist its investigation', true)
    }
  }, config.reviewedEffects ?? null)
  let contextKey, compacted, proofCheck, checkedSettlementKey = null, mutationSeq = 0
  let owner, claimant, admittedTurn, pending, writing, flushBarrier = Promise.resolve(), stopped = false, shutdown, round
  const settlementKey = () => {
    const libs = (config.liveLibs ?? []).map(path => {
      try { const st = lstatSync(path); return [path, st.mtimeMs, st.size] } catch { return [path, null, null] }
    })
    const s = science?.settlement?.()
    return JSON.stringify([s && [s.id, s.results, s.correspondence], lastSettled, mutationSeq, libs])
  }
  const offlineNotice = () => config.liveAvailable === false
    ? 'Envelope: offline-only (static research, implementation, and offline diagnostics only; live EU4 capture/trace tools are disabled and cannot establish live correspondence).'
    : ''
  const validatorDriftNotice = () => {
    const d = config.validatorDrift, sha8 = String(d?.commit ?? '').slice(0, 8)
    if (!d) return ''
    return [
      ...(d.integration?.length ? [`At launch, bound validator ${sha8} TRUSTED_ABI differed from integration (${d.integration.join(', ')}); refresh the approved validator before the next session.`] : []),
      ...(d.candidate?.length ? [`At launch, candidate TRUSTED_ABI differed from bound validator ${sha8} (${d.candidate.join(', ')}); eu4_qualify will reject differing interfaces until reconciled—do not revert reconciled headers.`] : []),
    ].join(' ')
  }
  let lastSettled = head, trackedGoal, wrapup = false, cancelRequested = false, operational, idleRounds = 0
  const anchor = SHA.test(String(config.anchor ?? '')) ? config.anchor : head
  let failure = !SHA.test(String(head)) || !Number.isFinite(remaining)
    ? new Error('the EU4 session requires a bound initial commit and deadline') : undefined
  let persistenceFailure

  const timeExpired = () => performance.now() >= expires || Date.now() >= Number(deadline) * 1000
  const expired = () => stopped || timeExpired()
  const owns = agent => Boolean(owner && agent && agent.session === owner.session)
  const compatiblePreset = agent => {
    const presets = ctx.get('agentPresets')
    return Boolean(presets && agent
      && presets.composedPreset?.(agent.ctx) === REQUIRED_PRESET
      && presets.presetForSession?.(agent.session) === REQUIRED_PRESET)
  }
  const admitted = () => !expired() && admittedTurn !== undefined && pending === undefined
    && !writing && !failure && !stopController.signal.aborted
  const nativeWrapup = messages => Array.isArray(messages) && messages.length === 1
    && messages[0]?.role === 'user' && messages[0]?.source?.kind === 'tool-goal'
    && messages[0].source.form === 'notice'
    && typeof messages[0].source.summary === 'string'
    && messages[0].content?.length === 1 && messages[0].content[0]?.type === 'text'
    && /^<(?:goal_complete|goal_blocked)>\n/.test(messages[0].content[0].text)
  const wrapupStep = (agent, turn, messages) => wrapup && !failure && !timeExpired()
    && owns(agent) && admittedTurn === turn && nativeWrapup(messages)
  const activeJobs = () => ctx.get('jobs').list(owner.session.id)
    .filter(job => job.finishedAt === undefined)
  const settlementApplicability = () => {
    const settlement = science?.settlement?.()
    if (!settlement) return { applicable: null, reason: null }
    if (!proofCheck) return { applicable: null, reason: 'proof_unavailable' }
    if (activeJobs().length > 0) return { applicable: null, reason: 'active_background_jobs' }
    if (checkedSettlementKey === null || checkedSettlementKey !== settlementKey()) {
      return { applicable: null, reason: science.current() ? 'active_investigation' : 'pending_reconciliation' }
    }
    return { applicable: !settlement.invalidated?.length, reason: null }
  }
  async function reconcileSettlement(agent, signal = stopController.signal) {
    if (!science || science.current() || !science.settlement() || !proofCheck) return true
    if (activeJobs().length > 0) {
      checkedSettlementKey = null
      return true
    }
    const key = settlementKey()
    if (key === checkedSettlementKey) return true
    try {
      const proof = await proofCheck(agent, science.records('reconcile'), signal)
      if (signal.aborted || failure || expired()) return false
      science.reconcile(proof)
      checkedSettlementKey = activeJobs().length === 0 && settlementKey() === key ? key : null
      return true
    } catch (error) {
      if (!signal.aborted && !failure && !expired()) failOperational(agent, {
        tool: 'eu4_progress', request: { action: 'reconcile' }, failure: error.message,
      })
      return false
    }
  }

  ctx.effect(() => {
    const runtime = ctx.get('subprocess')
    const spawn = runtime.spawn
    runtime.spawn = function tracked(spec) {
      const current = round
      if (!current) return spawn.call(this, spec)
      const signal = spec.signal ? AbortSignal.any([spec.signal, current.stop.signal]) : current.stop.signal
      const handle = spawn.call(this, { ...spec, signal })
      const exited = handle.waitForExit().catch(() => false)
      current.exited = Promise.all([current.exited, exited]).then(([prior, next]) => prior && next)
      return handle
    }
    return () => { runtime.spawn = spawn }
  })

  function settleRound(current) {
    if (!current) return Promise.resolve()
    if (current.settling) return current.settling
    current.stop.abort()
    current.settling = (async () => {
      const registry = ctx.get('jobs')
      const jobs = activeJobs()
      for (const job of jobs) registry.kill(job.id, owner.session.id)
      await Promise.all(jobs.map(job => registry.wait(job.id, 15_000, owner.session.id)))
      if (activeJobs().length) throw new Error('native jobs did not confirm shutdown')
      if (!await Promise.race([current.exited, delay(15_000, false, { ref: false })])) {
        throw new Error('native shell processes did not confirm shutdown')
      }
      if (!await Promise.race([current.live, delay(15_000, false, { ref: false })])) {
        throw new Error('live acquisition settlement was not established')
      }
    })().catch(error => { failure ??= error; throw error })
    return current.settling
  }

  function trackLive(settlement) {
    const current = round
    const checked = Promise.resolve(settlement).then(
      value => {
        if (value !== true) throw new Error('live acquisition settlement was not established')
        return true
      },
      () => { throw new Error('live acquisition settlement evidence was not retained') })
    if (!current) {
      if (!failure) {
        failure = new Error('live acquisition occurred outside an admitted round')
        void stop(false, 'settlement-failed').catch(error => ctx.logger.error(error))
      }
      void checked.catch(() => {})
      return
    }
    current.live = Promise.all([
      current.live,
      checked.then(() => true, () => false),
    ]).then(([prior, next]) => prior && next)
    void checked.catch(error => {
      if (failure) return
      failure = error
      void stop(false, 'settlement-failed').catch(error => ctx.logger.error(error))
    })
  }

  function failOperational(agent, details) {
    if (stopped || failure || timeExpired() || !owns(agent)) return false
    const trace = join(dirname(dirname(recordPath)), 'sessions')
    const sessionId = String((owner ?? claimant)?.session?.id ?? 'unknown')
    const d = { tool: details.tool, request: details.request ?? null, failure: details.failure,
      checkpoint: lastSettled, settlement: details.settlement ?? null,
      acquisition: details.acquisition ?? null, report: details.report ?? null,
      session: sessionId, record: recordPath, trace }
    d.message = `operational failure in ${d.tool}: ${d.failure}; request=${JSON.stringify(d.request)}; `
      + `session=${d.session}; durable checkpoint at failure=${d.checkpoint}; `
      + `unresolved operational state=${JSON.stringify(d.settlement)}; `
      + `acquisition or recovery=${JSON.stringify(d.acquisition)}; report=${JSON.stringify(d.report)}; `
      + `launch record=${d.record}; session trace=${d.trace}; final settled SHA, if any, is in the launch record`
    operational = d
    const goal = ctx.goals.get(agent)
    try {
      if (goal?.phase === 'active') {
        ctx.goals.block(agent, { id: goal.id, revision: goal.revision },
          { code: 'operational-error', message: d.message })
        return true
      }
    } catch (error) { ctx.logger.error(error) }
    void stop(false, 'operational-error').catch(error => ctx.logger.error(error))
    return true
  }

  async function flush(session) {
    if (session !== owner?.session || pending === undefined) return
    if (writing) return writing
    if (failure) throw failure
    const turn = pending
    let stage = 'settlement-failed'
    writing = (async () => {
      await shutdown
      await settleRound(round)
      stage = 'checkpoint-failed'
      if (ctx.get('terminals')?.list(owner).length) throw new Error('cannot checkpoint while native terminals remain active')
      const settled = await checkpoint(config, `round ${turn}`, lastSettled)
      idleRounds = settled === lastSettled && !round?.tools ? idleRounds + 1 : 0
      updateLaunch({ settled })
      lastSettled = settled
      await shutdown
      pending = undefined; round = undefined
      ctx.logger.info(`candidate checkpoint ${lastSettled}`)
    })().catch(error => {
      failure ??= error
      void stop(false, stage).catch(error => ctx.logger.error(error))
      throw error
    }).finally(() => { writing = undefined })
    return writing
  }

  function stop(cancelTurn, reason = 'cancelled') {
    if (!stopped) {
      stopped = true
      if (reason !== 'completed' && reason !== 'blocked') wrapup = false
      stopController.abort()
      try {
        updateLaunch(operational && reason === 'operational-error'
          ? { disposition: reason, operational } : { disposition: reason })
      } catch (error) { ctx.logger.error(error) }
      try { writeFileSync(stopPath, '', { mode: 0o600 }) } catch (error) { ctx.logger.error(error) }
      const subject = owner ?? claimant
      if (subject) shutdown = (async () => {
        try { ctx.goals.disarm(subject) } catch (error) { ctx.logger.error(error) }
        await settleRound(round)
      })()
    }
    if (cancelTurn) {
      wrapup = false
      if (owner && !cancelRequested) {
        cancelRequested = true
        try { owner.cancel({ kind: 'user' }) } catch (error) { ctx.logger.error(error) }
      }
    }
    return shutdown ?? Promise.resolve()
  }

  function flushFailure(error) {
    if (failure || persistenceFailure) return
    ctx.logger.error(error)
    persistenceFailure = error
    void stop(wrapup, 'persistence-failed').catch(error => ctx.logger.error(error))
  }

  ctx.effect(() => {
    const sessions = ctx.sessions
    const nativeFlush = sessions.flush
    sessions.flush = session => {
      const relevant = owner
        ? session === owner.session
        : Boolean(claimant && session === claimant.session)
      let native
      try { native = nativeFlush.call(sessions, session) } catch (error) {
        if (relevant) flushFailure(error)
        throw error
      }
      const observed = Promise.resolve(native).catch(error => {
        if (relevant) flushFailure(error)
        throw error
      })
      if (relevant) flushBarrier = Promise.allSettled([flushBarrier, observed]).then(() => {})
      return observed
    }
    return () => { sessions.flush = nativeFlush }
  })

  async function awaitFlushes() {
    while (true) {
      const barrier = flushBarrier
      await barrier
      if (barrier === flushBarrier) return
    }
  }

  async function qualificationTarget() {
    if (failure) throw failure
    if (persistenceFailure) throw persistenceFailure
    if (expired()) throw new ToolError('the bounded scientific session has closed admission')
    try { await assertCandidateIdentity(config, lastSettled) } catch (error) {
      if (!(error instanceof ToolError)) throw error
      throw new ToolError('qualification requires the last settled checkpoint; finish the round first')
    }
    if ((await status(workspace)).length)
      throw new ToolError('qualification requires a clean candidate worktree; finish the round first')
    return lastSettled
  }

  async function modifiedPaths() {
    const paths = new Set((await status(workspace)).map(entry => entry.path.replace(/\/$/, '')))
    if (lastSettled !== anchor) {
      const committed = await git(workspace, ['diff', '--name-only', '-z', anchor, lastSettled])
      for (const entry of committed.split('\0')) if (entry) paths.add(entry)
    }
    return paths
  }

  ctx.effect(() => {
    const timer = setTimeout(() => {
      void (async () => {
        try { await stop(true, 'expired') } catch (error) { ctx.logger.error(error) }
        try {
          if (owner?.status === 'idle') await ctx.sessions.flush(owner.session)
        } catch (error) { flushFailure(error) }
      })()
    }, Number.isFinite(remaining) ? Math.max(0, remaining) : 0)
    return () => clearTimeout(timer)
  })

  ctx.on('session/flush', flush)
  ctx.on('goal/changed', ({ agent, change }) => {
    if (!owns(agent)) return
    const inTurn = ctx.agents.currentInitiator() === agent
    const pause = change.operation === 'pause' && !inTurn
    const terminal = ['complete', 'block', 'clear'].includes(change.operation)
    const current = goalOf(agent)
    try {
      if (!expired() && !failure) updateLaunch({ goal: current })
      if (current) trackedGoal = current
    } catch (error) {
      failure ??= error; ctx.logger.error(error)
      if (!pause) { void stop(false, 'launch-record-failed').catch(error => ctx.logger.error(error)); return }
    }
    if (terminal && (!trackedGoal || change.ref?.id === trackedGoal.id)) {
      const reason = change.operation === 'complete' ? 'completed' : change.operation === 'block'
        ? (operational ? 'operational-error' : 'blocked') : 'cleared'
      if (change.operation !== 'clear' && inTurn && !stopped && !failure) wrapup = true
      void stop(change.operation === 'clear' || !inTurn, reason)
        .catch(error => ctx.logger.error(error))
      return
    }
    if (pause) void stop(true, 'paused').catch(error => ctx.logger.error(error))
  })
  ctx.on('session/event', (session, event) => {
    if (!owner || session !== owner.session) return
    if (event.type === 'compaction/end') compacted = true
    if (event.type !== 'turn/end') return
    if (event.data.turn === admittedTurn) { pending = admittedTurn; admittedTurn = undefined }
    if (event.data.reason.kind === 'aborted')
      stop(false).catch(error => ctx.logger.error(error))
  })
  ctx.on('agent/status', ({ agent, status }) => {
    if (status === 'idle' && owns(agent) && pending !== undefined)
      return ctx.sessions.flush(agent.session).catch(flushFailure)
  })
  ctx.on('agent/pre-step', async ({ agent, turn, messages }, next) => {
    const closed = () => failure || (expired() && !wrapupStep(agent, turn, messages))
    if (closed() || agent.session.header.cwd !== workspace || !compatiblePreset(agent)
        || (owner ? !owns(agent) : claimant && claimant !== agent)) return { kind: 'reject' }
    if (!owner && agent.session.snapshotEvents().some(event => event.type === 'user/message')) return { kind: 'reject' }
    if (!owner) claimant = agent
    try {
      const reserveExpired = () => owner && turn > 1 && admittedTurn !== turn
        && !wrapupStep(agent, turn, messages)
        && (remainingMs() < ROUND_RESERVE_MS
            || (idleRounds >= MAX_IDLE_ROUNDS && remainingMs() < IDLE_RESERVE_MS))
      const expireReserve = async () => {
        try { await stop(true, 'expired') } catch (error) { ctx.logger.error(error) }
        return { kind: 'reject' }
      }
      try {
        await awaitFlushes()
        if (pending !== undefined) {
          await ctx.sessions.flush(agent.session)
          await awaitFlushes()
        }
      } catch (error) {
        flushFailure(error); return { kind: 'reject' }
      }
      if (closed()) return { kind: 'reject' }
      if (reserveExpired()) return expireReserve()
      const decision = await next()
      await awaitFlushes()
      if (decision.kind === 'reject' || closed() || !compatiblePreset(agent)) return { kind: 'reject' }
      if (reserveExpired()) return expireReserve()
      if (!owner) {
        if (claimant !== agent) return { kind: 'reject' }
        try { updateLaunch({ session: String(agent.session.id), disposition: 'open', goal: goalOf(agent) }) }
        catch (error) { failure ??= error; stop(false, 'launch-record-failed'); return { kind: 'reject' } }
        owner = agent
        trackedGoal = goalOf(agent)
      } else if (!owns(agent)) return { kind: 'reject' }
      if (decision.kind === 'enter' && admittedTurn !== turn) {
        round = { stop: new AbortController(), exited: Promise.resolve(true),
          live: Promise.resolve(true), tools: 0 }; admittedTurn = turn
      }
      if (science && !wrapupStep(agent, turn, messages)) {
        if (!await reconcileSettlement(agent)) return { kind: 'reject' }
        const current = science.current()
        const key = JSON.stringify([turn, current?.id, current?.stage])
        if (key !== contextKey || compacted) {
          contextKey = key; compacted = false
          const notices = [offlineNotice(), validatorDriftNotice()].filter(Boolean).join(' ')
          const text = (current
            ? `Active scientific investigation: ${current.question} (${current.id}, stage ${current.stage}). Use eu4_progress and compare the required effects: ${current.effects.join(', ')}.`
            : 'Use eu4_progress status to inspect state or eu4_progress open for the earliest material gap in scientific evidence.') + (notices ? ` ${notices}` : '')
          return { ...decision, messages: [...(decision.messages ?? []), { id: randomUUID(), role: 'user',
            source: { kind: 'eu4-science', form: 'snapshot', sections: [{ name: 'eu4-science', text }] },
            content: [{ type: 'text', text }] }] }
        }
      }
      return decision
    } finally {
      if (claimant === agent) claimant = undefined
    }
  })

  ctx.effect(() => ctx.tools.guard(exec => {
    if (!owns(exec.agent) || !admitted()) return 'the bounded EU4 session has closed admission'
    if (!compatiblePreset(exec.agent)) return 'the bounded EU4 session requires the standard agent preset'
    if (!confined(ctx.get('sandboxPolicy').resolve({ session: exec.agent.session }), workspace)) {
      return 'the bounded EU4 session requires confined workspace writes'
    }
    const args = exec.arguments ?? {}
    const name = exec.name
    if (name === 'update_goal' && args.action === 'complete') {
      if (config.liveAvailable === false)
        return 'This offline-only session cannot establish live migration completion; live EU4 execution is unavailable.'
      const settled = science?.settlement?.()
      if (science?.current())
        return 'Settle the active scientific investigation before requesting goal completion.'
      if (settled?.correspondence === 'og')
        return 'The latest settled investigation established O/G correspondence only; Metal correspondence remains unestablished for mission completion.'
      if (settled && proofCheck && (activeJobs().length > 0 || settlementKey() !== checkedSettlementKey))
        return activeJobs().length > 0
          ? 'Wait for active background jobs to finish and reconcile the settled investigation before requesting goal completion.'
          : 'Reconcile the settled investigation before requesting goal completion.'
      if (settled?.invalidated?.length)
        return `The latest settled investigation is no longer applicable to current binaries/revision${settled.rejection_reasons?.length ? ` (${settled.rejection_reasons.join('; ')})` : ''}; re-verify or establish applicable cumulative/live evidence before requesting goal completion.`
    }
    const scientific = scientificTools.has(name)
    if (scientific && !ctx.tools.executable(name, exec.agent, exec.toolSet)
        || !scientific && typeof name === 'string' && name.startsWith('eu4_')) {
      failOperational(exec.agent, { tool: name, request: args,
        failure: scientific ? 'the required scientific tool is unavailable'
          : 'the required scientific tool is not registered in this session' })
      return `the required scientific tool ${name} is unavailable`
    }
    if (!scientific && !FOREGROUND_TOOLS.has(name)) {
      return 'use confined foreground tools or a background bash job for offline diagnostics'
    }
    if ((args.run_in_background && name !== 'bash')
        || (args.sandbox_permissions && args.sandbox_permissions !== 'workspace-write')) {
      return 'use confined foreground tools or a background bash job for offline diagnostics'
    }
    if (protectedWrite(exec, workspace)) {
      return 'Git metadata, auto-loaded instructions and harness-development docs are protected. Put policy proposals in ordinary documentation.'
    }
    const readIssue = readScopeViolation(exec, workspace, sessionSpillRoot(ctx, exec.agent))
    if (readIssue === 'harness-doc') {
      return 'harness-development documentation (AGENTS.md, docs/budget.md, docs/assessment/, docs/plans/) is outside the autonomous migration scope'
    }
    if (readIssue === 'outside') {
      return 'read and search paths must stay inside the candidate workspace (use eu4_inspect for evidence)'
    }
    if (['edit', 'write', 'apply_patch', 'bash'].includes(name)) mutationSeq += 1
    if (round) round.tools += 1
    return undefined
  }))

  return {
    owns,
    open: admitted,
    failOperational,
    launchRecord: recordPath,
    signal: execSignal => {
      const signals = [stopController.signal]
      if (round) signals.push(round.stop.signal)
      if (execSignal) signals.push(execSignal)
      signals.push(AbortSignal.timeout(Math.max(1, Math.ceil(remainingMs()))))
      return AbortSignal.any(signals)
    },
    qualificationTarget,
    modifiedPaths,
    trackLive,
    science,
    settlementApplicability,
    reconcileSettlement,
    setProofCheck: fn => { proofCheck = fn },
  }

  function remainingMs() {
    return Math.max(0, Math.min(expires - performance.now(), Number(deadline) * 1000 - Date.now()))
  }
}
