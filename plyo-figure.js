// <plyo-figure> — a 3D athlete that performs plyometric drills.
// Drop-in web component. Requires three.js via an import map ("three" + "three/addons/").
//
//   <plyo-figure exercise="squat-jump" speed="1" view="three-quarter"></plyo-figure>
//
//   el.play() / el.pause() / el.toggle()
//   el.speed = 0.5          el.loop = false          el.view = 'side' | 'front' | 'three-quarter'
//   el.addEventListener('phasechange', e => e.detail)   // { phase, cue, index }
//   el.addEventListener('progress',    e => e.detail)   // { t, duration, rep }

import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

/* ------------------------------------------------------------------ *
 * Body dimensions (metres) — roughly a 1.78 m athlete
 * ------------------------------------------------------------------ */
const DIM = {
  thigh: 0.44, shin: 0.43, upperArm: 0.29, forearm: 0.26,
  torso: 0.50, hipHalf: 0.095, shoulderHalf: 0.175, shoulderDrop: 0.035,
  neck: 0.07, footFwdX: 0.13, ballZ: 0.12,
};

/* ------------------------------------------------------------------ *
 * Monotone cubic keyframe tracks — smooth, no overshoot.
 * key = [time, value, (optional) explicit tangent]
 * ------------------------------------------------------------------ */
function track(keys) {
  const n = keys.length, m = new Array(n);
  for (let i = 0; i < n; i++) {
    if (keys[i][2] !== undefined) { m[i] = keys[i][2]; continue; }
    if (i === 0 || i === n - 1) { m[i] = 0; continue; }
    const [t0, a] = keys[i - 1], [t1, b] = keys[i], [t2, c] = keys[i + 1];
    const d0 = (b - a) / (t1 - t0), d1 = (c - b) / (t2 - t1);
    if (d0 * d1 <= 0) { m[i] = 0; continue; }
    const mm = (c - a) / (t2 - t0);
    m[i] = Math.sign(mm) * Math.min(Math.abs(mm), 3 * Math.abs(d0), 3 * Math.abs(d1));
  }
  return (t) => {
    if (t <= keys[0][0]) return keys[0][1];
    if (t >= keys[n - 1][0]) return keys[n - 1][1];
    let i = 0;
    while (t > keys[i + 1][0]) i++;
    const [t0, p0] = keys[i], [t1, p1] = keys[i + 1], h = t1 - t0, s = (t - t0) / h;
    const s2 = s * s, s3 = s2 * s;
    return (2 * s3 - 3 * s2 + 1) * p0 + (s3 - 2 * s2 + s) * h * m[i] +
           (-2 * s3 + 3 * s2) * p1 + (s3 - s2) * h * m[i + 1];
  };
}

/* ------------------------------------------------------------------ *
 * Exercise library. Each exercise describes poses over time;
 * the rig solves legs with IK so feet stay planted on the ground.
 * ------------------------------------------------------------------ */
const G = 9.81;
function makeSquatJump() {
  // Timing (s). Flight time follows real ballistics for a ~35 cm jump.
  const tTake = 0.92, jumpH = 0.35;
  const v0 = Math.sqrt(2 * G * jumpH), flight = 2 * v0 / G;           // ≈ 0.53 s
  const tLand = tTake + flight, tPeak = tTake + flight / 2;
  const yTake = 1.04, yLand = 1.02;
  const ballistic = (dt) => yTake + v0 * dt - 0.5 * G * dt * dt;

  const pelvisY = track([
    [0, .93], [.15, .93], [.62, .60], [.80, .79],
    [tTake, yTake, v0],
    [tTake + flight * .25, ballistic(flight * .25)],
    [tPeak, ballistic(flight / 2), 0],
    [tTake + flight * .75, ballistic(flight * .75)],
    [tLand, yLand, -v0 * 0.9],
    [tLand + .21, .69], [tLand + .70, .93], [3.0, .93],
  ]);
  const pelvisZ = track([[0, 0], [.15, 0], [.62, -.13], [.80, -.07], [tTake, 0], [tLand, 0], [tLand + .21, -.10], [tLand + .70, 0], [3, 0]]);
  const lean = track([[0, .04], [.15, .04], [.62, .64], [.80, .42], [tTake, .08], [tPeak, .02], [tLand, .12], [tLand + .21, .52], [tLand + .70, .05], [3, .04]]);
  const footPitch = track([[0, 0], [.80, 0], [tTake, .80], [tTake + .12, .88], [tLand - .06, .62], [tLand, .52], [tLand + .11, 0], [3, 0]]);
  const arm = track([[0, .08], [.15, .08], [.62, -1.15], [.80, .95], [tTake, 2.4], [tPeak, 2.78], [tLand, 1.35], [tLand + .21, .75], [tLand + .70, .10], [3, .08]]);
  const elbow = track([[0, .15], [.62, .28], [.80, .55], [tTake, .25], [tPeak, .18], [tLand, .40], [tLand + .21, .95], [tLand + .70, .20], [3, .15]]);
  const tuck = (t) => (t > tTake && t < tLand) ? Math.sin(Math.PI * (t - tTake) / flight) : 0;

  return {
    name: 'Squat Jump',
    duration: 3.0,
    phases: [
      { phase: 'ready',  from: 0,          cue: 'Feet hip-width, chest tall' },
      { phase: 'load',   from: .15,        cue: 'Hips back, arms swing back' },
      { phase: 'drive',  from: .62,        cue: 'Arms drive up' },
      { phase: 'flight', from: tTake,      cue: 'Full extension, toes pointed' },
      { phase: 'land',   from: tLand,      cue: 'Soft knees on landing' },
      { phase: 'reset',  from: tLand + .3, cue: 'Stand tall, reset' },
    ],
    pose(t) {
      const py = pelvisY(t);
      const airborne = t > tTake && t < tLand;
      return {
        pelvis: new THREE.Vector3(0, py, pelvisZ(t)),
        lean: lean(t),
        footPitch: footPitch(t),
        toeY: airborne ? Math.max(0, py - yTake + 0.17 * tuck(t)) : 0,
        arm: arm(t), elbow: elbow(t),
        effort: smoothBump(t, .56, .70, tTake + .02),   // drives the muscle glow
      };
    },
  };
}
function smoothBump(t, a, b, c) {
  if (t <= a || t >= c) return 0;
  if (t < b) { const s = (t - a) / (b - a); return s * s * (3 - 2 * s); }
  const s = (t - b) / (c - b); return 1 - s * s * (3 - 2 * s);
}
const EXERCISES = { 'squat-jump': makeSquatJump };

/* ------------------------------------------------------------------ *
 * Geometry helpers
 * ------------------------------------------------------------------ */
// A smooth limb along +Y, length L, radius profile [[s, r], ...], rounded ends.
function limbGeometry(L, profile, seg = 40) {
  const r = (s) => {
    let i = 0;
    while (i < profile.length - 2 && s > profile[i + 1][0]) i++;
    const [s0, r0] = profile[i], [s1, r1] = profile[i + 1];
    const k = Math.min(1, Math.max(0, (s - s0) / (s1 - s0)));
    return r0 + (r1 - r0) * k * k * (3 - 2 * k);
  };
  const pts = [], r0 = r(0), r1 = r(1);
  for (let i = 0; i <= 10; i++) { const a = -Math.PI / 2 + (i / 10) * Math.PI / 2; pts.push(new THREE.Vector2(r0 * Math.cos(a) + 1e-4, r0 * Math.sin(a))); }
  for (let i = 1; i < 24; i++) { const s = i / 24; pts.push(new THREE.Vector2(r(s), s * L)); }
  for (let i = 0; i <= 10; i++) { const a = (i / 10) * Math.PI / 2; pts.push(new THREE.Vector2(r1 * Math.cos(a) + 1e-4, L + r1 * Math.sin(a))); }
  const g = new THREE.LatheGeometry(pts, seg);
  g.computeVertexNormals();
  return g;
}
const Y = new THREE.Vector3(0, 1, 0);
const _v = new THREE.Vector3(), _q = new THREE.Quaternion();
function placeSegment(mesh, a, b) {
  mesh.position.copy(a);
  _v.subVectors(b, a).normalize();
  mesh.quaternion.setFromUnitVectors(Y, _v);
}

/* ------------------------------------------------------------------ *
 * The rig
 * ------------------------------------------------------------------ */
class Athlete {
  constructor(palette) {
    this.group = new THREE.Group();
    const skin = new THREE.MeshPhysicalMaterial({ color: palette.body, roughness: .45, metalness: 0, clearcoat: .35, clearcoatRoughness: .55, sheen: .4, sheenColor: new THREE.Color(palette.accent), sheenRoughness: .6 });
    const kit = new THREE.MeshPhysicalMaterial({ color: palette.kit, roughness: .7, sheen: .6, sheenColor: new THREE.Color('#5a6450'), sheenRoughness: .5 });
    const shoe = new THREE.MeshPhysicalMaterial({ color: palette.accent, roughness: .35, clearcoat: .6, emissive: palette.accent, emissiveIntensity: .08 });
    const sole = new THREE.MeshStandardMaterial({ color: '#f4f6ef', roughness: .8 });
    this.muscle = new THREE.MeshPhysicalMaterial({ color: palette.body, roughness: .45, clearcoat: .35, clearcoatRoughness: .55, emissive: palette.accent, emissiveIntensity: 0 });
    this.mats = [skin, kit, shoe, sole, this.muscle];
    const add = (geo, mat) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; this.group.add(m); return m; };

    // Torso: elliptical cross-section (wide side to side, shallow front to back)
    const torsoG = limbGeometry(DIM.torso, [[0, .128], [.22, .116], [.5, .140], [.74, .166], [.88, .160], [1, .085]]);
    torsoG.scale(1.12, 1, .62);
    this.torso = add(torsoG, kit);                       // fitted training top
    this.pelvisMesh = add(new THREE.SphereGeometry(.152, 40, 24).scale(1, .72, .7), kit); // shorts
    this.neck = add(limbGeometry(DIM.neck + .04, [[0, .05], [1, .045]]), skin);
    const headG = new THREE.SphereGeometry(.094, 48, 32); headG.scale(1, 1.22, 1.12);
    this.head = add(headG, skin);

    this.side = [-1, 1].map((sgn) => ({
      sgn,
      thigh: add(limbGeometry(DIM.thigh, [[0, .084], [.3, .086], [.72, .064], [.92, .056], [1, .054]]), this.muscle),
      short: add(limbGeometry(.17, [[0, .099], [1, .093]]), kit),
      shin: add(limbGeometry(DIM.shin + .03, [[0, .054], [.1, .054], [.3, .058], [.72, .041], [1, .036]]), this.muscle),
      collar: add(limbGeometry(.07, [[0, .040], [.5, .046], [1, .05]]), shoe),
      upper: add(limbGeometry(DIM.upperArm + .03, [[0, .064], [.18, .062], [.45, .052], [.85, .042], [1, .040]]), skin),
      fore: add(limbGeometry(DIM.forearm, [[0, .040], [.25, .043], [.85, .030], [1, .028]]), skin),
      hand: add(limbGeometry(.07, [[0, .028], [.4, .032], [1, .022]]).scale(1, 1, .6), skin),
      foot: add(new THREE.CapsuleGeometry(.048, .17, 12, 32).rotateX(Math.PI / 2).scale(1, .9, 1).translate(0, .008, 0), shoe),
      soleM: add(new THREE.CapsuleGeometry(.048, .17, 8, 32).rotateX(Math.PI / 2).scale(1, .22, 1).translate(0, -.03, 0), sole),
    }));
  }

  apply(p) {
    const up = new THREE.Vector3(0, 1, 0);
    const dir = new THREE.Vector3(0, Math.cos(p.lean), Math.sin(p.lean));
    const P = p.pelvis;

    // Trunk
    this.torso.position.copy(P); this.torso.quaternion.setFromUnitVectors(Y, dir);
    const pelvisDir = new THREE.Vector3(0, Math.cos(p.lean * .8), Math.sin(p.lean * .8));
    this.pelvisMesh.position.copy(P).addScaledVector(pelvisDir, -.03);
    this.pelvisMesh.quaternion.setFromUnitVectors(Y, pelvisDir);
    const neckBase = P.clone().addScaledVector(dir, DIM.torso + .005);
    const hl = p.lean * .35, headDir = new THREE.Vector3(0, Math.cos(hl), Math.sin(hl));
    const headC = neckBase.clone().addScaledVector(headDir, DIM.neck + .1);
    placeSegment(this.neck, neckBase.clone().addScaledVector(dir, -.04), headC);
    this.head.position.copy(headC); this.head.quaternion.setFromUnitVectors(Y, headDir);

    this.muscle.emissiveIntensity = p.effort * .55;

    for (const s of this.side) {
      const x = s.sgn;
      // ---- Leg: foot pose → ankle target → two-bone IK ----
      const fwd = new THREE.Vector3(x * .13, 0, 1).normalize();          // slight toe-out
      const axis = new THREE.Vector3().crossVectors(up, fwd).normalize();
      const q = new THREE.Quaternion().setFromAxisAngle(axis, p.footPitch);
      const ball = new THREE.Vector3(x * DIM.footFwdX, p.toeY + .03, DIM.ballZ);
      const local = (f, u) => fwd.clone().multiplyScalar(f).addScaledVector(up, u).applyQuaternion(q);
      let ankle = ball.clone().add(local(-.175, .072));
      const hip = P.clone().add(new THREE.Vector3(x * DIM.hipHalf, 0, 0)).addScaledVector(dir, -.02);

      const reach = DIM.thigh + DIM.shin - 1e-3;
      const d = new THREE.Vector3().subVectors(ankle, hip);
      let dl = d.length();
      if (dl > reach) {                                      // fully extended: foot follows the leg
        const shift = d.clone().setLength(reach).add(hip).sub(ankle);
        ball.add(shift); ankle.add(shift); dl = reach;
      }
      const dn = d.normalize();
      const a = (DIM.thigh ** 2 + dl * dl - DIM.shin ** 2) / (2 * dl);
      const h = Math.sqrt(Math.max(0, DIM.thigh ** 2 - a * a));
      const pole = new THREE.Vector3(x * .2, 0, 1);         // knees track over toes
      const perp = pole.addScaledVector(dn, -pole.dot(dn)).normalize();
      const knee = hip.clone().addScaledVector(dn, a).addScaledVector(perp, h);

      placeSegment(s.thigh, hip, knee);
      placeSegment(s.short, hip, knee);
      const shinEnd = ankle.clone().addScaledVector(new THREE.Vector3().subVectors(ankle, knee).normalize(), .03);
      placeSegment(s.shin, knee, shinEnd);

      // Foot (shoe) — oriented on the foot frame
      const heel = ball.clone().add(local(-.215, .0));
      const center = ball.clone().add(local(-.06, .005));
      const f2 = fwd.clone().applyQuaternion(q), u2 = up.clone().applyQuaternion(q);
      const m = new THREE.Matrix4().makeBasis(axis, u2, f2);
      s.foot.position.copy(center); s.foot.quaternion.setFromRotationMatrix(m);
      s.soleM.position.copy(center); s.soleM.quaternion.copy(s.foot.quaternion);
      void heel;
      // ankle collar: shin flows into the shoe
      const collarBase = ball.clone().add(local(-.15, .035));
      placeSegment(s.collar, collarBase, ankle.clone().addScaledVector(new THREE.Vector3().subVectors(ankle, knee).normalize(), -.015));

      // ---- Arm: forward kinematics in the sagittal plane ----
      const sh = P.clone().addScaledVector(dir, DIM.torso - DIM.shoulderDrop).add(new THREE.Vector3(x * DIM.shoulderHalf, 0, 0));
      const abd = .12;
      const armVec = (ang) => new THREE.Vector3(x * Math.sin(abd), -Math.cos(ang), Math.sin(ang)).normalize();
      const elbowP = sh.clone().addScaledVector(armVec(p.arm), DIM.upperArm);
      const foreDir = armVec(p.arm + p.elbow);
      const wrist = elbowP.clone().addScaledVector(foreDir, DIM.forearm);
      // start the upper arm inside the torso so the deltoid reads as one form
      const armIn = sh.clone().addScaledVector(armVec(p.arm), -.03).add(new THREE.Vector3(-x * .01, 0, 0));
      placeSegment(s.upper, armIn, elbowP);
      placeSegment(s.fore, elbowP, wrist);
      s.hand.position.copy(wrist).addScaledVector(foreDir, .01);
      s.hand.quaternion.setFromUnitVectors(Y, foreDir);
    }
  }
  dispose() { this.group.traverse((o) => o.geometry && o.geometry.dispose()); this.mats.forEach((m) => m.dispose()); }
}

/* ------------------------------------------------------------------ *
 * Contact shadow texture
 * ------------------------------------------------------------------ */
function blobTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 128;
  const g = c.getContext('2d'), grd = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  grd.addColorStop(0, 'rgba(0,0,0,0.55)'); grd.addColorStop(.5, 'rgba(0,0,0,0.25)'); grd.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

const VIEWS = { 'three-quarter': .62, side: Math.PI / 2, front: 0 };

/* ------------------------------------------------------------------ *
 * The custom element
 * ------------------------------------------------------------------ */
class PlyoFigure extends HTMLElement {
  static get observedAttributes() { return ['speed', 'view', 'paused', 'exercise', 'accent']; }

  constructor() {
    super();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>:host{display:block;position:relative;min-height:240px;touch-action:pan-y;cursor:grab}
      :host(:active){cursor:grabbing} canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block}</style>`;
    this._t = 0; this._speed = 1; this._loop = true; this._paused = false; this._phaseIdx = -1; this._rep = 0;
    this._yaw = VIEWS['three-quarter']; this._yawTarget = this._yaw;
  }

  connectedCallback() {
    const accent = this.getAttribute('accent') || '#c8f560';
    this._speed = parseFloat(this.getAttribute('speed') || '1');
    this._paused = this.hasAttribute('paused');
    if (this.hasAttribute('view')) this._yaw = this._yawTarget = VIEWS[this.getAttribute('view')] ?? this._yaw;
    this._ex = (EXERCISES[this.getAttribute('exercise')] || makeSquatJump)();

    const r = this._renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    r.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    r.outputColorSpace = THREE.SRGBColorSpace;
    r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.0;
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
    this.shadowRoot.appendChild(r.domElement);

    const scene = this._scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(r);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), .04).texture;
    scene.environmentIntensity = .38;

    const key = new THREE.DirectionalLight('#fff6e8', 2.4);
    key.position.set(2.2, 4.5, 3.2); key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0004; key.shadow.normalBias = .02; key.shadow.radius = 6;
    Object.assign(key.shadow.camera, { left: -1.6, right: 1.6, top: 3, bottom: -.6, near: .5, far: 12 });
    scene.add(key);
    const rim = new THREE.DirectionalLight(accent, 5.5); rim.position.set(-3, 2.6, -3.2); scene.add(rim);
    const rim2 = new THREE.DirectionalLight('#dfe8ff', .9); rim2.position.set(3.5, 1.5, -2.5); scene.add(rim2);
    scene.add(new THREE.HemisphereLight('#f2f5ea', '#1a1d16', .35));

    const ground = new THREE.Mesh(new THREE.PlaneGeometry(8, 8), new THREE.ShadowMaterial({ opacity: .32 }));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
    this._blob = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: blobTexture(), transparent: true, depthWrite: false }));
    this._blob.rotation.x = -Math.PI / 2; this._blob.position.y = .002; scene.add(this._blob);
    // floor ring in accent colour
    const ring = new THREE.Mesh(new THREE.RingGeometry(.52, .535, 96), new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: .22 }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = .003; scene.add(ring);

    this._athlete = new Athlete({ body: '#e7e9e2', kit: '#2c3128', accent });
    scene.add(this._athlete.group);

    this._camera = new THREE.PerspectiveCamera(26, 1, .1, 50);

    // Drag to orbit
    let dragX = null, startYaw = 0;
    this.addEventListener('pointerdown', (e) => { dragX = e.clientX; startYaw = this._yawTarget; this.setPointerCapture(e.pointerId); });
    this.addEventListener('pointermove', (e) => { if (dragX !== null) this._yawTarget = startYaw - (e.clientX - dragX) * .01; });
    const end = () => { dragX = null; };
    this.addEventListener('pointerup', end); this.addEventListener('pointercancel', end);

    this._ro = new ResizeObserver(() => this._resize()); this._ro.observe(this);
    this._visible = true;
    this._io = new IntersectionObserver(([en]) => { this._visible = en.isIntersecting; }); this._io.observe(this);
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches && !this.hasAttribute('speed')) this._speed = .5;

    this._resize();
    this._last = performance.now();
    const loop = (now) => {
      this._raf = requestAnimationFrame(loop);
      const dt = Math.min(.05, (now - this._last) / 1000); this._last = now;
      if (!this._visible) return;
      if (!this._paused) this._advance(dt * this._speed);
      this._render(dt);
    };
    this._raf = requestAnimationFrame(loop);
  }

  disconnectedCallback() {
    cancelAnimationFrame(this._raf); this._ro?.disconnect(); this._io?.disconnect();
    this._athlete?.dispose(); this._renderer?.dispose(); this._renderer?.domElement.remove();
  }

  attributeChangedCallback(name, _, v) {
    if (!this._renderer) return;
    if (name === 'speed') this._speed = parseFloat(v || '1');
    if (name === 'paused') this._paused = v !== null;
    if (name === 'view') this._yawTarget = VIEWS[v] ?? this._yawTarget;
  }

  _advance(dt) {
    const D = this._ex.duration;
    this._t += dt;
    if (this._t >= D) {
      if (this._loop) { this._t -= D; this._rep++; } else { this._t = D - 1e-4; this.pause(); }
    }
  }

  _resize() {
    const w = this.clientWidth, h = this.clientHeight || 1;
    this._renderer.setSize(w, h, false);
    this._camera.aspect = w / h; this._camera.updateProjectionMatrix();
  }

  _render(dt) {
    const t = this._t, pose = this._ex.pose(t);
    this._athlete.apply(pose);

    const lift = pose.toeY;
    const s = 1.05 + lift * .9;
    this._blob.scale.set(s, s * .8, 1); this._blob.material.opacity = 1 / (1 + lift * 4);

    // Camera framing: fit ~2.6 m of height (arms overhead at the top of the jump)
    this._yaw += (this._yawTarget - this._yaw) * Math.min(1, dt * 6);
    const cam = this._camera, aspect = cam.aspect;
    const halfH = 1.42, halfW = .68;
    const vf = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
    const dist = Math.max(halfH / vf, halfW / (vf * aspect)) + .15;
    const tgt = new THREE.Vector3(0, 1.16, 0);
    cam.position.set(Math.sin(this._yaw) * dist, tgt.y + .25, Math.cos(this._yaw) * dist);
    cam.lookAt(tgt);
    this._renderer.render(this._scene, cam);

    // Events
    const ph = this._ex.phases; let idx = 0;
    while (idx < ph.length - 1 && t >= ph[idx + 1].from) idx++;
    if (idx !== this._phaseIdx) {
      this._phaseIdx = idx;
      this.dispatchEvent(new CustomEvent('phasechange', { detail: { ...ph[idx], index: idx } }));
    }
    this.dispatchEvent(new CustomEvent('progress', { detail: { t, duration: this._ex.duration, rep: this._rep } }));
  }

  // Public API
  play() { this._paused = false; this._last = performance.now(); this.dispatchEvent(new Event('playstate')); }
  pause() { this._paused = true; this.dispatchEvent(new Event('playstate')); }
  toggle() { this._paused ? this.play() : this.pause(); }
  seek(t) { this._t = Math.max(0, Math.min(this._ex.duration, t)); }
  get paused() { return this._paused; }
  get speed() { return this._speed; } set speed(v) { this._speed = +v; }
  get loop() { return this._loop; } set loop(v) { this._loop = !!v; }
  get view() { return this._yawTarget; } set view(v) { this._yawTarget = VIEWS[v] ?? +v; }
  get phases() { return this._ex.phases; }
}

if (!customElements.get('plyo-figure')) customElements.define('plyo-figure', PlyoFigure);
export { PlyoFigure, EXERCISES };
