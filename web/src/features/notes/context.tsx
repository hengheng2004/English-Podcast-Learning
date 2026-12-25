import { createContext, useContext } from 'react'
import type { NoteLang } from '@/types'

export const NoteLangContext = createContext<NoteLang>('both')

export function useNoteLang(): NoteLang {
  return useContext(NoteLangContext)
}

export function showZh(lang: NoteLang): boolean {
  return lang !== 'en'
}

export function showEn(lang: NoteLang): boolean {
  return lang !== 'zh'
}
