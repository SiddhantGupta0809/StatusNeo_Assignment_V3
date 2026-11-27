export function TypingIndicator() {
  return (
    <div role="status" aria-label="The bot is typing" className="flex w-fit items-center gap-1 rounded-2xl bg-muted px-4 py-3">
      {[0, 150, 300].map((d) => (
        <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-slate-500" style={{ animationDelay: `${d}ms` }} />
      ))}
    </div>
  );
}
