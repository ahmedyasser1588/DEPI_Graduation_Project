import { build } from 'esbuild';
import { spawnSync } from 'node:child_process';
import { rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const entry = path.join(__dirname, 'platform.test.ts');
const outfile = path.join(__dirname, '.bundle.test.mjs');

await build({
  entryPoints: [entry],
  bundle: true,
  platform: 'node',
  format: 'esm',
  outfile,
  banner: {
    js: "import { createRequire } from 'node:module'; const require = createRequire(import.meta.url);"
  }
});

const result = spawnSync(process.execPath, ['--test', outfile], { stdio: 'inherit' });
rmSync(outfile, { force: true });
process.exit(result.status ?? 1);
