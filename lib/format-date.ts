// Turns a WordPress date such as 2026-12-10T10:00:00 into 12.10.2026, or into
// nothing when the date is missing or unreadable.
export function formatDate(date?: string | null): string {
	if (!date) return '';
	const parsed = new Date(date);
	if (Number.isNaN(parsed.getTime())) return '';
	// getMonth() counts from 0.
	return `${parsed.getMonth() + 1}.${parsed.getDate()}.${parsed.getFullYear()}`;
}
