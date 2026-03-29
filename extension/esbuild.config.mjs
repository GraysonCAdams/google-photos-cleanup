import * as esbuild from 'esbuild';
import { copyFileSync, mkdirSync, existsSync } from 'fs';
import { join, dirname } from 'path';

const isWatch = process.argv.includes('--watch');

const entryPoints = [
  'src/content.ts',
  'src/page-bridge.ts',
  'src/service-worker.ts',
  'src/popup/popup.ts',
];

/** @type {import('esbuild').BuildOptions} */
const buildOptions = {
  entryPoints,
  bundle: true,
  outdir: 'dist',
  format: 'iife',
  target: 'chrome120',
  sourcemap: true,
  minify: !isWatch,
  logLevel: 'info',
};

// Copy static files to dist
function copyStatic() {
  const dist = 'dist';
  if (!existsSync(dist)) mkdirSync(dist, { recursive: true });
  if (!existsSync(join(dist, 'popup'))) mkdirSync(join(dist, 'popup'), { recursive: true });

  copyFileSync('src/manifest.json', join(dist, 'manifest.json'));
  copyFileSync('src/popup/popup.html', join(dist, 'popup', 'popup.html'));
  copyFileSync('src/popup/popup.css', join(dist, 'popup', 'popup.css'));
  copyFileSync('src/overlay/overlay.css', join(dist, 'overlay.css'));
}

async function main() {
  copyStatic();

  if (isWatch) {
    const ctx = await esbuild.context(buildOptions);
    await ctx.watch();
    console.log('Watching for changes...');
  } else {
    await esbuild.build(buildOptions);
    console.log('Build complete.');
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
