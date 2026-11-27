import { useId, type SelectHTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

export interface SelectOption { value: string; label: string }

interface Props extends Omit<SelectHTMLAttributes<HTMLSelectElement>, 'onChange'> {
  label: string;
  options: SelectOption[];
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  hint?: string;
}

/** Labelled native <select>: fully accessible and keyboard friendly with zero dependencies. */
export function Select({ label, options, value, onChange, placeholder = 'Select…', hint, className, ...rest }: Props) {
  const id = useId();
  return (
    <div className={cn('flex min-w-[12rem] flex-col gap-1', className)}>
      <label htmlFor={id} className="text-xs font-semibold text-muted-foreground">{label}</label>
      <select
        {...rest}
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="h-10 rounded-md border bg-card px-3 text-sm disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground"
      >
        <option value="">{placeholder}</option>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      {hint && <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
