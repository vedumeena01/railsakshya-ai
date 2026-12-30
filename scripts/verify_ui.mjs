import { createRequire } from 'node:module';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { spawn } from 'node:child_process';

const require = createRequire(import.meta.url);
const { chromium } = require(
  process.env.PLAYWRIGHT_CORE ?? 'playwright-core',
);

const rootDir = resolve(process.cwd());
const outDir = resolve(rootDir, 'docs', 'reports', 'screenshots');
mkdirSync(outDir, { recursive: true });

const chromePath =
  process.env.CHROME_PATH ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';

// Launch vite preview bound to localhost:4173
const server = spawn(
  process.platform === 'win32' ? 'cmd.exe' : 'npx',
  process.platform === 'win32'
    ? ['/c', 'npx', 'vite', 'preview', '--port', '4173', '--strictPort', '--host', '127.0.0.1']
    : ['vite', 'preview', '--port', '4173', '--strictPort', '--host', '127.0.0.1'],
  { cwd: resolve(rootDir, 'frontend'), stdio: 'pipe' },
);

async function waitForServer(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Preview server did not start within ${timeoutMs}ms`);
}

const results = {
  consoleErrors: [],
  pageErrors: [],
  overflowChecks: [],
  a11yChecks: {},
  screenshots: [],
};

try {
  await waitForServer('http://127.0.0.1:4173');
  const browser = await chromium.launch({
    executablePath: chromePath,
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });

  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  page.on('console', (msg) => {
    if (msg.type() === 'error') results.consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => {
    results.pageErrors.push(err.message);
  });

  await page.goto('http://127.0.0.1:4173', { waitUntil: 'networkidle' });
  await page.waitForTimeout(800);

  // Check overflow & basic a11y landmarks on Overview
  const checkLayout = async (label) => {
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      hasMain: Boolean(document.querySelector('main')),
      hasNav: Boolean(document.querySelector('nav')),
      hasHeader: Boolean(document.querySelector('header')),
      h1Count: document.querySelectorAll('h1').length,
      buttonsWithoutName: Array.from(document.querySelectorAll('button')).filter(
        (b) => !b.innerText.trim() && !b.getAttribute('aria-label'),
      ).length,
      inputsWithoutLabel: Array.from(document.querySelectorAll('input,select,textarea')).filter(
        (el) => {
          const id = el.getAttribute('id');
          const hasAria = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby');
          const wrapped = el.closest('label');
          const htmlFor = id ? document.querySelector(`label[for="${id}"]`) : null;
          return !hasAria && !wrapped && !htmlFor && el.getAttribute('type') !== 'file';
        },
      ).length,
    }));
    results.overflowChecks.push({ label, overflow: metrics.scrollWidth > metrics.innerWidth, ...metrics });
  };

  await checkLayout('overview-desktop-light');
  await page.screenshot({ path: resolve(outDir, '01_overview_light.png'), fullPage: true });
  results.screenshots.push('01_overview_light.png');

  // Toggle Dark Mode and capture Overview Dark
  await page.getByRole('button', { name: /Switch to dark mode/i }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: resolve(outDir, '02_overview_dark.png'), fullPage: true });
  results.screenshots.push('02_overview_dark.png');
  await page.getByRole('button', { name: /Switch to light mode/i }).click();
  await page.waitForTimeout(250);

  // Audio Analysis (DEMO-JOB-008) — verify waveform rendered
  await page.getByRole('button', { name: 'Audio Analysis' }).click();
  await page.waitForTimeout(1000);
  await checkLayout('audio-analysis');
  // Test speed toggle
  await page.getByRole('button', { name: '1.5x' }).click();
  await page.waitForTimeout(300);
  // Test invalid file upload
  await page.getByTestId('audio-file-input').setInputFiles({
    name: 'invalid.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('not audio'),
  });
  await page.waitForSelector('[role="alert"]');
  await page.screenshot({ path: resolve(outDir, '03_audio_analysis.png'), fullPage: true });
  results.screenshots.push('03_audio_analysis.png');

  // Transcript View
  await page.getByRole('button', { name: 'Transcript' }).click();
  await page.waitForTimeout(900);
  await checkLayout('transcript');
  await page.screenshot({ path: resolve(outDir, '04_transcript_multilingual.png'), fullPage: true });
  results.screenshots.push('04_transcript_multilingual.png');

  // Extracted Info / Structured Transactions
  await page.getByRole('button', { name: 'Extracted Info' }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: resolve(outDir, '05_extracted_info.png'), fullPage: true });
  results.screenshots.push('05_extracted_info.png');

  // Compliance Rules
  await page.getByRole('button', { name: 'Compliance Rules' }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: resolve(outDir, '06_compliance_rules.png'), fullPage: true });
  results.screenshots.push('06_compliance_rules.png');

  // Evidence Timeline
  await page.getByRole('button', { name: 'Evidence Timeline' }).click();
  await page.waitForTimeout(900);
  await page.screenshot({ path: resolve(outDir, '07_evidence_timeline.png'), fullPage: true });
  results.screenshots.push('07_evidence_timeline.png');

  // Human Review (submit an entry and verify audit trail updates)
  await page.getByRole('button', { name: 'Human Review' }).click();
  await page.waitForTimeout(400);
  await page.getByPlaceholder(/A\. Verma/i).fill('A. Verma (Demo)');
  await page.getByPlaceholder(/Document audio evidence/i).fill('Verified 74 vs 47 readback discrepancy at 02:04.');
  await page.getByRole('button', { name: /Append Review Entry/i }).click();
  await page.waitForSelector('text=Audit History (1)');
  await page.screenshot({ path: resolve(outDir, '08_human_review.png'), fullPage: true });
  results.screenshots.push('08_human_review.png');

  // Report Export
  await page.getByRole('button', { name: 'Report Export' }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: resolve(outDir, '09_report_export.png'), fullPage: true });
  results.screenshots.push('09_report_export.png');

  // System Status -> LIVE_API_MODE (verify honest error, no silent fallback)
  await page.getByRole('button', { name: 'System Status' }).click();
  await page.waitForTimeout(300);
  await page.getByRole('button', { name: /LIVE_API_MODE/i }).click();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: resolve(outDir, '10_system_status_live_error.png'), fullPage: true });
  results.screenshots.push('10_system_status_live_error.png');

  // Switch back to DEMO_MODE and test Mobile 390x844
  await page.getByRole('button', { name: /DEMO_MODE/i }).click();
  await page.getByRole('button', { name: 'Overview' }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(600);
  await checkLayout('overview-mobile-390');
  await page.screenshot({ path: resolve(outDir, '11_overview_mobile.png'), fullPage: true });
  results.screenshots.push('11_overview_mobile.png');

  await browser.close();
} finally {
  if (process.platform === 'win32' && server.pid) {
    spawn('taskkill', ['/pid', String(server.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    server.kill('SIGTERM');
  }
}

console.log(JSON.stringify(results, null, 2));
process.exit(0);
