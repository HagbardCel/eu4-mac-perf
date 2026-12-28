/** EU4 scientific integration for one bounded native DSH session. */
import { createSession } from './session.js'
import { activeDefinitions, mountTools } from './tools.js'

export const name = 'eu4'
export const inject = ['tools', 'goals', 'agents', 'sessions', 'agentPresets']

export function apply(ctx, config) {
  const { python, infra, validator, validatorCommit, evidenceRoot, researchCorpus,
    qualifierEnvironment, diagnostics, acquisitionPattern, native } = config ?? {}
  const bindings = [python, infra, validator, validatorCommit, evidenceRoot, researchCorpus,
    native?.workspace, native?.branch, native?.gitDir, native?.head, native?.deadline, native?.stopPath]
  if (!bindings.every(value => typeof value === 'string' && value.length > 0)
      || typeof qualifierEnvironment !== 'object' || qualifierEnvironment === null
      || !Array.isArray(diagnostics) || typeof acquisitionPattern !== 'string') {
    throw new Error('the EU4 plugin requires the launcher-bound session configuration')
  }
  const emulateAvailable = config?.emulateAvailable !== false
  const live = config?.live ?? null
  const liveAvailable = Boolean(live?.capture)
  const session = createSession(ctx, { ...native, liveAvailable },
    activeDefinitions({ emulateAvailable, live, integrationCommit: native.integrationCommit }).map(definition => definition.name))
  mountTools(ctx, { python, validatorCommit, evidenceRoot, researchCorpus, qualifierEnvironment, session,
    diagnostics, acquisition: new RegExp(`^${acquisitionPattern}$`), emulateAvailable,
    roots: { candidate: native.workspace, integration: infra, validator },
    live, integrationCommit: native.integrationCommit,
    reviewedContract: native.reviewedContract })
  return session
}
