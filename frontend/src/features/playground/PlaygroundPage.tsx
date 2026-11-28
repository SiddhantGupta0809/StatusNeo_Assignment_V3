import { useState } from 'react';
import { MessagesSquare } from 'lucide-react';
import type { BotType } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { PageHeader } from '@/components/common/PageHeader';
import { BotSelector } from '@/components/common/BotSelector';
import { EmptyState, ErrorState, LoadingState } from '@/components/common/States';
import { Card, CardContent } from '@/components/ui/Card';
import { getBot } from '@/services';
import { useAsync } from '@/hooks/useAsync';
import { ChatPanel } from './ChatPanel';
import { ClassifierPanel } from './ClassifierPanel';

export function PlaygroundPage() {
  const [botType, setBotType] = useState<BotType | ''>('');
  const [botId, setBotId] = useState('');
  const bot = useAsync(() => getBot(botId), [botId], botId !== '');

  return (
    <>
      <PageHeader title="Playground" description="Try any registered bot before you test it. Pick a bot type, then a bot." />
      <Card className="mb-5"><CardContent className="flex flex-wrap gap-4">
        <BotSelector source="api" botType={botType} botId={botId} onBotTypeChange={setBotType} onBotIdChange={setBotId} />
        {botType && <p className="self-end pb-2 text-sm text-muted-foreground">{BOT_TYPE_META[botType].description}</p>}
      </CardContent></Card>

      {!botId && <EmptyState title="Select a bot to start" description="The interaction panel is enabled once both a bot type and a bot name are selected." />}
      {botId && bot.loading && <LoadingState label="Connecting to bot" />}
      {botId && bot.error && <ErrorState message={bot.error} onRetry={bot.reload} />}
      {bot.data && botId && !bot.loading && (
        bot.data.type === 'classifier'
          ? <ClassifierPanel key={bot.data.id} bot={bot.data} />
          : <ChatPanel key={bot.data.id} bot={bot.data} />
      )}
      {bot.data && botId && !bot.loading && <p className="mt-3 flex items-center gap-2 text-xs text-muted-foreground"><MessagesSquare className="h-3.5 w-3.5" aria-hidden />{bot.data.description}</p>}
    </>
  );
}
