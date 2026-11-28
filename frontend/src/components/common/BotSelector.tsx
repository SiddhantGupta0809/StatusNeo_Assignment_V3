import type { BotType } from '@/types';
import { Button } from '@/components/ui/Button';
import { Select } from '@/components/ui/Select';
import { getBotTypes, getBots, getMockBotTypes, getMockBots } from '@/services';
import { useAsync } from '@/hooks/useAsync';

interface Props {
  /** Where bots come from. Playground = 'api' (real UI API); Test Arena = 'mock' until it is migrated. */
  source: 'api' | 'mock';
  botType: BotType | '';
  botId: string;
  onBotTypeChange: (t: BotType | '') => void;
  onBotIdChange: (id: string) => void;
}

/**
 * Two dropdowns, one after the other: Bot Type, then Bot Name (filtered by the type).
 * Changing the type always clears the bot, so a bot can never be paired with the wrong type.
 * Shows its own loading and error (with retry) states, so an unreachable API is never a blank screen.
 */
export function BotSelector({ source, botType, botId, onBotTypeChange, onBotIdChange }: Props) {
  const api = source === 'api';
  const types = useAsync(() => (api ? getBotTypes() : getMockBotTypes()), [source]);
  const bots = useAsync(() => (api ? getBots(botType as BotType) : getMockBots(botType as BotType)), [source, botType], botType !== '');
  const error = types.error ?? bots.error;

  return (
    <>
      <Select
        label="1. Bot Type"
        value={botType}
        onChange={(v) => { onBotTypeChange(v as BotType | ''); onBotIdChange(''); }}
        options={(types.data ?? []).map((t) => ({ value: t.code, label: t.name }))}
        disabled={types.loading || types.error !== undefined}
        placeholder={types.loading ? 'Loading bot types…' : types.error ? 'Unavailable' : 'Select a bot type'}
      />
      <Select
        label="2. Bot Name"
        value={botId}
        onChange={onBotIdChange}
        options={(bots.data ?? []).map((b) => ({ value: b.id, label: b.name }))}
        disabled={!botType || bots.loading || bots.error !== undefined}
        placeholder={!botType ? 'Select a bot type first' : bots.loading ? 'Loading bots…' : 'Select a bot'}
      />
      {error && (
        <div role="alert" className="flex basis-full flex-wrap items-center gap-3 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
          <span className="flex-1">{error}</span>
          <Button variant="outline" size="sm" onClick={() => { types.reload(); if (botType) bots.reload(); }}>Try again</Button>
        </div>
      )}
    </>
  );
}
