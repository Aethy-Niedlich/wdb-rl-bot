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

const step = bonk.Physics.prototype.step;
const FPS = 30, SUB = 1;

// ---------- EXACT OBS.MJS LOGIC ----------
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
            const dist = Math.sqrt((bx - ego.x) ** 2 + (by - ego.y) ** 2) - 1.0417;
            if (dist < 10.0 && dist >= 0) {
                const nrm = Math.sqrt((bx - ego.x) ** 2 + (by - ego.y) ** 2);
                candidates.push({ dx: (bx - ego.x) / nrm * dist, dy: (by - ego.y) / nrm * dist, d: dist, is_ball: true });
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

    outBuf[baseOffset + 120] = (state.rl ?? 0) / 2000.0; outBuf[baseOffset + 121] = (state.ftu ?? -1) > 0 ? 1.0 : 0.0;
}

// ---------- EXACT JS RULE BOSS LOGIC ----------
const WIDTH = 730, HALF_W = 365, BALL_MAX_V = 600, BALL_R = 12.5;
const FLOOR_Y = 475.0, CEIL_Y = 5.0, NET_Y0 = 324.5, NET_LEFT_X = 22.5, NET_RIGHT_X = 707.5;
const GROUND_VMAX = 120.0, ACCEL_DV = 4.80, GRAV_FREE = 8.04, GRAV_UP = 3.24, BALL_GRAV = 120.0;
const UP = 4, DOWN = 8, LEFT = 1, RIGHT = 2, HEAVY = 16, GRAPPLE = 32;
const TEAM_RED = 0, TEAM_BLUE = 1;

const JUMP_MODES = [
  ['up10',   -120.0, 0, 10,   0.0, UP],
  ['low_g',  -135.0, 2,  2, 620.0, UP | GRAPPLE],
  ['high_g', -145.0, 2, 24, 620.0, UP | GRAPPLE],
  ['super2', -280.0, 2,  2, 640.0, UP | HEAVY | GRAPPLE],
];

function inNet(x, y, whose) {
  if (y < NET_Y0 - BALL_R * 0.5 || y > FLOOR_Y) return false;
  return whose === 'ours' ? (x <= NET_LEFT_X + BALL_R) : (x >= NET_RIGHT_X - BALL_R);
}
function simFlight(bx, by, bvx, bvy, horizonS = 1.6) {
  const path = [[0, bx, by, bvx, bvy]];
  let x = bx, y = by, vx = bvx, vy = bvy;
  const dt = 1 / 30, n = Math.max(1, Math.round(horizonS / dt));
  for (let i = 1; i <= n; i++) {
    vy += BALL_GRAV * dt; x += vx * dt; y += vy * dt;
    if (y > FLOOR_Y - BALL_R) { y = FLOOR_Y - BALL_R; if (vy > 0) vy = 0; }
    else if (y < CEIL_Y + BALL_R) { y = CEIL_Y + BALL_R; if (vy < 0) vy = 0; }
    if (y < NET_Y0) {
      if (x < NET_LEFT_X + BALL_R) { x = NET_LEFT_X + BALL_R; if (vx < 0) vx = 0; }
      else if (x > NET_RIGHT_X - BALL_R) { x = NET_RIGHT_X - BALL_R; if (vx > 0) vx = 0; }
    }
    path.push([i * dt, x, y, vx, vy]);
    if (inNet(x, y, 'ours') || inNet(x, y, 'theirs')) break;
  }
  return path;
}
function expectedBallAt(traj, fi) {
  if (!traj || !traj.length) return null;
  for (let idx = 0; idx < traj.length; idx++) {
    const row = traj[idx];
    if (row[0] >= fi) {
      if (idx === 0 || row[0] === fi) return [row[5], row[6]];
      const prev = traj[idx - 1];
      const a = (fi - prev[0]) / Math.max(1, row[0] - prev[0]);
      return [prev[5] + a * (row[5] - prev[5]), prev[6] + a * (row[6] - prev[6])];
    }
  }
  const last = traj[traj.length - 1];
  return [last[5], last[6]];
}
const brakeDir = (vx) => (vx > 4 ? LEFT : vx < -4 ? RIGHT : 0);
const mirrorBits = (bits) => {
    let out = 0;
    if (bits & LEFT) out |= RIGHT;
    if (bits & RIGHT) out |= LEFT;
    if (bits & UP) out |= UP;
    if (bits & DOWN) out |= DOWN;
    if (bits & HEAVY) out |= HEAVY;
    if (bits & GRAPPLE) out |= GRAPPLE;
    return out;
};

class JsRuleBoss {
  constructor(enablePlaybook, rushKickoff, stride, aggro = false, randomDelay = false) {
    this.enablePlaybook = enablePlaybook; this.rushKickoff = rushKickoff; this.stride = Math.max(1, stride);
    this.aggro = aggro; this.randomDelay = randomDelay; this.reset();
  }
  reset() {
    this.lastBits = 0; this.holdTicks = 0; this.grabStartDist = 0;
    this.noRegrabUntil = -1; this.ownThrowUntil = -1; this.jump = null; this.jumpT = 0;
    this.lastJumpEnd = -99; this.clipIdx = null; this.clipFrame = 0; this.koStop = null; this.clipCd = 0;
    this.rushDelay = (this.randomDelay && Math.random() < 0.35) ? (5 + Math.floor(Math.random() * 20)) : 0;
  }
  ballNearest(ox, oy, bx, by) {
    const dist = Math.hypot(bx - ox, by - oy), bd = dist - BALL_R;
    if (bd > 112 || dist < 32) return false;
    const od = Math.min(Math.max(0, FLOOR_Y - oy), Math.max(0, 365 - ox), Math.max(0, ox), Math.max(0, oy - CEIL_Y));
    return bd <= od - 4;
  }
  safePerpGrab(ox, oy, ovx, ovy, flight, t0, still) {
    const f0 = flight[Math.min(t0, flight.length - 1)];
    const dist0 = Math.hypot(f0[1] - ox, f0[2] - oy);
    if (still) return dist0 >= 32;
    const radV = ((f0[1] - ox) * (f0[3] - ovx) + (f0[2] - oy) * (f0[4] - ovy)) / Math.max(1, dist0);
    if (radV < -180 && dist0 < 76) return false;
    if (dist0 < 40 && radV < -65) return false;
    let inAir = oy < 454.5, mx = ox, my = oy, vx = ovx, vy = ovy;
    const dt = 1 / 30, end = Math.min(flight.length, t0 + 10);
    for (let i = t0 + 1; i < end; i++) {
      if (inAir) { vy += GRAV_FREE; my = Math.min(463, my + vy * dt); if (my >= 462.5) { vy = 0; inAir = false; } }
      mx = Math.max(12, Math.min(353, mx + vx * dt));
      if (Math.hypot(flight[i][1] - mx, flight[i][2] - my) - 24.5 < 5.5) return false;
    }
    return true;
  }
  simMotion(ox, oy, ovx, ovy, flight, h, holdTicks, jspec = null) {
    let onFloor = oy >= 454.5, vx = ovx, vy = ovy, mx = ox, my = oy;
    if (jspec && onFloor) { vy = jspec[1]; onFloor = false; }
    const dt = 1 / 30, limit = Math.min(flight.length, 26), hut = jspec ? jspec[3] : 0;
    let minC = Math.hypot(flight[0][1] - mx, flight[0][2] - my) - 24.5;
    for (let i = 1; i < limit; i++) {
      if (i <= holdTicks && h !== 0) vx += h * ACCEL_DV;
      else if (h === 0) vx = vx > 0 ? Math.max(0, vx - ACCEL_DV) : Math.min(0, vx + ACCEL_DV);
      if (onFloor) vx = Math.max(-GROUND_VMAX, Math.min(GROUND_VMAX, vx));
      mx = Math.max(12, Math.min(353, mx + vx * dt));
      if (!onFloor) {
        vy += (jspec && i <= hut) ? GRAV_UP : GRAV_FREE;
        my += vy * dt;
        if (my >= 462.5) { my = 463; vy = 0; onFloor = true; }
        else if (my < 17) { my = 17; vy = 0; }
      }
      const c = Math.hypot(flight[i][1] - mx, flight[i][2] - my) - 24.5;
      if (c < minC) minC = c;
    }
    return minC;
  }
  planInterceptJump(ox, oy, ovx, flight, stamina, deadline, still) {
    const killM = still ? 4 : 8.5, dt = 1 / 30;
    let best = null;
    for (let ij = 0; ij < JUMP_MODES.length; ij++) {
      const [jname, vy0, bt, hut, minSt, jbits] = JUMP_MODES[ij];
      if (stamina < minSt) continue;
      for (const dh of [0, -1, 1]) {
        let mx = ox, my = oy, vx = ovx, vy = vy0, found = null;
        const limit = Math.min(flight.length, 42);
        for (let i = 1; i < limit; i++) {
          const [t, bx, by] = flight[i];
          if (t > deadline) break;
          if (i > bt && dh !== 0) vx += dh * ACCEL_DV;
          mx = Math.max(12, Math.min(353, mx + vx * dt));
          vy += i <= hut ? GRAV_UP : GRAV_FREE;
          my += vy * dt;
          if (my >= 462.5) break;
          if (my < 17) { my = 17; vy = 0; }
          if (jname === 'super2' && by > 380 && i > 6) continue;
          const dist = Math.hypot(bx - mx, by - my);
          if (dist - 24.5 < killM) break;
          if (i >= bt + 3) {
            const bd = dist - BALL_R;
            const od = Math.min(Math.max(0, FLOOR_Y - my), Math.max(0, 365 - mx), Math.max(0, mx), Math.max(0, my - CEIL_Y));
            if (bd <= 110 && dist >= (still ? 32 : 42) && bd <= od - 4 && this.safePerpGrab(mx, my, vx, vy, flight, i, still)) {
              found = [t, my < by - 35 ? -0.1 : 0];
              break;
            }
          }
        }
        if (!found) continue;
        const cost = found[0] + ij * 0.03 + (dh !== 0 ? 0.01 : 0) + found[1];
        if (!best || cost < best.cost) best = { type: jname, vy0, bt, hut, jbits, dh, t: found[0], cost };
      }
    }
    return best;
  }
  airSteer(ox, oy, ovx, ovy, flight, still, holdUp) {
    const killM = still ? 4 : 8.5, dt = 1 / 30, limit = Math.min(flight.length, 16);
    let bestH = 0, bestSc = -1e9;
    for (const h of [0, -1, 1]) {
      let x = ox, y = oy, vx = ovx, vy = ovy, minC = 1e9, sc = null;
      for (let i = 1; i < limit; i++) {
        const [t, bx, by] = flight[i];
        if (h !== 0) vx += h * ACCEL_DV;
        vy += holdUp ? GRAV_UP : GRAV_FREE;
        x = Math.max(12, Math.min(353, x + vx * dt));
        y = Math.min(463, y + vy * dt);
        const d = Math.hypot(bx - x, by - y);
        minC = Math.min(minC, d - 24.5);
        if (minC < killM) break;
        const bd = d - BALL_R, od = Math.min(Math.max(0, FLOOR_Y - y), Math.max(0, 365 - x), Math.max(0, x), Math.max(0, y - CEIL_Y));
        if (sc === null && bd <= 110 && d >= 42 && bd <= od - 4 && this.safePerpGrab(x, y, vx, vy, flight, i, still)) sc = 500 - 100 * t;
      }
      if (minC < killM) continue;
      if (sc === null) {
        const [, bxE, byE] = flight[limit - 1];
        sc = -Math.hypot(bxE - x, Math.max(40, byE - 60) - y) * 0.5 + Math.min(minC, 40) * 0.4;
      }
      if (sc > bestSc) { bestSc = sc; bestH = h; }
    }
    return bestH;
  }
  releaseValue(bx, by, bvx, bvy, meX, meY, meVx, meVy, ex, ey) {
    let v = -100, crossed = false, mx = meX, my = meY, mvx = meVx, mvy = meVy, inAir = my < 454.5;
    const dt = 1 / 30;
    for (const [t, qx, qy, qvx, qvy] of simFlight(bx, by, bvx, bvy, 1.5)) {
      if (t > 0) {
        mvx = mvx > 0 ? Math.max(0, mvx - ACCEL_DV) : Math.min(0, mvx + ACCEL_DV);
        mx = Math.max(12, Math.min(353, mx + mvx * dt));
        if (inAir) { mvy += GRAV_FREE; my = Math.min(463, my + mvy * dt); if (my >= 462.5) { inAir = false; mvy = 0; } }
      }
      if (inNet(qx, qy, 'ours')) return -1000;
      if (t < 0.9 && Math.hypot(qx - mx, qy - my) - 24.5 < 10) return -1000;
      if (inNet(qx, qy, 'theirs')) return Math.max(v, 1000 - t * 100);
      if (qx > 385) {
        if (!crossed) { crossed = true; v = Math.max(v, 100); }
        const sp = Math.hypot(qvx, qvy);
        if (qx > 460 && sp > 150) v = Math.max(v, 320);
        const dE = Math.hypot(qx - ex, qy - ey);
        if (dE < 65) v = Math.max(v, 320 + 500 * (1 - dE / 65) * (1 - Math.min(1, t / 0.7)) * Math.min(1, sp / 250));
      } else if (crossed) return v - 200;
    }
    return v;
  }
  planRelease(ox, oy, ovx, ovy, bx, by, bvx, bvy, ex, ey) {
    const rx = bx - ox, ry = by - oy, r = Math.hypot(rx, ry) || 1;
    const w = (rx * (bvy - ovy) - ry * (bvx - ovx)) / (r * r), th0 = Math.atan2(ry, rx);
    const nowV = this.releaseValue(bx, by, bvx, bvy, ox, oy, ovx, ovy, ex, ey);
    let bestV = nowV;
    for (const t of [0.06, 0.12, 0.20, 0.30, 0.42, 0.55]) {
      const th = th0 + w * t, mx = Math.max(12, Math.min(353, ox + ovx * t)), my = Math.min(463, oy + ovy * t + 120 * t * t);
      const v = this.releaseValue(mx + r * Math.cos(th), my + r * Math.sin(th), ovx - Math.sin(th) * w * r, ovy + Math.cos(th) * w * r, mx, my, ovx, ovy, ex, ey) - 140 * t;
      if (v > bestV) bestV = v;
    }
    return [nowV, bestV];
  }
  safetyLayer(ox, oy, ovx, ovy, flight, bits, stamina, still, stepNum) {
    const onFloor = oy >= 454.5, h = (bits & RIGHT ? 1 : 0) - (bits & LEFT ? 1 : 0), killM = still ? 4 : 10;
    const planned = this.simMotion(ox, oy, ovx, ovy, flight, h, 10);
    if (planned >= killM && !(ox < 57 && h < 0)) return bits;
    const bx0 = flight[0][1], away = bx0 > ox ? -1 : 1;
    let bestC = -1e9, bestH = 0;
    for (const hh of new Set([0, away, -away])) {
      let c = this.simMotion(ox, oy, ovx, ovy, flight, hh, 26);
      if (hh < 0 && ox < 60 && bx0 > ox) c -= 22;
      if (c > bestC) { bestC = c; bestH = hh; }
    }
    if (onFloor && bestC < killM + 10 && stepNum - this.lastJumpEnd > 8) {
      let bestJ = null;
      for (const spec of [JUMP_MODES[0], JUMP_MODES[1]]) {
        if (stamina < spec[4]) continue;
        for (const hh of new Set([0, away, -away])) {
          const jc = this.simMotion(ox, oy, ovx, ovy, flight, hh, 18, spec);
          if (jc > bestC + 3 && (!bestJ || jc > bestJ[0])) bestJ = [jc, spec, hh];
        }
      }
      if (bestJ) {
        const [, spec, hh] = bestJ;
        this.jump = { type: spec[0], vy0: spec[1], bt: spec[2], hut: spec[3], jbits: spec[5], dh: hh, grab: true };
        this.jumpT = 1;
        return spec[5];
      }
    }
    if (bestC > planned || (ox < 57 && h < 0)) return bestH === 0 ? brakeDir(ovx) : (bestH < 0 ? LEFT : RIGHT);
    return bits;
  }
  act(state, oppId, selfId, stepNum) {
    if (state.ftu >= 0) return 0;
    const o = state.discs[String(oppId)];
    if (!o || !o.alive) { this.reset(); return 0; }
    if (this.stride > 1 && (stepNum % this.stride !== 0) && !o.holdingBall) return this.lastBits;
    const out = this._actCore(state, o, selfId, stepNum);
    this.lastBits = out;
    return out;
  }
  _actCore(state, o, selfId, stepNum) {
    const e = state.discs[String(selfId)] || {}, b = state.ball, isRed = o.team === TEAM_RED;
    const cx = (x) => (isRed ? WIDTH - x : x), cvx = (v) => (isRed ? -v : v);
    const ox = cx(o.x), oy = o.y, ovx = cvx(o.xv), ovy = o.yv;
    const bx = cx(b.x), by = b.y, bvx = cvx(b.xv), bvy = b.yv;
    const ex = e.alive ? cx(e.x) : 520, ey = e.alive ? e.y : 463;
    const stamina = o.stamina ?? 1000, onFloor = oy >= 454.5, holding = !!o.holdingBall;
    const dist = Math.hypot(bx - ox, by - oy);

    if (holding) {
      if (this.holdTicks === 0) this.grabStartDist = dist;
      this.holdTicks++; this.jump = null;
      if (dist > 154 || (this.holdTicks > 6 && dist > this.grabStartDist + 35)) { this.holdTicks = 0; return 0; }
      const doRel = (mb = 0) => {
        this.holdTicks = 0; this.noRegrabUntil = stepNum + 12; this.ownThrowUntil = stepNum + 45;
        return isRed ? mirrorBits(mb) : mb;
      };
      const radV = ((bx - ox) * (bvx - ovx) + (by - oy) * (bvy - ovy)) / Math.max(1, dist);
      const bspd = Math.hypot(bvx, bvy);
      if ((dist < 38 && radV < -25) || dist < 30) return doRel((bx < ox ? RIGHT : LEFT) | (by > oy && oy < 452 ? UP : 0));
      const [nowV, bestV] = this.planRelease(ox, oy, ovx, ovy, bx, by, bvx, bvy, ex, ey);
      if (this.aggro && this.holdTicks >= 2 && (nowV >= 450 || (nowV >= 190 && bvx >= 180 && nowV >= bestV - 40))) return doRel(0);
      if (this.holdTicks >= 3 && (nowV >= 650 || (nowV >= 280 && bvx >= 250 && nowV >= bestV - 30))) return doRel(0);
      if (this.holdTicks >= 16 && nowV >= 160 && bvx >= 210) return doRel(0);
      if (this.holdTicks >= 28 && nowV >= 90 && bvx >= 150) return doRel(0);
      if (this.holdTicks >= 24 && bspd < 70 && dist >= 44 && radV > -15 && nowV > -900) return doRel(0);
      if ((stamina <= 560 || this.holdTicks > 55) && nowV > -900) return doRel(0);
      if (stamina <= 525 || this.holdTicks > 80) return doRel((bx < ox ? RIGHT : LEFT) | (by > oy && oy < 452 ? UP : 0));
      let bits = GRAPPLE;
      if (ox < 80) { bits |= RIGHT; if (oy < 452) bits |= UP; }
      else {
        const dx = bx - ox, dy = by - oy, cross = dx * bvy - dy * bvx;
        let px, py;
        if (bspd < 45 || Math.abs(cross) < 1e-2) {
          [px, py] = bx >= ox ? [-dy, dx] : [dy, -dx];
          if (by > 410) { px = 1; py = -1; }
        } else {
          [px, py] = cross >= 0 ? [-dy, dx] : [dy, -dx];
        }
        if (!(px < 0 && ox < 85)) bits |= px < 0 ? LEFT : RIGHT;
        if (py < 0 && oy < 452) bits |= UP;
        else if (py > 0 && by < oy - 20 && oy < 395) bits |= DOWN;
      }
      return isRed ? mirrorBits(bits) : bits;
    }

    this.holdTicks = 0;
    const flight = simFlight(bx, by, bvx, bvy, 1.6);
    const still = stepNum < 90 && Math.hypot(bvx, bvy) < 40;
    const ownThrow = stepNum < this.noRegrabUntil || (stepNum < this.ownThrowUntil && bvx > 55);
    const bn = this.ballNearest(ox, oy, bx, by);
    const minD = (still || Math.hypot(bvx, bvy) <= 120) ? 32 : 42;

    if (this.jump) {
      const j = this.jump; this.jumpT++;
      let bits = 0; const holdUp = this.jumpT <= j.hut;
      if (this.jumpT <= j.bt) {
        bits = j.jbits;
        if (j.dh !== 0 && (j.type === 'super2' || j.type === 'high_g')) bits |= j.dh > 0 ? RIGHT : LEFT;
      } else {
        if (holdUp) bits |= UP;
        if (!onFloor) {
          if (j.grab && !ownThrow && this.jumpT > j.bt + 2 && bn && dist >= minD && stamina >= 540 && this.safePerpGrab(ox, oy, ovx, ovy, flight, 0, still)) {
            this.jump = null; this.lastJumpEnd = stepNum; return isRed ? mirrorBits(GRAPPLE) : GRAPPLE;
          }
          const ha = this.airSteer(ox, oy, ovx, ovy, flight, still, holdUp);
          if (ha < 0) bits |= LEFT; else if (ha > 0) bits |= RIGHT;
        }
      }
      if ((onFloor && this.jumpT > j.bt + 4) || this.jumpT > 60) { this.jump = null; this.lastJumpEnd = stepNum; }
      return isRed ? mirrorBits(bits) : bits;
    }

    if (!onFloor && (bx <= 385 || stepNum < 75) && bn && dist >= minD && !ownThrow && stamina >= 540 && this.safePerpGrab(ox, oy, ovx, ovy, flight, 0, still)) {
      return isRed ? mirrorBits(GRAPPLE) : GRAPPLE;
    }

    const hitGoalPt = flight.find((q) => inNet(q[1], q[2], 'ours'));
    const ours = bx <= (this.aggro ? 405 : 380) || stepNum < 50;
    const onTheirRope = !ours && Math.hypot(ex - bx, ey - by) < 140 && dist > 160;
    if (onFloor && !ownThrow && !onTheirRope && (ours || hitGoalPt || (bx <= 380 && bvx < -40)) && stepNum - this.lastJumpEnd > 8) {
      const plan = this.planInterceptJump(ox, oy, ovx, flight, stamina, hitGoalPt ? hitGoalPt[0] - 0.03 : 1.4, still);
      if (plan) { this.jump = { ...plan, grab: true }; this.jumpT = 1; return isRed ? mirrorBits(plan.jbits) : plan.jbits; }
    }

    let spotX = 190;
    if (hitGoalPt) {
      const cp = flight.find((q) => q[1] >= 90 && q[1] <= 260) || hitGoalPt;
      spotX = Math.max(75, Math.min(280, cp[1]));
      if (onFloor && cp[2] > 370 && cp[0] <= 0.48 && Math.abs(ox - spotX) < 70 && stepNum - this.lastJumpEnd > 8) {
        const spec = stamina >= 620 ? JUMP_MODES[1] : JUMP_MODES[0];
        if (this.simMotion(ox, oy, ovx, ovy, flight, 0, 12, spec) >= 8) {
          this.jump = { type: spec[0], vy0: spec[1], bt: spec[2], hut: spec[3], jbits: spec[5], dh: 0, grab: true };
          this.jumpT = 1;
          return isRed ? mirrorBits(spec[5]) : spec[5];
        }
      }
    } else if (ours && stepNum >= this.ownThrowUntil) {
      spotX = Math.max(75, Math.min(this.aggro ? 340 : 315, bx - (this.aggro ? 42 : 55)));
    }

    let bits = 0;
    if (onFloor) {
      const dx = spotX - ox, wantV = Math.max(-GROUND_VMAX, Math.min(GROUND_VMAX, dx * 2.2));
      if (Math.abs(dx) < 8 && Math.abs(ovx) < 8) bits = 0;
      else if (wantV > ovx + 6) bits = RIGHT;
      else if (wantV < ovx - 6) bits = LEFT;
    } else {
      const ha = this.airSteer(ox, oy, ovx, ovy, flight, still, false);
      if (ha < 0) bits = LEFT; else if (ha > 0) bits = RIGHT;
    }
    bits = this.safetyLayer(ox, oy, ovx, ovy, flight, bits, stamina, still, stepNum);
    return isRed ? mirrorBits(bits) : bits;
  }
}
// ------------------------------------------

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
} else if (process.argv[2] === '--harvest') {
  const replayPath = process.argv[3];
  const outputPath = process.argv[4];
  harvestBonkverse(replayPath, outputPath);
} else {
  probeMode();
}

export function harvestBonkverse(replayPath, outputPath, egoSlot = 0) {
  const replay = JSON.parse(fs.readFileSync(replayPath, 'utf8'));
  const byTick = decodeInputs(replay.inputs);
  
  let state = JSON.parse(JSON.stringify(replay.startingState));
  const outLines = [];
  
  outLines.push(JSON.stringify({ type: "meta", tool: "bonkverse-harvester", savedAt: new Date().toISOString() }));
  
  let tick = 0;
  while (state.fte !== 0) {
    const inputs = byTick[tick] || [];
    state = step.call(bonk.Physics, state, inputs, null, FPS, replay.gameSettings, SUB);
    if (!state || !state.discs) break;
    
    const bodies = [];
    for (let b of state.physics.bodies) {
      if (b && b.s) bodies.push([b.id, b.p[0], b.p[1], b.lv[0], b.lv[1], b.s.r || null]);
    }
    
    const joints = [];
    if (state.physics.joints) {
      for (let j of state.physics.joints) {
        if (j[0] === 3) joints.push([3, j[1], j[2], j[3]]);
      }
    }
    
    const logLine = { n: tick, t: tick * 33.3, b: bodies };
    if (joints.length) logLine.j = joints;
    outLines.push(JSON.stringify(logLine));
    
    if (inputs[egoSlot]) {
      const act = inputs[egoSlot];
      if (act.left) outLines.push(JSON.stringify({ k: "down", code: "KeyA", n: tick }));
      if (act.right) outLines.push(JSON.stringify({ k: "down", code: "KeyD", n: tick }));
      if (act.up) outLines.push(JSON.stringify({ k: "down", code: "KeyW", n: tick }));
      if (act.down) outLines.push(JSON.stringify({ k: "down", code: "KeyS", n: tick }));
      if (act.action) outLines.push(JSON.stringify({ k: "down", code: "Space", n: tick }));
      if (act.action2) outLines.push(JSON.stringify({ k: "down", code: "KeyT", n: tick }));
    }
    
    tick++;
    if (tick > 3000) break;
  }
  
  fs.writeFileSync(outputPath, outLines.join('\n') + '\n');
  console.log(`Saved harvested replay to ${outputPath}`);
}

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
  
  // 26 observed masks mapped to 0..25, rest fallback to 0
  const OBSERVED_MASKS = [0, 1, 2, 4, 5, 6, 8, 9, 10, 16, 17, 18, 20, 21, 22, 24, 25, 26, 32, 33, 34, 36, 37, 38, 40, 48];
  const VOCAB = vocabPath ? JSON.parse(fs.readFileSync(vocabPath, 'utf8')).vocab : OBSERVED_MASKS;
  
  const OBS_DIM = 122;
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
    if (!env) { doneBuf[i] = 1; rewBuf[i] = 0; rlBuf[i] = 0; buildObs(null, 0, 0, obsBuf, i * OBS_DIM); return; }
    const prev = env.state;
    
    if (!prev || prev.fte === 0) {
      doneBuf[i] = 1; rewBuf[i] = 0; rlBuf[i] = (prev?.rl ?? 0) | 0; buildObs(prev, env.egoSlot, env.lastMask, obsBuf, i * OBS_DIM); return;
    }
    
    const prevAlive = prev.discs[env.egoSlot] != null;
    const mask = VOCAB[actionId] !== undefined ? VOCAB[actionId] : 0;
    env.lastMask = mask;
    
    const inp = new Array(prev.discs.length);
    if (env.egoSlot >= 0 && env.egoSlot < inp.length) inp[env.egoSlot] = maskToAct(mask);
    
    const oppSlot = env.egoSlot === 0 ? 1 : 0;
    const oppMask = env.boss.act(prev, oppSlot, env.egoSlot, env.stepCount);
    if (prev.discs[oppSlot]) inp[oppSlot] = maskToAct(oppMask);
    
    const next = step.call(bonk.Physics, prev, inp, null, FPS, env.gameSettings, SUB);
    if (!next || !next.discs) { doneBuf[i] = 1; rewBuf[i] = 0; buildObs(null, 0, 0, obsBuf, i * OBS_DIM); return; }
    
    env.state = next;
    env.stepCount++;
    
    const prevFte = prev.fte;
    const nextFte = next.fte;
    const nextAlive = next.discs[env.egoSlot] != null;
    const nextBall = next.physics.bodies.find(b => b && b.s && b.s.n === 'DeathBall');
    
    // --- EXACT REWARD SHAPING FROM TURBO BRIDGE ---
    let reward = 0.0;
    let isTrunc = 0;
    let isDone = 0;

    if (prevAlive && !nextAlive) { reward -= 3.0; isDone = 1; process.stderr.write(`Env ${i} DIED!\n`); }
    if (nextFte === 0 && nextAlive) { reward += 6.0 + 1.5 * Math.max(0, 1 - next.rl / MAX_ROUND_TICKS); isDone = 1; process.stderr.write(`Env ${i} WON!\n`); }
    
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
        } else {
            const dPrev = Math.hypot(prevBall.p[0] - prevEgo.x, prevBall.p[1] - prevEgo.y);
            const dist = Math.hypot(nextBall.p[0] - ego.x, nextBall.p[1] - ego.y);
            if (dist > 65 && bspd < 480) reward += 0.005 * Math.max(-3, Math.min(3, dPrev - dist));
        }
    }

    if (!isDone && ((prevFte === -1 && nextFte >= 0) || (next.rl > MAX_ROUND_TICKS))) { isTrunc = 1; isDone = 1; }
    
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
        let egoSlot = cached.discs.findIndex(d => d !== null && d.team === desc.ego_team);
        if (egoSlot === -1) egoSlot = cached.discs.findIndex(d => d !== null);
        return { state: cached, egoSlot, gameSettings: cached.gameSettings, boss: new JsRuleBoss(true, true, 1, false, false), stepCount: 0, lastMask: 0 };
      }

      const players = desc.players ?? [{id: 0, team: 2}, {id: 1, team: 3}];
      const settings = desc.settings ?? { tea: true, mo: 'sp', bal: 1, gt: 1, wl: 1, q: 1, map: RAW_MAP };
      
      let s = bonk.Physics.createNewState(players, RAW_MAP, seed, false, null, settings, false);
      
      for (let k = 0; k < 91; k++) {
        if (!s || s.fte === 0) break;
        s = step.call(bonk.Physics, s, [], null, FPS, settings, SUB);
      }
      
      s.gameSettings = settings; 
      roundStartCache.set(cacheKey, s);
      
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
