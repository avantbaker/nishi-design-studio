// The two smaller checks beside the rendered-site check: "imgix" in the code
// and config, and in WordPress field values.

import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const REPO_ROOT = fileURLToPath(new URL('../..', import.meta.url));

// Paths the code search skips. They mention imgix as history or by design.
export const CODE_SEARCH_EXCLUDES = {
	'docs/': 'documentation',
	'CONTEXT.md': 'the domain glossary',
	'scripts/restore-plan/': 'the one-off photo-restore tooling, which reads old imgix paths',
	'scripts/wordpress-setup-wizard.sh': 'the one-off WordPress setup wizard for the restore',
	'scripts/check-images/': 'this check, which looks for imgix',
};

// Every line mentioning imgix in the repo, tracked or not (ignored files aside): [{ file, line, text }].
export function searchCode() {
	const excludes = Object.keys(CODE_SEARCH_EXCLUDES).map((path) => `:(exclude)${path}`);
	let output;
	try {
		output = execFileSync('git', ['grep', '--untracked', '-n', '-I', '-i', 'imgix', '--', '.', ...excludes], {
			cwd: REPO_ROOT,
			encoding: 'utf8',
			maxBuffer: 64 * 1024 * 1024,
		});
	} catch (error) {
		if (error.status === 1) return []; // git grep found nothing
		throw error;
	}
	return output
		.split('\n')
		.filter(Boolean)
		.map((entry) => {
			const [, file, line, text] = /^(.*?):(\d+):(.*)$/.exec(entry);
			const at = text.toLowerCase().indexOf('imgix');
			return { file, line: Number(line), text: snippet(text, at) };
		});
}

function snippet(text, at) {
	const start = Math.max(0, at - 60);
	return `${start > 0 ? '…' : ''}${text.slice(start, at + 80).trim()}${at + 80 < text.length ? '…' : ''}`;
}

// The WordPress site to search: WP_BASE_URL from the environment or .env.local, else Live,
// which is what the site's GraphQL queries read.
export function wordpressBase() {
	let value = process.env.WP_BASE_URL;
	try {
		for (const line of readFileSync(join(REPO_ROOT, '.env.local'), 'utf8').split('\n')) {
			const [key, ...rest] = line.split('=');
			if (!value && key.trim() === 'WP_BASE_URL') value = rest.join('=').trim().replace(/^["']|["']$/g, '');
		}
	} catch {
		// no .env.local
	}
	return (value || 'https://live-nishi-design-studio.pantheonsite.io').replace(/\/$/, '');
}

// Every ACF field value on posts and pages that mentions imgix, read over the
// public REST API: [{ owner, field, value }].
export async function searchWordPress(base) {
	const found = [];
	for (const type of ['posts', 'pages']) {
		for (const item of await fetchEveryPage(`${base}/wp-json/wp/v2/${type}?per_page=100&_fields=id,slug,acf`)) {
			for (const [field, value] of imgixValues(item.acf)) {
				found.push({ owner: `${type.slice(0, -1)} ${item.id} ${item.slug}`, field, value });
			}
		}
	}
	return found;
}

async function fetchEveryPage(url) {
	const items = [];
	for (let page = 1, pages = 1; page <= pages; page++) {
		const response = await fetch(`${url}&page=${page}`, { signal: AbortSignal.timeout(60_000) });
		if (!response.ok) throw new Error(`WordPress answered HTTP ${response.status} for ${url}`);
		items.push(...(await response.json()));
		pages = Number(response.headers.get('x-wp-totalpages') ?? 1);
	}
	return items;
}

function* imgixValues(value, path = '') {
	if (Array.isArray(value)) {
		for (const [i, v] of value.entries()) yield* imgixValues(v, `${path}[${i}]`);
	} else if (value && typeof value === 'object') {
		for (const [k, v] of Object.entries(value)) yield* imgixValues(v, path ? `${path}.${k}` : k);
	} else if (typeof value === 'string' && /imgix/i.test(value)) {
		yield [path, value];
	}
}
