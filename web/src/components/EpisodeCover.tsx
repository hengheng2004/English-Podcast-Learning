import { cn, hashString } from '@/lib/utils'

const PALETTES: Array<[string, string, string]> = [
  ['#1e2330', '#3b2a36', '#c8482e'],
  ['#1c2b27', '#2f3d33', '#c5974b'],
  ['#2a2233', '#4a3440', '#e07a5f'],
  ['#1b2933', '#2c4050', '#d9a441'],
  ['#2f2820', '#4a3a2c', '#c8482e'],
  ['#232a3a', '#3a3558', '#b985c9'],
]

const BAR_HEIGHTS = [10, 18, 12, 24, 16, 28, 14, 22, 9, 20, 13, 26, 11, 17]

interface EpisodeCoverProps {
  coverUrl?: string | null
  title: string
  seed: string
  className?: string
}

/** Video cover frame when available, otherwise deterministic generative artwork. */
export function EpisodeCover({ coverUrl, title, seed, className }: EpisodeCoverProps) {
  const palette = PALETTES[hashString(seed) % PALETTES.length]
  const initial = (title.trim().match(/[\p{L}\p{N}]/u)?.[0] || '播').toUpperCase()

  return (
    <div
      className={cn('relative select-none overflow-hidden', className)}
      style={{
        background: `radial-gradient(130% 130% at 88% 8%, ${palette[2]}66 0%, transparent 52%), linear-gradient(140deg, ${palette[0]} 0%, ${palette[1]} 100%)`,
      }}
    >
      {coverUrl ? (
        <img src={coverUrl} alt={title} loading="lazy" className="absolute inset-0 size-full object-cover" />
      ) : (
        <>
          <span className="pointer-events-none absolute -bottom-[22%] -right-3 font-serif text-[8.5rem] font-bold leading-none text-white/[0.085]">
            {initial}
          </span>
          <div className="absolute left-5 top-5 flex h-8 items-end gap-[3px] text-white/45">
            {BAR_HEIGHTS.map((height, index) => (
              <span
                key={index}
                className="w-[3px] rounded-full bg-current"
                style={{ height: `${height}px`, opacity: 0.45 + ((index * 7) % 10) / 20 }}
              />
            ))}
          </div>
          <div className="absolute bottom-4 right-4 font-mono text-[9px] uppercase tracking-[0.24em] text-white/35">
            Podcast · Study
          </div>
        </>
      )}
    </div>
  )
}
