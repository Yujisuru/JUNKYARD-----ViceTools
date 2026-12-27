// JUNKYARD - GPL-3.0-or-later. The 3D view: the lead and the fitted pieces, and the pieces' small pictures.
import * as THREE from './vendor/three/build/three.module.min.js';
import {OrbitControls} from './vendor/three/examples/jsm/controls/OrbitControls.js';
import {GLTFLoader} from './vendor/three/examples/jsm/loaders/GLTFLoader.js';
import {RoomEnvironment} from './vendor/three/examples/jsm/environments/RoomEnvironment.js';

const TUBE = {lucia: 0xc797fd, jason: 0x46ded6};

function lights(scene, renderer) {
  const gen = new THREE.PMREMGenerator(renderer);
  scene.environment = gen.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.75;
  gen.dispose();
  const key = new THREE.DirectionalLight(0xfff4ea, 1.9);
  key.position.set(1.4, 2.6, 3);
  const back = new THREE.DirectionalLight(0xbfb4ff, 0.9);
  back.position.set(-2, 2, -3);
  scene.add(key, back);
}

// Skin and clothes lie millimetres apart, and the game cuts away the skin that clothes cover. Here it is drawn as if it were
// a centimetre further away along the line of sight: it looks the same, and what is worn over it wins.
function behind(shader) {
  shader.vertexShader = shader.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n  mvPosition.xyz *= 1.0 + 0.01 / length(mvPosition.xyz); gl_Position = projectionMatrix * mvPosition;');
}

// what lies over the picture has its own room: the buttons at the top, the tools at the left, the line at the bottom. -> {t, l, w, h}: the free part
export function room(canvas) {
  const p = canvas.parentElement, r = p.getBoundingClientRect(), of = s => { const q = p.querySelector(s)?.getBoundingClientRect(); return q?.width && q.height ? q : null; };
  const over = of('.stage-tools'), side = of('.tools'), under = of('.tip');
  const t = over ? over.bottom - r.top + 6 : 12, l = side ? side.right - r.left : 0, b = under ? r.bottom - under.top + 2 : 12;
  return r.height - t - b < r.height * 0.45 || r.width - l < r.width * 0.45 ? {t: 0, l: 0, w: r.width, h: r.height} : {t, l, w: r.width - l, h: r.height - t - b};
}
export const watch = (canvas, f) => { const o = new ResizeObserver(f); o.observe(canvas.parentElement); for (const e of canvas.parentElement.querySelectorAll('.stage-tools, .tools, .tip')) o.observe(e); };
export function createViewer(canvas) {
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true});
  } catch { return null; }
  renderer.toneMapping = THREE.NeutralToneMapping;
  const scene = new THREE.Scene();
  lights(scene, renderer);
  const cam = new THREE.PerspectiveCamera(28, 1, 0.05, 30);
  const orbit = new OrbitControls(cam, canvas);
  orbit.enableDamping = true;
  orbit.minDistance = 0.45;
  orbit.maxDistance = 7;
  orbit.maxPolarAngle = Math.PI * 0.62;
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.44, 0.452, 96), new THREE.MeshBasicMaterial({color: TUBE.lucia, transparent: true, opacity: 0.85}));
  ring.rotation.x = -Math.PI / 2;
  const floor = new THREE.Mesh(new THREE.CircleGeometry(0.44, 96), new THREE.MeshBasicMaterial({color: 0x000000, transparent: true, opacity: 0.28}));
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.001;
  const people = new THREE.Group(), clothes = new THREE.Group();
  scene.add(ring, floor, people, clothes);
  const loader = new GLTFLoader();
  let dirty = true, foot = 0, size = 1.7, tween = null;
  orbit.addEventListener('change', () => { dirty = true; });

  function free(o) {
    o.traverse(m => {
      if (!m.isMesh) return;
      if (m.userData.own) m.material = m.userData.own;
      m.geometry.dispose();
      for (const x of [].concat(m.material)) { x.map?.dispose(); x.normalMap?.dispose(); x.roughnessMap?.dispose(); x.dispose(); }
    });
    o.removeFromParent();
  }
  let led = 'lucia';
  const tint = () => { ring.material.color.set(getComputedStyle(document.body).getPropertyValue('--ring').trim() || TUBE[led]); dirty = true; };
  addEventListener('look-changed', tint);
  const parse = data => new Promise((ok, no) => loader.parse(data, '', g => ok(g.scene), no));

  function resize() {
    const r = canvas.parentElement.getBoundingClientRect();
    if (!r.width || !r.height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.setSize(r.width, r.height, false);
    const {t, l, w, h} = room(canvas);                                          // the free part is what the person stands in
    cam.aspect = w / h;
    cam.setViewOffset(w, h, -l, -t, r.width, r.height);
    dirty = true;
  }
  watch(canvas, resize);

  const PART = {face: [0.86, 1.01], close: [0.885, 0.985], top: [0.52, 0.86], legs: [0.05, 0.56], shoes: [0, 0.13]};
  const partBox = (name, foot, size) => { const [a, b] = PART[name], w = size * (name === 'shoes' ? 0.13 : name === 'close' ? 0.05 : 0.09); return Object.assign(new THREE.Box3(new THREE.Vector3(-w, foot + size * a, -w), new THREE.Vector3(w, foot + size * b, w)), {least: name === 'close' ? 0.22 : 0.34}); };
  function aim(back, box, foot, size, aspect) {                                // where the camera stands, and what it looks at
    const c = new THREE.Vector3(0, foot + size * 0.5, 0);
    let h = size * 1.14, w = size * 0.5;
    if (box && !box.isEmpty()) {
      box.getCenter(c);
      const s = box.getSize(new THREE.Vector3());
      h = Math.max(s.y * 1.45, box.least || 0.34);
      w = Math.max(s.x, s.z) * 1.35;
    }
    const half = THREE.MathUtils.degToRad(cam.fov / 2);
    const d = Math.max(h / 2 / Math.tan(half), w / 2 / Math.tan(half) / Math.max(aspect, 0.2)) + 0.1;
    return {c, to: c.clone().add(new THREE.Vector3(back ? -0.16 : 0.16, 0.05, back ? -1 : 1).normalize().multiplyScalar(d))};
  }
  function look(back = false, box = null, now = false) {
    const {c, to} = aim(back, box, foot, size, cam.aspect);
    if (now || matchMedia('(prefers-reduced-motion: reduce)').matches) { cam.position.copy(to); orbit.target.copy(c); orbit.update(); dirty = true; tween = null; return; }
    tween = {t: 0, p0: cam.position.clone(), p1: to, c0: orbit.target.clone(), c1: c, r0: cam.position.distanceTo(orbit.target)};
  }

  let last = performance.now(), stopped = false;
  function frame(t) {
    if (stopped) return;
    requestAnimationFrame(frame);
    const dt = Math.min((t - last) / 1000, 0.1);
    last = t;
    if (tween) {
      tween.t = Math.min(1, tween.t + dt / 0.55);
      const k = 1 - (1 - tween.t) ** 3;
      orbit.target.lerpVectors(tween.c0, tween.c1, k);
      // round the body, not through it
      const a = tween.p0.clone().sub(tween.c0), b = tween.p1.clone().sub(tween.c1);
      const sa = new THREE.Spherical().setFromVector3(a), sb = new THREE.Spherical().setFromVector3(b);
      let turn = sb.theta - sa.theta;
      if (turn > Math.PI) turn -= 2 * Math.PI;
      if (turn < -Math.PI) turn += 2 * Math.PI;
      const s = new THREE.Spherical(sa.radius + (sb.radius - sa.radius) * k, sa.phi + (sb.phi - sa.phi) * k, sa.theta + turn * k);
      cam.position.setFromSpherical(s).add(orbit.target);
      dirty = true;
      if (tween.t >= 1) tween = null;
    }
    orbit.update();
    if (dirty && !document.hidden) { renderer.render(scene, cam); dirty = false; }
  }
  requestAnimationFrame(frame);

  // the pieces' pictures: a small renderer of its own
  let shot = null;
  async function photograph(data, front = false) {                             // a garment of the game, for its tile. front: as a shop shows it, larger
    const g = await parse(data), still = new THREE.Group(), v = new THREE.Vector3();
    g.updateMatrixWorld(true);
    g.traverse(m => {                                                          // as it stands, without its bones
      if (!m.isMesh) return;
      const geo = m.geometry.clone(), p = geo.attributes.position, n = geo.attributes.normal;
      if (m.isSkinnedMesh) for (let i = 0; i < p.count; i++) { m.getVertexPosition(i, v); p.setXYZ(i, v.x, v.y, v.z); }
      geo.applyMatrix4(m.matrixWorld);
      if (!n) geo.computeVertexNormals();
      geo.computeBoundingBox();
      still.add(new THREE.Mesh(geo, m.material));
    });
    const url = still.children.length ? picture(still, front ? 384 : 256, front) : '';
    const pics = new Set();
    for (const m of still.children) { m.geometry.dispose(); for (const x of [].concat(m.material)) for (const t of Object.values(x)) if (t?.isTexture) pics.add(t); }
    free(g);
    for (const t of pics) { t.dispose(); t.source?.data?.close?.(); }           // at once: thousands are taken in a row
    return url;
  }
  function darkroom() {
    if (shot) return;
    const r = new THREE.WebGLRenderer({antialias: true, alpha: true, preserveDrawingBuffer: true});
    r.toneMapping = THREE.NeutralToneMapping;
    const s = new THREE.Scene();
    lights(s, r);
    shot = {r, s, c: new THREE.PerspectiveCamera(24, 1, 0.01, 20), b: new THREE.PerspectiveCamera(28, 1, 0.05, 30)};
  }
  function evening(w, h) {                                                     // a sheet with the sky the pictures of people have
    const out = Object.assign(document.createElement('canvas'), {width: w, height: h}), x = out.getContext('2d'), sky = x.createLinearGradient(0, 0, 0, h);
    sky.addColorStop(0, '#1b1230'); sky.addColorStop(0.62, '#4a1d4f'); sky.addColorStop(1, '#8a2f56');
    x.fillStyle = sky;
    x.fillRect(0, 0, w, h);
    return [out, x];
  }
  function dressed(g, skin) {                                                  // a whole person's meshes, ready to be drawn
    g.traverse(o => { o.userData.part ??= o.parent?.userData.part; });
    g.traverse(m => {
      if (!m.isMesh) return;
      m.frustumCulled = false;
      for (const t of [m.material.map, m.material.normalMap]) if (t) t.anisotropy = 4;
      if (skin(m.userData.part)) m.material.onBeforeCompile = behind;
      if (m.material.transparent) { m.material.depthWrite = false; m.renderOrder = 2; }
    });
    return g;
  }
  function picture(group, side = 256, front = false) {
    darkroom();
    const copy = group.clone(), box = new THREE.Box3().setFromObject(copy);
    if (box.isEmpty()) return '';
    const c = box.getCenter(new THREE.Vector3()), e = box.getSize(new THREE.Vector3());
    if (shot.side !== side) { shot.side = side; shot.r.setSize(side, side); }
    const flat = e.y < Math.max(e.x, e.z) * 0.45 && e.z > 0.12;               // shoes, hats, chains: from a little above
    const dir = new THREE.Vector3(flat ? 0.55 : front ? 0.14 : 0.3, flat ? 0.5 : front ? 0.06 : 0.12, 1).normalize();
    copy.visible = true;
    shot.s.add(copy);
    shot.c.position.copy(c).add(dir.multiplyScalar(e.length() / 2 / Math.sin(THREE.MathUtils.degToRad(12)) * 0.96));
    shot.c.lookAt(c);
    shot.r.render(shot.s, shot.c);
    shot.s.remove(copy);
    return shot.r.domElement.toDataURL('image/webp', 0.9);
  }

  resize();
  const on = new Map();                                                      // key -> group
  const grey = new THREE.MeshStandardMaterial({color: 0x8d8898, roughness: 0.86, side: THREE.DoubleSide});
  grey.onBeforeCompile = behind;
  return {
    photograph,
    async body(data, who) {
      const g = await parse(data);
      while (people.children.length) free(people.children[0]);
      g.traverse(m => {
        if (!m.isMesh) return;
        m.material = new THREE.MeshStandardMaterial({color: 0x8d8898, roughness: 0.86, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 4});
      });
      people.add(g);
      const box = new THREE.Box3().setFromObject(g);
      foot = box.min.y;
      size = box.max.y - box.min.y;
      ring.position.y = foot;
      floor.position.y = foot - 0.001;
      led = who;
      tint();
      dirty = true;
    },
    lead(visible) { if (people.visible !== visible) { people.visible = visible; dirty = true; } },
    async put(key, data, skin = '') {                                          // skin: a character's own part, by its name; drawn a little behind what is worn over it
      const g = await parse(data);
      if (skin) g.traverse(m => { m.userData.part = skin; });
      if (skin) g.traverse(m => { if (m.isMesh) { m.material.roughness = 0.7; m.material.onBeforeCompile = behind; } });
      const old = on.get(key);
      g.traverse(m => { if (m.isMesh && m.material.transparent) { m.material.depthWrite = false; m.renderOrder = 2; } if (m.isMesh && m.material.map) m.material.map.anisotropy = 4; });
      if (old) { g.visible = old.visible; free(old); }
      clothes.add(g);
      on.set(key, g);
      dirty = true;
      return skin ? '' : picture(g);
    },
    // a whole person in one file, whose meshes say which part they are (extras.part): real(key, file, skin), then parts(key, shows)
    async real(key, data, skin) {
      const g = dressed(await parse(data), skin), old = on.get(key);
      if (old) free(old);
      clothes.add(g);
      on.set(key, g);
      dirty = true;
    },
    parts(key, shows) { on.get(key)?.traverse(m => { if (m.isMesh) m.visible = shows(m.userData.part); }); dirty = true; },
    portrait(key, part) {                                                     // one part's picture, for its tile: as it stands, without its bones
      const g = new THREE.Group(), v = new THREE.Vector3();
      on.get(key)?.updateMatrixWorld(true);
      on.get(key)?.traverse(m => {
        if (!m.isMesh || m.userData.part !== part) return;
        const geo = m.geometry.clone(), p = geo.attributes.position;
        for (let i = 0; i < p.count; i++) { m.getVertexPosition(i, v); p.setXYZ(i, v.x, v.y, v.z); }
        geo.computeBoundingBox();
        g.add(new THREE.Mesh(geo, m.material));
      });
      const url = g.children.length ? picture(g) : '';
      for (const m of g.children) m.geometry.dispose();
      return url;
    },
    // halves of the body with nothing on them stand as the mannequin does: bare(half) for 'T' (torso and arms) and 'B' (legs)
    mannequin(bare) {
      for (const g of on.values()) g.traverse(m => {
        const h = m.isMesh && /(^|_)(hand|feet)_/.exec(m.userData.part || '');
        if (!h) return;
        m.userData.own ??= m.material;
        const want = bare(h[2] === 'hand' ? 'T' : 'B') ? grey : m.userData.own;
        if (m.material !== want) { m.material = want; dirty = true; }
      });
    },
    has: key => on.has(key),
    snap(wanted, side = 512) {                                                // the chosen clothes by themselves, as a picture
      const g = new THREE.Group();
      for (const [k, x] of on) if (x.visible && k[0] === '[' && wanted(k)) g.add(x.clone());
      return g.children.length ? picture(g, side, true) : '';
    },
    stage(w = 900, h = 1200) {                                                // what the stage shows now, as a poster: the middle of its free part
      renderer.render(scene, cam);
      const c = renderer.domElement, r = c.parentElement.getBoundingClientRect(), k = c.width / r.width;
      const free = room(c), fw = free.w * k, fh = free.h * k, sh = Math.min(fh, fw * h / w), sw = sh * w / h;
      const [out, x] = evening(w, h);
      x.drawImage(c, free.l * k + (fw - sw) / 2, free.t * k + (fh - sh) / 2, sw, sh, 0, 0, w, h);
      dirty = true;
      return out.toDataURL('image/webp', 0.9);
    },
    async bust(data, hair, name = 'face', side = 384) {                       // a person's portrait, taken beside the stage: name: the part of the body it is about
      darkroom();
      const g = new THREE.Group();
      for (const x of [data, hair]) if (x) g.add(dressed(await parse(x), () => false));
      g.updateMatrixWorld(true);
      const all = new THREE.Box3().setFromObject(g.children[0]), foot = all.min.y, size = all.max.y - foot;
      const {c, to} = aim(false, PART[name] ? partBox(name, foot, size) : null, foot, size, 1);
      if (shot.side !== side) { shot.side = side; shot.r.setSize(side, side); }
      shot.b.position.copy(to);
      shot.b.lookAt(c);
      shot.s.add(g);
      shot.r.render(shot.s, shot.b);
      const [out, x] = evening(side, side);
      x.drawImage(shot.r.domElement, 0, 0, side, side);
      const pics = new Set();
      g.traverse(m => { if (m.isMesh) for (const y of [].concat(m.material)) for (const t of Object.values(y)) if (t?.isTexture) pics.add(t); });
      for (const p of [...g.children]) free(p);
      g.removeFromParent();
      for (const t of pics) { t.dispose(); t.source?.data?.close?.(); }         // at once: hundreds are taken in a row
      return out.toDataURL('image/webp', 0.9);
    },
    keep(keys) { for (const [k, g] of on) if (!keys.has(k)) { free(g); on.delete(k); } dirty = true; },
    show(visible) { for (const [k, g] of on) g.visible = visible(k); dirty = true; },
    // a part of the body, from the front ('back': all of it from behind); the way the camera stands is kept
    spot(name) {
      if (name === 'full' || name === 'back') { look(name === 'back'); return; }
      look(false, partBox(name, foot, size));
    },
    turn(way) {                                                                // an eighth of a turn round what is looked at
      const s = new THREE.Spherical().setFromVector3(cam.position.clone().sub(orbit.target));
      s.theta += way * Math.PI / 4;
      tween = {t: 0, p0: cam.position.clone(), p1: new THREE.Vector3().setFromSpherical(s).add(orbit.target), c0: orbit.target.clone(), c1: orbit.target.clone(), r0: s.radius};
    },
    look, focus(key, back) { const g = on.get(key); look(back, g ? new THREE.Box3().setFromObject(g) : null); },
  };
}
