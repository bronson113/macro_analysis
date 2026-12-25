import test from 'node:test';
import assert from 'node:assert/strict';

import { buildMarkdownUrl, compactDigest } from './markdownSource.js';

test('weekly captions keep original commentary and omit repeated headlines', () => {
  const headline = '- **2026-12-24** — *[Policy]* **Fed meeting - Reuters**';
  const summary = '  > A different summary from the same publisher.';
  const input = [headline, '  > Fed meeting&nbsp;&nbsp;Reuters', headline, summary, '', '> A report note.'];
  assert.equal(compactDigest(input.join('\n')), [headline, headline, summary, '', '> A report note.'].join('\n'));
});

test('buildMarkdownUrl keeps the latest report inside the deployed base path', () => {
  assert.equal(
    buildMarkdownUrl('/macro_analysis/', 'latest_report.md', 42),
    '/macro_analysis/latest_report.md?t=42',
  );
});

test('buildMarkdownUrl does not turn a root-relative report path into an external host', () => {
  assert.equal(
    buildMarkdownUrl('/', '/latest_report.md', 42),
    '/latest_report.md?t=42',
  );
});
