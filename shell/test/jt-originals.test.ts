import { OriginalsModal } from '../src/ui/originals-modal';
import { req } from './req';
import { asFake, createApp } from './__mocks__/obsidian';

const R = req('REQ-SHL-11');

it(R('JT-11 organizing selected originals requires preview and reuses the exact plan on Apply'), async () => {
  const organize = jest.fn().mockResolvedValueOnce({
    status: 'preview', plan: 'test-plan',
    rows: [{relative: 'input/scan.pdf', target: '/output/input/scan.pdf', operation: 'copy', status: 'ready'}],
  }).mockResolvedValueOnce({
    status: 'applied', journal: '/journal/transfer.jsonl',
    rows: [{relative: 'input/scan.pdf', target: '/output/input/scan.pdf', operation: 'copy', status: 'copied'}],
  });
  const modal = new OriginalsModal(createApp(), 'en', 1, organize);
  modal.open();
  const content = asFake(modal.contentEl);
  const button = (label: string) => content.findAll(el => el.tagName === 'button' && el.textContent === label)[0];
  expect(button('Apply this plan')).toBeUndefined();
  expect(organize).not.toHaveBeenCalled();
  button('Preview').click();
  await Promise.resolve();
  expect(organize).toHaveBeenCalledWith('copy-ocr', '', true, undefined);
  expect(content.textContent).toContain('/output/input/scan.pdf');
  button('Apply this plan').click();
  expect(organize).toHaveBeenLastCalledWith('copy-ocr', '', true, 'test-plan');
  expect(button('Preview').disabled).toBe(true);
  await Promise.resolve();
  expect(button('Preview').disabled).toBe(false);
  expect(content.textContent).toContain('/journal/transfer.jsonl');
});

it.each([
  ['en', 'Preview', 'including rows hidden by filters', 'Attempted destination'],
  ['ko', '미리보기', '필터로 숨긴 행까지', '이동 시도 목적지'],
] as const)(R('JT-11 describes whole-job scope and a reverted move destination in %s'), async (locale, preview, scope, pathLabel) => {
  const target = '/output/문서.pdf';
  const organize = jest.fn().mockResolvedValue({
    status: 'applied',
    rows: [{relative: '문서.pdf', target, operation: 'move', status: 'move_reverted'}],
  });
  const modal = new OriginalsModal(createApp(), locale, 0, organize);
  modal.open();
  const content = asFake(modal.contentEl);
  expect(content.textContent).toContain(scope);
  content.findAll(el => el.tagName === 'button' && el.textContent === preview)[0].click();
  await Promise.resolve();
  expect(organize).toHaveBeenCalledWith('copy-ocr', '', false, undefined);
  expect(content.textContent).toContain(`${pathLabel} · ${target}`);
});

it(R('JT-11 finds a transfer issue on a later page without altering the confirmed plan'), async () => {
  const rows = Array.from({ length: 80 }, (_, index) => ({
    relative: `input/ready-${index}.txt`, target: `/output/ready-${index}.txt`, operation: 'move', status: 'ready',
  }));
  rows.push({relative: 'input/conflict.txt', target: '/output/conflict.txt', operation: 'move', status: 'destination_conflict'});
  const organize = jest.fn().mockResolvedValue({status: 'preview', plan: 'full-plan', rows});
  const modal = new OriginalsModal(createApp(), 'en', 0, organize);
  modal.open();
  const content = asFake(modal.contentEl);
  const button = (label: string) => content.findAll(el => el.tagName === 'button' && el.textContent === label)[0];
  button('Preview').click();
  await Promise.resolve();
  expect(content.textContent).toContain('input/ready-0.txt');
  expect(content.textContent).not.toContain('input/conflict.txt');
  button('Show issues (1)').click();
  expect(content.textContent).toContain('input/conflict.txt');
  expect(content.textContent).not.toContain('input/ready-0.txt');
  button('Show all (81)').click();
  expect(content.textContent).toContain('input/ready-0.txt');
  button('Show issues (1)').click();
  button('Apply this plan').click();
  expect(organize).toHaveBeenLastCalledWith('copy-ocr', '', false, 'full-plan');
});
