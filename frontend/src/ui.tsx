export function LiveBadge({ online }: { online: boolean }) {
  return <span className={`live ${online ? 'on' : 'off'}`}>{online ? '● Live' : '○ Reconnecting…'}</span>
}
