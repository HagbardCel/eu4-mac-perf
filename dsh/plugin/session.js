/** Session ownership, deadline, cancellation and Git checkpointing.
 *
 * One DSH session owns the bounded window. The absolute deadline is fixed at
 * launch and is never refreshed. A changed round becomes one ordinary commit
 * before the next round is admitted; unchanged rounds leave HEAD alone.
 */
import { execFile } from 'node:child_process'
import { existsSync, lstatSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { promisify } from 'node:util'

const run = promisify(execFile)
const GIT = '/usr/bin/git'

const ADMITTED_TREES = ['renderer/', 'tests/', 'docs/knowledge/']
const ADMITTED_FILES = new Set(['CMakeLists.txt', 'requirements.txt'])
const PROTECTED = ['validation/', 'dsh/', 'AGENTS.md', 'docs/budget.md',
  'docs/architecture.md', 'tools/evidence.py', 'tools/compare.py', 'tools/process.py']
const CONFLICTS = ['MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply']

export const FOREGROUND_TOOLS = new Set([
  'bash', 'read', 'edit', 'write', 'apply_patch', 'glob', 'grep', 'read_image',
  'skill', 'todo_write', 'get_goal', 'create_goal', 'update_goal',
  'eu4_research', 'eu4_replay', 'eu4_compare', 'eu4_qualify',
])

export async function checkpoint(config, reason) {
  const { workspace, branch, gitDir } = config
  const symbolic = (await git(workspace, ['symbolic-ref', '--quiet', 'HEAD'])).trim()
  if (symbolic !== `refs/heads/${branch}`) {
    throw new Error(`checkpoint requires the bound branch refs/heads/${branch}`)
  }
  const resolved = (await git(workspace, ['rev-parse', '--absolute-git-dir'])).trim()
  if (resolved !== gitDir) throw new Error('checkpoint Git metadata does not match the bound worktree')
  for (const name of CONFLICTS) {
    if (existsSync(join(gitDir, name))) throw new Error(`checkpoint refuses an active Git operation: ${name}`)
  }
  const entries = await status(workspace)
  const paths = new Set()
  for (const entry of entries) {
    for (const path of [entry.path, entry.oldPath].filter(Boolean)) {
      if (!admitted(path)) throw new Error(`checkpoint refuses a path outside the admitted scope: ${path}`)
      paths.add(path)
    }
    if (!entry.code.includes('D')) {
      const target = join(workspace, entry.path)
      if (existsSync(target) && lstatSync(target).isSymbolicLink()) {
        throw new Error(`checkpoint refuses a symlink: ${entry.path}`)
      }
    }
  }
  if (!entries.length) return (await git(workspace, ['rev-parse', 'HEAD'])).trim()
  await git(workspace, ['add', '-A', '--', ...[...paths].sort()])
  await git(workspace, [
    '-c', 'user.name=eu4-dsh', '-c', 'user.email=eu4-dsh@localhost',
    'commit', '--no-verify', '-m', `Candidate checkpoint: ${reason}`,
  ])
  const head = (await git(workspace, ['rev-parse', 'HEAD'])).trim()
  if ((await status(workspace)).length) {
    throw new Error('checkpoint did not leave a clean candidate worktree')
  }
  return head
}

async function git(workspace, args) {
  const { stdout } = await run(GIT, ['-C', workspace, ...args], {
    cwd: workspace,
    maxBuffer: 16 * 1024 * 1024,
    env: { PATH: '/usr/bin:/bin', LC_ALL: 'C', HOME: process.env.HOME ?? '/tmp' },
  })
  return stdout
}

async function status(workspace) {
  const raw = await git(workspace, ['status', '--porcelain=v1', '-z',
    '--untracked-files=all', '--ignored=no'])
  const tokens = raw.split('\0')
  const entries = []
  for (let index = 0; index < tokens.length; index += 1) {
    const token = tokens[index]
    if (!token) continue
    const code = token.slice(0, 2)
    if (['DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'].includes(code)) {
      throw new Error(`checkpoint refuses an unmerged path: ${token.slice(3)}`)
    }
    const entry = { code, path: token.slice(3) }
    if (code.includes('R') || code.includes('C')) {
      entry.oldPath = tokens[(index += 1)]
    }
    entries.push(entry)
  }
  return entries
}

function admitted(path) {
  if (!path || path.startsWith('/') || path.split('/').includes('..')) return false
  if (PROTECTED.some(item => path === item || path.startsWith(item))) return false
  return ADMITTED_FILES.has(path) || ADMITTED_TREES.some(item => path.startsWith(item))
}

export function createSession(ctx, config) {
  const { workspace, branch, gitDir, deadline, stopPath } = config
  const remaining = Number(deadline) * 1000 - Date.now()
  const expires = performance.now() + remaining
  const stopController = new AbortController()
  let owner
  let admittedTurn
  let pending
  let writing
  let failure = !workspace || !branch || !gitDir || !Number.isFinite(remaining)
    ? new Error('the EU4 session requires a bound workspace, branch, Git metadata and deadline')
    : undefined
  let stopped = false
  let shutdown
  let round

  const expired = () => stopped || performance.now() >= expires || Date.now() >= Number(deadline) * 1000
  const owns = agent => Boolean(owner && agent && agent.session === owner.session)
  const activeJobs = () => ctx.get('jobs')?.list(owner.session.id)
    .filter(job => job.finishedAt === undefined) ?? []

  // A closed job result only proves the shell exited. DSH's subprocess handle
  // observes the managed process group, which is what checkpointing waits for.
  ctx.effect(() => {
    const runtime = ctx.get('subprocess')
    if (!runtime) {
      failure = new Error('the native subprocess service is unavailable')
      return
    }
    const spawn = runtime.spawn
    runtime.spawn = function tracked(spec) {
      const current = round
      if (!current) return spawn.call(this, spec)
      const signal = spec.signal
        ? AbortSignal.any([spec.signal, current.stop.signal])
        : current.stop.signal
      const handle = spawn.call(this, { ...spec, signal })
      const exited = handle.waitForExit().catch(() => false)
      current.exited = Promise.all([current.exited, exited])
        .then(([prior, next]) => prior && next)
      return handle
    }
    return () => { runtime.spawn = spawn }
  })

  async function settleWriters() {
    if (!owner) return
    round?.stop.abort()
    const registry = ctx.get('jobs')
    const jobs = activeJobs()
    for (const job of jobs) registry?.kill(job.id, owner.session.id)
    await Promise.all(jobs.map(job => registry?.wait(job.id, 15_000, owner.session.id)))
    if (activeJobs().length) throw new Error('native jobs did not confirm shutdown')
    if (round && !await Promise.race([round.exited, delay(15_000, false, { ref: false })])) {
      throw new Error('native shell processes did not confirm shutdown')
    }
  }

  async function flush(session) {
    if (session !== owner?.session || pending === undefined) return
    if (failure) throw failure
    if (writing) return writing
    const turn = pending
    writing = (async () => {
      await shutdown
      await settleWriters()
      if (ctx.get('terminals')?.list(owner).length) {
        throw new Error('cannot checkpoint while native terminals remain active')
      }
      const head = await checkpoint(config, `round ${turn}`)
      pending = undefined
      round = undefined
      ctx.logger.info(`candidate checkpoint ${head}`)
    })().catch(error => { failure = error; throw error }).finally(() => { writing = undefined })
    return writing
  }

  function stop(cancelTurn) {
    if (stopped) return shutdown
    stopped = true
    stopController.abort()
    if (stopPath) {
      try {
        writeFileSync(stopPath, '', { mode: 0o600 })
      } catch (error) {
        ctx.logger.error(error)
      }
    }
    if (!owner) return
    shutdown = Promise.resolve().then(async () => {
      ctx.goals.disarm(owner)
      if (cancelTurn) owner.cancel({ kind: 'user' })
      await settleWriters()
    })
    return shutdown
  }

  ctx.effect(() => {
    const timer = setTimeout(() => {
      void (async () => {
        try {
          await stop(true)
          if (owner?.status === 'idle') await ctx.sessions.flush(owner.session)
        } catch (error) { ctx.logger.error(error) }
      })()
    }, Number.isFinite(remaining) ? Math.max(0, remaining) : 0)
    return () => clearTimeout(timer)
  })

  ctx.on('session/flush', flush)
  ctx.on('goal/changed', ({ agent, change }) => {
    if (agent.session.header.cwd === workspace && (!owner || owns(agent))
        && change.operation === 'pause' && ctx.agents.currentInitiator() !== agent) {
      Promise.resolve(stop(true)).catch(error => ctx.logger.error(error))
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
    // A session that already has history is not the fresh window's owner.
    if (!owner && agent.session.snapshotEvents().some(event => event.type === 'user/message')) {
      return { kind: 'reject' }
    }
    owner ??= agent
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
    if (!owns(exec.agent) || admittedTurn === undefined || expired()
        || pending !== undefined || writing || failure) {
      return 'the bounded EU4 session has closed admission'
    }
    const policy = ctx.get('sandboxPolicy')?.resolve({ session: exec.agent.session })
    if (policy?.mode !== 'workspace-write' || policy.workspaceRoot !== workspace
        || policy.additionalWritableRoots?.length) {
      return 'the bounded EU4 session requires confined workspace writes'
    }
    const args = exec.arguments ?? {}
    if (!FOREGROUND_TOOLS.has(exec.name) || args.run_in_background
        || (args.sandbox_permissions && args.sandbox_permissions !== 'workspace-write')) {
      return 'use confined foreground tools for offline diagnostics'
    }
    return undefined
  }))

  return {
    owns,
    open: () => !expired() && admittedTurn !== undefined && pending === undefined
      && !writing && !failure && !stopController.signal.aborted,
    signal: execSignal => {
      const signals = [stopController.signal]
      if (execSignal) signals.push(execSignal)
      signals.push(AbortSignal.timeout(Math.max(1, Math.ceil(remainingMs()))))
      return AbortSignal.any(signals)
    },
    remainingMs,
    checkpoint: reason => checkpoint(config, reason),
  }

  function remainingMs() {
    return Math.max(0, Math.min(expires - performance.now(), Number(deadline) * 1000 - Date.now()))
  }
}
