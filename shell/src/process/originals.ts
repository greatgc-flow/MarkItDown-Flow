import type { Env } from '../pure/env';
import type { JobSnapshot } from './launcher';
import { withInputList } from './node-apis';
import { launchLines, type FileRow } from './strict';
import type { Spawner } from './types';

export type OriginalMode = 'move-complete' | 'move-ocr' | 'copy-ocr' | 'move-pending';

export interface OriginalTransfer {
  relative: string;
  target: string;
  operation: 'move' | 'copy';
  status: string;
  recovery_path?: string;
}

export interface OriginalPlan {
  status: string;
  plan?: string;
  journal?: string;
  rows: OriginalTransfer[];
}

export async function runOriginals(
  spawner: Spawner, snapshot: JobSnapshot, host: Env, signal: AbortSignal,
  records: readonly (FileRow & { selected: boolean })[], mode: OriginalMode, destination: string,
  journalDir: string, token?: string,
): Promise<OriginalPlan> {
  const args = ['organize-originals', mode, '--destination', destination, '--journal-dir', journalDir];
  if (token) args.push('--apply', token);
  const rows: OriginalTransfer[] = [];
  const result: OriginalPlan = {status: '', rows};
  const code = await withInputList(records, manifest => launchLines(
    spawner, snapshot, host, [...args, ...manifest], signal, line => {
      const record = JSON.parse(line);
      if (result.status) throw Error('Unexpected transfer record after summary');
      if (record.kind === 'transfer' && rows.length < 10_000 && typeof record.relative === 'string' &&
          typeof record.target === 'string' && ['move', 'copy'].includes(record.operation) &&
          typeof record.status === 'string') {
        rows.push(record);
      } else if (record.kind === 'summary' &&
          ['preview','applied','plan_changed','nothing_to_do','upgrade_core'].includes(record.status)) {
        result.plan = typeof record.plan === 'string' ? record.plan : undefined;
        result.journal = typeof record.journal === 'string' ? record.journal : undefined;
        result.status = record.status;
      } else throw Error('Invalid transfer record');
    }));
  if (!result.status || (code !== 0 && !(code === 2 && ['applied', 'plan_changed', 'upgrade_core'].includes(result.status)))) {
    throw Error('Incomplete transfer response');
  }
  return result;
}
