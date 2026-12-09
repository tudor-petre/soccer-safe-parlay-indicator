// Loading published JSON. Match and skipped files load only when their page opens, once per session.
import { useEffect, useState } from 'react'

export async function getJson<T>(path: string): Promise<T> {
  const r = await fetch(path, { cache: 'no-store' })
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
  return r.json() as Promise<T>
}

const cache = new Map<string, Promise<unknown>>()

/** getJson once per path per session; a failed load is retried next time it's asked for. */
export function loadJson<T>(path: string): Promise<T> {
  let p = cache.get(path) as Promise<T> | undefined
  if (!p) {
    p = getJson<T>(path)
    cache.set(path, p)
    p.catch(() => cache.delete(path))
  }
  return p
}

/** { data } once loaded, { error } if the file failed (never stale or made-up data), {} while loading. */
export function useJson<T>(path: string | null): { data?: T; error?: string } {
  const [got, setGot] = useState<{ path: string; data?: T; error?: string } | null>(null)
  useEffect(() => {
    if (!path) return
    const p = loadJson<T>(path)
    let live = true
    p.then((data) => live && setGot({ path, data }), (e: Error) => live && setGot({ path, error: e.message }))
    return () => { live = false }
  }, [path])
  return got && got.path === path ? got : {}
}
