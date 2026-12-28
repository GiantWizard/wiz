// Which stretch of price history to fetch next. Times are in seconds.
export const BLOCK = 12 * 3600;
export const DAYS = 3;
const FRESH = 45 * 60; // refresh the newest block when it's older than this

export function blocks(time) {
	const last = Math.floor(time / BLOCK), first = Math.floor((time - DAYS * 86400) / BLOCK);
	return Array.from({ length: last - first + 1 }, (_, i) => last - i); // newest first
}

// Which block this batch should fetch, given how far each one got.
export function choose(time, done) {
	const [newest, ...older] = blocks(time);
	if (time - (done[newest] ?? 0) > FRESH && time - newest * BLOCK > 600) return newest;
	return older.find((b) => (done[b] ?? 0) < (b + 1) * BLOCK) ?? null;
}
