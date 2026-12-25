import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium leading-4 tracking-wide whitespace-nowrap',
  {
    variants: {
      variant: {
        neutral: 'bg-ink/[0.06] text-ink-soft',
        outline: 'border border-line-strong text-ink-soft',
        accent: 'bg-accent-soft text-accent-deep',
        moss: 'bg-moss/12 text-moss',
        amber: 'bg-amber/12 text-amber',
        danger: 'bg-danger/12 text-danger',
        dark: 'bg-black/55 text-white backdrop-blur-sm',
        paper: 'bg-card/90 text-ink shadow-sm backdrop-blur-sm',
      },
    },
    defaultVariants: { variant: 'neutral' },
  },
)

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />
}
