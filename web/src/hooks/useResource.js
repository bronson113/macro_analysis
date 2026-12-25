import { useCallback, useEffect, useState } from 'react'
import {validDate} from '../utils/market'

function validate(path, value) {
  if (path === 'data.json') {
    if (!validDate(value?.metadata?.date) || !value?.macro_regime?.current_state ||
        !value?.macro_quantitative) throw Error('Incomplete snapshot')
  } else if (path.endsWith('.json')) {
    if (!Array.isArray(value)) throw Error('Unexpected data format')
  } else if (!value.trim().startsWith('#')) throw Error('Missing report')
  return value
}

// Keep a successful response visible while revalidating, only for the same path.
export function useResource(path, version = 0) {
  const [state, setState] = useState({})
  const [retryCount, setRetry] = useState(0)
  const retry = useCallback(() => setRetry(v => v + 1), [])
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 15000)
    let active = true
    setState(s => ({path, value: s.path === path ? s.value : null, loading: true}))
    async function load() {
      try {
        const res = await fetch(import.meta.env.BASE_URL + path, {cache: 'no-cache', signal: controller.signal})
        if (!res.ok) throw Error('HTTP ' + res.status)
        const value = validate(path, path.endsWith('.json') ? await res.json() : await res.text())
        if (active) setState({path, value})
      } catch (err) {
        if (active) setState(s => ({...s, loading:false, error:err.name === 'AbortError' ? 'Request timed out' : err.message}))
      } finally {
        clearTimeout(timer)
      }
    }
    load()
    return () => { active = false; clearTimeout(timer); controller.abort() }
  }, [path, version, retryCount])
  return {...(state.path === path ? state : {loading: !!path}), retry}
}
