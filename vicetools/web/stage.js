// ViceTools - GPL-3.0-or-later. The 3D stage: the lead and the piece, and the tools that shape, cut and paint it.
import {room, watch} from './viewer.js';
import * as THREE from './vendor/three/build/three.module.min.js';
import {OrbitControls} from './vendor/three/examples/jsm/controls/OrbitControls.js';
import {GLTFLoader} from './vendor/three/examples/jsm/loaders/GLTFLoader.js';
import {RoomEnvironment} from './vendor/three/examples/jsm/environments/RoomEnvironment.js';

const V = (...a) => new THREE.Vector3(...a);

function lights(scene, renderer) {
  const gen = new THREE.PMREMGenerator(renderer);
  scene.environment = gen.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = 0.75;
  gen.dispose();
  const key = new THREE.DirectionalLight(0xfff4ea, 1.9), back = new THREE.DirectionalLight(0xbfe8ff, 0.9);
  key.position.set(1.4, 2.6, 3);
  back.position.set(-2, 2, -3);
  scene.add(key, back);
}
// skin under cloth is drawn as if it were a little farther off, so that cloth lying on it doesn't flicker
const behind = far => shader => { shader.vertexShader = shader.vertexShader.replace('#include <project_vertex>', `#include <project_vertex>\n  mvPosition.xyz *= 1.0 + ${far} / length(mvPosition.xyz); gl_Position = projectionMatrix * mvPosition;`); };

// A part's dye and brightness, worked out on the graphics card as the app works them out for the game (outfits.dyed).
function dyeing(u) {
  return shader => {
    Object.assign(shader.uniforms, u);
    shader.fragmentShader = shader.fragmentShader.replace('#include <common>', `#include <common>
      uniform vec3 uDye; uniform float uAmount, uTop, uLight;`).replace('#include <map_fragment>', `#include <map_fragment>
      vec3 seen = pow(max(diffuseColor.rgb, 0.0), vec3(1.0 / 2.2));
      if (uAmount > 0.0) seen = mix(seen, clamp(dot(seen, vec3(0.301, 0.586, 0.113)) / uTop, 0.0, 1.25) * uDye, uAmount);
      if (uLight != 0.0) seen = pow(clamp(seen, 0.0, 1.0), vec3(exp2(-1.6 * uLight)));
      diffuseColor.rgb = pow(clamp(seen, 0.0, 1.0), vec3(2.2));`);
  };
}

export function createStage(canvas, on) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true, preserveDrawingBuffer: false}); } catch { return null; }
  renderer.toneMapping = THREE.NeutralToneMapping;
  const scene = new THREE.Scene();
  lights(scene, renderer);
  const cam = new THREE.PerspectiveCamera(28, 1, 0.03, 30), orbit = new OrbitControls(cam, canvas);
  Object.assign(orbit, {enableDamping: true, minDistance: 0.18, maxDistance: 7, zoomToCursor: true});
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.44, 0.452, 96), new THREE.MeshBasicMaterial({color: 0x46ded6, transparent: true, opacity: 0.7}));
  ring.rotation.x = -Math.PI / 2;
  const cursor = new THREE.Mesh(new THREE.RingGeometry(0.94, 1, 64), new THREE.MeshBasicMaterial({color: 0xffffff, transparent: true, opacity: 0.9, depthTest: false, side: THREE.DoubleSide}));
  const twin = cursor.clone();
  cursor.renderOrder = twin.renderOrder = 9;
  cursor.visible = twin.visible = false;
  scene.add(ring, cursor, twin);
  let dirty = true, foot = -1, size = 1.75, tween = null, stopped = false;
  orbit.addEventListener('change', () => { dirty = true; });

  function resize() {
    const r = canvas.parentElement.getBoundingClientRect();
    if (!r.width || !r.height) return;
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
    renderer.setSize(r.width, r.height, false);
    const {t, l, w, h} = room(canvas);
    cam.aspect = w / h;
    cam.setViewOffset(w, h, -l, -t, r.width, r.height);
    dirty = true;
  }
  watch(canvas, resize);

  // ---- the lead
  const skin = new THREE.MeshStandardMaterial({color: 0x8d8898, roughness: 0.86, side: THREE.DoubleSide});
  skin.onBeforeCompile = behind('0.004');
  const map = new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.9, side: THREE.DoubleSide});
  let lead = null, region = null, chosen = null, leadShows = true;
  function setBody(buf) {
    const d = new DataView(buf), n = d.getUint32(4, true), m = d.getUint32(8, true), flags = d.getUint32(12, true);
    const p = new Float32Array(buf.slice(16, 16 + n * 12)), f = new Uint32Array(buf.slice(16 + n * 12, 16 + n * 12 + m * 12));
    region = flags & 1 ? new Uint32Array(buf.slice(16 + n * 12 + m * 12, 16 + n * 12 + m * 12 + n * 4)) : null;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(p, 3));
    g.setIndex(new THREE.BufferAttribute(f, 1));
    g.computeVertexNormals();
    if (lead) { lead.geometry.dispose(); lead.removeFromParent(); }
    lead = new THREE.Mesh(g, skin);
    lead.userData.lead = true;
    seen();
    scene.add(lead);
    g.computeBoundingBox();
    foot = g.boundingBox.min.y;
    size = g.boundingBox.max.y - foot;
    ring.position.y = foot;
    if (chosen) paintRegions();
    dirty = true;
    return {real: !!(flags & 2), regions: !!region};
  }
  const bump1 = r => { const x = Math.sin(r * 12.9898) * 43758.5453; return x - Math.floor(x); };
  function paintRegions() {                                                    // the skin as a map of the regions a garment can hide
    const n = region.length, c = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const r = region[i], layer = r >> 8, b = r & 255, off = layer < 2 && b && chosen[layer].has(b), t = 0.13 * (bump1(r) - 0.5);
      const col = !b || layer > 1 ? [0.16, 0.16, 0.19] : off ? [0.86 + t, 0.17 + t, 0.22 + t] : [0.40 + t, 0.46 + t, 0.50 + t];
      c.set(col, i * 3);
    }
    lead.geometry.setAttribute('color', new THREE.BufferAttribute(c, 3));
    dirty = true;
  }
  function regions(hidden) {                                                   // {0: Set, 1: Set} to choose from, or null for the plain lead
    chosen = hidden && region ? hidden : null;
    if (lead) { lead.material = chosen ? map : skin; if (chosen) paintRegions(); }
    seen();
    for (const p of parts.values()) p.mesh.material.opacity = chosen ? 0.16 : 1, p.mesh.material.transparent = !!chosen, p.mesh.material.depthWrite = !chosen, p.mesh.material.needsUpdate = true;
    dirty = true;
  }

  // ---- someone from the game in the lead's place: their skin, face, hair and own clothes, each part a file or a mesh of one
  const folk = new Map(), crowd = new THREE.Group();
  scene.add(crowd);
  let posed = false;
  function seen() {                                                            // the plain lead, or the person: never both
    const person = folk.size > 0 && !posed && !chosen;
    crowd.visible = person && leadShows;
    if (lead) lead.visible = !!chosen || leadShows && !person;
    dirty = true;
  }
  function free(g) {
    g.traverse(m => { if (!m.isMesh) return; m.geometry.dispose(); for (const x of [].concat(m.userData.own || m.material)) { x.map?.dispose(); x.normalMap?.dispose(); x.roughnessMap?.dispose(); x.dispose(); } });
    g.removeFromParent();
  }
  async function person(key, data, isSkin) {
    const g = await new Promise((ok, no) => new GLTFLoader().parse(data, '', x => ok(x.scene), no));
    g.traverse(o => { o.userData.part ??= o.parent?.userData.part; });
    g.traverse(m => {
      if (!m.isMesh) return;
      m.frustumCulled = false;
      if (m.material.map) m.material.map.anisotropy = 4;
      if (isSkin(m.userData.part)) m.material.onBeforeCompile = behind('0.01');
      if (m.material.transparent) { m.material.depthWrite = false; m.renderOrder = 2; }
    });
    if (folk.has(key)) free(folk.get(key));
    folk.set(key, g);
    crowd.add(g);
    seen();
  }

  // ---- the parts
  const parts = new Map();
  let plain = false, wire = false;
  function normals(p) {
    const {pos, idx, weld, places} = p, acc = new Float32Array(places * 3), n = p.nrm;
    for (let i = 0; i < idx.length; i += 3) {
      const a = idx[i] * 3, b = idx[i + 1] * 3, c = idx[i + 2] * 3;
      const ux = pos[b] - pos[a], uy = pos[b + 1] - pos[a + 1], uz = pos[b + 2] - pos[a + 2], vx = pos[c] - pos[a], vy = pos[c + 1] - pos[a + 1], vz = pos[c + 2] - pos[a + 2];
      const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;
      for (const v of [idx[i], idx[i + 1], idx[i + 2]]) { const w = weld[v] * 3; acc[w] += x; acc[w + 1] += y; acc[w + 2] += z; }
    }
    for (let i = 0; i < weld.length; i++) {
      const w = weld[i] * 3, l = Math.hypot(acc[w], acc[w + 1], acc[w + 2]) || 1;
      n[i * 3] = acc[w] / l; n[i * 3 + 1] = acc[w + 1] / l; n[i * 3 + 2] = acc[w + 2] / l;
    }
  }
  function setPart(id, buf) {
    const d = new DataView(buf), n = d.getUint32(4, true), m = d.getUint32(8, true);
    let at = 16;
    const take = (T, k) => { const a = new T(buf.slice(at, at + k * 4)); at += k * 4; return a; };
    const pos = take(Float32Array, n * 3), uv = take(Float32Array, n * 2), idx = take(Uint32Array, m * 3), weld = take(Uint32Array, n);
    const old = parts.get(id), p = old || {id, canvas: document.createElement('canvas')};
    let places = 0;
    for (const w of weld) if (w >= places) places = w + 1;
    Object.assign(p, {pos, uv, idx, weld, places, nrm: new Float32Array(n * 3), near: null, tris: null, gone: null});
    normals(p);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('normal', new THREE.BufferAttribute(p.nrm, 3));
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    if (old) { old.mesh.geometry.dispose(); old.mesh.geometry = g; old.heat = null; dress(old); } else {
      p.uniforms = {uDye: {value: V(1, 1, 1)}, uAmount: {value: 0}, uTop: {value: 1}, uLight: {value: 0}};
      p.canvas.width = p.canvas.height = 4;
      p.tex = texture(p.canvas, true);
      const mat = new THREE.MeshStandardMaterial({map: p.tex, roughness: 0.88, side: THREE.DoubleSide});
      mat.onBeforeCompile = dyeing(p.uniforms);
      p.own = mat;
      p.mesh = new THREE.Mesh(g, mat);
      p.mesh.userData.part = id;
      p.mesh.frustumCulled = false;
      scene.add(p.mesh);
      parts.set(id, p);
    }
    if (wire) wires(p);
    dirty = true;
    return p;
  }
  function texture(source, colour) {
    const t = new THREE.CanvasTexture(source);
    t.flipY = false;
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.anisotropy = 4;
    if (colour) t.colorSpace = THREE.SRGBColorSpace;
    return t;
  }
  function picture(id, img) {                                                  // the part's picture: drawn on its canvas, which the brushes paint on
    const p = parts.get(id);
    if (!p) return;
    const again = p.canvas.width !== img.width || p.canvas.height !== img.height;
    p.canvas.width = img.width;
    p.canvas.height = img.height;
    p.ctx = p.canvas.getContext('2d', {willReadFrequently: true});
    p.ctx.drawImage(img, 0, 0);
    if (again) { p.tex.dispose(); p.own.map = p.tex = texture(p.canvas, true); }
    p.tex.needsUpdate = true;
    p.top = null;
    dirty = true;
  }
  function relief(id, img, strength) {
    const p = parts.get(id);
    if (!p) return;
    if (img !== undefined) { p.bump?.dispose(); p.bump = img ? texture(img, false) : null; p.own.normalMap = p.bump; p.own.needsUpdate = true; }
    p.own.normalScale.set(strength, -strength);
    dirty = true;
  }
  function brightest(p) {                                                      // as outfits.dyed: the cloth's bright parts take the dye as it is
    const w = p.canvas.width, h = p.canvas.height, d = p.ctx.getImageData(0, 0, w, h).data, step = Math.max(1, w >> 7), count = new Uint32Array(256);
    let n = 0;
    for (let y = 0; y < h; y += step) for (let x = 0; x < w; x += step) { const i = (y * w + x) * 4; if (d[i + 3] > 40) { count[(d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8]++; n++; } }
    let k = 0, v = 0;
    for (; v < 255 && k < n * 0.85; v++) k += count[v];
    return Math.max(v - 1, 70);
  }
  function look(id, l) {
    const p = parts.get(id);
    if (!p?.ctx) return;
    p.look = l;
    if (l.dye) {
      p.top ??= brightest(p);
      p.uniforms.uTop.value = p.top / 255;
      p.uniforms.uDye.value.set(...[1, 3, 5].map(i => parseInt(l.dye.slice(i, i + 2), 16) / 255));
    }
    p.uniforms.uAmount.value = l.dye ? l.amount : 0;
    p.uniforms.uLight.value = l.light;
    p.own.side = l.inside ? THREE.DoubleSide : THREE.FrontSide;
    p.own.alphaTest = l.holes ? 0.5 : 0;
    p.own.normalScale.set(l.bump, -l.bump);
    p.own.needsUpdate = true;
    dirty = true;
  }
  const clay = new THREE.MeshStandardMaterial({color: 0xb9b4c4, roughness: 0.72, side: THREE.DoubleSide}), hot = new THREE.MeshBasicMaterial({vertexColors: true, side: THREE.DoubleSide});
  function dress(p) { p.mesh.material = p.heat ? hot : plain ? clay : p.own; dirty = true; }
  function heat(id, values, two) {                                              // one number a point, 0..1 (two: -1..1, two sides), or null
    const p = parts.get(id);
    if (!p) return;
    p.heat = values;
    if (values) {
      const c = new Float32Array(values.length * 3);
      for (let i = 0; i < values.length; i++) {
        const v = values[i];
        c.set(two ? (v >= 0 ? [0.12, 0.62, 0.60] : [0.86, 0.20, 0.30]) : [Math.min(1, v * 2.2) ** 2, 0.08 + 0.75 * Math.sin(Math.min(v, 1) * Math.PI) ** 1.5 + 0.55 * Math.max(0, v - 0.7), 0.30 * (1 - v)], i * 3);
      }
      p.mesh.geometry.setAttribute('color', new THREE.BufferAttribute(c, 3));
    }
    dress(p);
  }
  function wires(p) {
    p.lines?.geometry.dispose();
    p.lines?.removeFromParent();
    p.lines = null;
    if (!wire) return;
    p.lines = new THREE.LineSegments(new THREE.WireframeGeometry(p.mesh.geometry), new THREE.LineBasicMaterial({color: 0x46ded6, transparent: true, opacity: 0.35}));
    p.lines.material.onBeforeCompile = behind('-0.001');
    p.mesh.add(p.lines);
  }

  // ---- looking
  function goTo(back = false, target = null, now = false) {
    const c = V(0, foot + size * 0.5, 0);
    let h = size * 1.12, w = size * 0.5;
    if (target && !target.isEmpty()) {
      target.getCenter(c);
      const s = target.getSize(V());
      h = Math.max(s.y * 1.35, 0.3);
      w = Math.max(s.x, s.z) * 1.25;
    }
    const half = THREE.MathUtils.degToRad(cam.fov / 2), dist = Math.max(h / 2 / Math.tan(half), w / 2 / Math.tan(half) / Math.max(cam.aspect, 0.2)) + 0.1;
    const to = c.clone().add(V(back ? -0.2 : 0.2, 0.06, back ? -1 : 1).normalize().multiplyScalar(dist));
    if (now || matchMedia('(prefers-reduced-motion: reduce)').matches) { cam.position.copy(to); orbit.target.copy(c); orbit.update(); dirty = true; tween = null; return; }
    tween = {t: 0, p0: cam.position.clone(), p1: to, c0: orbit.target.clone(), c1: c};
  }
  function whole() {
    const b = new THREE.Box3();
    for (const p of parts.values()) if (p.mesh.visible) { p.mesh.geometry.computeBoundingBox(); b.union(p.mesh.geometry.boundingBox); }
    return b;
  }

  // ---- tools
  let tool = 'look', opt = {radius: 0.05, strength: 0.5, colour: '#ffffff', soft: 0.5, mirror: true, stamp: null, turn: 0}, stroke = null, part = null;
  const ray = new THREE.Raycaster(), at2 = new THREE.Vector2();
  const aim = e => { const r = canvas.getBoundingClientRect(); at2.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1); ray.setFromCamera(at2, cam); return ray; };
  const paints = () => tool === 'paint' || tool === 'stamp' || tool === 'pick' || tool === 'fill';
  function hitPart(e, any = false) {
    const rows = aim(e).intersectObjects([...parts.values()].filter(p => p.mesh.visible && (any || !part || p.id === part)).map(p => p.mesh), false);
    return rows.find(h => (h.object.material.side === THREE.DoubleSide || h.face.normal.dot(ray.ray.direction) < 0) && !(parts.get(h.object.userData.part).gone?.[h.faceIndex]));
  }
  function basis(n) {                                                          // across and up on the cloth, as one looks at it
    const up = Math.abs(n.y) > 0.92 ? V(0, 0, n.y > 0 ? -1 : 1) : V(0, 1, 0), x = V().crossVectors(up, n).normalize();
    return [x, V().crossVectors(n, x).normalize()];
  }
  const outward = (h, dir) => { const n = h.normal ? h.normal.clone() : h.face.normal.clone(); if (n.dot(dir) > 0) n.negate(); return n; };
  function showCursor(h) {
    const on2 = h && !['look', 'line', 'region', 'fill', 'pick'].includes(tool);
    cursor.visible = !!on2;
    twin.visible = !!on2 && opt.mirror && tool !== 'stamp';
    if (on2) {
      const n = outward(h, ray.ray.direction), r = opt.radius;
      cursor.position.copy(h.point);
      cursor.quaternion.setFromUnitVectors(V(0, 0, 1), n);
      cursor.scale.setScalar(r);
      twin.position.set(-h.point.x, h.point.y, h.point.z);
      twin.quaternion.setFromUnitVectors(V(0, 0, 1), V(-n.x, n.y, n.z));
      twin.scale.setScalar(r);
    }
    dirty = true;
  }

  // neighbours of each place, for smoothing
  function neighbours(p) {
    if (p.near) return p.near;
    const sets = Array.from({length: p.places}, () => new Set());
    for (let i = 0; i < p.idx.length; i += 3) {
      const a = p.weld[p.idx[i]], b = p.weld[p.idx[i + 1]], c = p.weld[p.idx[i + 2]];
      if (a !== b) { sets[a].add(b); sets[b].add(a); } if (b !== c) { sets[b].add(c); sets[c].add(b); } if (a !== c) { sets[a].add(c); sets[c].add(a); }
    }
    const first = new Int32Array(p.places).fill(-1), all = Array.from({length: p.places}, () => []);
    for (let i = 0; i < p.weld.length; i++) { if (first[p.weld[i]] < 0) first[p.weld[i]] = i; all[p.weld[i]].push(i); }
    return (p.near = {sets: sets.map(s => [...s]), first, all});
  }
  const soft = t => { const k = Math.max(0, 1 - t * t); return k * k; };
  function under(p, c, n) {                                                    // the places under the brush: [place, how much]
    const {first} = neighbours(p), out = [], r2 = opt.radius * opt.radius, {pos, nrm} = p;
    for (let w = 0; w < p.places; w++) {
      const i = first[w] * 3;
      if (i < 0) continue;
      const dx = pos[i] - c.x, dy = pos[i + 1] - c.y, dz = pos[i + 2] - c.z, d2 = dx * dx + dy * dy + dz * dz;
      if (d2 < r2 && nrm[i] * n.x + nrm[i + 1] * n.y + nrm[i + 2] * n.z > -0.25) out.push([w, soft(Math.sqrt(d2 / r2))]);
    }
    return out;
  }
  const move = (p, w, x, y, z) => { for (const i of p.near.all[w]) { p.pos[i * 3] += x; p.pos[i * 3 + 1] += y; p.pos[i * 3 + 2] += z; } };
  function shaped(p) {
    normals(p);
    p.mesh.geometry.attributes.position.needsUpdate = true;
    p.mesh.geometry.attributes.normal.needsUpdate = true;
    p.mesh.geometry.boundingSphere = null;
    p.mesh.geometry.boundingBox = null;
    if (wire) wires(p);
    dirty = true;
  }
  function push(p, c, n, way) {
    for (const [w, k] of under(p, c, n)) move(p, w, n.x * k * way, n.y * k * way, n.z * k * way);
  }
  function smooth(p, c, n) {
    const {sets, first} = neighbours(p), todo = [];
    for (const [w, k] of under(p, c, n)) {
      const s = sets[w], i = first[w] * 3;
      if (s.length < 3) continue;
      let x = 0, y = 0, z = 0;
      for (const o of s) { const j = first[o] * 3; x += p.pos[j]; y += p.pos[j + 1]; z += p.pos[j + 2]; }
      const f = k * opt.strength * 0.9;
      todo.push([w, (x / s.length - p.pos[i]) * f, (y / s.length - p.pos[i + 1]) * f, (z / s.length - p.pos[i + 2]) * f]);
    }
    for (const t of todo) move(p, ...t);
  }

  // which way the cloth faces under the whole brush, not just at the one point
  function facing(p, c, n, r) {
    const out = V(), r2 = r * r, {pos, nrm} = p;
    for (let i = 0; i < pos.length; i += 3) {
      if ((pos[i] - c.x) ** 2 + (pos[i + 1] - c.y) ** 2 + (pos[i + 2] - c.z) ** 2 > r2) continue;
      const k = nrm[i] * n.x + nrm[i + 1] * n.y + nrm[i + 2] * n.z;
      if (k > 0.1) { out.x += nrm[i]; out.y += nrm[i + 1]; out.z += nrm[i + 2]; }
    }
    return out.lengthSq() > 1e-6 ? out.normalize() : n;
  }

  // painting: each triangle under the brush gets its share, through its own place on the picture, so seams don't show
  function onCloth(p, c, n, r, draw, turn = 0) {
    const [x0, y0] = basis(n), cs = Math.cos(turn), sn = Math.sin(turn);
    const x = V().addScaledVector(x0, cs).addScaledVector(y0, sn), y = V().addScaledVector(y0, cs).addScaledVector(x0, -sn);
    const {pos, idx, uv, ctx} = p, W = p.canvas.width, H = p.canvas.height, reach = r * 1.5;
    if (!ctx) return;
    for (let t = 0; t < idx.length; t += 3) {
      if (p.gone?.[t / 3]) continue;
      const q = [];
      let far = true, fn = 0;
      for (let k = 0; k < 3; k++) {
        const i = idx[t + k], dx = pos[i * 3] - c.x, dy = pos[i * 3 + 1] - c.y, dz = pos[i * 3 + 2] - c.z;
        const px = dx * x.x + dy * x.y + dz * x.z, py = dx * y.x + dy * y.y + dz * y.z, pz = dx * n.x + dy * n.y + dz * n.z;
        q.push([px, py, uv[i * 2] * W, uv[i * 2 + 1] * H]);
        if (Math.abs(px) < reach && Math.abs(py) < reach && Math.abs(pz) < r) far = false;
        fn += p.nrm[i * 3] * n.x + p.nrm[i * 3 + 1] * n.y + p.nrm[i * 3 + 2] * n.z;
      }
      if (far || fn < 0.5) continue;
      const [a, b, d] = q;
      if (Math.max(a[0], b[0], d[0]) < -r || Math.min(a[0], b[0], d[0]) > r || Math.max(a[1], b[1], d[1]) < -r || Math.min(a[1], b[1], d[1]) > r) continue;
      const det = (b[0] - a[0]) * (d[1] - a[1]) - (d[0] - a[0]) * (b[1] - a[1]);
      const area = Math.abs((b[2] - a[2]) * (d[3] - a[3]) - (d[2] - a[2]) * (b[3] - a[3]));
      if (Math.abs(det) < 1e-12 || area < 1e-3) continue;
      const m = k => [((b[k] - a[k]) * (d[1] - a[1]) - (d[k] - a[k]) * (b[1] - a[1])) / det, ((d[k] - a[k]) * (b[0] - a[0]) - (b[k] - a[k]) * (d[0] - a[0])) / det];
      const [ux, uy] = m(2), [vx, vy] = m(3);
      ctx.save();
      // the triangle on the picture, a hair larger, so that neighbours meet
      const mx = (a[2] + b[2] + d[2]) / 3, my = (a[3] + b[3] + d[3]) / 3;
      ctx.beginPath();
      for (const v of q) { const l = Math.hypot(v[2] - mx, v[3] - my) || 1, g = 1 + 1.1 / l; ctx.lineTo(mx + (v[2] - mx) * g, my + (v[3] - my) * g); }
      ctx.closePath();
      ctx.clip();
      ctx.transform(ux, vx, uy, vy, a[2] - ux * a[0] - uy * a[1], a[3] - vx * a[0] - vy * a[1]);
      draw(ctx);
      ctx.restore();
    }
    p.tex.needsUpdate = true;
    dirty = true;
  }
  const rgba = (c, a) => `rgba(${[1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)).join(',')},${a})`;
  function dab(p, c, n) {
    n = facing(p, c, n, opt.radius * 0.8);
    const r = opt.radius, g = p.ctx.createRadialGradient(0, 0, 0, 0, 0, r), hard = 1 - opt.soft * 0.98, a = opt.strength;
    g.addColorStop(0, rgba(opt.colour, a));
    g.addColorStop(Math.min(hard, 0.985), rgba(opt.colour, a));
    g.addColorStop(1, rgba(opt.colour, 0));
    onCloth(p, c, n, r, x => { x.fillStyle = g; x.fillRect(-r, -r, 2 * r, 2 * r); });
  }
  function stamp(p, c, n, target) {
    const s = opt.stamp;
    if (!s) return;
    n = facing(p, c, n, opt.radius);
    const w = opt.radius * Math.min(1, s.width / s.height), h = opt.radius * Math.min(1, s.height / s.width);
    onCloth(p, c, n, Math.hypot(w, h), x => { x.globalAlpha = opt.strength; x.scale(1, -1); x.drawImage(s, -w, -h, 2 * w, 2 * h); }, opt.turn * Math.PI / 180);
    return target;
  }
  function erase(p, c) {
    p.gone ??= new Uint8Array(p.idx.length / 3);
    const r2 = opt.radius * opt.radius;
    let n = 0;
    for (let t = 0; t < p.gone.length; t++) {
      if (p.gone[t]) continue;
      let x = 0, y = 0, z = 0;
      for (let k = 0; k < 3; k++) { const i = p.idx[t * 3 + k] * 3; x += p.pos[i]; y += p.pos[i + 1]; z += p.pos[i + 2]; }
      if ((x / 3 - c.x) ** 2 + (y / 3 - c.y) ** 2 + (z / 3 - c.z) ** 2 < r2) { p.gone[t] = 1; n++; }
    }
    if (n) {
      const left = new Uint32Array(p.idx.length);
      let k = 0;
      for (let t = 0; t < p.gone.length; t++) if (!p.gone[t]) { left[k++] = p.idx[t * 3]; left[k++] = p.idx[t * 3 + 1]; left[k++] = p.idx[t * 3 + 2]; }
      p.stay = k / 3;
      p.show = left.slice(0, k);                                              // drawn without them; `idx` stays, so the numbers do too
      const d = new Uint32Array(p.idx.length);
      for (let t = 0; t < p.gone.length; t++) if (!p.gone[t]) d.set(p.idx.subarray(t * 3, t * 3 + 3), t * 3);
      p.mesh.geometry.setIndex(new THREE.BufferAttribute(d, 1));
      dirty = true;
    }
    return n;
  }
  const both = (h, n, f) => { f(h.point, n); if (opt.mirror) f(V(-h.point.x, h.point.y, h.point.z), V(-n.x, n.y, n.z)); };

  function step(e, first) {
    const h = hitPart(e);
    if (!h) return;
    const p = stroke.p, n = outward(h, ray.ray.direction);
    if (tool === 'push') { both(h, n, (c, m) => push(p, c, m, opt.radius * 0.06 * opt.strength * (e.shiftKey || stroke.minus ? -1 : 1))); shaped(p); stroke.did = true; }
    else if (tool === 'smooth') { both(h, n, (c, m) => smooth(p, c, m)); shaped(p); stroke.did = true; }
    else if (tool === 'erase') { both(h, n, c => { stroke.did = erase(p, c) > 0 || stroke.did; }); }
    else if (tool === 'paint') {
      const from = stroke.last && stroke.last.distanceTo(h.point) < opt.radius * 6 ? stroke.last : null, far = from ? from.distanceTo(h.point) : 0, every = opt.radius * 0.28;
      if (!first && far < every) return;
      const k = Math.max(1, Math.ceil(far / every));
      for (let i = 1; i <= k; i++) both({point: from ? from.clone().lerp(h.point, i / k) : h.point}, n, (c, m) => dab(p, c, m));
      stroke.last = h.point.clone();
      stroke.did = true;
    }
  }
  canvas.addEventListener('pointerdown', e => {
    if (tool === 'look' || e.button !== 0 || e.altKey || !e.isPrimary) return;
    if (tool === 'region') {
      const h = lead && region && aim(e).intersectObject(lead, false)[0];
      stroke = h ? {region: region[lead.geometry.index.getX(h.faceIndex * 3)], x: e.clientX, y: e.clientY} : null;
      return;                                                                  // the view may still be turned; a click without a drag chooses
    }
    const h = hitPart(e, paints());
    if (tool === 'line') {
      stroke = {line: true, x: e.clientX, y: e.clientY};
      orbit.enabled = false;
      canvas.setPointerCapture(e.pointerId);
      return;
    }
    if (!h) return;                                                            // beside the piece: turn the view
    const p = parts.get(h.object.userData.part), n = outward(h, ray.ray.direction);
    orbit.enabled = false;
    canvas.setPointerCapture(e.pointerId);
    if (tool === 'pick' || tool === 'fill') {
      if (tool === 'pick' && p.ctx) { const W = p.canvas.width, H = p.canvas.height, d = p.ctx.getImageData(((h.uv.x % 1) + 1) % 1 * W | 0, ((h.uv.y % 1) + 1) % 1 * H | 0, 1, 1).data; on.colour('#' + [d[0], d[1], d[2]].map(v => v.toString(16).padStart(2, '0')).join('')); }
      else if (p.ctx) { on.painting(p.id); p.ctx.save(); p.ctx.globalAlpha = opt.strength; p.ctx.fillStyle = opt.colour; p.ctx.fillRect(0, 0, p.canvas.width, p.canvas.height); p.ctx.restore(); p.tex.needsUpdate = true; dirty = true; on.painted(p.id); }
      orbit.enabled = true;
      return;
    }
    if (tool === 'paint' || tool === 'stamp') on.painting(p.id);
    stroke = {p, minus: e.shiftKey, did: false, last: null};
    if (tool === 'grab') {
      neighbours(p);
      stroke.set = [[under(p, h.point, n), 1]];
      if (opt.mirror) stroke.set.push([under(p, V(-h.point.x, h.point.y, h.point.z), V(-n.x, n.y, n.z)), -1]);
      // a place under both brushes goes with neither to the side
      stroke.plane = new THREE.Plane().setFromNormalAndCoplanarPoint(cam.getWorldDirection(V()).negate(), h.point);
      stroke.from = h.point.clone();
      stroke.was = p.pos.slice();
    } else if (tool === 'stamp') { stamp(p, h.point, n); stroke.did = true; }
    else step(e, true);
  });
  canvas.addEventListener('pointermove', e => {
    if (stroke?.line) { on.line(stroke.x, stroke.y, e.clientX, e.clientY); return; }
    if (stroke?.p && tool === 'grab') {
      const to = aim(e).ray.intersectPlane(stroke.plane, V());
      if (!to) return;
      const d = to.sub(stroke.from), p = stroke.p, sum = new Map();
      for (const [set, s] of stroke.set) for (const [w, k] of set) { const o = sum.get(w) || [0, 0, 0]; o[0] += d.x * k * s; o[1] += d.y * k; o[2] += d.z * k; sum.set(w, o); }
      p.pos.set(stroke.was);
      for (const [w, v] of sum) move(p, w, ...v);
      shaped(p);
      stroke.did = d.length() > 0.0005;
      cursor.position.copy(stroke.from).add(d);
      return;
    }
    if (stroke?.p) { step(e, false); showCursor(hitPart(e)); return; }
    if (tool !== 'look' && !e.buttons) showCursor(hitPart(e, paints()));
  });
  function end(e) {
    const s = stroke;
    stroke = null;
    orbit.enabled = true;
    if (!s) return;
    if ('region' in s) { if (Math.hypot(e.clientX - s.x, e.clientY - s.y) < 5) on.region(s.region >> 8, s.region & 255); return; }
    if (s.line) {
      on.line();
      if (Math.hypot(e.clientX - s.x, e.clientY - s.y) < 12) return;
      const a = aim({clientX: s.x, clientY: s.y}).ray.direction.clone(), b = aim(e).ray.direction.clone(), n = V().crossVectors(a, b).normalize();
      on.plane([cam.position.x, cam.position.y, cam.position.z], [n.x, n.y, n.z]);
      return;
    }
    if (!s.did) return;
    if (tool === 'paint' || tool === 'stamp') on.painted(s.p.id);
    else if (tool === 'erase') on.erased(s.p.id, s.p.gone);
    else on.shaped(s.p.id, s.p.pos);
  }
  canvas.addEventListener('pointerup', end);
  canvas.addEventListener('pointercancel', end);
  canvas.addEventListener('pointerleave', () => { if (!stroke) showCursor(null); });
  canvas.addEventListener('dblclick', e => { if (tool === 'look') { const h = hitPart(e, true); if (h) on.picked(h.object.userData.part); } });

  // ---- drawing
  let last = performance.now();
  function frame(t) {
    if (stopped) return;
    requestAnimationFrame(frame);
    const dt = Math.min((t - last) / 1000, 0.1);
    last = t;
    if (tween) {
      tween.t = Math.min(1, tween.t + dt / 0.5);
      const k = 1 - (1 - tween.t) ** 3;
      orbit.target.lerpVectors(tween.c0, tween.c1, k);
      const sa = new THREE.Spherical().setFromVector3(tween.p0.clone().sub(tween.c0)), sb = new THREE.Spherical().setFromVector3(tween.p1.clone().sub(tween.c1));
      let turn = sb.theta - sa.theta;
      if (turn > Math.PI) turn -= 2 * Math.PI;
      if (turn < -Math.PI) turn += 2 * Math.PI;
      cam.position.setFromSpherical(new THREE.Spherical(sa.radius + (sb.radius - sa.radius) * k, sa.phi + (sb.phi - sa.phi) * k, sa.theta + turn * k)).add(orbit.target);
      dirty = true;
      if (tween.t >= 1) tween = null;
    }
    orbit.update();
    if (dirty && !document.hidden) { renderer.render(scene, cam); dirty = false; }
  }
  resize();
  requestAnimationFrame(frame);

  return {
    setBody, regions, setPart, picture, relief, look, heat, goTo,
    has: id => parts.has(id),
    canvas: id => parts.get(id)?.canvas,
    data: id => parts.get(id),
    touched(id) { const p = parts.get(id); p.tex.needsUpdate = true; p.top = null; dirty = true; },
    remove(id) { const p = parts.get(id); if (!p) return; p.mesh.geometry.dispose(); p.own.dispose(); p.tex.dispose(); p.bump?.dispose(); p.mesh.removeFromParent(); parts.delete(id); dirty = true; },
    ids: () => [...parts.keys()],
    show(id, v) { const p = parts.get(id); if (p && p.mesh.visible !== v) { p.mesh.visible = v; dirty = true; } },
    lead(v) { leadShows = v; seen(); },
    person,
    personShows(f) { for (const [k, g] of folk) g.traverse(m => { if (m.isMesh) { m.userData.own ??= m.material; const v = f(k, m.userData.part || ''); m.visible = !!v; m.material = v === 'grey' ? skin : m.userData.own; } }); dirty = true; },
    personGone() { for (const g of folk.values()) free(g); folk.clear(); seen(); },
    posed(v) { posed = v; seen(); },
    plain(v) { plain = v; for (const p of parts.values()) dress(p); },
    wire(v) { wire = v; for (const p of parts.values()) wires(p); dirty = true; },
    tool(name, part_) { tool = name; part = part_ ?? null; if (name === 'look') showCursor(null); canvas.dataset.tool = name; orbit.enableZoom = true; dirty = true; },
    set(o) { Object.assign(opt, o); if (cursor.visible && 'radius' in o) { cursor.scale.setScalar(opt.radius); twin.scale.setScalar(opt.radius); dirty = true; } },
    focus(back) { goTo(back, whole()); },
    poster(w = 900, h = 1200) {                                                // what the stage shows now: its middle, as a cover
      renderer.render(scene, cam);
      const c = renderer.domElement, k = c.width / c.getBoundingClientRect().width, free = room(c), sh = Math.min(free.h * k, free.w * k * h / w), sw = sh * w / h, out = Object.assign(document.createElement('canvas'), {width: w, height: h}), x = out.getContext('2d'), sky = x.createLinearGradient(0, 0, 0, h);
      sky.addColorStop(0, '#0d1f2e'); sky.addColorStop(0.62, '#155058'); sky.addColorStop(1, '#2b8f86');
      x.fillStyle = sky;
      x.fillRect(0, 0, w, h);
      x.drawImage(c, (free.l + free.w / 2) * k - sw / 2, (free.t + free.h / 2) * k - sh / 2, sw, sh, 0, 0, w, h);
      dirty = true;
      return out.toDataURL('image/webp', 0.9);
    },
    still(side = 512) {                                                        // the piece by itself, for its picture
      const r = new THREE.WebGLRenderer({antialias: true, alpha: true, preserveDrawingBuffer: true}), b = whole();
      if (b.isEmpty()) return null;
      r.toneMapping = THREE.NeutralToneMapping;
      r.setSize(side, side);
      const s = new THREE.Scene(), c = new THREE.PerspectiveCamera(24, 1, 0.01, 20), mid = b.getCenter(V()), e = b.getSize(V());
      lights(s, r);
      for (const p of parts.values()) if (p.mesh.visible) { const m = new THREE.Mesh(p.mesh.geometry, p.own); s.add(m); }
      c.position.copy(mid).add(V(0.28, 0.1, 1).normalize().multiplyScalar(e.length() / 2 / Math.sin(THREE.MathUtils.degToRad(12)) * 0.98));
      c.lookAt(mid);
      r.render(s, c);
      const url = r.domElement.toDataURL('image/webp', 0.88);
      r.dispose();
      r.forceContextLoss();
      return url;
    },
    redraw() { dirty = true; },
  };
}
