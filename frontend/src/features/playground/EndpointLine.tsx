import { Link2 } from 'lucide-react';

export function EndpointLine({ url }: { url: string }) {
  return (
    <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <Link2 className="h-3.5 w-3.5" aria-hidden />Endpoint (mocked):
      <code className="rounded bg-muted px-1.5 py-0.5 text-foreground">{url}</code>
    </p>
  );
}
