// Finds what's wrong with each image slot's URLs: an imgix reference, a
// malformed URL, or a request that doesn't return 200 with an image content type.

const MALFORMED = /(^|[^a-z0-9])(undefined|null)([^a-z0-9]|$)/i;
const IMGIX = /imgix/i;

// The URLs to check for one ref. A /_next/image URL is checked as served, and
// so is the original photo named in its `url` parameter.
export function urlsToCheck(ref, baseUrl) {
	if (ref.url === null) return [{ raw: ref.raw, url: null }];
	const urls = [ref];
	const url = new URL(ref.url);
	if (url.origin === new URL(baseUrl).origin && url.pathname === '/_next/image') {
		const underlying = url.searchParams.get('url');
		urls.push({ raw: underlying ?? '', url: underlying?.trim() ? new URL(underlying, baseUrl).href : null });
	}
	return urls;
}

// Problems visible in the URL itself, before any request.
export function urlProblems({ raw, url }) {
	const problems = [];
	if (!raw.trim()) problems.push('empty image URL');
	else if (MALFORMED.test(raw)) problems.push('malformed URL (contains undefined or null)');
	if (IMGIX.test(raw) || IMGIX.test(url ?? '')) problems.push('imgix reference');
	return problems;
}

// Requests each URL, a few at a time. Returns Map<url, problem | null>.
export async function checkUrls(urls, { concurrency = 4, onProgress = () => {} } = {}) {
	const results = new Map();
	const pending = [...new Set(urls)];
	let done = 0;
	const worker = async () => {
		while (pending.length) {
			const url = pending.shift();
			results.set(url, await fetchWithRetries(url));
			onProgress(++done, results.size + pending.length);
		}
	};
	await Promise.all(Array.from({ length: concurrency }, worker));
	return results;
}

// A dropped connection or a 5xx can be a passing hiccup (Pantheon, or Next's
// optimizer under load), so those are tried again before they count.
const TRANSIENT = /^(request failed|HTTP 5\d\d)/;
const RETRY_DELAYS_MS = [3_000, 10_000];

async function fetchWithRetries(url) {
	let problem = await fetchProblem(url);
	for (const delay of RETRY_DELAYS_MS) {
		if (!problem || !TRANSIENT.test(problem)) break;
		await new Promise((resolve) => setTimeout(resolve, delay));
		problem = await fetchProblem(url);
	}
	return problem;
}

async function fetchProblem(url) {
	try {
		// Next's image optimizer can take a while on a large original.
		const response = await fetch(url, {
			headers: { accept: 'image/avif,image/webp,image/*,*/*;q=0.8' },
			signal: AbortSignal.timeout(180_000),
		});
		await response.body?.cancel();
		const type = response.headers.get('content-type') ?? '';
		if (response.status !== 200) return `HTTP ${response.status}`;
		if (!type.startsWith('image/')) return `not an image (${type || 'no content type'})`;
		return null;
	} catch (error) {
		return `request failed (${error.cause?.code ?? error.name})`;
	}
}

// Attaches each slot's problems: [{ problem, urls }].
export function slotProblems(slot, baseUrl, fetched) {
	const byProblem = new Map();
	const add = (problem, url) => {
		if (!byProblem.has(problem)) byProblem.set(problem, new Set());
		byProblem.get(problem).add(url);
	};
	for (const ref of slot.refs) {
		for (const target of urlsToCheck(ref, baseUrl)) {
			const shown = target.url ?? JSON.stringify(target.raw);
			for (const problem of urlProblems(target)) add(problem, shown);
			const requestProblem = target.url && fetched.get(target.url);
			if (requestProblem) add(requestProblem, shown);
		}
	}
	return [...byProblem].map(([problem, urls]) => ({ problem, urls: [...urls] }));
}

export function urlsToFetch(slots, baseUrl) {
	return slots.flatMap((slot) => slot.refs.flatMap((ref) => urlsToCheck(ref, baseUrl))).flatMap((t) => (t.url ? [t.url] : []));
}
