import { nativeSession } from './native.js'

export const name = 'eu4-goal'
export const inject = ['tools', 'goals', 'agents', 'sessions']

export function apply(ctx, { native, python, infra }) {
  if (!native || !python || !infra) throw new Error('launch a bounded EU4 session with run.sh')
  return nativeSession(ctx, { ...native, infra, python })
}
