import { createContext, useContext, useEffect, useState } from 'react'
import type { ComponentPropsWithoutRef, ReactNode } from 'react'

export type ReceiptPrinterStage = 'processing' | 'printing' | 'complete'

const STATUS_LABEL: Record<ReceiptPrinterStage, string> = {
  processing: 'Confirming your payment',
  printing: 'Printing your receipt',
  complete: 'Receipt ready',
}

const StageContext = createContext<ReceiptPrinterStage>('processing')

const reducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Runs processing, then printing, then complete on its own. Skips straight to complete for reduced motion. */
export function usePrinterStage(): ReceiptPrinterStage {
  const [stage, setStage] = useState<ReceiptPrinterStage>(() => (reducedMotion() ? 'complete' : 'processing'))
  useEffect(() => {
    if (reducedMotion()) return
    const toPrinting = window.setTimeout(() => setStage('printing'), 900)
    const toComplete = window.setTimeout(() => setStage('complete'), 900 + 1750)
    return () => {
      window.clearTimeout(toPrinting)
      window.clearTimeout(toComplete)
    }
  }, [])
  return stage
}

function Root({ stage, children }: { stage: ReceiptPrinterStage; children: ReactNode }) {
  return (
    <StageContext.Provider value={stage}>
      <section className="printer" aria-label="Receipt printer" data-stage={stage}>
        {children}
      </section>
    </StageContext.Provider>
  )
}

function Machine({ children }: { children: ReactNode }) {
  return (
    <div className="printer-machine">
      {children}
      <div className="printer-slot" aria-hidden="true" />
    </div>
  )
}

function Screen({ children }: { children: ReactNode }) {
  return <div className="printer-screen">{children}</div>
}

function Status() {
  const stage = useContext(StageContext)
  return (
    <div className="printer-status" role="status" aria-live="polite">
      <span className={`printer-icon ${stage === 'complete' ? 'done' : 'busy'}`} aria-hidden="true">
        {stage === 'complete' ? '✓' : ''}
      </span>
      <span key={stage} className="printer-status-text">{STATUS_LABEL[stage]}</span>
    </div>
  )
}

function Output({ children }: { children: ReactNode }) {
  return (
    <div className="printer-output">
      <div className="printer-feed">{children}</div>
    </div>
  )
}

function Paper({ children, ...props }: ComponentPropsWithoutRef<'article'>) {
  return (
    <article className="printer-paper" {...props}>
      {children}
    </article>
  )
}

export const ReceiptPrinter = { Root, Machine, Screen, Status, Output, Paper }
