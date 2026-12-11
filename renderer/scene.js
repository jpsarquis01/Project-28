// Replay renderer: rebuilds any moment of a recorded match from its demo file
// (positions, aim, animation per tick) and draws it from any camera.
// It runs in headless Chromium; render.mjs drives it frame by frame.

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';

const loader = new GLTFLoader();
const load = (url) => new Promise((ok, fail) => loader.load(url, ok, undefined, fail));

let W = 1280, H = 720;
let renderer, scene, camera, hudScene, hudCam, hudCanvas, hudCtx, hudTex;
let demo, players = [], clips = {}, viewGun, viewFlash, tracers, sparks, glowTex;
const solids = [];  // walls and cover, for keeping the replay camera out of them
const ray = new THREE.Raycaster();
const GUN = 'assets/blasters/blaster-c.glb';

// ------------------------------------------------------------------ textures

function canvasTex(w, h, draw, repeat = [1, 1]) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(...repeat);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

function rng(seed) { let s = seed; return () => (s = (s * 16807) % 2147483647) / 2147483647; }

const concrete = (r) => (g, w, h) => {
  g.fillStyle = '#8d8a84'; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 4000; i++) {
    const v = 120 + r() * 40;
    g.fillStyle = `rgba(${v},${v - 3},${v - 8},0.25)`;
    g.fillRect(r() * w, r() * h, 2 + r() * 3, 2 + r() * 3);
  }
  g.strokeStyle = 'rgba(40,40,40,0.35)'; g.lineWidth = 3;
  g.strokeRect(0, 0, w, h);
};

const corrugated = (base) => (g, w, h) => {
  g.fillStyle = base; g.fillRect(0, 0, w, h);
  for (let x = 0; x < w; x += 16) {
    g.fillStyle = 'rgba(0,0,0,0.18)'; g.fillRect(x, 0, 6, h);
    g.fillStyle = 'rgba(255,255,255,0.08)'; g.fillRect(x + 8, 0, 3, h);
  }
  g.fillStyle = 'rgba(0,0,0,0.25)'; g.fillRect(0, 0, w, 10); g.fillRect(0, h - 10, w, 10);
};

const wood = (g, w, h) => {
  g.fillStyle = '#a5743f'; g.fillRect(0, 0, w, h);
  for (let y = 0; y < h; y += 32) { g.fillStyle = 'rgba(60,30,10,0.35)'; g.fillRect(0, y, w, 3); }
  g.strokeStyle = '#6b4520'; g.lineWidth = 14; g.strokeRect(7, 7, w - 14, h - 14);
  g.beginPath(); g.moveTo(10, 10); g.lineTo(w - 10, h - 10); g.stroke();
};

// ------------------------------------------------------------------ world

function buildWorld() {
  const [AX, AZ, WH] = demo.arena;
  scene.background = canvasTex(4, 256, (g, w, h) => {
    const gr = g.createLinearGradient(0, 0, 0, h);
    gr.addColorStop(0, '#5d8fc9'); gr.addColorStop(0.6, '#a9c6e3'); gr.addColorStop(1, '#e8d9c0');
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
  });
  scene.fog = new THREE.Fog(0xb9c9d8, 35, 110);

  scene.add(new THREE.HemisphereLight(0xe4eeff, 0x8a7a60, 1.7));
  const fill = new THREE.DirectionalLight(0xcfe0ff, 1.0);  // soft light on the walls the sun misses
  fill.position.set(-18, 14, -12); scene.add(fill);
  const sun = new THREE.DirectionalLight(0xfff0d8, 2.6);
  sun.position.set(18, 30, 10);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 22, bottom: -22, near: 1, far: 80 });
  sun.shadow.bias = -0.0005;
  scene.add(sun);

  const r = rng(7);
  const floorTex = canvasTex(512, 512, concrete(r), [AX / 4, AZ / 4]);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(AX + 40, AZ + 40),
    new THREE.MeshStandardMaterial({ map: floorTex, roughness: 0.95 }));
  floorTex.repeat.set((AX + 40) / 4, (AZ + 40) / 4);
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);

  // painted lines on the floor
  const lineMat = new THREE.MeshBasicMaterial({ color: 0xe8c547, transparent: true, opacity: 0.6 });
  for (const z of [-AZ / 2 + 1, AZ / 2 - 1]) {
    const l = new THREE.Mesh(new THREE.PlaneGeometry(AX - 2, 0.15), lineMat);
    l.rotation.x = -Math.PI / 2; l.position.set(0, 0.01, z); scene.add(l);
  }

  const wallTex = canvasTex(512, 256, (g, w, h) => {
    concrete(rng(3))(g, w, h);
    // hazard stripe along the bottom and a painted band, so the walls read in the clips
    g.fillStyle = '#e2b93b'; g.fillRect(0, h * 0.86, w, h * 0.14);
    g.fillStyle = '#222'; for (let x = -h; x < w; x += 36) {
      g.beginPath(); g.moveTo(x, h); g.lineTo(x + 18, h); g.lineTo(x + 18 + h * 0.14, h * 0.86);
      g.lineTo(x + h * 0.14, h * 0.86); g.fill();
    }
    g.fillStyle = 'rgba(70,120,170,0.55)'; g.fillRect(0, h * 0.18, w, h * 0.08);
  }, [AX / 6, 1]);
  const wallMat = new THREE.MeshStandardMaterial({ map: wallTex, color: 0xe6dfd3, roughness: 0.85 });
  const wall = (x, z, w, d) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, WH, d), wallMat);
    m.position.set(x, WH / 2, z); m.castShadow = m.receiveShadow = true; scene.add(m); solids.push(m);
  };
  wall(0, -AZ / 2 - 0.5, AX + 2, 1); wall(0, AZ / 2 + 0.5, AX + 2, 1);
  wall(-AX / 2 - 0.5, 0, 1, AZ); wall(AX / 2 + 0.5, 0, 1, AZ);

  const containerColors = ['#2f6b8f', '#a8432f', '#3f7d4a'];
  let ci = 0;
  for (const [x0, z0, x1, z1, h] of demo.obstacles) {
    const w = x1 - x0, d = z1 - z0;
    let mat;
    if (h >= 2.5 && h < 3) {
      const tex = canvasTex(256, 128, corrugated(containerColors[ci++ % 3]), [Math.max(w, d) / 3, 1]);
      mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.6, metalness: 0.3 });
    } else if (h <= 1.25) {
      mat = new THREE.MeshStandardMaterial({ map: canvasTex(256, 256, wood), roughness: 0.85 });
    } else {
      mat = new THREE.MeshStandardMaterial({ map: canvasTex(256, 256, concrete(rng(11))), color: 0xc9c2b5, roughness: 0.9 });
    }
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    m.position.set((x0 + x1) / 2, h / 2, (z0 + z1) / 2);
    m.castShadow = m.receiveShadow = true;
    scene.add(m); solids.push(m);
  }

  // light poles outside the walls for silhouette
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x444444, roughness: 0.5, metalness: 0.6 });
  for (const [x, z] of [[-26, -18], [26, -18], [-26, 18], [26, 18]]) {
    const p = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.2, 12, 8), poleMat);
    p.position.set(x, 6, z); p.castShadow = true; scene.add(p);
  }
}

// ------------------------------------------------------------------ characters

async function buildPlayers() {
  const [male, female, anims, gun] = await Promise.all([
    load('assets/characters/Superhero_Male_FullBody.gltf'),
    load('assets/characters/Superhero_Female_FullBody.gltf'),
    load('assets/UAL1_Standard.glb'),
    load(GUN),
  ]);
  for (const a of anims.animations) clips[a.name] = a;
  const models = { male, female };

  for (const p of demo.players) {
    const root = SkeletonUtils.clone(models[p.model].scene);
    const tint = new THREE.Color(`rgb(${p.color.join(',')})`);
    root.traverse((o) => {
      if (o.isMesh) {
        o.castShadow = true; o.frustumCulled = false;
        o.material = o.material.clone();
        if (/Superhero/i.test(o.material.name)) o.material.color.lerp(tint, 0.75);
      }
    });
    // The gun, vest and helmet follow bones in world space each frame
    // (see poseCharacter), so they stay right whatever the bone axes are.
    const handGun = gun.scene.clone();
    handGun.scale.setScalar(0.6);
    scene.add(handGun);
    const dark = tint.clone().multiplyScalar(0.55);
    const vest = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.42, 0.3),
      new THREE.MeshStandardMaterial({ color: dark, roughness: 0.7 }));
    const plate = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.24, 0.04),
      new THREE.MeshStandardMaterial({ color: tint, roughness: 0.5, emissive: tint, emissiveIntensity: 0.15 }));
    plate.position.set(0, 0.02, 0.16); vest.add(plate);
    const helmet = new THREE.Mesh(new THREE.SphereGeometry(0.165, 20, 12, 0, Math.PI * 2, 0, Math.PI * 0.55),
      new THREE.MeshStandardMaterial({ color: dark, roughness: 0.5, metalness: 0.2 }));
    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.06, 0.05),
      new THREE.MeshStandardMaterial({ color: 0x111418, roughness: 0.15, metalness: 0.8, emissive: tint, emissiveIntensity: 0.4 }));
    visor.position.set(0, -0.02, 0.15); helmet.add(visor);
    for (const m of [handGun, vest, helmet]) m.traverse((o) => { if (o.isMesh) o.castShadow = true; });
    scene.add(vest); scene.add(helmet);

    // a colored ring at the feet, so teams read at a glance from far away
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.35, 0.45, 32),
      new THREE.MeshBasicMaterial({ color: tint, transparent: true, opacity: 0.7 }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02;

    const group = new THREE.Group();
    group.add(root); group.add(ring);
    scene.add(group);
    const mixer = new THREE.AnimationMixer(root);
    players.push({ ...p, group, root, mixer, actions: {}, current: null, handGun, vest, helmet,
      bones: { hand: root.getObjectByName('hand_r'), chest: root.getObjectByName('spine_03'),
               head: root.getObjectByName('Head') } });
  }

  // first-person gun
  viewGun = gun.scene.clone();
  viewGun.scale.setScalar(0.75);
  viewGun.rotation.set(0, Math.PI, 0);
  viewGun.position.set(0.2, -0.2, -0.42);
  viewGun.traverse((o) => { if (o.isMesh) { o.material = o.material.clone(); o.material.fog = false; } });
  camera.add(viewGun);
  viewFlash = new THREE.PointLight(0xffb347, 0, 8, 2);
  viewFlash.position.set(0.22, -0.12, -0.9);
  camera.add(viewFlash);
  const flashSprite = new THREE.Sprite(new THREE.SpriteMaterial({
    map: canvasTex(64, 64, (g) => {
      const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
      gr.addColorStop(0, 'rgba(255,255,220,1)'); gr.addColorStop(0.3, 'rgba(255,190,80,0.9)');
      gr.addColorStop(1, 'rgba(255,120,0,0)');
      g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
    }), transparent: true, depthTest: false, blending: THREE.AdditiveBlending }));
  flashSprite.scale.set(0.25, 0.25, 1); flashSprite.position.set(0.2, -0.13, -0.75);
  flashSprite.visible = false; flashSprite.name = 'flash';
  camera.add(flashSprite);
  scene.add(camera);

  tracers = new THREE.Group(); scene.add(tracers);
  sparks = new THREE.Group(); scene.add(sparks);
  glowTex = canvasTex(64, 64, (g) => {
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.25, 'rgba(255,255,255,0.8)');
    gr.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
  });
  for (const pl of players) {
    pl.muzzle = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color: 0xffc070,
      transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    pl.muzzle.scale.set(0.45, 0.45, 1); pl.muzzle.visible = false; scene.add(pl.muzzle);
  }
}

function poseCharacter(pl, row, t) {
  const [x, jy, z, yaw, , , , anim, start, body] = row;
  const face = body === undefined ? yaw : body;   // body yaw differs from aim while rolling
  pl.group.position.set(x, jy, z);
  // characters face +Z; yaw 0 looks along +X
  pl.group.rotation.y = Math.atan2(Math.cos(face * Math.PI / 180), Math.sin(face * Math.PI / 180));
  const name = demo.anims[anim];
  const clip = clips[name];
  if (!clip) return;
  if (!pl.actions[name]) {
    pl.actions[name] = pl.mixer.clipAction(clip);
  }
  const action = pl.actions[name];
  if (pl.current !== action) {
    if (pl.current) pl.current.stop();
    action.reset().play();
    pl.current = action;
  }
  const loop = /_Loop$/.test(name);
  action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
  action.clampWhenFinished = !loop;
  let at = Math.max(0, t - start);
  at = loop ? at % clip.duration : Math.min(at, clip.duration - 1e-3);
  action.time = at;
  pl.mixer.update(0);
  pl.group.updateMatrixWorld(true);

  const v = new THREE.Vector3(), q = new THREE.Quaternion();
  const yawR = yaw * Math.PI / 180, pitchR = row[4] * Math.PI / 180;
  const aim = new THREE.Vector3(Math.cos(yawR) * Math.cos(pitchR), Math.sin(pitchR), Math.sin(yawR) * Math.cos(pitchR));
  pl.bones.hand.getWorldPosition(v);
  pl.handGun.position.copy(v);
  pl.handGun.lookAt(v.clone().add(aim));
  pl.bones.chest.getWorldPosition(v);
  pl.bones.chest.getWorldQuaternion(q);
  pl.vest.position.copy(v); pl.vest.rotation.set(0, pl.group.rotation.y, 0);
  pl.vest.position.y -= 0.02;
  pl.bones.head.getWorldPosition(v);
  pl.helmet.position.copy(v); pl.helmet.position.y += 0.1;
  pl.helmet.rotation.set(0, pl.group.rotation.y, 0);
  // when dead, the gear drops with the body only roughly, so hide the hand gun
  pl.handGun.visible = row[5] === 1;
}

// ------------------------------------------------------------------ frames

const lerp = (a, b, u) => a + (b - a) * u;
const lerpAngle = (a, b, u) => a + (((b - a + 540) % 360) - 180) * u;

function stateAt(t) {
  const f = demo.tick_rate * t;
  const i = Math.max(0, Math.min(demo.frames.length - 2, Math.floor(f)));
  const u = Math.min(1, Math.max(0, f - i));
  const A = demo.frames[i], B = demo.frames[i + 1];
  const rows = A.p.map((ra, k) => {
    const rb = B.p[k];
    if (ra[5] !== rb[5]) return u < 0.5 ? ra : rb; // spawn/death: no blending
    return [lerp(ra[0], rb[0], u), lerp(ra[1], rb[1], u), lerp(ra[2], rb[2], u),
      lerpAngle(ra[3], rb[3], u), lerp(ra[4], rb[4], u), ra[5], ra[6], ra[7], ra[8],
      ra[9] === undefined ? undefined : lerpAngle(ra[9], rb[9], u)];
  });
  return { rows, i, frame: A };
}

function recentShots(t, window) {
  const out = [];
  const i1 = Math.floor(t * demo.tick_rate);
  const i0 = Math.max(0, Math.floor((t - window) * demo.tick_rate));
  for (let i = i0; i <= i1 && i < demo.frames.length; i++) {
    for (const s of demo.frames[i].shots) out.push({ ...s, t: i / demo.tick_rate });
  }
  return out;
}

function recentKills(t, window) {
  return demo.kills.filter((k) => k.t <= t && k.t > t - window);
}

const playerIndex = (name) => demo.players.findIndex((p) => p.name === name);

// ------------------------------------------------------------------ HUD

function drawHud(t, opts, rows, pov) {
  const g = hudCtx;
  g.clearRect(0, 0, W, H);
  g.textBaseline = 'middle';
  g.textAlign = 'left';
  const font = (s, w = 600) => `${w} ${s}px "DejaVu Sans", Arial, sans-serif`;

  // score bar
  const scores = demo.frames[Math.min(demo.frames.length - 1, Math.floor(t * demo.tick_rate))].scores;
  let x = 24;
  g.font = font(20, 700);
  for (const [name, s] of Object.entries(scores).sort((a, b) => b[1] - a[1])) {
    const c = demo.players[playerIndex(name)].color;
    const label = `${name.toUpperCase()} ${s}`;
    const w = g.measureText(label).width + 16;
    g.fillStyle = 'rgba(0,0,0,0.45)'; g.fillRect(x - 8, 16, w, 34);
    g.fillStyle = `rgb(${c.join(',')})`; g.fillText(label, x, 33);
    x += w + 8;
  }
  // clock
  g.textAlign = 'center';
  g.fillStyle = 'rgba(0,0,0,0.45)'; g.fillRect(W / 2 - 50, 16, 100, 34);
  g.fillStyle = '#fff'; g.font = font(20, 700);
  const left = Math.max(0, demo.duration - t);
  g.fillText(`${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, '0')}`, W / 2, 33);

  // kill feed
  g.textAlign = 'right';
  let y = 30;
  for (const k of recentKills(t, 5).slice(-5)) {
    const ck = demo.players[playerIndex(k.player)].color, cv = demo.players[playerIndex(k.victim)].color;
    const label = `${k.player.toUpperCase()}  ${k.headshot ? '◎' : '▸'}  ${k.victim.toUpperCase()}`;
    g.font = font(17, 700);
    const w = g.measureText(label).width + 24;
    g.fillStyle = k.player === pov ? 'rgba(180,30,30,0.6)' : 'rgba(0,0,0,0.5)';
    g.fillRect(W - 24 - w, y - 15, w, 30);
    g.fillStyle = `rgb(${ck.join(',')})`;
    g.fillText(k.player.toUpperCase(), W - 36 - g.measureText(`  ${k.headshot ? '◎' : '▸'}  ${k.victim.toUpperCase()}`).width, y);
    g.fillStyle = '#fff'; g.fillText(`${k.headshot ? '◎' : '▸'}  `, W - 36 - g.measureText(k.victim.toUpperCase()).width, y);
    g.fillStyle = `rgb(${cv.join(',')})`; g.fillText(k.victim.toUpperCase(), W - 36, y);
    y += 36;
  }

  if (pov) {
    const row = rows[playerIndex(pov)];
    // crosshair
    g.strokeStyle = 'rgba(255,255,255,0.9)'; g.lineWidth = 2;
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      g.beginPath(); g.moveTo(W / 2 + dx * 6, H / 2 + dy * 6); g.lineTo(W / 2 + dx * 16, H / 2 + dy * 16); g.stroke();
    }
    // hit marker and kill banner
    const mine = recentShots(t, 0.25).filter((s) => s.from === pov && s.hit);
    if (mine.length) {
      const head = mine.some((s) => s.head);
      g.strokeStyle = head ? '#ff4040' : '#ffffff'; g.lineWidth = 3;
      for (const [dx, dy] of [[1, 1], [-1, 1], [1, -1], [-1, -1]]) {
        g.beginPath(); g.moveTo(W / 2 + dx * 10, H / 2 + dy * 10); g.lineTo(W / 2 + dx * 22, H / 2 + dy * 22); g.stroke();
      }
    }
    const myKill = recentKills(t, 1.6).filter((k) => k.player === pov).slice(-1)[0];
    if (myKill) {
      const age = t - myKill.t, a = Math.min(1, 2.5 * (1.6 - age));
      g.textAlign = 'center'; g.globalAlpha = a;
      g.font = font(40, 800); g.fillStyle = '#ffffff';
      g.fillText(`ELIMINATED ${myKill.victim.toUpperCase()}`, W / 2, H / 2 + 90);
      if (myKill.headshot) { g.font = font(24, 800); g.fillStyle = '#ff5050'; g.fillText('HEADSHOT', W / 2, H / 2 + 130); }
      g.globalAlpha = 1;
    }
    // health
    const hp = row[6];
    g.fillStyle = 'rgba(0,0,0,0.45)'; g.fillRect(24, H - 70, 220, 40);
    g.fillStyle = hp > 25 ? '#5fd38a' : '#ff5a5a'; g.fillRect(30, H - 64, 208 * hp / 100, 28);
    g.textAlign = 'left'; g.fillStyle = '#fff'; g.font = font(18, 700);
    g.fillText(`${hp} HP`, 36, H - 50);
    // who we are watching
    const c = demo.players[playerIndex(pov)].color;
    g.textAlign = 'right'; g.fillStyle = 'rgba(0,0,0,0.45)'; g.fillRect(W - 264, H - 70, 240, 40);
    g.fillStyle = `rgb(${c.join(',')})`; g.fillText(`KILLCAM: ${pov.toUpperCase()}`, W - 36, H - 50);
  }

  if (opts.slowmo) {
    const v = g.createRadialGradient(W / 2, H / 2, H * 0.35, W / 2, H / 2, H * 0.85);
    v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,0.55)');
    g.fillStyle = v; g.fillRect(0, 0, W, H);
    g.textAlign = 'left'; g.font = font(22, 800); g.fillStyle = '#ffd34d';
    g.fillText(opts.replay ? '⟲ REPLAY' : '▶▶ SLOW MOTION', 28, 80);
  }
  if (opts.caption) {
    g.fillStyle = 'rgba(8,8,12,0.72)'; g.fillRect(0, H - 128, W, 46);
    g.fillStyle = opts.accent || '#ffd34d'; g.fillRect(0, H - 128, 8, 46);
    g.font = font(16, 700);
    const room = W - 24 - (opts.tag ? g.measureText(opts.tag).width + 40 : 0) - 24;
    let size = 20;   // shrink long captions so they never run into the tag
    g.font = font(size, 700);
    while (size > 13 && g.measureText(opts.caption).width > room) g.font = font(--size, 700);
    g.textAlign = 'left'; g.fillStyle = '#fff';
    g.fillText(opts.caption, 24, H - 105);
  }
  if (opts.tag) {
    g.textAlign = 'right'; g.font = font(16, 700); g.fillStyle = 'rgba(255,255,255,0.85)';
    g.fillText(opts.tag, W - 24, H - 100);
  }
  hudTex.needsUpdate = true;
}

// ------------------------------------------------------------------ main entry points

window.init = async (demoData, width, height) => {
  demo = demoData; W = width; H = height;
  renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(W, H);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  renderer.autoClear = false;
  document.body.appendChild(renderer.domElement);

  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(78, W / H, 0.05, 300);
  camera.rotation.order = 'YXZ';

  hudCanvas = document.createElement('canvas');
  hudCanvas.width = W; hudCanvas.height = H;
  hudCtx = hudCanvas.getContext('2d');
  hudTex = new THREE.CanvasTexture(hudCanvas);
  hudTex.colorSpace = THREE.SRGBColorSpace;
  hudScene = new THREE.Scene();
  hudCam = new THREE.OrthographicCamera(-W / 2, W / 2, H / 2, -H / 2, 0, 10);
  const hud = new THREE.Mesh(new THREE.PlaneGeometry(W, H), new THREE.MeshBasicMaterial({ map: hudTex, transparent: true, toneMapped: false }));
  hudScene.add(hud);

  buildWorld();
  await buildPlayers();
  return true;
};

const orbitState = { key: null, dist: 0 };
const BOLT_SPEED = 140;   // m/s, only for the look; the game resolves hits instantly
const boltGeo = new THREE.CylinderGeometry(0.035, 0.035, 1, 6, 1, true).rotateX(Math.PI / 2);
const boltMats = {}, glowMats = {};
const teamColor = (name) => {
  const c = demo.players[playerIndex(name)].color;
  return new THREE.Color(`rgb(${c.join(',')})`).lerp(new THREE.Color(0xffffff), 0.12);
};
function boltMat(name) {
  return boltMats[name] ??= new THREE.MeshBasicMaterial({ color: teamColor(name),
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false });
}
function glowMat(color, opacity) {
  const m = new THREE.SpriteMaterial({ map: glowTex, color, transparent: true,
    blending: THREE.AdditiveBlending, depthWrite: false, opacity });
  return m;
}
// tiny deterministic random so debris looks the same every render
const hash = (n) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };

function drawShots(t, rows, povName) {
  tracers.clear(); sparks.clear();
  players.forEach((pl) => { pl.muzzle.visible = false; });
  for (const s of recentShots(t, 0.7)) {
    const k = playerIndex(s.from), r = rows[k];
    const yaw = r[3] * Math.PI / 180;
    const from = new THREE.Vector3(r[0] + Math.cos(yaw) * 0.6, 1.45 + r[1], r[2] + Math.sin(yaw) * 0.6);
    const to = new THREE.Vector3(...s.to);
    const len = from.distanceTo(to);
    const dir = to.clone().sub(from).normalize();
    const age = t - s.t;
    const travel = len / BOLT_SPEED;
    if (age < 0.05 && r[5] === 1 && s.from !== povName) {   // muzzle flash on the shooter's gun
      players[k].muzzle.position.copy(players[k].handGun.position).addScaledVector(dir, 0.35);
      players[k].muzzle.visible = true;
    }
    if (age <= travel) {                // the bolt in flight, with a short glowing streak
      const head = from.clone().addScaledVector(dir, Math.min(len, age * BOLT_SPEED + 0.6));
      // a bolt flying right past the lens would fill the screen for one frame: skip it
      if (head.distanceTo(camera.position) < 2.0) continue;
      const streak = Math.min(2.2, head.distanceTo(from));
      const bolt = new THREE.Mesh(boltGeo, boltMat(s.from));
      bolt.scale.set(1, 1, streak);
      bolt.position.copy(head).addScaledVector(dir, -streak / 2);
      bolt.lookAt(head);
      tracers.add(bolt);
      const g = new THREE.Sprite(glowMat(teamColor(s.from), 0.9));
      g.position.copy(head); g.scale.set(0.55, 0.55, 1); tracers.add(g);
    } else {                            // impact: flash plus flying debris
      const u = (age - travel) / (s.hit ? 0.35 : 0.22);
      if (u > 1) continue;
      const color = s.hit ? (s.head ? 0xff3b3b : 0xff8a40) : 0xffe6a0;
      const size = (s.hit ? (s.head ? 0.9 : 0.6) : 0.4) * (0.5 + u);
      const f = new THREE.Sprite(glowMat(color, 1 - u));
      f.position.copy(to); f.scale.set(size, size, 1); sparks.add(f);
      const n = s.head ? 14 : 8, seed = s.t * 1000 + k;
      for (let i = 0; i < n; i++) {
        const a = hash(seed + i) * Math.PI * 2, e = hash(seed + i + 50) * 1.2 - 0.2;
        const v = new THREE.Vector3(Math.cos(a) * Math.cos(e), Math.sin(e), Math.sin(a) * Math.cos(e))
          .addScaledVector(dir, -0.8).normalize();
        const d = (age - travel) * (2.5 + hash(seed + i + 99) * 3);
        const p = new THREE.Sprite(glowMat(color, 1 - u));
        p.position.copy(to).addScaledVector(v, d); p.position.y -= 4.9 * (age - travel) ** 2;
        p.scale.set(0.07, 0.07, 1); sparks.add(p);
      }
    }
  }
}

window.renderAt = (t, cam, opts = {}) => {
  const { rows } = stateAt(t);
  players.forEach((pl, k) => poseCharacter(pl, rows[k], t));


  let pov = null;
  if (cam.mode === 'pov') {
    pov = cam.player;
    const k = playerIndex(pov), r = rows[k];
    players.forEach((pl, j) => { const v = j !== k || r[5] === 0; pl.group.visible = v; pl.vest.visible = v; pl.helmet.visible = v; if (!v) pl.handGun.visible = false; });
    camera.position.set(r[0], 1.6 + r[1], r[2]);
    camera.rotation.set(r[4] * Math.PI / 180, -(r[3] * Math.PI / 180) - Math.PI / 2, 0);
    viewGun.visible = r[5] === 1;
    players[k].muzzle.visible = false;
    const fired = recentShots(t, 0.06).some((s) => s.from === pov);
    const kick = recentShots(t, 0.15).some((s) => s.from === pov);
    viewFlash.intensity = fired ? 6 : 0;
    camera.getObjectByName('flash').visible = fired;
    viewGun.position.set(0.2, -0.2 + (kick ? 0.02 : 0), -0.42 + (kick ? 0.05 : 0));
    viewGun.rotation.set(kick ? 0.12 : 0, Math.PI, 0);
    if (r[5] === 0) { // dead: drift up and look down at the body
      camera.position.y += 1.2; camera.rotation.x = -0.9;
    }
  } else {
    // orbit: circle a player in third person
    players.forEach((pl) => { pl.group.visible = pl.vest.visible = pl.helmet.visible = true; });
    viewGun.visible = false; viewFlash.intensity = 0; camera.getObjectByName('flash').visible = false;
    const r = rows[playerIndex(cam.player)];
    const ang = (cam.angle0 || 0) + (t - (cam.t0 || t)) * (cam.speed || 0.6);
    let dist = cam.dist || 3.6;
    const focus = new THREE.Vector3(r[0], 1.15 + r[1], r[2]);
    const dir = new THREE.Vector3(Math.cos(ang), 0.2, Math.sin(ang)).normalize();
    ray.set(focus, dir); ray.far = dist + 0.4;
    const hit = ray.intersectObjects(solids, false)[0];
    if (hit) dist = Math.max(1.2, hit.distance - 0.4);
    // ease the camera in and out of cover instead of jumping (frames render in order)
    const key = `${cam.player}@${cam.t0}`;
    if (orbitState.key === key) dist = orbitState.dist + (dist - orbitState.dist) * (dist < orbitState.dist ? 0.6 : 0.15);
    orbitState.key = key; orbitState.dist = dist;
    camera.position.copy(focus).addScaledVector(dir, dist);
    camera.lookAt(focus);
  }

  drawShots(t, rows, pov);
  renderer.clear();
  renderer.render(scene, camera);
  drawHud(t, opts, rows, pov);
  renderer.clearDepth();
  renderer.render(hudScene, hudCam);
  return renderer.domElement.toDataURL('image/jpeg', 0.88);
};
