import type { AnalysisResult } from '../types/api';

function escapeCsvCell(value: string | number | boolean | null | undefined): string {
  const str = value === null || value === undefined ? '' : String(value);
  if (/[",\n\r]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export function buildReportJson(analysis: AnalysisResult): string {
  const payload = {
    report_id: `RPT-${analysis.job_id}-${Date.now()}`,
    generated_at: new Date().toISOString(),
    data_origin: analysis.data_origin,
    disclaimer: analysis.disclaimer,
    notice:
      analysis.data_origin === 'SYNTHETIC_DEMO'
        ? 'DEMONSTRATION DATA ONLY — Synthetic fixture for offline UX evaluation. Not real railway audio or verified AI accuracy.'
        : 'Offline decision-support report. Subject to authorized Railway review.',
    analysis,
  };
  return JSON.stringify(payload, null, 2);
}

export function buildRulesCsv(analysis: AnalysisResult): string {
  const header = [
    'data_origin',
    'job_id',
    'filename',
    'rule_pack_version',
    'overall_verdict',
    'transaction_id',
    'gate_id',
    'train_number',
    'direction',
    'scenario',
    'master_pn',
    'gate_pn',
    'observed_interval_sec',
    'rule_id',
    'rule_name',
    'category',
    'status',
    'severity',
    'confidence',
    'requires_human_review',
    'start_sec',
    'end_sec',
    'observed_value',
    'expected_value',
    'explanation',
  ];

  const txMap = new Map(analysis.transactions.map((t) => [t.transaction_id, t]));
  const rows = analysis.rule_evaluations.map((rule) => {
    const tx = txMap.get(rule.transaction_id);
    return [
      analysis.data_origin,
      analysis.job_id,
      analysis.recording.filename,
      analysis.rule_pack_version,
      analysis.overall_verdict,
      rule.transaction_id,
      tx?.gate_id ?? '',
      tx?.train_number ?? '',
      tx?.direction ?? '',
      tx?.scenario ?? '',
      tx?.master_pn ?? '',
      tx?.gate_pn ?? '',
      tx?.observed_interval_sec ?? '',
      rule.rule_id,
      rule.rule_name,
      rule.category,
      rule.status,
      rule.severity,
      rule.confidence?.toFixed(2) ?? '',
      rule.requires_human_review,
      rule.timestamp_range?.start_sec ?? '',
      rule.timestamp_range?.end_sec ?? '',
      rule.observed_value ?? '',
      rule.expected_value ?? '',
      rule.explanation,
    ]
      .map(escapeCsvCell)
      .join(',');
  });

  if (rows.length === 0) {
    rows.push(
      [
        analysis.data_origin,
        analysis.job_id,
        analysis.recording.filename,
        analysis.rule_pack_version,
        analysis.overall_verdict,
        '',
        '',
        '',
        '',
        '',
        '',
        '',
        '',
        'NONE',
        'No rule evaluations produced',
        '',
        '',
        '',
        '',
        'true',
        '',
        '',
        '',
        '',
        analysis.failure_detail?.message ?? 'Insufficient data or processing failed.',
      ]
        .map(escapeCsvCell)
        .join(','),
    );
  }

  return [header.join(','), ...rows].join('\n');
}

export function triggerDownload(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
