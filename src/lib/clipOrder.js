// Remembers the last clip a visitor saw, so each visit and each page opens on the next one.
const KEY = 'lastClip';

export const startIndex = (clips) => {
	try { return (clips.indexOf(localStorage.getItem(KEY)) + 1) % clips.length; } catch { return 0; }
};

export const rememberClip = (name) => {
	try { localStorage.setItem(KEY, name); } catch { /* storage is off: start from the first clip */ }
};
