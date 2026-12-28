<script>
	/*
	 * Muted background footage that plays through a list of clips. Only the clip on screen is loaded;
	 * the next one is fetched while the current one plays. Each visit starts one clip further on. Phones get the small files. Playback stops
	 * off screen, and visitors who ask for reduced motion or less data get a still picture.
	 */
	import { onMount } from 'svelte';
	import { daytimeClips } from '$lib/utils/leagueInfo';
	import { startIndex, rememberClip } from './clipOrder';

	let { clips, position = '50% 50%' } = $props();

	const DIR = '/clips/';
	const start = clips.length > 1 ? startIndex(clips) : 0;
	const remember = (i) => { if (clips.length > 1) rememberClip(clips[i]); };
	const day = (i) => daytimeClips.includes(clips[i]);
	let moving = $state(false);
	let small = $state(false);
	let front = $state(0); // which of the two video elements is showing
	let shown = $state([start, null]); // index into clips for each element
	let ready = [false, false];
	let waiting = false; // the front clip has ended and the next one is not ready yet
	let failed = 0;
	let onScreen = true;
	let videos = $state([]);
	let root;

	const src = (i) => `${DIR}${clips[i]}${small ? '-sm' : ''}.mp4`;
	const play = (el) => el?.play()?.catch(() => {});

	const queueNext = () => {
		const back = 1 - front;
		if (clips.length < 2 || shown[back] !== null) return;
		ready[back] = false;
		shown[back] = (shown[front] + 1) % clips.length;
	};

	const swap = () => {
		const old = front;
		waiting = false;
		front = 1 - front;
		if (onScreen) play(videos[front]);
		remember(shown[front]);
		// Free the old clip once it has faded out.
		setTimeout(() => { if (front !== old) { shown[old] = null; ready[old] = false; queueNext(); } }, 700);
	};

	const ended = (slot) => {
		if (slot !== front) return;
		if (clips.length < 2) { videos[slot].currentTime = 0; play(videos[slot]); return; }
		queueNext();
		if (ready[1 - front]) swap();
		else waiting = true;
	};

	const canPlay = (slot) => {
		ready[slot] = true;
		failed = 0;
		if (slot === front) { if (onScreen) play(videos[slot]); queueNext(); } else if (waiting) swap();
	};

	// Skip a clip that will not load, and stop once every clip has failed.
	const broken = (slot) => {
		if (shown[slot] === null || ++failed >= clips.length) return;
		ready[slot] = false;
		shown[slot] = (shown[slot] + 1) % clips.length;
	};

	onMount(() => {
		remember(start);
		small = window.innerWidth <= 760;
		moving = !window.matchMedia('(prefers-reduced-motion: reduce)').matches && !navigator.connection?.saveData;
		const update = (visible) => {
			onScreen = visible && !document.hidden;
			if (onScreen) { if (!waiting) play(videos[front]); } else videos.forEach((v) => v?.pause());
		};
		let visible = true;
		const observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; update(visible); });
		observer.observe(root);
		const onVisibility = () => update(visible);
		document.addEventListener('visibilitychange', onVisibility);
		return () => { observer.disconnect(); document.removeEventListener('visibilitychange', onVisibility); };
	});
</script>

<div class="clips" bind:this={root} style:--position={position} aria-hidden="true">
	<img class:day={day(start)} src="{DIR}{clips[start]}.jpg" alt="" />
	{#if moving}
		{#each [0, 1] as slot}
			{#if shown[slot] !== null}
				<video
					bind:this={videos[slot]}
					class:front={slot === front}
					class:day={day(shown[slot])}
					src={src(shown[slot])}
					muted
					playsinline
					preload="auto"
					oncanplay={() => canPlay(slot)}
					onended={() => ended(slot)}
					onerror={() => broken(slot)}
				></video>
			{/if}
		{/each}
	{/if}
</div>

<style>
	.clips, img, video { position: absolute; inset: 0; width: 100%; height: 100%; }
	.clips { overflow: hidden; }
	img, video { display: block; object-fit: cover; object-position: var(--position); }
	.day { filter: brightness(0.55); }
	video { opacity: 0; transition: opacity 0.6s ease; }
	video.front { opacity: 1; }
</style>
