import { useId, type InputHTMLAttributes, type TextareaHTMLAttributes } from 'react';
import { cn } from '@/lib/cn';

const base = 'w-full rounded-md border bg-card px-3 text-sm placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:bg-muted';

export function Input({ label, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-semibold text-muted-foreground">{label}</label>
      <input {...rest} id={id} className={cn(base, 'h-10', className)} />
    </div>
  );
}

export function Textarea({ label, className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { label: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-semibold text-muted-foreground">{label}</label>
      <textarea {...rest} id={id} className={cn(base, 'min-h-[5rem] py-2', className)} />
    </div>
  );
}
