import type { BotType } from '@/types';
import { Button } from '@/components/ui/Button';
import { Select } from '@/components/ui/Select';
import { getBotTypes, getBots } from '@/services';
import { useAsync } from '@/hooks/useAsync';

interface Props {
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
export function BotSelector({ botType, botId, onBotTypeChange, onBotIdChange }: Props) {
  const types = useAsync(() => getBotTypes(), []);
  const bots = useAsync(() => getBots(botType as BotType), [botType], botType !== '');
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
