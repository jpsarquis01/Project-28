// Drive scene.js in headless Chromium and pipe frames into ffmpeg.
//
//   node render.mjs <demo.json> <spec.json> <out.mp4>
//
// spec = { width, height, fps, segments: [{ t0, t1, rate, camera: {mode, player, ...}, opts }] }
// A segment plays match time t0..t1; rate < 1 is slow motion.
// It also writes <out>.timeline.json: which match second each output frame shows,
// so the sound track can be laid out on the same clock.

import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
// Playwright is used from wherever it is installed (set NODE_PATH to its folder).
const { chromium } = createRequire(import.meta.url)('playwright');
const [demoPath, specPath, outPath] = process.argv.slice(2);
const demo = JSON.parse(readFileSync(demoPath, 'utf8'));
const spec = JSON.parse(readFileSync(specPath, 'utf8'));
const { width = 1280, height = 720, fps = 30 } = spec;

const browser = await chromium.launch({
  args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
         '--allow-file-access-from-files', '--disable-web-security'],
});
const page = await browser.newPage({ viewport: { width, height } });
page.on('pageerror', (e) => console.error('page error:', e.message));
await page.goto(pathToFileURL(resolve(here, 'render.html')).href);
await page.waitForFunction('window.sceneLoaded && window.init', null, { timeout: 60000 });
await page.evaluate(([d, w, h]) => window.init(d, w, h), [demo, width, height]);

const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg',
  '-framerate', String(fps), '-i', '-', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20',
  '-pix_fmt', 'yuv420p', '-g', '30', '-movflags', '+faststart', outPath], { stdio: ['pipe', 'inherit', 'inherit'] });

const timeline = [];
const started = Date.now();
for (const seg of spec.segments) {
  const rate = seg.rate ?? 1;
  const n = Math.max(1, Math.round((seg.t1 - seg.t0) / rate * fps));
  for (let k = 0; k < n; k++) {
    const t = seg.t0 + (k / fps) * rate;
    const url = await page.evaluate(([t, cam, opts]) => window.renderAt(t, cam, opts),
      [t, { ...seg.camera, t0: seg.t0 }, { ...(spec.opts || {}), ...(seg.opts || {}) }]);
    const buf = Buffer.from(url.slice(url.indexOf(',') + 1), 'base64');
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
    timeline.push(+t.toFixed(4));
  }
}
ff.stdin.end();
await new Promise((r) => ff.on('close', r));
await browser.close();
writeFileSync(outPath + '.timeline.json', JSON.stringify({ fps, t: timeline }));
console.log(`rendered ${timeline.length} frames in ${((Date.now() - started) / 1000).toFixed(1)} s`);
