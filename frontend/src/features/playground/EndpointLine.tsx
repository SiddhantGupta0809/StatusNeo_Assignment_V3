import { Link2 } from 'lucide-react';

/** Shows the bot's endpoint URL, or "Not configured yet" when the registry has none. */
export function EndpointLine({ url }: { url: string | null }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <Link2 className="h-3.5 w-3.5" aria-hidden />Endpoint:
      {url
        ? <code className="rounded bg-muted px-1.5 py-0.5 text-foreground">{url}</code>
        : <span className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-900">Not configured yet</span>}
    </p>
  );
}
