import { useEffect, useMemo } from 'react'
import { staffApi, type StaffApi } from './api'
import { useLiveData } from './live'
import type { StaffProps } from './types'

/** Live data for a staff screen; logs staff out if the server stops accepting their PIN. */
export function useStaffData<T>(props: StaffProps, fetcher: (api: StaffApi) => Promise<T>, key = '') {
  const { slug, pin, onAuthError } = props
  const sapi = useMemo(() => staffApi(slug, pin), [slug, pin])
  const live = useLiveData(() => fetcher(sapi), `${slug}:${key}`)
  const status = live.error?.status
  useEffect(() => {
    if (status === 401) onAuthError()
  }, [status, onAuthError])
  return { ...live, sapi }
}
