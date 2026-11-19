import fs from 'node:fs';
import path from 'node:path';

export function previewSignature(root: string): string {
  const folder = path.join(root, 'data/eod_sync/candidates');
  try {
    return fs.readdirSync(folder).sort().map(name => {
      try { const stat = fs.statSync(path.join(folder, name, 'manifest.json')); return `${name}:${stat.mtimeMs}:${stat.size}`; }
      catch { return ''; }
    }).join('|');
  } catch { return 'no-preview'; }
}
