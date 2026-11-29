import { App, Modal, Notice, Setting } from 'obsidian';
import type { UiLocale } from '../pure/i18n';

import type { OriginalMode, OriginalPlan } from '../process/originals';

export type OrganizeOriginals = (
  mode: OriginalMode, destination: string, selectedOnly: boolean, plan?: string,
) => Promise<OriginalPlan>;

const statusLabels: Record<string, [string, string]> = {
  ready: ['Ready', '실행 가능'],
  identical_destination: ['Identical copy exists', '동일 사본 있음'],
  destination_conflict: ['Destination conflict', '목적지 충돌'],
  source_changed: ['Original changed or unavailable', '원본이 변경되었거나 확인할 수 없음'],
  note_changed: ['Markdown changed or missing', 'Markdown이 변경되었거나 없음'],
  copied: ['Copied', '복사됨'],
  moved: ['Moved', '이동됨'],
  already_present: ['Identical copy kept', '동일 사본 유지'],
  move_reverted: ['Original returned to its input path', '원본을 입력 위치로 복구함'],
  recovery_needed: ['Original retained at recovery path', '원본이 복구 경로에 보존됨'],
  io_error: ['File operation failed', '파일 작업 실패'],
};

const routineStatuses = new Set(['ready', 'identical_destination', 'copied', 'moved', 'already_present']);

export class OriginalsModal extends Modal {
  private mode: OriginalMode = 'copy-ocr';
  private destination = '';
  private busy = false;

  constructor(
    app: App, private locale: UiLocale, private selectedCount: number, private organize: OrganizeOriginals,
  ) { super(app); }

  private t(en: string, ko: string): string { return this.locale === 'ko' ? ko : en; }

  override onOpen(): void {
    this.setTitle(this.t('Organize originals', '원본 정리'));
    this.modalEl.addClass('mdflow-modal-wide');
    const content = this.contentEl;
    const invalid = () => summary.empty();
    const scope = {selectedOnly: this.selectedCount > 0};
    const actionSetting = new Setting(content).setName(this.t('Action', '작업'))
      .setDesc(this.t('The relative folder structure is preserved. A ZIP with listed members moves only when every member is complete and in scope. OCR and unresolved actions copy individual members that need OCR.',
        '상대 폴더 구조를 유지합니다. 멤버 목록이 있는 ZIP은 모든 멤버가 완료되고 작업 범위에 포함된 경우에만 이동합니다. OCR 대상 및 미완료 원본 작업에서는 ZIP 안의 OCR 대상만 개별 복사합니다.'))
      .addDropdown(dropdown => dropdown.addOptions({
        'copy-ocr': this.t('Copy OCR originals', 'OCR 대상 원본 복사'),
        'move-ocr': this.t('Move OCR originals', 'OCR 대상 원본 이동'),
        'move-complete': this.t('Move completed originals', '완료 원본 이동'),
        'move-pending': this.t('Move unresolved originals', '미완료 원본 이동'),
      }).setValue(this.mode).onChange(value => { this.mode = value as OriginalMode; invalid(); }));
    const destinationSetting = new Setting(content).setName(this.t('Destination', '목적지'))
      .setDesc(this.t('Leave blank to use a subfolder of the job output. For a custom destination, enter an absolute local path outside the input folders or under the job output.',
        '비워두면 작업의 출력 폴더 아래에 정리합니다. 직접 지정하려면 입력 폴더 바깥이나 작업의 출력 폴더 아래에 있는 로컬 절대 경로를 입력하세요.'))
      .addText(input => input.onChange(value => { this.destination = value.trim(); invalid(); }));
    const scopeSetting = new Setting(content).setName(this.t('Only selected results', '선택 항목만'))
      .setDesc(this.t('Select rows in Document results to limit the scope. With this off or no rows selected, Preview includes the entire job, including rows hidden by filters.',
        '작업 범위를 좁히려면 문서 처리 결과에서 해당 행을 선택하세요. 이 옵션이 꺼져 있거나 선택한 행이 없으면 필터로 숨긴 행까지 전체 작업을 미리봅니다.'))
      .addToggle(toggle => toggle.setDisabled(!this.selectedCount).setValue(scope.selectedOnly).onChange(value => {
        scope.selectedOnly = value;
        invalid();
      }));
    const previewSetting = new Setting(content).addButton(button => button.setButtonText(this.t('Preview', '미리보기'))
      .setCta().onClick(() => execute()));
    const summary = content.createDiv();

    const execute = async (token?: string) => {
      if (this.busy) return;
      this.busy = true;
      const options = [this.mode, this.destination, scope.selectedOnly] as const;
      if (token) {
        actionSetting.setDisabled(true);
        destinationSetting.setDisabled(true);
        scopeSetting.setDisabled(true);
        previewSetting.setDisabled(true);
      }
      try {
        const plan = await this.organize(...options, token);
        if (!token && (this.mode !== options[0] || this.destination !== options[1] || scope.selectedOnly !== options[2])) return;
        summary.empty();
        if (plan.status === 'upgrade_core') {
          summary.createEl('p', {text: this.t('Update markitdown-gc in the engine environment to use this action.',
            '이 작업을 사용하려면 엔진 환경에서 markitdown-gc를 업데이트하세요.')});
          return;
        }
        if (plan.status === 'plan_changed') {
          summary.createEl('p', {text: this.t('The plan changed. Run Preview again before applying.',
            '계획이 변경되었습니다. 실행 전에 다시 미리보기를 선택하세요.')});
        }
        this.showRows(summary, plan);
        if (plan.status === 'preview' && plan.plan && plan.rows.some(row => ['ready', 'identical_destination'].includes(row.status))) {
          new Setting(summary).addButton(button => button.setButtonText(this.t('Apply this plan', '이 계획 실행'))
            .setCta().onClick(() => execute(plan.plan)));
        }
      } catch {
        new Notice(this.t('Could not organize originals. Check the destination and the local engine.',
          '원본을 정리하지 못했습니다. 목적지와 로컬 엔진을 확인하세요.'));
      } finally {
        if (token) {
          actionSetting.setDisabled(false);
          destinationSetting.setDisabled(false);
          scopeSetting.setDisabled(!this.selectedCount);
          previewSetting.setDisabled(false);
        }
        this.busy = false;
      }
    };
  }

  private showRows(summary: HTMLElement, plan: OriginalPlan): void {
    if (!plan.rows.length) {
      summary.createEl('p', {text: this.t('No originals match this selection.', '이 조건에 해당하는 원본이 없습니다.')});
      return;
    }
    const labels = (status: string) => statusLabels[status]?.[this.locale === 'ko' ? 1 : 0] ?? status;
    const counts = new Map<string, number>();
    for (const row of plan.rows) {
      const key = row.status === 'ready'
        ? (row.operation === 'move' ? this.t('Ready to move', '이동 가능') : this.t('Ready to copy', '복사 가능'))
        : labels(row.status);
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    summary.createEl('p', {text: Array.from(counts, ([label, count]) => `${label} ${count}`).join(' · ')});
    if (plan.journal) summary.createEl('p', {text: `${this.t('Transfer record', '처리 기록')} — ${plan.journal}`});
    const issues = plan.rows.filter(row => !routineStatuses.has(row.status));
    const filter = issues.length && issues.length < plan.rows.length ? new Setting(summary) : undefined;
    const controls = summary.createDiv();
    const list = summary.createDiv();
    let visibleRows = plan.rows;
    let page = 0;
    const render = () => {
      controls.empty();
      list.empty();
      const start = page * 25;
      new Setting(controls).setName(`${start + 1}–${Math.min(start + 25, visibleRows.length)} / ${visibleRows.length}`)
        .addButton(b => b.setButtonText('‹').setTooltip(this.t('Previous page', '이전 페이지')).setDisabled(!page)
          .onClick(() => { page--; render(); }))
        .addButton(b => b.setButtonText('›').setTooltip(this.t('Next page', '다음 페이지'))
          .setDisabled(start + 25 >= visibleRows.length).onClick(() => { page++; render(); }));
      for (const row of visibleRows.slice(start, start + 25)) {
        const operation = row.operation === 'move' ? this.t('Move', '이동') : this.t('Copy', '복사');
        const path = row.status === 'move_reverted'
          ? `${this.t('Attempted destination', '이동 시도 목적지')} · ${row.target}`
          : row.recovery_path ?? row.target;
        new Setting(list).setClass('mdflow-original-transfer').setName(row.relative)
          .setDesc(`${operation} · ${labels(row.status)} · ${path}`);
      }
    };
    filter?.addButton(button => {
      const updateLabel = () => button.setButtonText(visibleRows === plan.rows
        ? `${this.t('Show issues', '문제 항목만 보기')} (${issues.length})`
        : `${this.t('Show all', '전체 보기')} (${plan.rows.length})`);
      updateLabel();
      button.onClick(() => {
        visibleRows = visibleRows === plan.rows ? issues : plan.rows;
        page = 0;
        updateLabel();
        render();
      });
    });
    render();
  }
}
