#!/usr/bin/env node
// reference/bridge_worker.mjs

import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
const require = createRequire(import.meta.url);

// ---------- browser shims ----------
globalThis.window = globalThis; globalThis.self = globalThis;
try { Object.defineProperty(globalThis,'navigator',{value:{userAgent:'node'},configurable:true}); } catch {}
globalThis.document = { createElement: () => ({ getContext: () => null, style:{}, width:0, height:0 }),
                        body:{ appendChild(){} }, getElementById: () => null };
globalThis.requestAnimationFrame = cb => setTimeout(() => cb(Date.now()), 16);
globalThis.cancelAnimationFrame = id => clearTimeout(id);
const rdr = { width:0,height:0,resize(){},render(){},destroy(){},view:{},stage:{children:[]},forceRendererSize(){},backgroundColor:0 };
globalThis.PIXI = { autoDetectRenderer: () => ({...rdr}), settings:{}, utils:{},
  Container: class { addChild(){} },
  Graphics: class { beginFill(){} lineStyle(){} drawRect(){} beginTextureFill(){} },
  Text: class { constructor(){ this.resolution=1; this.width=100; this.height=20; this.x=0; this.y=0; this.alpha=1; this.visible=true; } },
  filters:{ AdjustmentFilter:class{}, BlurFilter:class{}, FXAAFilter:class{} },
  resources:{ SVGResource: class { load(){ return Promise.resolve(); } } } };
globalThis.AudioContext = class { constructor(){ this.destination={}; } createGain(){ return {connect(){},gain:{value:0}}; } };
globalThis.peerjs = { peerjs:{ Peer: class{} } };
globalThis.Howl = class { constructor(){} play(){} volume(){return this} stereo(){return this} on(){} };
globalThis.GameResources = { soundStrings:{capIncrease:'',capDecrease:'',discDisc:'',platBounce:''}, svgStrings:{} };
globalThis.dcodeIO = { PSON:{ StaticPair: class { constructor(d){this.dict=d} encode(){return{toBase64:()=>''}} decode(){return{}} } } };

{ const src = fs.readFileSync(new URL('./SafeTrig.js', import.meta.url), 'utf8');
  (0, eval)(src + '\n;globalThis.SafeTrig = SafeTrig;'); }

let amd = null;
globalThis.define = (...a) => { const f = a[a.length-1];
  if (typeof f !== 'function') { amd = f; return; }
  const deps = a.find(x => Array.isArray(x)) || []; const ex = {}, mo = { exports: ex };
  let v = deps.map(d => d==='exports'?ex : d==='module'?mo : globalThis[d]);
  if (!deps.length && f.length) v = [ex, mo].slice(0, f.length);
  const r = f(...v); amd = (r != null) ? r : (Object.keys(ex).length ? ex : mo.exports); };
globalThis.define.amd = true;
let box2d = require('./Box2DModuleGlMod.js');
const isB2 = x => x && typeof x === 'object' && (x.Common || x.Dynamics);
box2d = isB2(box2d) ? box2d : isB2(globalThis.Box2D) ? globalThis.Box2D : isB2(amd) ? amd : amd;
const bonk = (await import('./bonk-core.mjs')).createBonkCore(box2d, { thumbScale: 1 });

// Resolve JsRuleBoss from bridge modules if present; fallback to idle/null boss.
let JsRuleBoss = null;
for (const modPath of ['./js_rule_boss.mjs', './opponents.mjs', './boss_rule.mjs', './boss.mjs']) {
  try {
    const mod = await import(modPath);
    if (mod && mod.JsRuleBoss) { JsRuleBoss = mod.JsRuleBoss; break; }
    if (mod && mod.default && mod.default.JsRuleBoss) { JsRuleBoss = mod.default.JsRuleBoss; break; }
  } catch (_) { /* ignore missing/broken optional module */ }
}
if (!JsRuleBoss) {
  JsRuleBoss = class JsRuleBoss {
    constructor(...args) { this.args = args; }
    // Null/idle boss: always returns mask 0 (no keys pressed)
    act(state, oppSlot, egoSlot, stepCount) { return 0; }
  };
}

const step = bonk.Physics.prototype.step;
const FPS = 30, SUB = 1;

const OBS_DIM = 122;
const L = 500.0, R_g = 10.0, v_s = Math.sqrt(2 * 20 * L);

function getWorldShapeTransform(sh, b) {
    const bx = (b && b.p) ? b.p[0] : 0;
    const by = (b && b.p) ? b.p[1] : 0;
    const ba = (b && b.a !== undefined) ? b.a : 0;
    const lcx = sh && sh.c ? sh.c[0] : 0;
    const lcy = sh && sh.c ? sh.c[1] : 0;
    const cos_b = Math.cos(ba), sin_b = Math.sin(ba);
    return { cx: lcx * cos_b - lcy * sin_b + bx, cy: lcx * sin_b + lcy * cos_b + by, angle: (sh && sh.a !== undefined ? sh.a : 0) + ba };
}

function rayIntersectShape(ox, oy, dx, dy, sh, tr, ss, shapeIdx) {
    if (!sh) return -1;
    let w = Math.min(sh.w || 0, 10000) / 2;
    let h = Math.min(sh.h || 0, 10000) / 2;
    let r = Math.min(sh.r || 0, 10000);
    if (sh.sk === 1) { for (const pair of ss) { if (pair[0] === shapeIdx) { w *= pair[1]; h *= pair[1]; r *= pair[1]; } } }
    const cos_a = Math.cos(-tr.angle), sin_a = Math.sin(-tr.angle);
    const lox = (ox - tr.cx) * cos_a - (oy - tr.cy) * sin_a;
    const loy = (ox - tr.cx) * sin_a + (oy - tr.cy) * cos_a;
    const ldx = dx * cos_a - dy * sin_a;
    const ldy = dx * sin_a + dy * cos_a;
    if (sh.type === 'ci') {
        const b_val = lox * ldx + loy * ldy;
        const c_val = lox * lox + loy * loy - r * r;
        const disc = b_val * b_val - c_val;
        if (disc >= 0) { const t1 = -b_val - Math.sqrt(disc); if (t1 >= 0) return t1; const t2 = -b_val + Math.sqrt(disc); if (t2 >= 0) return t2; }
        return -1;
    } else if (sh.type === 'bx') {
        let tmin = -Infinity, tmax = Infinity;
        if (Math.abs(ldx) < 1e-8) { if (lox < -w || lox > w) return -1; }
        else { const t1 = (-w - lox) / ldx, t2 = (w - lox) / ldx; tmin = Math.max(tmin, Math.min(t1, t2)); tmax = Math.min(tmax, Math.max(t1, t2)); }
        if (Math.abs(ldy) < 1e-8) { if (loy < -h || loy > h) return -1; }
        else { const t1 = (-h - loy) / ldy, t2 = (h - loy) / ldy; tmin = Math.max(tmin, Math.min(t1, t2)); tmax = Math.min(tmax, Math.max(t1, t2)); }
        if (tmax >= tmin && tmax >= 0) return tmin >= 0 ? tmin : tmax;
        return -1;
    }
    return -1;
}

function aabbOverlap(px, py, sh, tr, shIdx, ss) {
    if (!sh) return false;
    let w = Math.min(sh.w || 0, 10000) / 2;
    let h = Math.min(sh.h || 0, 10000) / 2;
    let r = Math.min(sh.r || 0, 10000);
    if (sh.sk === 1) { for (const p of ss) { if (p[0] === shIdx) { w *= p[1]; h *= p[1]; r *= p[1]; } } }
    let ex = r, ey = r;
    if (sh.type === 'bx') { const cos_a = Math.cos(tr.angle), sin_a = Math.sin(tr.angle); ex = Math.abs(w * cos_a) + Math.abs(h * sin_a); ey = Math.abs(w * sin_a) + Math.abs(h * cos_a); }
    return Math.abs(px - tr.cx) <= ex + 10 && Math.abs(py - tr.cy) <= ey + 10;
}

function testPoint(px, py, sh, tr, ss, shIdx) {
    if (!sh) return false;
    let w = Math.min(sh.w || 0, 10000) / 2;
    let h = Math.min(sh.h || 0, 10000) / 2;
    let r = Math.min(sh.r || 0, 10000);
    if (sh.sk === 1) { for (const p of ss) { if (p[0] === shIdx) { w *= p[1]; h *= p[1]; r *= p[1]; } } }
    const cos_a = Math.cos(-tr.angle), sin_a = Math.sin(-tr.angle);
    const lpx = (px - tr.cx) * cos_a - (py - tr.cy) * sin_a;
    const lpy = (px - tr.cx) * sin_a + (py - tr.cy) * cos_a;
    if (sh.type === 'ci') return lpx * lpx + lpy * lpy <= r * r;
    if (sh.type === 'bx') return Math.abs(lpx) <= w && Math.abs(lpy) <= h;
    return false;
}

function getClosestPointOnShape(px, py, sh, tr, ss, shIdx) {
    if (!sh) return [px, py, Infinity];
    let w = Math.min(sh.w || 0, 10000) / 2;
    let h = Math.min(sh.h || 0, 10000) / 2;
    let r = Math.min(sh.r || 0, 10000);
    if (sh.sk === 1) { for (const p of ss) { if (p[0] === shIdx) { w *= p[1]; h *= p[1]; r *= p[1]; } } }
    if (sh.type === 'ci') {
        const dx = px - tr.cx, dy = py - tr.cy;
        const L_dist = Math.sqrt(dx * dx + dy * dy);
        const d = Math.max(0, L_dist - r);
        if (L_dist === 0) return [tr.cx + r, tr.cy, d];
        const nx = dx / L_dist, ny = dy / L_dist;
        return [px - nx * d, py - ny * d, d];
    } else if (sh.type === 'bx') {
        const cos_a = Math.cos(-tr.angle), sin_a = Math.sin(-tr.angle);
        const lpx = (px - tr.cx) * cos_a - (py - tr.cy) * sin_a;
        const lpy = (px - tr.cx) * sin_a + (py - tr.cy) * cos_a;
        const clx = Math.max(-w, Math.min(w, lpx)), cly = Math.max(-h, Math.min(h, lpy));
        const cos_a2 = Math.cos(tr.angle), sin_a2 = Math.sin(tr.angle);
        const wx = clx * cos_a2 - cly * sin_a2 + tr.cx;
        const wy = clx * sin_a2 + cly * cos_a2 + tr.cy;
        return [wx, wy, Math.sqrt((px - wx) ** 2 + (py - wy) ** 2)];
    }
    return [px, py, Infinity];
}

function buildObs(state, egoSlot, prevActionMask, outBuf, baseOffset) {
    for (let i = 0; i < OBS_DIM; i++) outBuf[baseOffset + i] = 0;
    if (!state || !state.discs || egoSlot < 0 || egoSlot >= state.discs.length) return;
    const ego = state.discs[egoSlot]; if (!ego) return;
    
    const physics = state.physics || {};
    const shapes = physics.shapes || [];
    const fixtures = physics.fixtures || [];
    const bodies = physics.bodies || [];
    const ss = physics.ss || [];
    const capZones = state.capZones || [];

    const capZoneSet = new Set();
    for (const cz of capZones) { if (cz && cz.i !== undefined) capZoneSet.add(cz.i); }

    const fixtureToBody = new Map();
    for (let bIdx = 0; bIdx < bodies.length; bIdx++) {
        const b = bodies[bIdx];
        if (b && b.fx) for (const fx of b.fx) fixtureToBody.set(fx, bIdx);
    }

    const fixtureTransforms = new Array(fixtures.length);
    for (let i = 0; i < fixtures.length; i++) {
        const f = fixtures[i];
        if (!f || f.np) continue;
        const sh = shapes[f.sh];
        if (!sh) continue;
        const b = bodies[fixtureToBody.get(i)];
        fixtureTransforms[i] = getWorldShapeTransform(sh, b);
    }

    outBuf[baseOffset + 0] = ego.x / L; outBuf[baseOffset + 1] = ego.y / L;
    outBuf[baseOffset + 2] = ego.xv / v_s; outBuf[baseOffset + 3] = ego.yv / v_s;
    outBuf[baseOffset + 4] = (ego.a1a ?? 1000) / 1000.0;
    outBuf[baseOffset + 5] = ego.heavy ? 1.0 : 0.0;
    
    const sw = ego.swing;
    outBuf[baseOffset + 6] = sw ? 1.0 : 0.0;
    if (sw) {
        let ax = ego.x, ay = ego.y;
        if (sw.p !== undefined && sw.b !== undefined && bodies[sw.b]) {
            let lx = 0, ly = 0;
            if (Array.isArray(sw.p)) { lx = sw.p[0]; ly = sw.p[1]; }
            else if (sw.p.x !== undefined) { lx = sw.p.x; ly = sw.p.y; }
            const b = bodies[sw.b];
            const ba = b.a || 0;
            ax = b.p[0] + lx * Math.cos(ba) - ly * Math.sin(ba);
            ay = b.p[1] + lx * Math.sin(ba) + ly * Math.cos(ba);
        } else if (sw.a && typeof sw.a === 'object') {
            if (sw.a.x !== undefined) { ax = sw.a.x; ay = sw.a.y; }
            else if (Array.isArray(sw.a)) { ax = sw.a[0]; ay = sw.a[1]; }
        } else if (sw.x !== undefined) { ax = sw.x; ay = sw.y; }
        else if (sw.p && typeof sw.p === 'object') {
            if (sw.p.x !== undefined) { ax = sw.p.x; ay = sw.p.y; }
            else if (Array.isArray(sw.p)) { ax = sw.p[0]; ay = sw.p[1]; }
        }
        const dx = ax - ego.x, dy = ay - ego.y;
        outBuf[baseOffset + 7] = dx / R_g; outBuf[baseOffset + 8] = dy / R_g; outBuf[baseOffset + 9] = Math.sqrt(dx * dx + dy * dy) / R_g;
    }

    let isGrounded = 0.0;
    if (Math.abs(ego.yv) < 4.0) {
        let min_d = L;
        for (let i = 0; i < fixtures.length; i++) {
            const f = fixtures[i]; if (!f || f.np || f.d || capZoneSet.has(i)) continue;
            const hit = rayIntersectShape(ego.x, ego.y, 0, 1, shapes[f.sh], fixtureTransforms[i], ss, f.sh);
            if (hit >= 0 && hit < min_d) min_d = hit;
        }
        if (min_d < 1.15) isGrounded = 1.0;
    }
    outBuf[baseOffset + 10] = isGrounded;
    for (let i = 0; i < 6; i++) outBuf[baseOffset + 11 + i] = (prevActionMask & (1 << i)) ? 1.0 : 0.0;

    let ball = null;
    for (const b of bodies) { if (b && b.s && b.s.n === 'DeathBall') { ball = b; break; } }

    const feats = [];
    if (ball) {
        const bx = ball.p[0], by = ball.p[1], bvx = ball.lv[0], bvy = ball.lv[1];
        const dist = Math.sqrt((bx - ego.x) ** 2 + (by - ego.y) ** 2);
        const closing = ((ego.x - bx) * (ego.xv - bvx) + (ego.y - by) * (ego.yv - bvy)) / Math.max(dist, 1e-5);
        feats.push([ (bx - ego.x) / L, (by - ego.y) / L, (bvx - ego.xv) / v_s, (bvy - ego.yv) / v_s, dist / L, closing / v_s, 1.0, 0.0, 0.0, 1.0, 0.0 ]);
    }
    for (let i = 0; i < state.discs.length; i++) {
        const d = state.discs[i]; if (i === egoSlot || !d) continue;
        const dist = Math.sqrt((d.x - ego.x) ** 2 + (d.y - ego.y) ** 2);
        const closing = ((ego.x - d.x) * (ego.xv - d.xv) + (ego.y - d.y) * (ego.yv - d.yv)) / Math.max(dist, 1e-5);
        const isAlly = d.team === ego.team ? 1.0 : 0.0;
        feats.push([ (d.x - ego.x) / L, (d.y - ego.y) / L, (d.xv - ego.xv) / v_s, (d.yv - ego.yv) / v_s, dist / L, closing / v_s, 0.0, isAlly, 1.0 - isAlly, 1.0, (d.a1a ?? 1000) / 1000.0 ]);
    }
    if (feats.length > 0) {
        for (let f = 0; f < 11; f++) {
            let sum = 0, max = -Infinity;
            for (const row of feats) { sum += row[f]; if (row[f] > max) max = row[f]; }
            outBuf[baseOffset + 17 + f] = sum / feats.length; outBuf[baseOffset + 28 + f] = max;
        }
    }

    outBuf[baseOffset + 39] = 1.0; outBuf[baseOffset + 40] = 0.0;

    for (let i = 0; i < 24; i++) {
        const angle = i * (2 * Math.PI / 24), dx = Math.cos(angle), dy = Math.sin(angle);
        let solid = L, death = L, goal = L;
        for (let j = 0; j < fixtures.length; j++) {
            const f = fixtures[j]; if (!f || f.np) continue;
            const hit = rayIntersectShape(ego.x, ego.y, dx, dy, shapes[f.sh], fixtureTransforms[j], ss, f.sh);
            if (hit >= 0 && hit < L) {
                if (f.d) { if (hit < death) death = hit; }
                else if (capZoneSet.has(j)) { if (hit < goal) goal = hit; }
                else { if (hit < solid) solid = hit; }
            }
        }
        outBuf[baseOffset + 41 + i * 3 + 0] = solid / L; outBuf[baseOffset + 41 + i * 3 + 1] = death / L; outBuf[baseOffset + 41 + i * 3 + 2] = goal / L;
    }

    let candidates = [];
    if ((ego.a1a ?? 1000) > 500) {
        for (let i = 0; i < fixtures.length; i++) {
            const f = fixtures[i]; 
            if (!f || f.np || f.ng || f.d || capZoneSet.has(i)) continue;
            const b = bodies[fixtureToBody.get(i)];
            if (b && b.s && b.s.n === 'DeathBall') continue;
            const sh = shapes[f.sh]; if (!sh) continue;
            const tr = fixtureTransforms[i];
            if (!aabbOverlap(ego.x, ego.y, sh, tr, f.sh, ss)) continue;
            const [wx, wy, d] = getClosestPointOnShape(ego.x, ego.y, sh, tr, ss, f.sh);
            if (d < 10.0) {
                const inside = testPoint(ego.x, ego.y, sh, tr, ss, f.sh);
                if (!f.ig && inside) continue;
                candidates.push({ dx: wx - ego.x, dy: wy - ego.y, d, is_ball: false });
            }
        }
        if (ball) {
            const bx = ball.p[0], by = ball.p[1];
            const cdx = bx - ego.x, cdy = by - ego.y;
            const centerD = Math.hypot(cdx, cdy);
            const dist = centerD - 1.0417;
            if (dist < 10.0) {
                const nrm = centerD > 1e-6 ? centerD : 1;
                const clampedD = Math.max(0, dist);
                candidates.push({ dx: (cdx / nrm) * clampedD, dy: (cdy / nrm) * clampedD, d: clampedD, is_ball: true });
            }
        }
        candidates.sort((a, b) => a.d - b.d);
    }
    
    if (candidates.length > 0) {
        const best = candidates[0];
        outBuf[baseOffset + 113] = best.dx / R_g; outBuf[baseOffset + 114] = best.dy / R_g; outBuf[baseOffset + 115] = best.d / R_g;
        outBuf[baseOffset + 116] = best.is_ball ? 1.0 : 0.0;
        outBuf[baseOffset + 117] = 1.0;
    } else {
        outBuf[baseOffset + 113] = 0; outBuf[baseOffset + 114] = 0; outBuf[baseOffset + 115] = 2.0;
        outBuf[baseOffset + 116] = 0.0;
        outBuf[baseOffset + 117] = 0.0;
    }

    outBuf[baseOffset + 120] = (state.rl ?? 0) / 2000.0;
    outBuf[baseOffset + 121] = (state.ftu ?? -1) > -1 ? 1.0 : 0.0;
}

function decodeInputs(b64){
  const buf = Buffer.from(b64,'base64'); let off=0;
  const count = buf.readUInt16BE(off); off+=2; const byTick=[];
  for(let i=0;i<count;i++){
    const slot=buf.readUInt16BE(off); off+=2;
    const tick=buf.readUInt32BE(off); off+=4;
    const f=buf.readUInt8(off); off+=1;
    (byTick[tick] ||= [])[slot]={left:!!(f&1),right:!!(f&2),up:!!(f&4),down:!!(f&8),action:!!(f&16),action2:!!(f&32)};
  }
  return byTick;
}

function maskToAct(m){
  return { left:!!(m&1), right:!!(m&2), up:!!(m&4),
           down:!!(m&8), action:!!(m&16), action2:!!(m&32) };
}

if (process.argv[2] === '--serve') {
  await serveMode();
} else if (process.argv[2] === '--harvest-tensors') {
  const replayPath = process.argv[3];
  const outputPath = process.argv[4];
  harvestTensors(replayPath, outputPath);
} else {
  probeMode();
}

// --- NATIVE BONKVERSE TENSOR HARVESTER ---
export function harvestTensors(replayPath, outputPath, egoSlot = null) {
  const replay = JSON.parse(fs.readFileSync(replayPath, 'utf8'));
  const byTick = decodeInputs(replay.inputs);
  
  let state = JSON.parse(JSON.stringify(replay.startingState));
  const outLines = [];
  
  let tick = 0;
  const held = [];
  const prevMaskBySlot = {};
  const outBuf = new Float32Array(OBS_DIM);
  
  while (state && state.fte !== 0 && tick <= 3000) {
    if (byTick[tick]) {
      for (const slot in byTick[tick]) held[slot] = byTick[tick][slot];
    }
    
    const active = (state.ftu ?? -1) <= -1;
    if (active && state.discs) {
      const slots = (egoSlot !== null && egoSlot !== undefined) ? [egoSlot] : state.discs.map((d, i) => d ? i : -1).filter(i => i >= 0);
      for (const s of slots) {
        if (state.discs[s] == null) continue;
        buildObs(state, s, prevMaskBySlot[s] || 0, outBuf, 0);
        const obsArray = Array.from(outBuf);
        const act = held[s] || { left: false, right: false, up: false, down: false, action: false, action2: false };
        let mask = 0;
        if (act.left) mask |= 1;
        if (act.right) mask |= 2;
        if (act.up) mask |= 4;
        if (act.down) mask |= 8;
        if (act.action) mask |= 16;
        if (act.action2) mask |= 32;
        prevMaskBySlot[s] = mask;
        outLines.push(JSON.stringify({ obs: obsArray, action: mask }));
      }
    }
    
    const next = step.call(bonk.Physics, state, held, null, FPS, replay.gameSettings, SUB);
    if (!next || !next.discs) break;
    if (next.fte >= 0) { state = next; break; }
    if (!next.discs.some(d => d != null)) { state = next; break; }
    state = next;
    tick++;
  }
  
  fs.writeFileSync(outputPath, outLines.join('\n') + '\n');
  console.log(`Saved processed Bonkverse tensor replay to ${outputPath} (${outLines.length} rows)`);
}
// ----------------------------------------------

function probeMode(){
  const K = Number(process.argv[2] || 8);
  const T = Number(process.argv[3] || 500);
  const REPLAY_PATH = process.argv[4] || new URL('./replays/321746.json', import.meta.url).pathname;
  const replay = JSON.parse(fs.readFileSync(REPLAY_PATH,'utf8'));
  const byTick = decodeInputs(replay.inputs);
  const envs = [];
  for(let k=0; k<K; k++){
    const held = [];
    const at = t => { if(byTick[t]) for(const key in byTick[t]) held[key]=byTick[t][key]; return held; };
    envs.push({ state: JSON.parse(JSON.stringify(replay.startingState)), at, t: 0, atk: replay.adminInputs?.[0] || null });
  }
  const t2 = performance.now();
  for(let t=0; t<T; t++){
    for(let k=0; k<K; k++){
      const env = envs[k];
      if(env.state.fte === 0) continue;
      const inp = env.at(env.t);
      env.state = step.call(bonk.Physics, env.state, inp, env.atk, FPS, replay.gameSettings, SUB);
      env.t++;
    }
  }
  const totalTime = performance.now() - t2;
  console.log(`Benchmark complete. Steps/s: ${((T * K) / (totalTime / 1000)).toFixed(0)}`);
}

async function serveMode(){
  const rest = process.argv.slice(3);
  let K = 8, vocabPath = null;
  for (let i = 0; i < rest.length; i++) {
    if (rest[i] === '--vocab') vocabPath = rest[++i];
    else if (rest[i] === '--K') K = Number(rest[++i]);
    else if (!isNaN(Number(rest[i])) && rest[i] !== '') K = Number(rest[i]);
  }
  if (!Number.isFinite(K) || K < 1 || K > 256) throw new Error(`bad K: ${K}`);
  
  const OBSERVED_MASKS = [0, 1, 2, 4, 5, 6, 8, 9, 10, 16, 17, 18, 20, 21, 22, 24, 25, 26, 32, 33, 34, 36, 37, 38, 40, 48];
  const VOCAB = vocabPath ? JSON.parse(fs.readFileSync(vocabPath, 'utf8')).vocab : OBSERVED_MASKS;
  
  const N_ACTIONS = 32;
  const MAX_ROUND_TICKS = 3000; 

  const RAW_MAP_PATH = path.resolve(process.cwd(), 'WDB_live_map.json');
  let RAW_MAP = null;
  if (fs.existsSync(RAW_MAP_PATH)) RAW_MAP = JSON.parse(fs.readFileSync(RAW_MAP_PATH, 'utf8'));

  const TAG_STEP = 0x01, TAG_RESET = 0x02, TAG_OBS = 0x03, TAG_STATS = 0x04;

  function encodeFrame(tag, payload) {
    const out = Buffer.allocUnsafe(5 + payload.length);
    out.writeUInt32LE(1 + payload.length, 0); out.writeUInt8(tag, 4); payload.copy(out, 5);
    return out;
  }

  class FrameReader {
    constructor(stream) {
      this.stream = stream; this.buf = Buffer.alloc(1 << 20); this.len = 0; this.queue = []; this.waiters = []; this.closed = false;
      stream.on('data', c => this._onData(c)); stream.on('end', () => { this.closed = true; this._drain(); });
    }
    _onData(chunk) {
      while (this.buf.length < this.len + chunk.length) { const nb = Buffer.alloc(this.buf.length * 2); this.buf.copy(nb, 0, 0, this.len); this.buf = nb; }
      chunk.copy(this.buf, this.len); this.len += chunk.length; this._drain();
    }
    _drain() {
      while (this.len >= 4) {
        const total = this.buf.readUInt32LE(0); if (this.len < 4 + total) break;
        const tag = this.buf.readUInt8(4); const payload = Buffer.from(this.buf.subarray(5, 4 + total));
        this.buf.copy(this.buf, 0, 4 + total, this.len); this.len -= 4 + total;
        const f = { tag, payload }; if (this.waiters.length) this.waiters.shift()(f); else this.queue.push(f);
      }
      if (this.closed && this.len === 0) { while (this.waiters.length) this.waiters.shift()(null); }
    }
    read() {
      if (this.queue.length) return Promise.resolve(this.queue.shift());
      if (this.closed && this.len === 0) return Promise.resolve(null);
      return new Promise(r => this.waiters.push(r));
    }
  }

  const reader = new FrameReader(process.stdin);
  const envs = new Array(K).fill(null);
  const roundStartCache = new Map();

  const obsBuf   = new Float32Array(K * OBS_DIM);
  const rewBuf   = new Float32Array(K);
  const doneBuf  = new Uint8Array(K);
  const truncBuf = new Uint8Array(K);
  const rlBuf    = new Int32Array(K);

  process.stdout.write(encodeFrame(TAG_STATS, Buffer.from(JSON.stringify({ obs_dim: OBS_DIM, K, schema: 'stub.v0', n_actions: N_ACTIONS, vocab_len: VOCAB.length, vocab_version: 1 }), 'utf8')));

  let batches = 0; let engineNs = 0n, outNs = 0n; let lastReport = process.hrtime.bigint();

  function emitObs() {
    const bodyLen = obsBuf.byteLength + rewBuf.byteLength + K + K + rlBuf.byteLength;
    const out = Buffer.allocUnsafe(5 + bodyLen);
    out.writeUInt32LE(1 + bodyLen, 0); out.writeUInt8(TAG_OBS, 4);
    let o = 5;
    Buffer.from(obsBuf.buffer).copy(out, o); o += obsBuf.byteLength;
    Buffer.from(rewBuf.buffer).copy(out, o); o += rewBuf.byteLength;
    Buffer.from(doneBuf.buffer).copy(out, o); o += K;
    Buffer.from(truncBuf.buffer).copy(out, o); o += K;
    Buffer.from(rlBuf.buffer).copy(out, o);
    process.stdout.write(out);
  }

  function stepOne(i, actionId) {
    const env = envs[i];
    if (!env || !env.state) { doneBuf[i] = 1; rewBuf[i] = 0; rlBuf[i] = 0; buildObs(null, 0, 0, obsBuf, i * OBS_DIM); return; }
    const prev = env.state;
    if (!prev.discs || prev.fte === 0 || env.egoSlot < 0 || env.egoSlot >= prev.discs.length || prev.discs[env.egoSlot] == null) {
      doneBuf[i] = 1; rewBuf[i] = 0; rlBuf[i] = (prev.rl ?? 0) | 0;
      buildObs(prev, env.egoSlot, env.lastMask, obsBuf, i * OBS_DIM); return;
    }
    const prevAlive = true;
    const mask = VOCAB[actionId] !== undefined ? VOCAB[actionId] : 0;
    env.lastMask = mask;
    
    const inp = new Array(prev.discs.length);
    inp[env.egoSlot] = maskToAct(mask);
    
    const oppSlot = env.egoSlot === 0 ? 1 : 0;
    if (prev.discs[oppSlot]) {
      const oppMask = env.boss ? env.boss.act(prev, oppSlot, env.egoSlot, env.stepCount) : 0;
      inp[oppSlot] = maskToAct(oppMask ?? 0);
    }
    
    const next = step.call(bonk.Physics, prev, inp, null, FPS, env.gameSettings, SUB);
    if (!next || !next.discs) { doneBuf[i] = 1; rewBuf[i] = 0; buildObs(null, 0, 0, obsBuf, i * OBS_DIM); return; }
    
    env.state = next;
    env.stepCount++;
    
    const prevFte = prev.fte;
    const nextFte = next.fte;
    const nextAlive = next.discs[env.egoSlot] != null;
    const prevBall = prev.physics?.bodies?.find(b => b && b.s && b.s.n === 'DeathBall');
    const nextBall = next.physics?.bodies?.find(b => b && b.s && b.s.n === 'DeathBall');
    
    let reward = 0.0;
    let isTrunc = 0;
    let isDone = 0;

    if (prevAlive && !nextAlive) {
      reward -= 3.0; isDone = 1; process.stderr.write(`Env ${i} DIED!\n`);
    } else if (nextAlive && prevFte === -1 && nextFte >= 0) {
      reward += 6.0 + 1.5 * Math.max(0, 1 - next.rl / MAX_ROUND_TICKS);
      isDone = 1; process.stderr.write(`Env ${i} WON!\n`);
    } else if (nextFte === 0) {
      isDone = 1;
    }
    
    if (nextAlive && nextBall) {
        const ego = next.discs[env.egoSlot];
        const prevEgo = prev.discs[env.egoSlot] || {};
        const canonVx = (ego.team === 2) ? nextBall.lv[0] : -nextBall.lv[0];
        const bspd = Math.hypot(nextBall.lv[0], nextBall.lv[1]);
        
        if (ego.swing) {
            if (!prevEgo.swing) reward += (canonVx >= -100) ? 0.14 : 0.04;
            reward += 0.03 * Math.max(0, canonVx / 600);
        } else if (prevEgo.swing && canonVx > 190) {
            reward += 0.40 * Math.min(1.5, canonVx / 600);
        } else if (prevBall) {
            const dPrev = Math.hypot(prevBall.p[0] - prevEgo.x, prevBall.p[1] - prevEgo.y);
            const dist = Math.hypot(nextBall.p[0] - ego.x, nextBall.p[1] - ego.y);
            if (dist > 65 && bspd < 480) reward += 0.005 * Math.max(-3, Math.min(3, dPrev - dist));
        }
    }

    if (!isDone && next.rl > MAX_ROUND_TICKS) { isTrunc = 1; isDone = 1; }
    
    doneBuf[i] = isDone; truncBuf[i] = isTrunc; rewBuf[i] = reward; rlBuf[i] = next.rl | 0;
    buildObs(next, env.egoSlot, env.lastMask, obsBuf, i * OBS_DIM);
  }

  function buildEnvFromReset(desc) {
    if (desc.kind === 'replay') {
      const replay = JSON.parse(fs.readFileSync(desc.path, 'utf8'));
      let state = JSON.parse(JSON.stringify(replay.startingState));
      const byTick = decodeInputs(replay.inputs);
      const held = [];
      const at = t => { if(byTick[t]) for(const k in byTick[t]) held[k]=byTick[t][k]; return held; };
      const targetTick = desc.tick ?? 0;
      for (let t = 0; t < targetTick; t++) {
        if (state.fte === 0) break;
        state = step.call(bonk.Physics, state, at(t), replay.adminInputs?.[t] || null, FPS, replay.gameSettings, SUB);
        if (!state || !state.discs) break;
      }
      const egoSlot = desc.ego_slot ?? state.discs.findIndex(d => d !== null);
      return { state, egoSlot, gameSettings: replay.gameSettings, boss: new JsRuleBoss(true, true, 1, false, false), stepCount: 0, lastMask: 0 };
    } 
    
    if (desc.kind === 'round_start') {
      if (!RAW_MAP) throw new Error("WDB_live_map.json not found in cwd");
      const mapId = desc.map_id ?? RAW_MAP.m?.dbid ?? 80622;
      const seed = desc.seed ?? 0;
      const cacheKey = `${mapId}_${seed}`;

      if (roundStartCache.has(cacheKey)) {
        const cached = roundStartCache.get(cacheKey);
        const cloned = structuredClone(cached);
        let egoSlot = cloned.discs.findIndex(d => d !== null && d.team === desc.ego_team);
        if (egoSlot === -1) egoSlot = cloned.discs.findIndex(d => d !== null);
        return { state: cloned, egoSlot, gameSettings: cloned.gameSettings, boss: new JsRuleBoss(true, true, 1, false, false), stepCount: 0, lastMask: 0 };
      }

      const players = desc.players ?? [{id: 0, team: 2}, {id: 1, team: 3}];
      const settings = desc.settings ?? { tea: true, mo: 'sp', bal: 1, gt: 1, wl: 1, q: 1, map: RAW_MAP };
      
      let s = bonk.Physics.createNewState(players, RAW_MAP, seed, false, null, settings, false);
      
      for (let k = 0; k < 91; k++) {
        if (!s || s.fte === 0) break;
        s = step.call(bonk.Physics, s, [], null, FPS, settings, SUB);
      }
      
      s.gameSettings = settings; 
      roundStartCache.set(cacheKey, structuredClone(s));
      
      let egoSlot = s.discs.findIndex(d => d !== null && d.team === desc.ego_team);
      if (egoSlot === -1) egoSlot = s.discs.findIndex(d => d !== null);
      
      return { state: s, egoSlot, gameSettings: settings, boss: new JsRuleBoss(true, true, 1, false, false), stepCount: 0, lastMask: 0 };
    }

    throw new Error(`reset kind not implemented: ${desc.kind}`);
  }

  function handleReset(payload) {
    const flags = payload.subarray(0, K); let off = K;
    for (let i = 0; i < K; i++) {
      if (!flags[i]) continue;
      const jsonLen = payload.readUInt32LE(off); off += 4;
      const jsonBytes = payload.subarray(off, off + jsonLen); off += jsonLen;
      const desc = JSON.parse(jsonBytes.toString('utf8'));
      if (desc.kind === 'round_start' && desc.seed === undefined) desc.seed = Math.floor(Math.random() * 100000);
      envs[i] = buildEnvFromReset(desc);
      rewBuf[i] = 0; doneBuf[i] = 0; truncBuf[i] = 0; rlBuf[i] = (envs[i]?.state?.rl ?? 0) | 0;
      buildObs(envs[i].state, envs[i].egoSlot, envs[i].lastMask, obsBuf, i * OBS_DIM);
    }
    emitObs();
  }

  while (true) {
    const frame = await reader.read();
    if (!frame) break;
    if (frame.tag === TAG_STEP) {
      const actions = new Int32Array(frame.payload.buffer, frame.payload.byteOffset, frame.payload.byteLength >> 2);
      if (actions.length !== K) throw new Error(`STEP payload has ${actions.length} actions, K=${K}`);
      const t0 = process.hrtime.bigint();
      for (let i = 0; i < K; i++) stepOne(i, actions[i]);
      engineNs += process.hrtime.bigint() - t0;
      const t1 = process.hrtime.bigint();
      emitObs();
      outNs += process.hrtime.bigint() - t1; batches += 1;
    } else if (frame.tag === TAG_RESET) {
      handleReset(frame.payload); batches += 1;
    } else {
      process.stderr.write(`bridge_worker: unknown tag 0x${frame.tag.toString(16)}\n`);
    }
    const now = process.hrtime.bigint();
    if (Number(now - lastReport) > 1_000_000_000 && batches > 0) {
      const stats = { batches, engine_ms_per_batch: Number(engineNs) / 1e6 / batches, out_ms_per_batch: Number(outNs) / 1e6 / batches, rss_kb: process.memoryUsage().rss >> 10 };
      process.stdout.write(encodeFrame(TAG_STATS, Buffer.from(JSON.stringify(stats), 'utf8')));
      batches = 0; engineNs = 0n; outNs = 0n; lastReport = now;
    }
  }
}
