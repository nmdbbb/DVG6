// Đóng gói src/dev/chartSmoke.ts bằng esbuild (có sẵn vì vite phụ thuộc vào nó; không thêm dependency) rồi chạy bằng Node.
import { build } from 'esbuild';
import { spawnSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const out = join(root, 'node_modules', '.cache', 'smoke', 'chartSmoke.mjs');
mkdirSync(dirname(out), { recursive: true });

await build({
  entryPoints: [join(root, 'src', 'dev', 'chartSmoke.ts')],
  outfile: out,
  bundle: true,
  platform: 'node',
  format: 'esm',
  jsx: 'automatic',
  logLevel: 'warning',
  // client.ts đọc import.meta.env của Vite; ngoài Vite thì để rỗng.
  define: { 'import.meta.env': '{}' },
  // banner để các gói CommonJS được bundle (react) dùng được require trong ESM.
  banner: { js: "import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);" },
});

const run = spawnSync(process.execPath, [out], { stdio: 'inherit' });
process.exit(run.status ?? 1);
