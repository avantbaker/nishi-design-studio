#!/usr/bin/env node
// The rendered-site image check, the definition of done for #14.
//
//   yarn check:images <base-url>       e.g. http://localhost:3000 or a Vercel preview URL
//
// Loads every public page in scope in headless Chrome, collects every image
// each page shows, and reports, per image slot, any image that doesn't return
// 200 with an image content type, any imgix reference, and any malformed URL.
// Then searches the code and WordPress for "imgix". Exits 1 if anything is found.
// See README.md beside this file.

import { browseSite, launchBrowser } from './browse.mjs';
import { CODE_SEARCH_EXCLUDES, searchCode, searchWordPress, wordpressBase } from './imgix-search.mjs';
import { checkUrls, slotProblems, urlsToFetch } from './verify.mjs';

const baseArg = process.argv[2];
if (!baseArg || baseArg.startsWith('-')) {
	console.error('Usage: yarn check:images <base-url>   (e.g. http://localhost:3000)');
	process.exit(2);
}
const baseUrl = new URL(baseArg).origin;
const progress = (text) => process.stderr.write(`\r\x1b[K${text}`);

const browser = await launchBrowser();
let pages;
try {
	pages = await browseSite(browser, baseUrl, { onPage: (page) => progress(`Loaded ${page.path}`) });
} finally {
	await browser.close();
}

const fetched = await checkUrls(
	pages.flatMap((page) => urlsToFetch(page.slots, baseUrl)),
	{ onProgress: (done, total) => progress(`Checked ${done}/${total} image URLs`) }
);
for (const page of pages) {
	for (const slot of page.slots) slot.problems = slotProblems(slot, baseUrl, fetched);
}

progress('Searching the code and WordPress for imgix');
const codeLines = searchCode();
const wpBase = wordpressBase();
let wpValues;
let wpError = null;
try {
	wpValues = await searchWordPress(wpBase);
} catch (error) {
	wpError = error.message;
	wpValues = [];
}
progress('');

// ── Report ──────────────────────────────────────────────────────────────────

const shown = (url) => {
	if (!url.startsWith(baseUrl)) return url;
	const { pathname, search, searchParams } = new URL(url);
	if (pathname === '/_next/image') return `/_next/image (w=${searchParams.get('w')}) of ${searchParams.get('url')}`;
	return pathname + search;
};
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const allSlots = pages.flatMap((page) => page.slots);
const failing = allSlots.filter((slot) => slot.problems.length);
const failedPages = pages.filter((page) => page.error);

console.log(`Image check for ${baseUrl}\n`);
console.log(`Pages (${pages.length})`);
for (const page of pages) {
	const bad = page.slots.filter((slot) => slot.problems.length).length;
	const mark = page.error || bad ? '✗' : '✓';
	const detail = page.error ?? `${plural(page.slots.length, 'image slot')}${bad ? `, ${bad} with problems` : ''}`;
	console.log(`  ${mark} ${page.path.padEnd(42)} ${detail}`);
}

console.log('\nImage slots by kind                          slots  with problems');
const kinds = new Map();
for (const slot of allSlots) {
	const kind = kinds.get(slot.label) ?? { slots: 0, failing: 0 };
	kind.slots += 1;
	kind.failing += slot.problems.length ? 1 : 0;
	kinds.set(slot.label, kind);
}
for (const [label, { slots, failing: bad }] of [...kinds].sort((a, b) => b[1].failing - a[1].failing || a[0].localeCompare(b[0]))) {
	console.log(`  ${bad ? '✗' : '✓'} ${label.padEnd(42)} ${String(slots).padStart(5)}  ${String(bad).padStart(13)}`);
}

if (failing.length) {
	console.log('\nProblems, per image slot');
	for (const page of pages) {
		const bad = page.slots.filter((slot) => slot.problems.length);
		if (!bad.length) continue;
		console.log(`\n${page.path}`);
		for (const slot of bad) {
			const alt = slot.alt ? `, alt "${slot.alt}"` : '';
			console.log(`  ✗ ${slot.label} (${slot.kind}${alt})`);
			for (const { problem, urls } of slot.problems) {
				const more = urls.length > 1 ? ` (+${urls.length - 1} more)` : '';
				console.log(`      ${problem}: ${shown(urls[0])}${more}`);
			}
		}
	}
}

console.log(`\nCode search for "imgix": ${plural(codeLines.length, 'line')}`);
console.log(`  Skipped: ${Object.entries(CODE_SEARCH_EXCLUDES).map(([path, why]) => `${path} (${why})`).join('; ')}`);
for (const { file, line, text } of codeLines) console.log(`  ${file}:${line}  ${text}`);

console.log(`\nWordPress fields containing "imgix" (${wpBase}): ${wpError ? 'not checked' : wpValues.length}`);
if (wpError) console.log(`  ${wpError}`);
for (const { owner, field, value } of wpValues) console.log(`  ${owner} · ${field}  ${value}`);

const passed = !failedPages.length && !failing.length && !codeLines.length && !wpValues.length && !wpError;
console.log(
	`\n${passed ? 'PASS' : 'FAIL'}: ${plural(failedPages.length, 'page')} not loaded, ` +
		`${plural(failing.length, 'image slot')} with problems (of ${allSlots.length}), ` +
		`${plural(codeLines.length, 'code line')} and ${wpError ? 'unknown' : wpValues.length} WordPress values mentioning imgix`
);
process.exit(passed ? 0 : 1);
