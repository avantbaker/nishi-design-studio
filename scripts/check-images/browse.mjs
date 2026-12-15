// Loads the site's public pages in headless Chrome and lists every image slot each page shows.

import { chromium } from 'playwright-core';

// The public pages in scope. Space pages are found by following links from these.
// style-guide, comingsoon and blog detail pages are left out: only links to
// Space pages are followed, so they are never loaded.
export const START_PATHS = ['/', '/about', '/expertise', '/press', '/blog', '/contact', '/legal', '/spaces'];
const SPACE_PAGE = /^\/spaces\/[^/]+$/;

export async function launchBrowser() {
	const options = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: 'chrome' };
	try {
		return await chromium.launch(options);
	} catch (error) {
		throw new Error(
			`Couldn't start Google Chrome (${error.message.split('\n')[0]}). Install Chrome, or set CHROME_PATH to a Chrome or Chromium binary.`
		);
	}
}

// Visits every page in scope, following links to Space pages. Returns
// [{ path, status, error, slots }] in visiting order.
export async function browseSite(browser, baseUrl, { onPage = () => {} } = {}) {
	const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
	const queue = [...START_PATHS];
	const seen = new Set(queue);
	const pages = [];
	try {
		while (queue.length) {
			const path = queue.shift();
			const result = await visit(context, new URL(path, baseUrl).href);
			pages.push({ path, ...result });
			onPage(pages.at(-1));
			for (const link of result.links) {
				const url = new URL(link);
				const linkPath = url.pathname.replace(/\/$/, '');
				if (url.origin === new URL(baseUrl).origin && SPACE_PAGE.test(linkPath) && !seen.has(linkPath)) {
					seen.add(linkPath);
					queue.push(linkPath);
				}
			}
		}
	} finally {
		await context.close();
	}
	return pages;
}

async function visit(context, url) {
	const page = await context.newPage();
	try {
		const response = await page.goto(url, { waitUntil: 'networkidle', timeout: 90_000 });
		const status = response?.status() ?? 0;
		// Lazy images load only once they're near the viewport, so scroll through the page.
		await page.evaluate(scrollThrough);
		await page.waitForLoadState('networkidle');
		const { slots, links } = await page.evaluate(collectSlots);
		return { status, error: status === 200 ? null : `HTTP ${status}`, slots, links };
	} catch (error) {
		return { status: 0, error: error.message.split('\n')[0], slots: [], links: [] };
	} finally {
		await page.close();
	}
}

// Runs in the page.
async function scrollThrough() {
	const step = window.innerHeight / 2;
	for (let y = 0; y <= document.documentElement.scrollHeight; y += step) {
		window.scrollTo(0, y);
		await new Promise((resolve) => setTimeout(resolve, 100));
	}
	window.scrollTo(0, 0);
}

// Runs in the page. One slot per <img> (with the no-JavaScript fallback Next
// renders beside it) and one per element showing a CSS background image.
// `refs` are the raw URL strings as written in the page.
function collectSlots() {
	const label = (el) => {
		const named = el.closest('[data-image-slot]');
		if (named) return named.getAttribute('data-image-slot');
		// styled-components class names carry the file and component: `space-card__ImgWrap-sc-…`.
		for (let node = el; node && node !== document.body; node = node.parentElement) {
			for (const name of node.classList) {
				const match = /^([\w-]+)__(\w+)-sc-/.exec(name);
				if (match) return `${match[1]} ${match[2]}`;
			}
		}
		return el.tagName.toLowerCase();
	};
	const srcsetRefs = (value) => (value.trim() ? value.split(',').map((c) => c.trim().split(/\s+/)[0]) : ['']);
	const imgRefs = (img) => [
		...(img.hasAttribute('src') ? [img.getAttribute('src')] : []),
		...(img.hasAttribute('srcset') ? srcsetRefs(img.getAttribute('srcset')) : []),
	];

	const slots = [];
	const byImg = new Map();
	for (const img of document.querySelectorAll('img')) {
		const slot = { kind: 'img', label: label(img), alt: img.getAttribute('alt'), refs: imgRefs(img) };
		byImg.set(img, slot);
		slots.push(slot);
	}
	// With JavaScript on, a <noscript>'s content is plain text: parse it to find its images.
	for (const noscript of document.querySelectorAll('noscript')) {
		const fallback = new DOMParser().parseFromString(noscript.textContent, 'text/html');
		const refs = [...fallback.querySelectorAll('img')].flatMap(imgRefs);
		if (!refs.length) continue;
		const owner = byImg.get(noscript.previousElementSibling);
		if (owner) owner.refs.push(...refs);
		else slots.push({ kind: 'noscript img', label: label(noscript), alt: null, refs });
	}
	for (const el of document.querySelectorAll('body *')) {
		for (const pseudo of [null, '::before', '::after']) {
			const background = getComputedStyle(el, pseudo).backgroundImage;
			if (!background || background === 'none') continue;
			const refs = [...background.matchAll(/url\(\s*(['"]?)(.*?)\1\s*\)/g)].map((m) => m[2]);
			if (refs.length) slots.push({ kind: `background${pseudo || ''}`, label: label(el), alt: null, refs });
		}
	}
	for (const slot of slots) {
		// Inline placeholders (Next's blank GIF before a lazy image loads) aren't images to check.
		slot.refs = [...new Set(slot.refs)].filter((ref) => !ref.trim().startsWith('data:'));
		slot.refs = slot.refs.map((ref) => ({ raw: ref, url: ref.trim() ? new URL(ref, document.baseURI).href : null }));
	}
	return {
		slots: slots.filter((slot) => slot.refs.length),
		links: [...document.querySelectorAll('a[href]')].map((a) => a.href).filter((href) => href.startsWith('http')),
	};
}
