/** Renders text with every occurrence of `highlight` wrapped in <mark>. Used for evidence. */
export function HighlightedText({ text, highlight }: { text: string; highlight?: string }) {
  if (!highlight) return <>{text}</>;
  const parts = text.split(highlight);
  if (parts.length === 1) return <>{text}</>;
  return (
    <>
      {parts.map((part, i) => (
        <span key={i}>
          {part}
          {i < parts.length - 1 && <mark className="rounded bg-yellow-200 px-0.5 font-semibold text-slate-900 ring-1 ring-yellow-500">{highlight}</mark>}
        </span>
      ))}
    </>
  );
}
