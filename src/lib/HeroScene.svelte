<script>
	import { onMount, onDestroy } from 'svelte';
	import { heroVideo, heroVideos } from '$lib/utils/leagueInfo';

	const clips = (heroVideos?.length ? heroVideos : heroVideo ? [heroVideo] : []).filter(Boolean);
	let clipIndex = $state(0);
	let videoEl = $state();
	let failures = 0;
	const skipBroken = () => {
		// Skip a clip that fails to load, but stop once every clip has failed so we never spin.
		if (reducedMotion || ++failures >= clips.length) return;
		nextClip();
	};
	const nextClip = () => {
		if (clips.length > 1) clipIndex = (clipIndex + 1) % clips.length;
		else videoEl?.play?.();
	};

	let canvas = $state();
	let fade = $state();
	// Read before the first render so a video never starts autoplaying for reduced-motion visitors.
	// This component is only imported client-side (see routes/+page.svelte), but guard for SSR anyway.
	let reducedMotion = $state(typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
	let animId, renderer, observer;
	let visible = true;
	let cleanupResize = () => {};

	// Field units are yards: goal lines at z = ±50, the runner heads toward -z.
	const START_Z = 38;
	const GOAL_Z = -50;
	const EYE = 1.85;

	onMount(async () => {
		if (clips.length) return;

		const THREE = await import('three');
		if (!canvas) return;

		const scene = new THREE.Scene();
		scene.background = new THREE.Color(0x0f1113);
		scene.fog = new THREE.FogExp2(0x0f1113, 0.0085);

		const camera = new THREE.PerspectiveCamera(76, canvas.clientWidth / canvas.clientHeight, 0.1, 600);

		try {
			renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
		} catch (e) {
			// No WebGL (old device, disabled GPU): leave the dark background and helmet overlay in place.
			return;
		}
		renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
		renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
		renderer.toneMapping = THREE.ACESFilmicToneMapping;
		renderer.toneMappingExposure = 0.95;

		const glowTexture = (() => {
			const c = document.createElement('canvas');
			c.width = c.height = 128;
			const g = c.getContext('2d');
			const grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
			grd.addColorStop(0, 'rgba(255,250,235,1)');
			grd.addColorStop(0.25, 'rgba(255,240,210,0.55)');
			grd.addColorStop(1, 'rgba(255,240,210,0)');
			g.fillStyle = grd;
			g.fillRect(0, 0, 128, 128);
			return new THREE.CanvasTexture(c);
		})();

		// Turf with mowing stripes every 5 yards
		for (let i = 0; i < 20; i++) {
			const stripe = new THREE.Mesh(
				new THREE.PlaneGeometry(53.3, 5),
				new THREE.MeshStandardMaterial({ color: i % 2 ? 0x1c5a22 : 0x226528, roughness: 0.95 }),
			);
			stripe.rotation.x = -Math.PI / 2;
			stripe.position.set(0, 0, -47.5 + i * 5);
			scene.add(stripe);
		}
		const apron = new THREE.Mesh(new THREE.PlaneGeometry(140, 220), new THREE.MeshStandardMaterial({ color: 0x173f1b, roughness: 1 }));
		apron.rotation.x = -Math.PI / 2;
		apron.position.y = -0.02;
		scene.add(apron);

		for (const z of [-55, 55]) {
			const ez = new THREE.Mesh(new THREE.PlaneGeometry(53.3, 10), new THREE.MeshStandardMaterial({ color: 0x7a0808, roughness: 0.85 }));
			ez.rotation.x = -Math.PI / 2;
			ez.position.set(0, 0.004, z);
			scene.add(ez);
		}

		const lineMat = (opacity) => new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity });
		for (let z = -50; z <= 50; z += 5) {
			const line = new THREE.Mesh(new THREE.PlaneGeometry(53.3, 0.12), lineMat(z % 10 === 0 ? 0.75 : 0.5));
			line.rotation.x = -Math.PI / 2;
			line.position.set(0, 0.01, z);
			scene.add(line);
		}
		for (const x of [-26.65, 26.65]) {
			const side = new THREE.Mesh(new THREE.PlaneGeometry(0.2, 120), lineMat(0.8));
			side.rotation.x = -Math.PI / 2;
			side.position.set(x, 0.01, 0);
			scene.add(side);
		}
		const hashGeo = new THREE.PlaneGeometry(0.66, 0.1);
		const hashes = new THREE.InstancedMesh(hashGeo, lineMat(0.6), 99 * 4);
		const m4 = new THREE.Matrix4();
		const rot = new THREE.Matrix4().makeRotationX(-Math.PI / 2);
		let hi = 0;
		for (let z = -49; z <= 49; z++) {
			for (const x of [-3.08, 3.08, -25.9, 25.9]) {
				m4.makeTranslation(x, 0.012, z).multiply(rot);
				hashes.setMatrixAt(hi++, m4);
			}
		}
		scene.add(hashes);

		// Gold goalposts
		const postMat = new THREE.MeshStandardMaterial({ color: 0xd0a64a, metalness: 0.4, roughness: 0.4, emissive: 0x3a2a08 });
		for (const z of [-60, 60]) {
			const g = new THREE.Group();
			const base = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 3.33, 8), postMat);
			base.position.y = 1.66;
			const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 6.17, 8), postMat);
			bar.rotation.z = Math.PI / 2;
			bar.position.y = 3.33;
			g.add(base, bar);
			for (const x of [-3.08, 3.08]) {
				const up = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 10, 8), postMat);
				up.position.set(x, 8.33, 0);
				g.add(up);
			}
			g.position.z = z;
			scene.add(g);
		}

		// Seating bowl and crowd
		const standMat = new THREE.MeshStandardMaterial({ color: 0x1b1f23, roughness: 0.8 });
		const crowdPos = [];
		const crowdCol = [];
		const palette = [[0.75, 0.2, 0.18], [0.82, 0.65, 0.3], [0.85, 0.87, 0.86], [0.35, 0.38, 0.4], [0.55, 0.1, 0.1]];
		const addTier = (w, d, x, y, z, rotY) => {
			const tier = new THREE.Mesh(new THREE.BoxGeometry(w, 1.2, d), standMat);
			tier.position.set(x, y, z);
			tier.rotation.y = rotY;
			scene.add(tier);
			const count = Math.floor(w * 2.2);
			for (let i = 0; i < count; i++) {
				const along = (Math.random() - 0.5) * w;
				const px = rotY ? x : x + along;
				const pz = rotY ? z + along : z;
				crowdPos.push(px + (Math.random() - 0.5) * 0.6, y + 1.0 + Math.random() * 0.4, pz + (Math.random() - 0.5) * 0.6);
				const c = palette[Math.floor(Math.random() * palette.length)];
				crowdCol.push(...c);
			}
		};
		for (let row = 0; row < 9; row++) {
			const off = 33 + row * 2.2;
			const y = 1 + row * 1.8;
			addTier(150, 2, -off, y, 0, Math.PI / 2);
			addTier(150, 2, off, y, 0, Math.PI / 2);
			addTier(70 + row * 4, 2, 0, y, -(68 + row * 2.2), 0);
			addTier(70 + row * 4, 2, 0, y, 68 + row * 2.2, 0);
		}
		const crowdGeo = new THREE.BufferGeometry();
		crowdGeo.setAttribute('position', new THREE.Float32BufferAttribute(crowdPos, 3));
		crowdGeo.setAttribute('color', new THREE.Float32BufferAttribute(crowdCol, 3));
		scene.add(new THREE.Points(crowdGeo, new THREE.PointsMaterial({ size: 0.38, vertexColors: true })));

		const flashCount = 60;
		const flashGeo = new THREE.BufferGeometry();
		const flashPos = new Float32Array(flashCount * 3);
		const crowdTotal = crowdPos.length / 3;
		const reseedFlash = (i) => {
			const k = Math.floor(Math.random() * crowdTotal) * 3;
			flashPos[i * 3] = crowdPos[k];
			flashPos[i * 3 + 1] = crowdPos[k + 1] + 0.3;
			flashPos[i * 3 + 2] = crowdPos[k + 2];
		};
		for (let i = 0; i < flashCount; i++) reseedFlash(i);
		flashGeo.setAttribute('position', new THREE.BufferAttribute(flashPos, 3));
		const flashMat = new THREE.PointsMaterial({ size: 1.6, map: glowTexture, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.9 });
		scene.add(new THREE.Points(flashGeo, flashMat));

		// Light towers with glare
		const towerMat = new THREE.MeshStandardMaterial({ color: 0x3a4044, metalness: 0.7, roughness: 0.4 });
		for (const [x, z] of [[-48, -45], [48, -45], [-48, 5], [48, 5], [-48, 55], [48, 55]]) {
			const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.4, 0.6, 40, 6), towerMat);
			pole.position.set(x, 20, z);
			scene.add(pole);
			const bank = new THREE.Mesh(new THREE.BoxGeometry(6, 3, 0.6), new THREE.MeshStandardMaterial({ color: 0xfff6dd, emissive: 0xfff0c8, emissiveIntensity: 1.2 }));
			bank.position.set(x, 41, z);
			bank.lookAt(0, 0, z);
			scene.add(bank);
			const glare = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.85 }));
			glare.scale.set(16, 16, 1);
			glare.position.set(x, 41, z);
			scene.add(glare);
		}
		for (const [x, z] of [[-30, -30], [30, -30], [-30, 30], [30, 30]]) {
			const spot = new THREE.SpotLight(0xfff1d6, 900, 160, Math.PI / 4, 0.6, 1.6);
			spot.position.set(x, 40, z);
			spot.target.position.set(x * 0.2, 0, z * 0.6);
			scene.add(spot, spot.target);
		}
		scene.add(new THREE.HemisphereLight(0x8a93a0, 0x0f1113, 0.6));
		scene.add(new THREE.AmbientLight(0x404650, 0.5));

		// Defenders converging on the runner
		const jerseyMat = new THREE.MeshStandardMaterial({ color: 0xe6e8e7, roughness: 0.7 });
		const pantsMat = new THREE.MeshStandardMaterial({ color: 0x2a2f33, roughness: 0.7 });
		const helmetMat = new THREE.MeshStandardMaterial({ color: 0x24292d, metalness: 0.5, roughness: 0.3 });
		const makeDefender = () => {
			const g = new THREE.Group();
			const legs = new THREE.Mesh(new THREE.CapsuleGeometry(0.32, 0.6, 4, 8), pantsMat);
			legs.position.y = 0.62;
			const torso = new THREE.Mesh(new THREE.CapsuleGeometry(0.42, 0.45, 4, 8), jerseyMat);
			torso.position.y = 1.35;
			const pads = new THREE.Mesh(new THREE.BoxGeometry(1.25, 0.32, 0.6), jerseyMat);
			pads.position.y = 1.72;
			const helmet = new THREE.Mesh(new THREE.SphereGeometry(0.3, 12, 10), helmetMat);
			helmet.position.y = 2.1;
			g.add(legs, torso, pads, helmet);
			return g;
		};
		const defenders = Array.from({ length: 7 }, () => {
			const d = makeDefender();
			scene.add(d);
			return { mesh: d, speed: 0 };
		});
		const placeDefender = (d, aheadOf) => {
			d.mesh.position.set((Math.random() - 0.5) * 34, 0, aheadOf - 14 - Math.random() * 40);
			d.speed = 2.5 + Math.random() * 3;
		};

		// Drifting light dust
		const dustCount = 300;
		const dustGeo = new THREE.BufferGeometry();
		const dustPos = new Float32Array(dustCount * 3);
		for (let i = 0; i < dustCount; i++) {
			dustPos[i * 3] = (Math.random() - 0.5) * 80;
			dustPos[i * 3 + 1] = Math.random() * 30;
			dustPos[i * 3 + 2] = (Math.random() - 0.5) * 140;
		}
		dustGeo.setAttribute('position', new THREE.BufferAttribute(dustPos, 3));
		scene.add(new THREE.Points(dustGeo, new THREE.PointsMaterial({ size: 0.12, color: 0xfff3dd, transparent: true, opacity: 0.5, depthWrite: false, blending: THREE.AdditiveBlending })));

		// Run state
		let z, x, vx, speed, phase, t, fadeT;
		const reset = () => {
			z = START_Z;
			x = (Math.random() - 0.5) * 10;
			vx = 0;
			speed = 4;
			phase = 0;
			t = 0;
			fadeT = -1;
			for (const d of defenders) placeDefender(d, z);
		};
		reset();

		const look = new THREE.Vector3();
		const placeCamera = (bob, roll) => {
			camera.position.set(x, EYE + bob, z);
			const scan = Math.sin(t * 0.8) * 1.4 + Math.sin(t * 2.3) * 0.3;
			look.set(x + vx * 1.2 + scan, EYE - 0.35, z - 14);
			camera.lookAt(look);
			camera.rotateZ(roll);
		};

		const step = (dt) => {
			t += dt;
			speed = Math.min(9.5, speed + dt * 2.2);
			z -= speed * dt;

			// Cut away from the nearest defender in the running lane
			let steer = Math.sin(t * 0.55) * 2.5;
			for (const d of defenders) {
				const dz = z - d.mesh.position.z;
				const dx = x - d.mesh.position.x;
				if (dz > 0 && dz < 11 && Math.abs(dx) < 5) steer += Math.sign(dx || 1) * (5 - Math.abs(dx)) * 1.6;
			}
			steer = Math.max(-5, Math.min(5, steer - x * 0.08));
			vx += (steer - vx) * Math.min(1, dt * 3);
			x = Math.max(-22, Math.min(22, x + vx * dt));

			for (const d of defenders) {
				const p = d.mesh.position;
				const toX = x - p.x;
				const toZ = z - p.z;
				const len = Math.hypot(toX, toZ) || 1;
				p.x += (toX / len) * d.speed * dt;
				p.z += (toZ / len) * d.speed * dt * 0.6;
				d.mesh.rotation.y = Math.atan2(toX, toZ);
				p.y = Math.abs(Math.sin(t * 9 + p.x)) * 0.08;
				if (p.z > z + 3) placeDefender(d, z);
			}

			for (let i = 0; i < flashCount; i++) if (Math.random() < 0.04) reseedFlash(i);
			flashGeo.attributes.position.needsUpdate = true;
			flashMat.opacity = 0.5 + Math.random() * 0.5;

			phase += dt * speed * 0.9;
			const bob = Math.abs(Math.sin(phase)) * 0.1;
			const roll = Math.sin(phase) * 0.022 + vx * 0.006;
			placeCamera(bob, roll);

			// Touchdown: cut to black and restart the drive
			if (z < GOAL_Z - 4 && fadeT < 0) fadeT = 0;
			if (fadeT >= 0) {
				fadeT += dt;
				if (fade) fade.style.opacity = String(Math.min(1, fadeT / 0.45));
				if (fadeT > 0.6) {
					reset();
					if (fade) fade.style.opacity = '0';
				}
			}
		};

		if (reducedMotion) {
			z = 18;
			x = -3;
			for (const [i, d] of defenders.entries()) d.mesh.position.set(-14 + i * 5, 0, -8 - (i % 3) * 9);
			placeCamera(0, 0);
			renderer.render(scene, camera);
		} else {
			const clock = new THREE.Clock();
			const loop = () => {
				animId = requestAnimationFrame(loop);
				const dt = Math.min(clock.getDelta(), 0.05);
				if (!visible) return;
				step(dt);
				renderer.render(scene, camera);
			};
			loop();
			observer = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; });
			observer.observe(canvas);
		}

		const handleResize = () => {
			if (!canvas) return;
			camera.aspect = canvas.clientWidth / canvas.clientHeight;
			camera.updateProjectionMatrix();
			renderer.setSize(canvas.clientWidth, canvas.clientHeight, false);
			if (reducedMotion) renderer.render(scene, camera);
		};
		window.addEventListener('resize', handleResize);
		cleanupResize = () => window.removeEventListener('resize', handleResize);
	});

	onDestroy(() => {
		if (animId) cancelAnimationFrame(animId);
		observer?.disconnect();
		cleanupResize();
		renderer?.dispose();
	});
</script>

<style>
	.scene,
	canvas,
	.bgVideo,
	.helmet,
	.breath,
	.fade {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}

	canvas {
		display: block;
	}

	.bgVideo {
		object-fit: cover;
	}

	.helmet,
	.breath,
	.fade {
		pointer-events: none;
	}

	.breath {
		background: radial-gradient(ellipse 40% 26% at 50% 104%, rgba(235, 240, 238, 0.32), rgba(235, 240, 238, 0) 70%);
		opacity: 0;
		animation: breathe 3.6s ease-in-out infinite;
	}

	.fade {
		background: #0f1113;
		opacity: 0;
	}

	.portrait {
		display: none;
	}

	@media (max-aspect-ratio: 4/5) {
		.landscape {
			display: none;
		}

		.portrait {
			display: block;
		}
	}

	@keyframes breathe {
		0%, 55%, 100% { opacity: 0; }
		18% { opacity: 1; }
	}

	@media (prefers-reduced-motion: reduce) {
		.breath {
			animation: none;
		}
	}
</style>

<div class="scene" aria-hidden="true">
	{#if clips.length}
		<!-- Reduced motion: no autoplay, and the #t fragment makes iOS paint a still frame instead of black. -->
		<!-- Clips play in sequence; ended advances to the next (a single clip just restarts). -->
		{#key clipIndex}
			<video
				class="bgVideo"
				bind:this={videoEl}
				src={reducedMotion ? `${clips[clipIndex]}#t=0.1` : clips[clipIndex]}
				autoplay={!reducedMotion}
				muted
				playsinline
				preload={reducedMotion ? 'metadata' : 'auto'}
				onended={nextClip}
				onplaying={() => (failures = 0)}
				onerror={skipBroken}
			></video>
		{/key}
	{:else}
		<canvas bind:this={canvas}></canvas>
		<div class="breath"></div>
		<svg class="helmet landscape" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
			<defs>
				<radialGradient id="helmetVignette" cx="50%" cy="42%" r="72%">
					<stop offset="52%" stop-color="#050607" stop-opacity="0" />
					<stop offset="80%" stop-color="#050607" stop-opacity="0.7" />
					<stop offset="100%" stop-color="#050607" stop-opacity="1" />
				</radialGradient>
				<linearGradient id="maskMetal" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0" stop-color="#d6dbdc" />
					<stop offset="0.45" stop-color="#8b9296" />
					<stop offset="1" stop-color="#363c40" />
				</linearGradient>
				<filter id="maskBlur" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="6" /></filter>
				<filter id="shellBlur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="18" /></filter>
			</defs>

			<rect width="1600" height="900" fill="url(#helmetVignette)" />
			<g fill="#07080a" filter="url(#shellBlur)">
				<path d="M-40 -40 H1640 V150 C1360 70 240 70 -40 150 Z" />
				<path d="M-40 240 C110 320 190 620 130 940 H-40 Z" />
				<path d="M1640 240 C1490 320 1410 620 1470 940 H1640 Z" />
			</g>

			<g filter="url(#maskBlur)" fill="none" stroke-linecap="round">
				<g stroke="#050607" stroke-opacity="0.55" stroke-width="44" transform="translate(0 10)">
					<path d="M80 570 C420 655 1180 655 1520 570" />
					<path d="M140 770 C470 845 1130 845 1460 770" />
					<path d="M800 640 V940" />
					<path d="M330 610 C360 710 382 810 382 940" />
					<path d="M1270 610 C1240 710 1218 810 1218 940" />
				</g>
				<g stroke="url(#maskMetal)" stroke-width="30">
					<path d="M80 570 C420 655 1180 655 1520 570" />
					<path d="M140 770 C470 845 1130 845 1460 770" stroke-width="34" />
					<path d="M800 640 V940" />
					<path d="M330 610 C360 710 382 810 382 940" stroke-width="26" />
					<path d="M1270 610 C1240 710 1218 810 1218 940" stroke-width="26" />
				</g>
				<g stroke="#ffffff" stroke-opacity="0.28" stroke-width="7" transform="translate(0 -9)">
					<path d="M80 570 C420 655 1180 655 1520 570" />
					<path d="M140 770 C470 845 1130 845 1460 770" />
				</g>
			</g>
		</svg>
		<svg class="helmet portrait" viewBox="0 0 900 1600" preserveAspectRatio="xMidYMid slice">
			<defs>
				<radialGradient id="helmetVignetteP" cx="50%" cy="40%" r="78%">
					<stop offset="50%" stop-color="#050607" stop-opacity="0" />
					<stop offset="80%" stop-color="#050607" stop-opacity="0.7" />
					<stop offset="100%" stop-color="#050607" stop-opacity="1" />
				</radialGradient>
				<linearGradient id="maskMetalP" x1="0" y1="0" x2="0" y2="1">
					<stop offset="0" stop-color="#d6dbdc" />
					<stop offset="0.45" stop-color="#8b9296" />
					<stop offset="1" stop-color="#363c40" />
				</linearGradient>
				<filter id="maskBlurP" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="6" /></filter>
				<filter id="shellBlurP" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="18" /></filter>
			</defs>

			<rect width="900" height="1600" fill="url(#helmetVignetteP)" />
			<g fill="#07080a" filter="url(#shellBlurP)">
				<path d="M-40 -40 H940 V230 C760 150 140 150 -40 230 Z" />
				<path d="M-40 420 C70 560 110 1100 60 1640 H-40 Z" />
				<path d="M940 420 C830 560 790 1100 840 1640 H940 Z" />
			</g>

			<g filter="url(#maskBlurP)" fill="none" stroke-linecap="round">
				<g stroke="#050607" stroke-opacity="0.55" stroke-width="40" transform="translate(0 10)">
					<path d="M30 1040 C250 1120 650 1120 870 1040" />
					<path d="M60 1330 C280 1400 620 1400 840 1330" />
					<path d="M450 1105 V1640" />
					<path d="M170 1070 C190 1250 205 1430 205 1640" />
					<path d="M730 1070 C710 1250 695 1430 695 1640" />
				</g>
				<g stroke="url(#maskMetalP)" stroke-width="28">
					<path d="M30 1040 C250 1120 650 1120 870 1040" />
					<path d="M60 1330 C280 1400 620 1400 840 1330" stroke-width="32" />
					<path d="M450 1105 V1640" />
					<path d="M170 1070 C190 1250 205 1430 205 1640" stroke-width="24" />
					<path d="M730 1070 C710 1250 695 1430 695 1640" stroke-width="24" />
				</g>
				<g stroke="#ffffff" stroke-opacity="0.28" stroke-width="7" transform="translate(0 -9)">
					<path d="M30 1040 C250 1120 650 1120 870 1040" />
					<path d="M60 1330 C280 1400 620 1400 840 1330" />
				</g>
			</g>
		</svg>
		<div class="fade" bind:this={fade}></div>
	{/if}
</div>
