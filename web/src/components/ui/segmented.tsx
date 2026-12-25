import { cn } from '@/lib/utils'

export interface SegmentedOption<T extends string | number> {
  value: T
  label: string
  title?: string
}

interface SegmentedProps<T extends string | number> {
  options: Array<SegmentedOption<T>>
  value: T
  onChange: (value: T) => void
  size?: 'sm' | 'md'
  tone?: 'paper' | 'dark'
  className?: string
}

export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  size = 'sm',
  tone = 'paper',
  className,
}: SegmentedProps<T>) {
  return (
    <div
      role="tablist"
      className={cn(
        'inline-flex items-center rounded-full p-0.5',
        tone === 'paper' ? 'bg-ink/[0.06]' : 'bg-white/[0.07]',
        className,
      )}
    >
      {options.map((option) => {
        const active = option.value === value
        return (
          <button
            key={String(option.value)}
            type="button"
            role="tab"
            aria-selected={active}
            title={option.title}
            onClick={() => onChange(option.value)}
            className={cn(
              'rounded-full font-medium transition-all whitespace-nowrap',
              size === 'sm' ? 'px-2.5 py-1 text-xs' : 'px-3.5 py-1.5 text-[13px]',
              tone === 'paper'
                ? active
                  ? 'bg-card text-ink shadow-sm'
                  : 'text-ink-soft hover:text-ink'
                : active
                  ? 'bg-white/15 text-white'
                  : 'text-white/55 hover:text-white/85',
            )}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
