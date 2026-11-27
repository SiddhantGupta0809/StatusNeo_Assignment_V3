import { useState } from 'react';
import { BOT_TYPES, type BotType } from '@/types';
import { BOT_TYPE_META } from '@/config/botTypes';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { Select } from '@/components/ui/Select';

interface Props {
  open: boolean;
  defaultType?: BotType;
  onClose: () => void;
  onCreate: (input: { name: string; botType: BotType }) => Promise<void>;
}

export function NewTestSetModal({ open, defaultType, onClose, onCreate }: Props) {
  const [name, setName] = useState('');
  const [botType, setBotType] = useState<BotType | ''>(defaultType ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const submit = async () => {
    if (!botType) return;
    setBusy(true); setError(undefined);
    try { await onCreate({ name, botType }); setName(''); onClose(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not create the test set.'); }
    finally { setBusy(false); }
  };

  return (
    <Modal open={open} title="New test set" onClose={onClose}>
      <div className="space-y-4">
        <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. HR Policy Q&A – Regression" />
        <Select
          label="Bot type" value={botType} onChange={(v) => setBotType(v as BotType | '')} placeholder="Select a bot type"
          options={BOT_TYPES.map((t) => ({ value: t, label: BOT_TYPE_META[t].label }))}
          hint="A test set belongs to exactly one bot type. This cannot be changed later."
        />
        {error && <p role="alert" className="text-sm text-red-800">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={submit} loading={busy} disabled={!name.trim() || !botType}>Create draft</Button>
        </div>
      </div>
    </Modal>
  );
}
