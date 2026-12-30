// <plyo-figure> — the Plyo athlete (modelled and animated in Blender, see /blender)
// performing any move from the library. Requires three.js via an import map.
//
//   <plyo-figure exercise="box-jump" speed="1" view="side"></plyo-figure>
//
//   el.play() / el.pause() / el.toggle() / el.seek(seconds) / el.step(frames)
//   el.speed = 0.5     el.loop = false     el.view = 'side' | 'front' | 'three-quarter'
//   el.exercise = 'depth-jump'
//   el.addEventListener('ready',       e => e.detail)   // { duration, phases }
//   el.addEventListener('phasechange', e => e.detail)   // { phase, cue, at, index }
//   el.addEventListener('progress',    e => e.detail)   // { t, duration, rep }
//   el.addEventListener('playstate',   () => el.paused)

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { clone as cloneSkinned } from 'three/addons/utils/SkeletonUtils.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const ASSETS = new URL('./assets/', import.meta.url);
let library;
function loadLibrary() {
  library ??= Promise.all([
    new GLTFLoader().loadAsync(new URL('plyo-athlete.glb', ASSETS).href),
    fetch(new URL('moves-anim.json', ASSETS)).then((r) => r.json()),
  ]).then(([gltf, meta]) => ({ gltf, meta, clips: Object.fromEntries(gltf.animations.map((a) => [a.name, a])) }));
  return library;
}

const VIEWS = { front: 0, 'three-quarter': 0.62, side: Math.PI / 2 };
const FADE_OUT = 0.32, FADE_IN = 0.22;

function floorTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const g = c.getContext('2d'), grd = g.createRadialGradient(128, 128, 0, 128, 128, 128);
  grd.addColorStop(0, 'rgba(255,255,255,0.10)'); grd.addColorStop(0.55, 'rgba(255,255,255,0.035)'); grd.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = grd; g.fillRect(0, 0, 256, 256);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

class PlyoFigure extends HTMLElement {
  static get observedAttributes() { return ['speed', 'view', 'paused', 'exercise']; }

  constructor() {
    super();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>
      :host{display:block;position:relative;min-height:220px;touch-action:pan-y;cursor:grab}
      :host(:active){cursor:grabbing}
      canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;transition:opacity .12s linear}
      .load{position:absolute;inset:0;display:grid;place-items:center;color:rgba(255,255,255,.4);font:500 12px/1 system-ui;letter-spacing:.08em;text-transform:uppercase}
    </style><div class="load">Loading athlete…</div>`;
    this._t = 0; this._speed = 1; this._loop = true; this._paused = false;
    this._phaseIdx = -1; this._rep = 0;
    this._yaw = this._yawTarget = VIEWS['three-quarter'];
  }

  async connectedCallback() {
    this._speed = parseFloat(this.getAttribute('speed') || '1');
    this._paused = this.hasAttribute('paused');
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches && !this.hasAttribute('speed')) this._speed = 0.5;

    const r = this._renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    r.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    r.outputColorSpace = THREE.SRGBColorSpace;
    r.toneMapping = THREE.AgXToneMapping; r.toneMappingExposure = 1.4;
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.VSMShadowMap;
    this.shadowRoot.appendChild(r.domElement);

    const scene = this._scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(r);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.environmentIntensity = 0.45;

    // Soft studio: large warm key with blurred shadows, cool fill, lime rim, gentle top light
    const key = this._key = new THREE.DirectionalLight('#fff3e4', 3.0);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 9; key.shadow.blurSamples = 16;
    key.shadow.bias = -0.0005; key.shadow.normalBias = 0.02;
    scene.add(key, key.target);
    const fill = new THREE.DirectionalLight('#dfe8ff', 1.0); fill.position.set(-3.5, 2.0, 2.5); scene.add(fill);
    const rim = this._rim = new THREE.DirectionalLight('#c8ff3d', 3.2); scene.add(rim, rim.target);
    const rim2 = new THREE.DirectionalLight('#eef3ff', 1.1); rim2.position.set(3, 2.4, -3); scene.add(rim2);
    scene.add(new THREE.HemisphereLight('#f4f6ee', '#16180f', 0.7));

    const ground = this._ground = new THREE.Mesh(new THREE.PlaneGeometry(14, 14), new THREE.ShadowMaterial({ opacity: 0.38 }));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
    const glow = this._glow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: floorTexture(), transparent: true, depthWrite: false }));
    glow.rotation.x = -Math.PI / 2; glow.position.y = 0.001; scene.add(glow);

    this._camera = new THREE.PerspectiveCamera(24, 1, 0.1, 60);

    // Drag to orbit
    let dragX = null, startYaw = 0;
    this.addEventListener('pointerdown', (e) => { dragX = e.clientX; startYaw = this._yawTarget; this.setPointerCapture(e.pointerId); });
    this.addEventListener('pointermove', (e) => { if (dragX !== null) this._yawTarget = startYaw - (e.clientX - dragX) * 0.01; });
    const end = () => { dragX = null; };
    this.addEventListener('pointerup', end); this.addEventListener('pointercancel', end);

    this._ro = new ResizeObserver(() => this._resize()); this._ro.observe(this);
    this._visible = true;
    this._io = new IntersectionObserver(([en]) => { this._visible = en.isIntersecting; }); this._io.observe(this);
    this._resize();

    const lib = this._lib = await loadLibrary();
    if (!this.isConnected) return;
    this.shadowRoot.querySelector('.load')?.remove();
    const model = this._model = cloneSkinned(lib.gltf.scene);
    model.traverse((o) => {
      if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; o.frustumCulled = false; }
    });
    this._props = [];
    model.traverse((o) => { if (/^prop__[\w-]+__\d+$/.test(o.name)) this._props.push(o); });
    scene.add(model);
    this._mixer = new THREE.AnimationMixer(model);
    this._setExercise(this.getAttribute('exercise') || 'squat-jump', this.getAttribute('view'));

    this._last = performance.now();
    const loop = (now) => {
      this._raf = requestAnimationFrame(loop);
      const dt = Math.min(0.05, (now - this._last) / 1000); this._last = now;
      // IntersectionObserver can miss elements that move into a <dialog>'s top layer
      const visible = this._visible || (this.checkVisibility ? this.checkVisibility() : true);
      if (!visible || document.hidden) return;
      if (!this._paused) this._advance(dt * this._speed);
      this._render(dt);
    };
    this._raf = requestAnimationFrame(loop);
  }

  disconnectedCallback() {
    cancelAnimationFrame(this._raf); this._ro?.disconnect(); this._io?.disconnect();
    this._mixer?.stopAllAction(); this._renderer?.dispose(); this._renderer?.domElement.remove();
  }

  attributeChangedCallback(name, _, v) {
    if (!this._mixer) return;
    if (name === 'speed') this._speed = parseFloat(v || '1');
    if (name === 'paused') v !== null ? this.pause() : this.play();
    if (name === 'view') this._yawTarget = VIEWS[v] ?? this._yawTarget;
    if (name === 'exercise' && v && v !== this._slug) this._setExercise(v);
  }

  _setExercise(slug, view) {
    const { meta, clips } = this._lib;
    if (!meta.moves[slug] || !clips[slug]) slug = 'squat-jump';
    this._slug = slug;
    this._info = meta.moves[slug];
    this._mixer.stopAllAction();
    this._action = this._mixer.clipAction(clips[slug]);
    this._action.play();
    this._action.paused = true;           // we drive time ourselves for exact seeking and slow-mo
    this._t = 0; this._rep = 0; this._phaseIdx = -1;
    for (const p of this._props) p.visible = this._info.props.includes(p.name);
    this._yawTarget = VIEWS[view || this._info.view] ?? this._yawTarget;
    if (!this._everSet) { this._yaw = this._yawTarget; this._everSet = true; }

    // Frame the move, aim lights and shadow camera at it
    const b = this._info.bounds;
    const c = new THREE.Vector3((b.min[0] + b.max[0]) / 2, 0, (b.min[2] + b.max[2]) / 2);
    this._center = c;
    this._half = new THREE.Vector3((b.max[0] - b.min[0]) / 2, b.max[1], (b.max[2] - b.min[2]) / 2);
    const span = Math.max(this._half.x, this._half.z) + 1.2;
    this._glow.position.set(c.x, 0.001, c.z); this._glow.scale.setScalar(span * 2.2);
    this._key.position.set(c.x + 2.4, 5.0, c.z + 3.4); this._key.target.position.copy(c);
    Object.assign(this._key.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 0.5, far: 14 });
    this._key.shadow.camera.updateProjectionMatrix();
    this._rim.position.set(c.x - 3, 2.8, c.z - 3.4); this._rim.target.position.copy(c).setY(1.2);
    this.dispatchEvent(new CustomEvent('ready', { detail: { slug, duration: this._info.duration, phases: this._info.phases } }));
  }

  _advance(dt) {
    const D = this._info.duration;
    this._t += dt;
    if (this._t >= D) {
      if (this._loop) { this._t -= D; this._rep++; } else { this._t = D; this.pause(); }
    }
  }

  _resize() {
    const w = this.clientWidth, h = this.clientHeight || 1;
    this._renderer.setSize(w, h, false);
    this._camera.aspect = w / h; this._camera.updateProjectionMatrix();
  }

  _render(dt) {
    const t = this._t, info = this._info, D = info.duration;
    this._action.time = Math.min(t, D - 1e-4);
    this._mixer.update(0);

    // Moves that travel fade out and back in at the start line instead of teleporting
    let alpha = 1;
    if (info.fade && this._loop) alpha = Math.max(0, Math.min(1, (D - t) / FADE_OUT, t / FADE_IN + (this._rep === 0 ? 1 : 0)));
    this._renderer.domElement.style.opacity = alpha.toFixed(3);

    // Camera: fit the whole move from the current orbit angle
    this._yaw += (this._yawTarget - this._yaw) * Math.min(1, dt * 6);
    const cam = this._camera, y = this._yaw, h = this._half;
    const vf = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
    const halfH = h.y / 2 + 0.16;
    const halfW = Math.abs(h.x * Math.cos(y)) + Math.abs(h.z * Math.sin(y)) + 0.32;
    const depth = Math.abs(h.x * Math.sin(y)) + Math.abs(h.z * Math.cos(y));
    const dist = Math.max(halfH / vf, halfW / (vf * cam.aspect)) + depth * 0.6 + 0.3;
    const tgt = new THREE.Vector3(this._center.x, h.y / 2 - 0.02, this._center.z);
    cam.position.set(tgt.x + Math.sin(y) * dist, tgt.y + 0.28, tgt.z + Math.cos(y) * dist);
    cam.lookAt(tgt);
    this._renderer.render(this._scene, cam);

    // Events
    const ph = info.phases; let idx = 0;
    while (idx < ph.length - 1 && t >= ph[idx + 1].at) idx++;
    if (idx !== this._phaseIdx) {
      this._phaseIdx = idx;
      this.dispatchEvent(new CustomEvent('phasechange', { detail: { ...ph[idx], index: idx } }));
    }
    this.dispatchEvent(new CustomEvent('progress', { detail: { t, duration: D, rep: this._rep } }));
  }

  // Public API
  play() { if (this._info && this._t >= this._info.duration) this._t = 0; this._paused = false; this._last = performance.now(); this.dispatchEvent(new Event('playstate')); }
  pause() { this._paused = true; this.dispatchEvent(new Event('playstate')); }
  toggle() { this._paused ? this.play() : this.pause(); }
  seek(t) { if (this._info) this._t = Math.max(0, Math.min(this._info.duration, t)); }
  step(frames = 1) { this.pause(); this.seek(this._t + frames / 60); }
  get paused() { return this._paused; }
  get time() { return this._t; }
  get duration() { return this._info?.duration ?? 0; }
  get speed() { return this._speed; } set speed(v) { this._speed = +v; }
  get loop() { return this._loop; } set loop(v) { this._loop = !!v; }
  get view() { return this._yawTarget; } set view(v) { this._yawTarget = VIEWS[v] ?? +v; }
  get exercise() { return this._slug; } set exercise(v) { this.setAttribute('exercise', v); }
  get phases() { return this._info?.phases ?? []; }
}

if (!customElements.get('plyo-figure')) customElements.define('plyo-figure', PlyoFigure);
export { PlyoFigure, loadLibrary };
