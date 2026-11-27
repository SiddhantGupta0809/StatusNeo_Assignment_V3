import { BOT_TYPES, type BotType } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { Select } from '@/components/ui/Select';
import { getBots } from '@/services';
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
 */
export function BotSelector({ botType, botId, onBotTypeChange, onBotIdChange }: Props) {
  const bots = useAsync(() => getBots(botType as BotType), [botType], botType !== '');
  const options = (bots.data ?? []).map((b) => ({ value: b.id, label: b.name }));
  return (
    <>
      <Select
        label="1. Bot Type"
        value={botType}
        onChange={(v) => { onBotTypeChange(v as BotType | ''); onBotIdChange(''); }}
        options={BOT_TYPES.map((t) => ({ value: t, label: BOT_TYPE_META[t].label }))}
        placeholder="Select a bot type"
      />
      <Select
        label="2. Bot Name"
        value={botId}
        onChange={onBotIdChange}
        options={options}
        disabled={!botType || bots.loading}
        placeholder={!botType ? 'Select a bot type first' : bots.loading ? 'Loading bots…' : 'Select a bot'}
      />
    </>
  );
}
