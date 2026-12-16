/** Session ownership, deadline, cancellation and Git checkpointing.
 *
 * A changed round becomes one ordinary commit before the next round is
 * admitted. Qualification consumes the last settled commit; it never commits.
 */
import { execFile } from 'node:child_process'
import { existsSync, lstatSync, readFileSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { promisify } from 'node:util'
import { setTimeout as delay } from 'node:timers/promises'

const run = promisify(execFile)
const GIT = '/usr/bin/git'
const GIT_TIMEOUT = 15_000
const GIT_OPTIONS = ['-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
  '-c', 'commit.gpgSign=false']
const SHA = /^[0-9a-f]{40}$/
const ADMITTED_TREES = ['renderer/', 'tools/', 'validation/', 'dsh/', 'tests/', 'docs/']
const ADMITTED_FILES = new Set(['CMakeLists.txt', 'requirements.txt', '.gitignore',
  'README.md'])
const INSTRUCTION_FILES = new Set(['agents.md', 'claude.md', 'agents.local.md',
  'claude.local.md'])
const instructionFile = name => typeof name === 'string' &&
  INSTRUCTION_FILES.has(name.toLowerCase())
const GENERATED_DIRECTORIES = new Set(['node_modules', '.build'])
const CONFLICTS = ['MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply']

const FOREGROUND_TOOLS = new Set([
  'bash', 'read', 'edit', 'write', 'apply_patch', 'glob', 'grep', 'read_image',
  'skill', 'todo_write', 'get_goal', 'create_goal', 'update_goal',
  'eu4_research', 'eu4_emulate', 'eu4_replay', 'eu4_compare', 'eu4_inspect', 'eu4_translate', 'eu4_qualify', 'eu4_function_compare', 'eu4_trace', 'eu4_capture',
  'eu4_live_compare',
])

async function assertCandidateIdentity(config, expectedHead) {
  const { workspace, branch, gitDir } = config
  if ((await git(workspace, ['rev-parse', 'HEAD'])).trim() !== expectedHead) {
    throw new Error('checkpoint refuses an unexpected branch-history change')
  }
  if ((await git(workspace, ['symbolic-ref', '--quiet', 'HEAD'])).trim() !== `refs/heads/${branch}`) {
    throw new Error(`candidate is not on the bound branch refs/heads/${branch}`)
  }
  if ((await git(workspace, ['rev-parse', '--absolute-git-dir'])).trim() !== gitDir) {
    throw new Error('candidate Git metadata does not match the bound worktree')
  }
}

export async function checkpoint(config, reason, expectedHead) {
  const { workspace, gitDir } = config
  await assertCandidateIdentity(config, expectedHead)
  for (const name of CONFLICTS) {
    if (existsSync(join(gitDir, name))) throw new Error(`checkpoint refuses active Git operation: ${name}`)
  }
  const entries = await status(workspace)
  if (!entries.length) return expectedHead
  const ignoredPaths = await ignored(workspace, entries.map(entry => entry.path))
  const paths = new Set()
  for (const entry of entries) {
    if (!admitted(entry.path)) {
      throw new Error(`checkpoint refuses a path outside the admitted scope: ${entry.path}`)
    }
    if (!entry.code.includes('D') && ignoredPaths.has(entry.path)) {
      throw new Error(`checkpoint refuses a generated or ignored path: ${entry.path}`)
    }
    paths.add(entry.path)
    if (entry.code.includes('D')) continue
    let info
    try {
      info = lstatSync(join(workspace, entry.path))
    } catch (error) {
      if (error.code === 'ENOENT') continue
      throw error
    }
    if (info.isSymbolicLink()) throw new Error(`checkpoint refuses a symlink: ${entry.path}`)
  }
  const list = [...paths].sort()
  await git(workspace, ['add', '-A', '--', ...list])
  const binary = (await git(workspace, ['diff', '--cached', '--numstat', '--diff-filter=AM',
    '--no-renames', '--', ...list])).split('\n').find(line => line.startsWith('-\t-\t'))
  if (binary) throw new Error(`checkpoint refuses a staged binary artifact: ${binary.split('\t')[2]}`)
  for (const record of (await git(workspace, ['ls-files', '-s', '-z', '--', ...list])).split('\0')) {
    if (record && ['120000', '160000'].includes(record.slice(0, 6))) {
      throw new Error(`checkpoint refuses a staged symlink or gitlink: ${record.slice(6)}`)
    }
  }
  await git(workspace, ['-c', 'user.name=eu4-dsh', '-c', 'user.email=eu4-dsh@localhost',
    'commit', '-m', `Candidate checkpoint: ${reason}`])
  const head = (await git(workspace, ['rev-parse', 'HEAD'])).trim()
  if ((await status(workspace)).length) throw new Error('checkpoint did not leave a clean worktree')
  return head
}

async function git(workspace, args, input) {
  const job = run(GIT, ['-C', workspace, ...GIT_OPTIONS, ...args], {
    cwd: workspace, maxBuffer: 16 * 1024 * 1024, timeout: GIT_TIMEOUT,
    env: { PATH: '/usr/bin:/bin', LC_ALL: 'C', HOME: process.env.HOME ?? '/tmp' },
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

async function status(workspace) {
  const raw = await git(workspace, ['status', '--porcelain=v1', '-z', '--no-renames',
    '--untracked-files=all', '--ignored=no'])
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
  const parts = path.split('/')
  if (instructionFile(parts.at(-1))) return false
  if (parts.some(part => GENERATED_DIRECTORIES.has(part))) return false
  return ADMITTED_FILES.has(path) || ADMITTED_TREES.some(item => path.startsWith(item))
}

function instructionWrite(exec) {
  if (exec.name !== 'write' && exec.name !== 'edit') return false
  const target = exec.arguments?.file_path
  return typeof target === 'string' &&
    instructionFile(target.split(/[\\/]/).at(-1))
}

export function confined(policy, workspace) {
  return policy.mode === 'workspace-write' && policy.workspaceRoot === workspace
    && !policy.additionalWritableRoots?.length
}

export function createSession(ctx, config) {
  const { workspace, head, deadline, stopPath } = config
  for (const name of ['subprocess', 'sandbox', 'sandboxPolicy', 'jobs']) {
    if (!ctx.get(name)) throw new Error(`the bounded EU4 session requires the ${name} service`)
  }
  const remaining = Number(deadline) * 1000 - Date.now()
  const expires = performance.now() + remaining
  const stopController = new AbortController()
  const recordPath = stopPath
    ? join(dirname(stopPath), `launch-${basename(stopPath).replace(/^stopped-/, '')}.json`)
    : undefined
  const launchId = stopPath ? basename(stopPath).replace(/^stopped-/, '') : undefined
  const goalFromEvents = events => {
    let goal
    for (const event of events ?? []) {
      if (event?.type !== 'goal/change') continue
      const data = event.data ?? {}
      const ref = data.operation === 'clear' ? data.cleared : data.goal
      if (ref?.id !== undefined && ref?.revision !== undefined) {
        goal = { id: String(ref.id), revision: Number(ref.revision) }
      }
    }
    return goal
  }
  const updateLaunch = changes => {
    if (!recordPath) return
    try {
      let record = {}
      try {
        const parsed = JSON.parse(readFileSync(recordPath, 'utf8'))
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) record = parsed
      } catch (error) {
        if (error?.code !== 'ENOENT') throw error
      }
      record.id ??= launchId
      for (const [key, value] of Object.entries(changes)) {
        if (value === undefined) delete record[key]
        else record[key] = value
      }
      writeFileSync(recordPath, JSON.stringify(record, null, 2) + '\n', { mode: 0o600 })
    } catch (error) { ctx.logger.error(error) }
  }
  let owner, admittedTurn, pending, writing, stopped = false, shutdown, round
  let lastSettled = head
  let failure = !SHA.test(String(head)) || !Number.isFinite(remaining)
    ? new Error('the EU4 session requires a bound initial commit and deadline') : undefined

  const expired = () => stopped || performance.now() >= expires || Date.now() >= Number(deadline) * 1000
  const owns = agent => Boolean(owner && agent && agent.session === owner.session)
  const admitted = () => !expired() && admittedTurn !== undefined && pending === undefined
    && !writing && !failure && !stopController.signal.aborted
  const activeJobs = () => ctx.get('jobs').list(owner.session.id)
    .filter(job => job.finishedAt === undefined)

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
    })().catch(error => { failure ??= error; throw error })
    return current.settling
  }

  async function flush(session) {
    if (session !== owner?.session || pending === undefined) return
    if (failure) throw failure
    if (writing) return writing
    const turn = pending
    writing = (async () => {
      await shutdown
      await settleRound(round)
      if (ctx.get('terminals')?.list(owner).length) {
        throw new Error('cannot checkpoint while native terminals remain active')
      }
      lastSettled = await checkpoint(config, `round ${turn}`, lastSettled)
      pending = undefined
      round = undefined
      ctx.logger.info(`candidate checkpoint ${lastSettled}`)
    })().catch(error => { failure ??= error; throw error }).finally(() => { writing = undefined })
    return writing
  }

  function stop(cancelTurn, reason = 'cancelled') {
    if (stopped) return shutdown
    stopped = true
    stopController.abort()
    updateLaunch({ disposition: reason })
    if (stopPath) {
      try { writeFileSync(stopPath, '', { mode: 0o600 }) } catch (error) { ctx.logger.error(error) }
    }
    if (!owner) return
    shutdown = (async () => {
      ctx.goals.disarm(owner)
      if (cancelTurn) owner.cancel({ kind: 'user' })
      await settleRound(round)
    })()
    return shutdown
  }

  async function qualificationTarget() {
    if (failure) throw failure
    if (expired()) throw new Error('the bounded scientific session has closed admission')
    try {
      await assertCandidateIdentity(config, lastSettled)
    } catch {
      throw new Error('qualification requires the last settled checkpoint; finish the round first')
    }
    if ((await status(workspace)).length) {
      throw new Error('qualification requires a clean candidate worktree; finish the round first')
    }
    return lastSettled
  }

  ctx.effect(() => {
    const timer = setTimeout(() => {
      void (async () => {
        try {
          await stop(true, 'expired')
          if (owner?.status === 'idle') await ctx.sessions.flush(owner.session)
        } catch (error) { ctx.logger.error(error) }
      })()
    }, Number.isFinite(remaining) ? Math.max(0, remaining) : 0)
    return () => clearTimeout(timer)
  })

  ctx.on('session/flush', flush)
  ctx.on('goal/changed', ({ agent, change }) => {
    if (agent.session.header.cwd !== workspace || (owner && !owns(agent))) return
    updateLaunch({
      goal: { id: String(change.ref.id), revision: Number(change.ref.revision) },
      disposition: {
        create: 'active', edit: 'active', resume: 'active', pause: 'paused',
        complete: 'complete', block: 'blocked', clear: 'cleared',
      }[change.operation] ?? 'active',
    })
    if (change.operation === 'pause' && ctx.agents.currentInitiator() !== agent) {
      Promise.resolve(stop(true, 'paused')).catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('session/event', (session, event) => {
    if (event.type !== 'turn/end' || session.header.cwd !== workspace
        || (owner && session !== owner.session)) return
    if (event.data.turn === admittedTurn) {
      pending = admittedTurn
      admittedTurn = undefined
    }
    if (event.data.reason.kind === 'aborted'
        && (owner || event.data.reason.reason?.kind === 'user')) {
      Promise.resolve(stop(false)).catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('agent/status', ({ agent, status }) => {
    if (status === 'idle' && owns(agent) && pending !== undefined) {
      void ctx.sessions.flush(agent.session).catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('agent/pre-step', async ({ agent, turn }, next) => {
    if (expired() || failure || agent.session.header.cwd !== workspace
        || (owner && !owns(agent))) return { kind: 'reject' }
    const events = owner ? undefined : agent.session.snapshotEvents()
    if (!owner && events.some(event => event.type === 'user/message')) {
      return { kind: 'reject' }
    }
    if (!owner) {
      owner = agent
      updateLaunch({ session: String(agent.session.id), goal: goalFromEvents(events) })
    }
    try {
      if (pending !== undefined) await ctx.sessions.flush(agent.session)
    } catch { return { kind: 'reject' } }
    if (expired()) return { kind: 'reject' }
    const decision = await next()
    if (expired() || failure) return { kind: 'reject' }
    if (decision.kind === 'enter' && admittedTurn !== turn) {
      round = { stop: new AbortController(), exited: Promise.resolve(true) }
      admittedTurn = turn
    }
    return decision
  })

  ctx.effect(() => ctx.tools.guard(exec => {
    if (!owns(exec.agent) || !admitted()) return 'the bounded EU4 session has closed admission'
    if (!confined(ctx.get('sandboxPolicy').resolve({ session: exec.agent.session }), workspace)) {
      return 'the bounded EU4 session requires confined workspace writes'
    }
    const args = exec.arguments ?? {}
    if (!FOREGROUND_TOOLS.has(exec.name) || args.run_in_background
        || (args.sandbox_permissions && args.sandbox_permissions !== 'workspace-write')) {
      return 'use confined foreground tools for offline diagnostics'
    }
    if (instructionWrite(exec)) {
      return 'policy proposals belong in ordinary documentation, not auto-loaded instruction files'
    }
    return undefined
  }))

  return {
    owns,
    open: admitted,
    signal: execSignal => {
      const signals = [stopController.signal]
      if (round) signals.push(round.stop.signal)
      if (execSignal) signals.push(execSignal)
      signals.push(AbortSignal.timeout(Math.max(1, Math.ceil(remainingMs()))))
      return AbortSignal.any(signals)
    },
    qualificationTarget,
  }

  function remainingMs() {
    return Math.max(0, Math.min(expires - performance.now(), Number(deadline) * 1000 - Date.now()))
  }
}
