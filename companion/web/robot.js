// JARVIS's body: one 3D robot, built and animated here.
//
// Every pose is a set of numbers ("channels": head turn, elbow bend, eye height...). A state such as
// "thinking" says where each channel should be; springs carry the robot there, so states blend and never snap.
// Gestures (wave, stretch, jump...) are short overlays on top of the state.
import * as THREE from 'three';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';

const AMBER = new THREE.Color('#ffae42');
// JARVIS himself: pink at the top, pearl in the middle, mint at the feet. Each agent has its own colour and prop.
const agent = (colour, light, prop) => ({ top: colour, middle: '#fbfcff', bottom: colour, light, eye: light, core: '#ffffff', heart: light, prop });
const SKINS = {
  jarvis: { top: '#ff8fc0', middle: '#fff3f5', bottom: '#74ebb2', light: '#3dffa8', eye: '#6dffc0', core: '#e9fff5', heart: '#ff4f9a' },
  scout: agent('#6fb4ff', '#8fd0ff', 'lens'), dj: agent('#b17dff', '#d9b8ff', 'headphones'), tube: agent('#ff6464', '#ffa6a0', 'play'),
  sage: agent('#45cfa8', '#8dfadb', 'cap'), clipper: agent('#ff9d3f', '#ffd199', 'clapper'), penny: agent('#f7c52e', '#ffe98a', 'letter'),
  dash: agent('#74cf4b', '#c2ff9b', 'bolt'), vera: agent('#aab4cc', '#dfe8ff', 'check'),
};
const { sin, cos, abs, PI, max, min, pow, sign, sqrt, exp } = Math;
const clamp = (v, a = 0, b = 1) => max(a, min(b, v));
const smooth = (v) => { v = clamp(v); return v * v * (3 - 2 * v); };
const pulse = (p, a, b, c, d) => smooth((p - a) / (b - a)) * (1 - smooth((p - c) / (d - c)));   // up a-b, down c-d

// ------------------------------------------------------------------ rest pose (hovering, arms relaxed)
const REST = {
  y: 0, x: 0, yaw: 0, lean: 0, pitch: 0, squash: 0, size: 1,
  headYaw: 0, headPitch: 0, headRoll: 0, headUp: 0,
  lOut: .42, lFwd: .1, lBend: .35, lUp: 0, rOut: .42, rFwd: .1, rBend: .35, rUp: 0,
  lLeg: .28, rLeg: .28, lFoot: .1, rFoot: .1, legOut: .1,
  turn: 0, eyeW: 40, eyeTop: 52, eyeBot: 52, eyeRound: 9, eyeTilt: 0, eyeX: 0, eyeY: 0, eyeGap: 108, wink: 0,
  mouthW: 20, mouthH: 0, mouthCurve: 8, mouth: 0,
  glow: 1, amber: 0, ears: 0, gaze: 1, bob: 1, ring: 1, cards: 0, orbit: 0, dots: 0, sparks: 0, zzz: 0, sit: 0,
  love: 0, dizzy: 0, blush: 0, hearts: 0, notes: 0, balls: 0,
};
const SOFT = { eyeTop: 260, eyeBot: 260, eyeW: 260, eyeX: 220, eyeY: 220, mouthH: 500, mouthW: 300, mouth: 220, ears: 300 };

const HAPPY_EYES = { eyeW: 50, eyeTop: 46, eyeBot: -24, eyeRound: 10 };
const CLOSED_EYES = { eyeW: 46, eyeTop: -12, eyeBot: 22, eyeRound: 7 };

// how he looks while nothing happens, by feeling (mood.py decides which)
const FEELINGS = {
  playful: (t) => ({ eyeTop: 56, eyeBot: 44, eyeW: 44, mouth: 1, mouthW: 18, mouthH: 5, mouthCurve: 12, headRoll: .1 * sin(t * 1.3), y: .03 * abs(sin(t * 2.2)) }),
  content: () => ({ eyeBot: 40, mouth: .8, mouthW: 15, mouthCurve: 9 }),
  proud: () => ({ ...HAPPY_EYES, headPitch: -.12, mouth: 1, mouthW: 20, mouthCurve: 13, lOut: .95, lFwd: -.1, lBend: 1.7, rOut: .95, rFwd: -.1, rBend: 1.7 }),
  loved: (t) => ({ ...HAPPY_EYES, blush: 1, mouth: 1, mouthW: 16, mouthCurve: 13, headRoll: .12 * sin(t * .9), hearts: .8 }),
  dizzy: (t) => ({ dizzy: 1, headRoll: .18 * sin(t * 2.2), lean: .07 * sin(t * 1.9), mouth: 1, mouthW: 14, mouthCurve: -4 }),
  sulky: () => ({ eyeTop: 16, eyeBot: 42, eyeTilt: .2, headYaw: .3, headPitch: .1, mouth: 1, mouthW: 15, mouthCurve: -9, lFwd: .95, lBend: 1.9, lOut: .1, rFwd: .95, rBend: 1.9, rOut: .1, gaze: .35 }),
  bored: (t) => ({ eyeTop: 18, eyeBot: 42, headRoll: .17, headPitch: .08, eyeX: 16 * sin(t * .5), mouth: .9, mouthW: 15, mouthCurve: 0, gaze: .5 }),
  curious: (t) => ({ eyeTop: 62, eyeBot: 58, eyeW: 44, headRoll: .17 * sin(t * .37), mouth: .8, mouthW: 9, mouthH: 5, mouthCurve: 0 }),
  drowsy: (t) => ({ eyeTop: 22 + 8 * sin(t * .7), eyeBot: 38, headPitch: .1 + .04 * sin(t * .7), glow: .85, mouth: .7, mouthW: 10, mouthCurve: 2 }),
};

// ------------------------------------------------------------------ states: where the channels should be at time t
const STATES = {
  idle: (t, r) => ({
    headYaw: .16 * sin(t * .43) * smooth(sin(t * .21) * 2), headRoll: .03 * sin(t * .6),
    lFwd: .1 + .05 * sin(t * 1.1), rFwd: .1 + .05 * sin(t * 1.1 + .6), mouth: .0,
    ...FEELINGS[r.feeling]?.(t),
  }),
  curious: (t) => ({
    headRoll: .24, headPitch: -.06, headUp: .04, eyeTop: 64, eyeBot: 62, eyeW: 46, pitch: .08,
    lBend: 1.1, lFwd: .5, mouth: .9, mouthW: 9, mouthH: 7, mouthCurve: 0, sparks: .0,
  }),
  listening: (t, r) => ({
    headRoll: .13, headPitch: -.03, pitch: .12, eyeTop: 60 + 8 * r.level, eyeBot: 58, eyeW: 43,
    rOut: 1.35, rFwd: .35, rBend: .1, rUp: 1.55, lOut: .35, ears: .55 + .45 * sin(t * 4) * .4 + r.level, glow: 1.15, bob: .6,
  }),
  thinking: (t) => ({
    headRoll: -.13, headYaw: .2, headPitch: -.16, eyeX: 15 + 5 * sin(t * .9), eyeY: -17, eyeTop: 44, eyeBot: 40,
    rOut: .16, rFwd: 1.05, rBend: 2.0, lOut: .2, lFwd: .5, lBend: 1.5, mouth: .9, mouthW: 15, mouthCurve: -2,
    dots: 1, gaze: .15, bob: .6,
  }),
  researching: (t) => ({
    headYaw: .3 * sin(t * 1.1), headPitch: .05, eyeX: 20 * sin(t * 1.1), eyeTop: 36, eyeBot: 44, eyeW: 44, eyeTilt: .08,
    lOut: .75, lFwd: .95, lBend: .8 + .2 * sin(t * 2.3), rOut: .75, rFwd: .95, rBend: .8 + .2 * sin(t * 2.3 + 2),
    cards: 1, glow: 1.2, gaze: .1, bob: .6,
  }),
  working: (t) => ({
    headPitch: .15, eyeTop: 24, eyeBot: 42, eyeW: 45, eyeTilt: .13, eyeY: 9 + 2 * sin(t * 2), pitch: .07,
    lOut: .3, lFwd: 1.05 + .16 * sin(t * 9), lBend: .75, rOut: .3, rFwd: 1.05 + .16 * sin(t * 9 + PI), rBend: .75,
    orbit: 1, glow: 1.15, gaze: .1, bob: .4,
  }),
  speaking: (t, r) => ({
    headPitch: -.03 + .05 * sin(t * 3.1), headRoll: .05 * sin(t * 1.7), headYaw: .06 * sin(t * 1.3),
    lOut: .6, lFwd: .5 + .2 * sin(t * 2.1), lBend: 1.0 + .3 * sin(t * 2.6),
    rOut: .6, rFwd: .5 + .2 * sin(t * 1.9 + 2), rBend: 1.0 + .3 * sin(t * 2.4 + 1),
    eyeTop: 48, eyeBot: 46, mouth: 1, mouthW: 21 + 7 * r.talk, mouthH: 3 + 21 * r.talk, mouthCurve: 7, glow: 1 + .25 * r.talk,
  }),
  happy: (t) => ({
    ...HAPPY_EYES, headRoll: .12 * sin(t * 5), y: .1 * abs(sin(t * 5)), mouth: 1, mouthW: 22, mouthH: 11, mouthCurve: 15,
    lOut: 1.55, lFwd: .4, lBend: 0, lUp: 1.0 + .3 * sin(t * 10), rOut: 1.55, rFwd: .4, rBend: 0, rUp: 1.0 + .3 * sin(t * 10 + 1),
    sparks: 1, glow: 1.3, bob: .4,
  }),
  confused: (t) => ({
    headRoll: -.27 + .03 * sin(t * 1.6), headYaw: -.1, eyeTop: 50, eyeBot: 48, eyeTilt: -.14, wink: .35, mouth: 1, mouthW: 17, mouthCurve: -7,
    rOut: 1.4, rFwd: .45, rBend: .1, rUp: 1.6 + .12 * sin(t * 7), lOut: .7, lFwd: .5, lBend: 1.2, gaze: .5,
  }),
  sleepy: (t) => ({
    eyeTop: 10 + 7 * sin(t * .8), eyeBot: 32, eyeW: 45, headPitch: .17 + .06 * sin(t * .8), headRoll: .09 * sin(t * .5), y: -.06,
    lOut: .2, rOut: .2, lBend: .2, rBend: .2, glow: .7, gaze: .25, bob: .6, mouth: .6, mouthW: 9, mouthCurve: -2,
  }),
  sleeping: (t) => ({
    ...CLOSED_EYES, sit: 1, y: -.34 + .012 * sin(t * 1.3), squash: .018 * sin(t * 1.3), headPitch: .3 + .025 * sin(t * 1.3), headRoll: .17,
    lOut: .3, lFwd: .62, lBend: .7, rOut: .3, rFwd: .62, rBend: .7, lLeg: 1.42, rLeg: 1.42, lFoot: -.1, rFoot: -.1, legOut: .3,
    glow: .32, ears: -.5, gaze: 0, bob: 0, ring: .35, zzz: 1,
  }),
  error: (t) => ({
    eyeTop: 42, eyeBot: 44, eyeTilt: -.22, headPitch: .09, headRoll: .07 * sin(t * 1.5), mouth: 1, mouthW: 18, mouthCurve: -10,
    lOut: .3, lFwd: .9, lBend: 1.75, rOut: .3, rFwd: .9, rBend: 1.75, amber: 1, sparks: .8, glow: 1.1 + .25 * sin(t * 4), gaze: .5,
  }),
  notification: (t) => ({
    headPitch: -.1, headUp: .05, eyeTop: 62, eyeBot: 58, eyeW: 45, rOut: 1.5, rFwd: .4, rBend: 0, rUp: 1.1 + .15 * sin(t * 6),
    sparks: 1, glow: 1.3, mouth: 1, mouthW: 16, mouthH: 6, mouthCurve: 9,
  }),
  dragged: (t) => ({
    eyeTop: 64, eyeBot: 62, eyeW: 45, lOut: 1.4, rOut: 1.4, lUp: .7 + .2 * sin(t * 9), rUp: .7 + .2 * sin(t * 9 + 2), lBend: 0, rBend: 0, lLeg: -.1, rLeg: -.1,
    mouth: 1, mouthW: 10, mouthH: 9, mouthCurve: 0, bob: .2,
  }),
};

// ------------------------------------------------------------------ gestures: [seconds, (progress 0-1, time) => changes]
const GESTURES = {
  wave: [2.0, (p, t) => { const k = pulse(p, 0, .18, .8, 1); return { add: { rOut: 1.05 * k, rFwd: .35 * k, rBend: -.3 * k, rUp: k * (1.15 + .42 * sin(t * 13)), headRoll: .1 * k }, face: [HAPPY_EYES, k] }; }],
  jump: [1.1, (p) => { const up = sin(clamp((p - .18) / .55) * PI), c = pulse(p, 0, .1, .14, .26) + .8 * pulse(p, .7, .78, .8, 1);
    return { add: { y: .42 * up - .08 * c, squash: -.12 * c + .07 * up, lOut: 1.2 * up, rOut: 1.2 * up, lUp: .9 * up, rUp: .9 * up, lFwd: .3 * up, rFwd: .3 * up, lLeg: .5 * up, rLeg: .5 * up }, face: [HAPPY_EYES, pulse(p, .05, .2, .85, 1)] }; }],
  stretch: [2.6, (p, t) => { const k = pulse(p, 0, .35, .7, 1); return { add: { lOut: 1.35 * k, rOut: 1.35 * k, lUp: .75 * k, rUp: .75 * k, lBend: -.3 * k, rBend: -.3 * k, lFwd: .2 * k, rFwd: .2 * k, squash: .07 * k, headPitch: -.2 * k, y: .05 * k, lean: .05 * sin(t * 9) * k }, face: [CLOSED_EYES, pulse(p, .05, .3, .65, .85)] }; }],
  yawn: [2.4, (p) => { const k = pulse(p, 0, .3, .65, 1); return { add: { headPitch: -.22 * k, mouthH: 24 * k, mouthW: -3 * k, mouth: k, mouthCurve: -6 * k, rFwd: 1.0 * k, rBend: 1.7 * k }, face: [CLOSED_EYES, k] }; }],
  nod: [.9, (p) => ({ add: { headPitch: .2 * sin(p * PI * 4) * (1 - p) } })],
  shake: [.9, (p) => ({ add: { headYaw: .32 * sin(p * PI * 5) * (1 - p) } })],
  poke: [.7, (p) => ({ add: { squash: -.09 * sin(p * PI * 3) * (1 - p), eyeTop: 12 * (1 - p), eyeBot: 10 * (1 - p), headRoll: .1 * sin(p * PI * 2) * (1 - p) } })],
  spin: [1.3, (p) => ({ add: { yaw: 2 * PI * smooth(p), y: .18 * sin(p * PI) }, face: [HAPPY_EYES, pulse(p, 0, .15, .85, 1)], hard: ['yaw'] })],
  peek: [2.2, (p) => { const k = pulse(p, 0, .2, .8, 1); return { add: { lean: -.16 * k, headRoll: .2 * k, headYaw: -.25 * k, eyeX: -14 * k } }; }],
  read: [5, (p, t) => { const k = pulse(p, 0, .1, .9, 1); return { add: { pitch: .07 * k, headPitch: .04 * k, headYaw: .16 * sin(t * 1.5) * k, eyeX: 20 * sin(t * 2.6) * k, eyeTop: -12 * k, rFwd: .95 * k, rBend: 1.55 * k } }; }],
  dance: [3, (p, t) => { const k = pulse(p, 0, .1, .88, 1); return { add: { lean: .16 * sin(t * 9) * k, yaw: .4 * sin(t * 4.5) * k, y: .1 * abs(sin(t * 9)) * k, lOut: 1.0 * k, rOut: 1.0 * k, lUp: k * (.8 + .6 * sin(t * 9)), rUp: k * (.8 - .6 * sin(t * 9)), headRoll: .14 * sin(t * 9) * k }, face: [HAPPY_EYES, k] }; }],
  giggle: [1.2, (p, t) => { const k = pulse(p, 0, .12, .7, 1); return { add: { y: .035 * abs(sin(t * 16)) * k, rFwd: 1.0 * k, rBend: 1.6 * k, mouth: k, mouthCurve: 6 * k, mouthH: 7 * k }, face: [HAPPY_EYES, k] }; }],
  wink: [1.3, (p) => { const k = pulse(p, .05, .25, .7, .95); return { add: { wink: .95 * k, headRoll: .16 * k, mouth: k, mouthCurve: 8 * k, rOut: .8 * k, rBend: .5 * k, rUp: 1.1 * k } }; }],
  flip: [1.4, (p) => { const q = clamp((p - .16) / .62); return { add: { pitch: -PI * 2 / .6 * smooth(q), y: .34 * sin(q * PI), squash: -.1 * pulse(p, 0, .1, .14, .24) }, face: [HAPPY_EYES, pulse(p, .1, .25, .85, 1)], hard: ['pitch'] }; }],
  hum: [4, (p, t) => { const k = pulse(p, 0, .1, .9, 1); return { add: { headRoll: .15 * sin(t * 3.4) * k, lean: .05 * sin(t * 3.4) * k, notes: k, mouth: k, mouthW: -7 * k, mouthH: 5 * k, mouthCurve: -8 * k }, face: [CLOSED_EYES, k] }; }],
  sneeze: [1.7, (p) => { const up = pulse(p, 0, .4, .46, .54), out = pulse(p, .48, .55, .62, .85); return { add: { headPitch: -.3 * up + .42 * out, mouth: up + out, mouthH: 12 * up + 18 * out, squash: .05 * up - .1 * out, y: -.05 * out, sparks: out, rFwd: 1.0 * out, rBend: 1.7 * out }, face: [CLOSED_EYES, max(up, out)] }; }],
  sigh: [2.4, (p) => { const k = pulse(p, .05, .35, .7, 1); return { add: { squash: -.07 * k, headPitch: .22 * k, y: -.06 * k, mouth: k, mouthH: 5 * k, mouthCurve: -12 * k, lOut: -.2 * k, rOut: -.2 * k }, face: [CLOSED_EYES, k] }; }],
  peekaboo: [2.6, (p) => { const k = pulse(p, 0, .14, .5, .6), o = pulse(p, .52, .62, .85, 1); return { add: { yaw: 2.8 * k, lOut: 1.1 * o, rOut: 1.1 * o, lUp: .7 * o, rUp: .7 * o, headPitch: .1 * k, y: .12 * o, mouth: o, mouthW: 8 * o, mouthH: 14 * o }, face: k > .01 ? [CLOSED_EYES, k] : [HAPPY_EYES, o] }; }],
  shy: [2.4, (p, t) => { const k = pulse(p, 0, .2, .75, 1); return { add: { headYaw: -.3 * k, headPitch: .16 * k, headRoll: .14 * k, blush: k, lFwd: .95 * k, lBend: 1.4 * k, rFwd: .95 * k, rBend: 1.4 * k, lOut: -.25 * k, rOut: -.25 * k, lean: .03 * sin(t * 6) * k, mouth: k, mouthW: -5 * k }, face: [HAPPY_EYES, k] }; }],
  love: [3.2, (p, t) => { const k = pulse(p, 0, .12, .85, 1); return { add: { love: k, hearts: k, blush: k, headRoll: .13 * sin(t * 4) * k, y: .05 * abs(sin(t * 4)) * k, lFwd: 1.0 * k, lBend: 1.5 * k, rFwd: 1.0 * k, rBend: 1.5 * k, mouth: k, mouthH: 7 * k, mouthCurve: 6 * k } }; }],
  dizzy: [3.4, (p, t) => { const k = pulse(p, 0, .06, .8, 1); return { add: { dizzy: k, lean: .17 * sin(t * 4.6) * k, headRoll: .24 * sin(t * 4.6 + 1) * k, x: .07 * sin(t * 2.3) * k, lOut: .8 * k, rOut: .8 * k, mouth: k, mouthH: 6 * k, mouthCurve: -9 * k } }; }],
  proud: [2.2, (p) => { const k = pulse(p, 0, .18, .82, 1); return { add: { headPitch: -.16 * k, squash: .05 * k, lOut: .6 * k, lBend: 1.4 * k, rOut: .6 * k, rBend: 1.4 * k, sparks: k, mouth: k, mouthCurve: 7 * k }, face: [HAPPY_EYES, k] }; }],
  sulk: [3, (p) => { const k = pulse(p, 0, .14, .85, 1); return { add: { yaw: .5 * k, headYaw: .3 * k, headPitch: .1 * k, eyeTop: -34 * k, eyeTilt: .2 * k, lFwd: .85 * k, lBend: 1.5 * k, rFwd: .85 * k, rBend: 1.5 * k, lOut: -.3 * k, rOut: -.3 * k, mouth: k, mouthCurve: -16 * k } }; }],
  juggle: [4, (p, t) => { const k = pulse(p, 0, .1, .9, 1); return { add: { balls: k, headPitch: -.1 * k, eyeX: 16 * sin(t * 5) * k, eyeY: -10 * k, lFwd: (1.0 + .25 * sin(t * 10)) * k, rFwd: (1.0 - .25 * sin(t * 10)) * k, lBend: .6 * k, rBend: .6 * k, mouth: k, mouthCurve: 4 * k } }; }],
};

// ------------------------------------------------------------------ the agents' extra pictures for fights and games (poses.html draws them, in this order, all facing right)
const ANGRY_FACE = { eyeTop: 2, eyeBot: 44, eyeW: 50, eyeTilt: -.42, amber: 1, mouth: 1, mouthW: 18, mouthCurve: -12 };
const POSES = [
  { ...ANGRY_FACE, yaw: .45, lean: -.06, headPitch: .1, lOut: 1.0, lFwd: -.1, lBend: 1.8, rOut: 1.0, rFwd: -.1, rBend: 1.8 },
  { ...ANGRY_FACE, yaw: .8, lean: -.2, rOut: .2, rFwd: 1.6, rBend: 0, lOut: .5, lFwd: -.5, lBend: 1.3, lLeg: .7, rLeg: -.3 },
  { yaw: .95, lean: -.2, lLeg: 1.05, rLeg: -.75, lFwd: -.7, rFwd: 1.1, lBend: 1.1, rBend: 1.1, mouth: 1, mouthW: 15, mouthH: 7 },
  { yaw: .95, lean: -.2, lLeg: -.75, rLeg: 1.05, lFwd: 1.1, rFwd: -.7, lBend: 1.1, rBend: 1.1, mouth: 1, mouthW: 15, mouthH: 7 },
  { dizzy: 1, headRoll: .24, lean: .1, lOut: 1.1, rOut: 1.1, mouth: 1, mouthW: 15, mouthH: 7, mouthCurve: -9 },
  { eyeTop: 8, eyeBot: 42, eyeTilt: .36, headPitch: .2, lOut: .2, rOut: .2, squash: -.05, mouth: 1, mouthW: 16, mouthCurve: -13 },
  { ...CLOSED_EYES, headPitch: .16, lOut: .05, lFwd: 2.15, lBend: 1.5, rOut: .05, rFwd: 2.15, rBend: 1.5, mouth: 1, mouthW: 14, mouthCurve: 10 },
  { eyeW: 50, eyeTop: 68, eyeBot: 64, headUp: .05, lOut: 1.5, rOut: 1.5, lUp: 1.2, rUp: 1.2, lBend: 0, rBend: 0, mouth: 1, mouthW: 12, mouthH: 13, mouthCurve: 0 },
  { love: 1, blush: 1, headRoll: .12, lFwd: 1.0, lBend: 1.5, rFwd: 1.0, rBend: 1.5, mouth: 1, mouthW: 17, mouthCurve: 13 },
];
GESTURES.count = [5.4, (p, t) => { const k = pulse(p, 0, .08, .9, 1); return { add: { yaw: 2.9 * k, headPitch: .22 * k, headRoll: .06 * sin(t * 6) * k, lOut: .1 * k, lFwd: 1.9 * k, lBend: 1.2 * k, rOut: .1 * k, rFwd: 1.9 * k, rBend: 1.2 * k }, face: [CLOSED_EYES, k] }; }];       // turns his back and counts
GESTURES.angry = [2.4, (p, t) => { const k = pulse(p, 0, .1, .85, 1); return { add: { lOut: .6 * k, lBend: 1.5 * k, rOut: .6 * k, rBend: 1.5 * k, headPitch: .1 * k, x: .02 * sin(t * 40) * k, amber: k }, face: [ANGRY_FACE, k] }; }];

// ------------------------------------------------------------------ geometry helpers
const gradPow = (v, r, n) => sign(v) * pow(abs(v / r), n - 1) / r;
function blob(a, b, c, n, seg = 72) {          // a sphere pushed towards a rounded box ("superellipsoid"), with exact normals
  const g = new THREE.SphereGeometry(1, seg, round(seg * .7)), p = g.attributes.position, m = g.attributes.normal, v = new THREE.Vector3();
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i).normalize();
    v.multiplyScalar(pow(pow(abs(v.x / a), n) + pow(abs(v.y / b), n) + pow(abs(v.z / c), n), -1 / n));
    p.setXYZ(i, v.x, v.y, v.z);
    v.set(gradPow(v.x, a, n), gradPow(v.y, b, n), gradPow(v.z, c, n)).normalize();
    m.setXYZ(i, v.x, v.y, v.z);
  }
  return g;
}
const round = Math.round;
const HEAD = { a: 1.06, b: .84, c: .86, n: 2.45 };
const headZ = (x, y) => HEAD.c * pow(max(0, 1 - pow(abs(x / HEAD.a), HEAD.n) - pow(abs(y / HEAD.b), HEAD.n)), 1 / HEAD.n);
const VISOR = { w: .8, h: .53, y: -.05, n: 3.6 };
const visorEdge = (q, k = 1) => [sign(cos(q)) * pow(abs(cos(q)), 2 / VISOR.n) * VISOR.w * k, VISOR.y + sign(sin(q)) * pow(abs(sin(q)), 2 / VISOR.n) * VISOR.h * k];

function visorGeometry(rings = 26, spokes = 96) {   // curved glass that follows the front of the head and bulges slightly
  const pos = [], uv = [], idx = [];
  for (let r = 0; r <= rings; r++) for (let s = 0; s < spokes; s++) {
    const k = r / rings, [x, y] = visorEdge(s / spokes * 2 * PI, max(k, 1e-3));
    pos.push(x, y, headZ(x, y) - .012 + .05 * (1 - pow(k, 5)));
    uv.push(x / VISOR.w / 2 + .5, (y - VISOR.y) / VISOR.h / 2 + .5);
    if (r < rings) { const i = r * spokes + s, j = r * spokes + (s + 1) % spokes; idx.push(i, i + spokes, j, j, i + spokes, j + spokes); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx); g.computeVertexNormals();
  return g;
}
const tube = (points, radius, closed = true, seg = 120) => new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, closed), seg, radius, 10, closed);
const V = (x, y, z) => new THREE.Vector3(x, y, z);

function glowTexture(draw, size = 128) {
  const c = document.createElement('canvas'); c.width = c.height = size;
  draw(c.getContext('2d'), size);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}

// ------------------------------------------------------------------ the robot
export class Robot {
  constructor(canvas, { pixelRatio = window.devicePixelRatio || 1, skin = 'jarvis' } = {}) {
    this.canvas = canvas; this.skin = SKINS[skin]; this.glow = new THREE.Color(this.skin.light); this.drift = 0;
    const r = this.renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' });
    r.setPixelRatio(min(pixelRatio, 2)); r.setClearColor(0, 0);
    r.toneMapping = THREE.NeutralToneMapping; r.toneMappingExposure = 1.02;
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(24, 1, .1, 50);
    this.camera.position.set(0, .5, 10.4); this.camera.lookAt(0, -.3, 0);
    const pmrem = new THREE.PMREMGenerator(r);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), .03).texture;
    this.scene.environmentIntensity = .44;
    const key = new THREE.DirectionalLight('#fff1e0', 1.75); key.position.set(-2.6, 5, 4.6); this.scene.add(key);
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFShadowMap; key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 5; key.shadow.normalBias = .03;
    Object.assign(key.shadow.camera, { left: -2.2, right: 2.2, top: 2.2, bottom: -2.6, near: 1, far: 14 });
    this.scene.add(new THREE.HemisphereLight('#dcefff', '#7f93b5', .55));
    const rim = new THREE.DirectionalLight('#ffc9e4', 1.5); rim.position.set(4, 2, -4); this.scene.add(rim);

    this.now = { ...REST }; this.vel = {}; for (const k in REST) this.vel[k] = 0;
    this.state = 'idle'; this.t = 0; this.since = 0; this.gestures = [];
    this.level = 0; this.talk = 0; this.talkTarget = 0; this.look = { x: 0, y: 0 }; this.lookNow = { x: 0, y: 0 };
    this.nextBlink = 1.5; this.blink = 0; this.motion = 1; this.facing = 0; this.faceKey = ''; this.feeling = '';
    this.build();
  }

  build() {
    const M = (o) => new THREE.MeshPhysicalMaterial(o);
    const pearl = M({ color: '#ffffff', vertexColors: true, roughness: .3, clearcoat: .85, clearcoatRoughness: .1, iridescence: .18, iridescenceIOR: 1.25 });
    const silver = M({ color: '#b9c6d3', roughness: .3, metalness: .75 });
    const joint = M({ color: '#141b26', roughness: .34, clearcoat: .6 });
    const ice = M({ color: this.skin.light, roughness: .34, clearcoat: .7 });
    const sole = M({ color: '#8f9aa6', roughness: .6 });
    this.light = new THREE.MeshBasicMaterial({ color: this.glow.clone(), toneMapped: false });
    const heart = new THREE.MeshBasicMaterial({ color: this.skin.heart, toneMapped: false });
    const mesh = (g, m, parent, x = 0, y = 0, z = 0) => { const o = new THREE.Mesh(g, m); o.position.set(x, y, z); parent.add(o); return o; };
    const group = (parent, x = 0, y = 0, z = 0) => { const o = new THREE.Group(); o.position.set(x, y, z); parent.add(o); return o; };

    const J = this.J = {};
    J.root = group(this.scene);
    J.torso = group(J.root, 0, -.78, 0);
    mesh(blob(.53, .58, .46, 2.35), pearl, J.torso);
    const neck = mesh(new THREE.CylinderGeometry(.3, .36, .2, 40), joint, J.torso, 0, .5, 0);
    neck.scale.z = .9;

    // chest emblem: glowing ring with a little heart
    const chest = group(J.torso, 0, .08, .445); chest.rotation.x = -.1;
    mesh(new THREE.CylinderGeometry(.2, .2, .05, 48), ice, chest).rotation.x = PI / 2;
    mesh(new THREE.CircleGeometry(.155, 40), M({ color: '#1f1a2e', roughness: .2, clearcoat: 1 }), chest, 0, 0, .028);
    mesh(new THREE.TorusGeometry(.158, .02, 14, 56), this.light, chest, 0, 0, .03);
    const h = new THREE.Shape(); h.moveTo(0, -.075); h.bezierCurveTo(-.1, -.005, -.085, .075, -.04, .075); h.bezierCurveTo(-.015, .075, 0, .055, 0, .04);
    h.bezierCurveTo(0, .055, .015, .075, .04, .075); h.bezierCurveTo(.085, .075, .1, -.005, 0, -.075);
    if (this.skin.prop !== 'play') mesh(new THREE.ShapeGeometry(h, 16), heart, chest, 0, -.003, .034);

    // head
    J.head = group(J.torso, 0, .58, .02);
    const skull = J.skull = group(J.head, 0, .72, 0);
    mesh(blob(HEAD.a, HEAD.b, HEAD.c, HEAD.n, 96), pearl, skull);
    this.faceCanvas = document.createElement('canvas'); this.faceCanvas.width = 512; this.faceCanvas.height = 340;
    this.faceTex = new THREE.CanvasTexture(this.faceCanvas); this.faceTex.colorSpace = THREE.SRGBColorSpace; this.faceTex.anisotropy = 4;
    mesh(visorGeometry(), M({ color: '#040913', roughness: .1, clearcoat: 1, clearcoatRoughness: .04, emissive: '#ffffff', emissiveMap: this.faceTex, emissiveIntensity: 1.25, envMapIntensity: .3 }), skull);
    const rim = []; for (let i = 0; i < 72; i++) { const [x, y] = visorEdge(i / 72 * 2 * PI, 1.012); rim.push(V(x, y, headZ(x, y) + .002)); }
    mesh(tube(rim, .024, true, 220), silver, skull);
    // dark band over the crown, and a fine panel line in front of it
    const arc = (z, r, lift, mat, spread) => { const pts = []; for (let i = 0; i <= 40; i++) { const q = (i / 40 - .5) * spread, d = V(sin(q), cos(q), z).normalize();
      pts.push(d.multiplyScalar(pow(pow(abs(d.x / HEAD.a), HEAD.n) + pow(abs(d.y / HEAD.b), HEAD.n) + pow(abs(d.z / HEAD.c), HEAD.n), -1 / HEAD.n) + lift)); } return mesh(tube(pts, r, false, 90), mat, skull); };
    arc(-.16, .05, -.026, joint, 1.9); arc(.14, .009, .0, silver, 1.5);
    // ears
    J.ears = [];
    for (const s of [-1, 1]) {
      const e = group(skull, s * 1.03, -.04, -.03); e.rotation.z = -s * PI / 2;
      const prof = [[0, .15], [.2, .15], [.27, .125], [.3, .07], [.3, -.04], [.27, -.1]].map(([x, y]) => new THREE.Vector2(x, y));
      mesh(new THREE.LatheGeometry(new THREE.SplineCurve(prof).getPoints(30), 56), pearl, e);
      mesh(new THREE.CylinderGeometry(.215, .215, .02, 48), ice, e, 0, .15, 0);
      mesh(new THREE.TorusGeometry(.165, .027, 14, 56), this.light, e, 0, .165, 0).rotation.x = PI / 2;
      mesh(new THREE.SphereGeometry(.085, 24, 16), joint, e, 0, .14, 0).scale.y = .6;
      J.ears.push(e);
    }

    // arms: shoulder > upper arm > band > forearm and mitten
    for (const s of [-1, 1]) {
      const sh = group(J.torso, s * .47, .24, .02), up = group(sh);
      mesh(new THREE.SphereGeometry(.13, 28, 20), joint, sh);
      mesh(new THREE.CapsuleGeometry(.125, .25, 10, 26), pearl, up, 0, -.2, 0);
      const el = group(up, 0, -.42, 0);
      mesh(new THREE.CylinderGeometry(.122, .13, .07, 30), joint, el);
      mesh(blob(.175, .23, .17, 2.2, 40), pearl, el, 0, -.21, 0);
      mesh(blob(.06, .085, .06, 2, 20), pearl, el, -s * .145, -.18, .08).rotation.z = -s * .5;
      J[s < 0 ? 'rArm' : 'lArm'] = { sh, up, el, s };
    }
    // legs: hip > band > boot with a grey sole
    for (const s of [-1, 1]) {
      const hip = group(J.torso, s * .225, -.43, .04);
      mesh(new THREE.CapsuleGeometry(.14, .12, 8, 26), pearl, hip, 0, -.12, 0);
      const ft = group(hip, 0, -.27, 0);
      mesh(new THREE.CylinderGeometry(.13, .14, .07, 30), joint, ft, 0, .02, 0);
      mesh(blob(.2, .15, .26, 2.3, 44), pearl, ft, 0, -.12, .06);
      mesh(blob(.155, .035, .205, 2.4, 36), sole, ft, 0, -.25, .06);
      J[s < 0 ? 'rLeg' : 'lLeg'] = { hip, ft, s };
    }

    this.prop(mesh, group, M, chest, joint);
    this.scene.updateMatrixWorld(true);
    const [top, middle, bottom] = [this.skin.top, this.skin.middle, this.skin.bottom].map((c) => new THREE.Color(c)), c = new THREE.Color(), v = new THREE.Vector3();
    J.root.traverse((o) => { if (o.material !== pearl) return;       // the shell's colour follows its height
      const p = o.geometry.attributes.position, rgb = new Float32Array(p.count * 3);
      for (let i = 0; i < p.count; i++) { const y = v.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld).y;
        c.copy(middle).lerp(top, smooth((y - .1) / .95)).lerp(bottom, smooth((-.62 - y) / .75)).toArray(rgb, i * 3); }
      o.geometry.setAttribute('color', new THREE.BufferAttribute(rgb, 3)); });
    J.root.traverse((o) => { if (o.isMesh && o.material !== this.light && o.material !== heart) { o.castShadow = true; o.receiveShadow = o.material === pearl; } });

    // light pool under him
    this.ringTex = glowTexture((g, n) => { const q = g.createRadialGradient(n / 2, n / 2, 0, n / 2, n / 2, n / 2);
      q.addColorStop(0, 'rgba(70,40,70,.5)'); q.addColorStop(.45, 'rgba(60,90,80,.26)'); q.addColorStop(.62, 'rgba(110,255,190,.8)'); q.addColorStop(.72, 'rgba(255,130,190,.45)'); q.addColorStop(1, 'rgba(255,130,190,0)');
      g.fillStyle = q; g.fillRect(0, 0, n, n); }, 256);
    this.ring = mesh(new THREE.PlaneGeometry(1.9, 1.9), new THREE.MeshBasicMaterial({ map: this.ringTex, transparent: true, depthWrite: false, toneMapped: false }), this.scene, 0, -2.02, 0);
    this.ring.rotation.x = -PI / 2 + .2;

    // holograms and effects
    const holo = (o = .5) => new THREE.MeshBasicMaterial({ color: this.glow.clone(), transparent: true, opacity: o, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
    this.fx = { cards: group(J.root, 0, -.5, .2), orbit: group(J.root, 0, -.62, .1), dots: group(J.root, 0, 1.05, 0), sparks: group(J.skull, .95, .82, .1), zzz: group(J.root, .55, .75, .3),
      hearts: group(J.root, 0, -.1, 1), notes: group(J.root, 0, -.1, 1), balls: group(J.root, 0, -.3, .95) };
    const cardTex = glowTexture((g, n) => { g.strokeStyle = 'rgba(200,255,230,.95)'; g.fillStyle = 'rgba(255,130,190,.32)'; g.lineWidth = 6; g.beginPath(); g.roundRect(8, 22, n - 16, n - 44, 14); g.fill(); g.stroke();
      g.fillStyle = 'rgba(240,255,248,.95)'; [[.16, .3, .42], [.16, .46, .66], [.16, .62, .54]].forEach(([x, y, w]) => { g.beginPath(); g.roundRect(x * n, y * n, w * n, 8, 4); g.fill(); }); });
    for (let i = 0; i < 4; i++) mesh(new THREE.PlaneGeometry(.52, .52), new THREE.MeshBasicMaterial({ map: cardTex, transparent: true, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }), this.fx.cards);
    for (let i = 0; i < 3; i++) mesh(new THREE.TorusGeometry(.96 + i * .1, .014, 8, 80, 4.2 - i * .9), holo(.85 - i * .2), this.fx.orbit).rotation.set(1.28, 0, i * 2.1);
    for (let i = 0; i < 3; i++) mesh(new THREE.SphereGeometry(.062, 18, 14), holo(.95), this.fx.dots, (i - 1) * .22, 0, 0);
    [[.0, .12, .28], [.15, .03, -.5], [.22, -.13, -1.15]].forEach(([x, y, q]) => mesh(new THREE.CapsuleGeometry(.024, .15, 6, 12), this.light, this.fx.sparks, x, y, 0).rotation.z = q);
    const zTex = glowTexture((g, n) => { g.font = `800 ${n * .8}px "Segoe UI", sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#ffe3f0'; g.shadowColor = '#d0508f'; g.shadowBlur = 12; g.fillText('z', n / 2, n / 2); });
    for (let i = 0; i < 3; i++) { const z = new THREE.Sprite(new THREE.SpriteMaterial({ map: zTex, transparent: true, depthWrite: false, toneMapped: false })); this.fx.zzz.add(z); }
    const sign2 = (text, colour) => glowTexture((g, n) => { g.font = `700 ${n * .72}px "Segoe UI Symbol", sans-serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = colour; g.fillText(text, n / 2, n / 2); });
    for (const [where, tex] of [[this.fx.hearts, sign2('\u2665', '#ff5c9e')], [this.fx.notes, sign2('\u266a', '#8dfadb')]])
      for (let i = 0; i < 4; i++) where.add(new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false })));
    ['#ff8fc0', '#74ebb2', '#ffd24d'].forEach((colour) => mesh(new THREE.SphereGeometry(.1, 20, 14), M({ color: colour, roughness: .3, clearcoat: .8 }), this.fx.balls));
  }

  prop(mesh, group, M, chest, joint) {       // what tells the agents apart
    const J = this.J, kind = this.skin.prop, mat = (color, o = {}) => M({ color, roughness: .35, clearcoat: .7, ...o }), hand = () => group(J.rArm.el, 0, -.4, .2);
    if (kind === 'lens') { const g = hand(); g.rotation.set(1.1, 0, -.2); g.position.set(-.1, -.5, .22);
      mesh(new THREE.TorusGeometry(.27, .05, 14, 40), mat('#28456e'), g, 0, .3, 0); mesh(new THREE.CircleGeometry(.25, 32), M({ color: '#d7efff', transparent: true, opacity: .5, side: THREE.DoubleSide }), g, 0, .3, 0); mesh(new THREE.CapsuleGeometry(.05, .3, 6, 14), mat('#28456e'), g, 0, -.1, 0); }
    if (kind === 'headphones') { const pts = []; for (let i = 0; i <= 30; i++) { const q = (i / 30 - .5) * PI; pts.push(V(sin(q) * 1.15, cos(q) * 1.02 - .04, 0)); }
      mesh(tube(pts, .085, false, 60), mat('#3a2560'), J.skull); for (const s of [-1, 1]) { const e = mesh(new THREE.CylinderGeometry(.36, .36, .2, 40), mat('#3a2560'), J.skull, s * 1.16, -.04, 0); e.rotation.z = PI / 2; mesh(new THREE.TorusGeometry(.2, .035, 12, 40), this.light, J.skull, s * 1.27, -.04, 0).rotation.y = PI / 2; } }
    if (kind === 'play') { mesh(blob(.27, .19, .05, 4, 40), mat('#e02424'), chest, 0, 0, .05); const t = new THREE.Shape(); t.moveTo(-.06, -.09); t.lineTo(.1, 0); t.lineTo(-.06, .09); t.closePath(); mesh(new THREE.ShapeGeometry(t), new THREE.MeshBasicMaterial({ color: '#ffffff', toneMapped: false }), chest, 0, 0, .104); }
    if (kind === 'cap') { const g = group(J.skull, 0, .84, 0); g.rotation.set(.1, .5, 0); mesh(new THREE.CylinderGeometry(.5, .56, .2, 40), mat('#17443a'), g); mesh(new THREE.BoxGeometry(1.35, .06, 1.35), mat('#1d574a'), g, 0, .13, 0);
      mesh(new THREE.CylinderGeometry(.018, .018, .42, 8), mat('#ffd24d'), g, .6, -.06, .6); mesh(new THREE.SphereGeometry(.06, 16, 12), mat('#ffd24d'), g, .6, -.28, .6); mesh(new THREE.SphereGeometry(.05, 16, 12), mat('#ffd24d'), g, 0, .18, 0); }
    if (kind === 'clapper') { const g = hand(); g.rotation.set(.9, 0, -.15); g.position.set(-.08, -.5, .25); mesh(new THREE.BoxGeometry(.72, .46, .05), mat('#2a2018'), g, 0, .18, 0);
      const bar = group(g, -.34, .44, 0); bar.rotation.z = .3; for (let i = 0; i < 6; i++) mesh(new THREE.BoxGeometry(.12, .12, .06), mat(i % 2 ? '#2a2018' : '#fff6e8'), bar, .06 + i * .12, .04, 0); }
    if (kind === 'check') { const g = hand(); g.rotation.set(1, 0, .1); g.position.set(-.08, -.48, .25); mesh(new THREE.BoxGeometry(.6, .74, .05), mat('#39425c'), g, 0, .24, 0); mesh(new THREE.BoxGeometry(.5, .6, .02), mat('#fbfcff'), g, 0, .21, .03);
      mesh(new THREE.BoxGeometry(.24, .09, .07), mat('#c9d2e6'), g, 0, .6, .02); mesh(tube([V(-.15, .22, .06), V(-.05, .1, .06), V(.16, .36, .06)], .036, false, 24), mat('#1fb573'), g); }
    if (kind === 'letter') { const g = hand(); g.rotation.set(1, 0, .12); g.position.set(-.06, -.46, .25); mesh(new THREE.BoxGeometry(.66, .44, .05), mat('#fffaf0'), g, 0, .16, 0);
      mesh(tube([V(-.32, .36, .03), V(0, .13, .035), V(.32, .36, .03)], .018, false, 30), mat('#b9860b'), g); mesh(new THREE.SphereGeometry(.06, 18, 14), mat('#e8455f'), g, 0, .14, .03).scale.z = .5; }
    if (kind === 'bolt') { const t = new THREE.Shape(); [[.02, .42], [-.17, .02], [-.02, .05], [-.06, -.26], [.17, .16], [.02, .13], [.12, .42]].forEach(([x, y], i) => (i ? t.lineTo(x, y) : t.moveTo(x, y))); t.closePath();
      const g = group(J.skull, 0, 1.12, 0); mesh(new THREE.ExtrudeGeometry(t, { depth: .07, bevelSize: .015, bevelThickness: .015 }), mat('#ffe14d', { emissive: '#ffb300', emissiveIntensity: .5 }), g, 0, 0, -.035); mesh(new THREE.CylinderGeometry(.03, .05, .16, 12), joint, J.skull, 0, .87, 0); }
  }

  // ---------------------------------------------------------------- controls
  set(state) { if (STATES[state] && state !== this.state) { this.state = state; this.since = 0; } }
  gesture(name) { if (GESTURES[name] && this.motion > 0) { this.gestures = this.gestures.filter((g) => g.name !== name); this.gestures.push({ name, t: 0 }); } }
  word() { this.talkTarget = .55 + Math.random() * .45; }
  resize(w, h) { this.renderer.setSize(w, h, false); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); }

  // ---------------------------------------------------------------- one frame
  step(dt) {
    dt = min(dt, .1);
    this.t += dt; this.since += dt;
    const t = this.t, n = this.now, calm = this.motion;
    // mouth: opens on each spoken word, closes by itself
    this.talk += (this.talkTarget - this.talk) * min(1, dt * 22); this.talkTarget *= exp(-dt * 7);
    this.lookNow.x += (this.look.x - this.lookNow.x) * min(1, dt * 6); this.lookNow.y += (this.look.y - this.lookNow.y) * min(1, dt * 6);

    const goal = { ...REST, ...STATES[this.state](calm ? t : .6, this) };
    const hard = new Set();
    this.gestures = this.gestures.filter((g) => {
      const [len, fn] = GESTURES[g.name]; g.t += dt; if (g.t >= len) return false;
      const o = fn(g.t / len, t);
      for (const k in o.add) goal[k] += o.add[k];
      if (o.face) for (const k in o.face[0]) goal[k] += (o.face[0][k] - goal[k]) * o.face[1];
      (o.hard || []).forEach((k) => hard.add(k));
      return true;
    });
    const go = this.drift * calm;                                      // flying sideways: turn and lean into it, legs behind
    goal.yaw += go * .75; goal.lean -= go * .17; goal.lLeg -= abs(go) * .45; goal.rLeg -= abs(go) * .2; goal.lFwd -= abs(go) * .35; goal.rFwd -= abs(go) * .35;
    goal.turn = this.facing * .3; goal.headYaw += this.lookNow.x * .5 * goal.gaze; goal.headPitch += this.lookNow.y * .26 * goal.gaze;
    goal.eyeX += this.lookNow.x * 24 * goal.gaze; goal.eyeY += this.lookNow.y * 15 * goal.gaze; goal.yaw += this.lookNow.x * .16 * goal.gaze;

    const sub = Math.ceil(dt / .02), h = dt / sub;
    for (const k in REST) {
      if (hard.has(k)) { n[k] = goal[k]; this.vel[k] = 0; continue; }
      const stiff = SOFT[k] || 95, damp = 2 * sqrt(stiff) * .78;
      for (let i = 0; i < sub; i++) { this.vel[k] += ((goal[k] - n[k]) * stiff - this.vel[k] * damp) * h; n[k] += this.vel[k] * h; }
    }
    if (hard.has('yaw') === false && n.yaw > PI) n.yaw -= 2 * PI;         // finishing a spin: same angle, no unwinding

    // blinking
    this.nextBlink -= dt; if (this.nextBlink < 0) { this.blink = .2; this.nextBlink = 2.2 + Math.random() * 3.6; if (Math.random() < .18) this.nextBlink = .3; }
    this.blink = max(0, this.blink - dt);
    this.pose(t, dt); this.drawFace(); this.effects(t, dt);
  }

  pose(t) {
    const n = this.now, J = this.J, bob = n.bob * this.motion;
    J.root.position.set(n.x, n.y + .055 * sin(t * 1.7) * bob, 0);
    J.root.rotation.set(n.pitch * .6, n.yaw + n.turn, n.lean + .016 * sin(t * 1.1) * bob);
    J.root.scale.set(n.size * (1 - n.squash * .5), n.size * (1 + n.squash), n.size * (1 - n.squash * .5));
    J.head.rotation.set(n.headPitch, n.headYaw, -n.headRoll, 'YXZ'); J.head.position.y = .58 + n.headUp + .01 * sin(t * 1.7 - .6) * bob;
    for (const [a, out, fwd, bend, up] of [[J.lArm, n.lOut, n.lFwd, n.lBend, n.lUp], [J.rArm, n.rOut, n.rFwd, n.rBend, n.rUp]]) {
      a.sh.rotation.set(-fwd, 0, a.s * out, 'ZXY'); a.el.rotation.set(-bend * .8, 0, a.s * (up - bend * .3));
    }
    for (const [l, lift, foot] of [[J.lLeg, n.lLeg, n.lFoot], [J.rLeg, n.rLeg, n.rFoot]]) {
      l.hip.rotation.set(-lift + .05 * sin(t * 1.7 + l.s) * bob, 0, l.s * n.legOut); l.ft.rotation.x = foot;
    }
    J.ears.forEach((e) => { const k = 1 + .1 * clamp(n.ears, 0, 1.6); e.scale.set(k, 1, k); });
    this.light.color.copy(this.glow).lerp(AMBER, clamp(n.amber)).multiplyScalar(clamp(n.glow, .15, 1.6));
    this.ring.material.opacity = clamp(n.ring) * (.72 - clamp(n.y) * .8) ; const rs = 1 - .25 * clamp(n.y * 2, -.5, 1); this.ring.scale.set(rs, rs, 1);
    this.ring.material.color.setRGB(1, 1, 1).lerp(AMBER, clamp(n.amber) * .8);
  }

  drawFace() {
    const n = this.now, blink = this.blink > 0 && this.state !== 'sleeping' ? 1 - sin((this.blink / .2) * PI) : 1;
    const key = [n.eyeW, n.eyeTop * blink, n.eyeBot * blink, n.eyeTilt * 60, n.eyeX, n.eyeY, n.mouthW * n.mouth, n.mouthH, n.mouthCurve, n.mouth * 9, n.glow * 12, n.amber * 9, n.wink * 20, n.love * 20, n.blush * 20, n.dizzy > .02 ? 30 * n.dizzy + 20 * this.t : 0].map((v) => v.toFixed(0)).join();
    if (key === this.faceKey) return; this.faceKey = key;
    const c = this.faceCanvas, g = c.getContext('2d'), W = c.width, H = c.height;
    g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.shadowBlur = 0; g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
    const col = new THREE.Color(this.skin.eye).lerp(new THREE.Color('#ffb454'), clamp(n.amber)), core = new THREE.Color(this.skin.core).lerp(new THREE.Color('#ffe2b0'), clamp(n.amber));
    const css = '#' + col.getHexString(THREE.SRGBColorSpace), hot = '#' + core.getHexString(THREE.SRGBColorSpace);
    g.lineJoin = g.lineCap = 'round'; g.globalAlpha = clamp(.3 + .7 * n.glow);
    const shape = (w, top, bot, r) => { g.beginPath();
      for (let i = 0; i <= 28; i++) { const q = PI - i / 28 * PI; g.lineTo(cos(q) * w, -sin(q) * top); }
      for (let i = 0; i <= 28; i++) { const q = i / 28 * PI; g.lineTo(cos(q) * w, sin(q) * bot); }
      g.closePath(); g.lineWidth = r * 2; g.fill(); g.stroke(); };
    const paint = (draw) => { g.shadowColor = css; g.shadowBlur = 34; g.fillStyle = g.strokeStyle = css; draw(0); g.shadowBlur = 12; draw(0); g.shadowBlur = 0; };
    for (const s of [-1, 1]) {
      const k = blink * (s > 0 ? 1 - clamp(n.wink) : 1), w = max(8, n.eyeW - n.eyeRound), top = n.eyeTop * k, bot = n.eyeBot * k;
      g.save(); g.translate(W / 2 + s * n.eyeGap + n.eyeX, H * .47 + n.eyeY); g.rotate(s * n.eyeTilt);
      if (n.dizzy > .5) { g.rotate(s * this.t * 5); paint(() => { g.beginPath(); for (let i = 0; i <= 60; i++) { const q = i / 60 * 5 * PI; g.lineTo(cos(q) * i * .8, sin(q) * i * .8); } g.lineWidth = 8; g.stroke(); }); g.restore(); continue; }
      if (n.love > .5) { const k2 = 1 + .09 * sin(this.t * 9); g.scale(k2 * 1.5, k2 * 1.5); g.shadowColor = g.fillStyle = '#ff5c9e'; g.shadowBlur = 26; g.beginPath(); g.moveTo(0, 30); g.bezierCurveTo(-44, 0, -36, -34, -16, -34); g.bezierCurveTo(-5, -34, 0, -25, 0, -18); g.bezierCurveTo(0, -25, 5, -34, 16, -34); g.bezierCurveTo(36, -34, 44, 0, 0, 30); g.fill(); g.restore(); continue; }
      paint(() => shape(w, top, bot, n.eyeRound));
      // lighter centre, so the eye looks lit from inside
      if (top + bot > 46) { const q = g.createRadialGradient(-w * .15, -top * .3, 2, 0, 0, max(w, top) * 1.1); q.addColorStop(0, hot); q.addColorStop(1, css); g.fillStyle = g.strokeStyle = q; shape(w * .82, top * .84, bot * .84, n.eyeRound * .6); }
      g.restore();
    }
    if (n.blush > .03) for (const s of [-1, 1]) { g.save(); g.globalAlpha = .6 * clamp(n.blush); g.fillStyle = g.shadowColor = '#ff6fa8'; g.shadowBlur = 20; g.beginPath(); g.ellipse(W / 2 + s * 168 + n.eyeX * .6, H * .72, 24, 13, 0, 0, 2 * PI); g.fill(); g.restore(); }
    if (n.mouth > .03) {
      g.save(); g.globalAlpha *= clamp(n.mouth); g.translate(W / 2 + n.eyeX * .6, H * .77 + n.eyeY * .6);
      const open = max(0, n.mouthH) * 1.35, cv = n.mouthCurve * 1.35, w = max(5, n.mouthW * 1.4);
      paint(() => { g.beginPath(); g.moveTo(-w, -cv * .5); g.quadraticCurveTo(0, cv * 1.2 - open * .25, w, -cv * .5); g.quadraticCurveTo(0, cv * 1.4 + open * 1.9, -w, -cv * .5); g.closePath(); g.lineWidth = 11; g.stroke(); if (open > 4) g.fill(); });
      g.restore();
    }
    this.faceTex.needsUpdate = true;
  }

  effects(t, dt) {
    const n = this.now, f = this.fx, show = (g, v) => { g.visible = v > .02; return clamp(v); };
    let k;
    if (k = show(f.cards, n.cards)) f.cards.children.forEach((m, i) => { const q = t * .55 + i * PI / 2; m.position.set(cos(q) * 1.28, .2 + .16 * sin(t * 1.3 + i * 2) + (i % 2) * .35, sin(q) * .75 + .1); m.rotation.y = -q * .0 + .25 * sin(q); m.material.opacity = k * (.5 + .4 * sin(q)); m.scale.setScalar(k * (.8 + .2 * sin(q))); });
    if (k = show(f.orbit, n.orbit)) f.orbit.children.forEach((m, i) => { m.rotation.z += dt * (1.7 - i * .9) * (i % 2 ? -1 : 1); m.material.color.copy(this.light.color); m.scale.setScalar(.7 + .3 * k); m.material.opacity = k * (.9 - i * .22); });
    if (k = show(f.dots, n.dots)) f.dots.children.forEach((m, i) => { m.position.y = .09 * max(0, sin(t * 4.2 - i * .75)); m.scale.setScalar(k * (.75 + .35 * max(0, sin(t * 4.2 - i * .75)))); });
    if (k = show(f.sparks, n.sparks)) f.sparks.scale.setScalar(k * (1 + .12 * sin(t * 8)));
    if (k = show(f.zzz, n.zzz)) f.zzz.children.forEach((m, i) => { const p = (t * .28 + i / 3) % 1; m.position.set(.25 + p * .42 + .07 * sin(t * 1.4 + i), p * .95, 0); m.scale.setScalar((.2 + .24 * p) * k); m.material.opacity = k * sin(p * PI); });
    for (const [name, wide] of [['hearts', 1.05], ['notes', 1.1]]) if (k = show(f[name], n[name])) f[name].children.forEach((m, i) => { const p = (t * .36 + i / 4) % 1; m.position.set((i % 2 ? 1 : -1) * (wide + .05 * i) + .07 * sin(t * 2.4 + i * 2), p * 1.3, 0); m.scale.setScalar((.3 + .07 * sin(i * 3)) * k); m.material.opacity = k * sin(p * PI); });
    if (k = show(f.balls, n.balls)) f.balls.children.forEach((m, i) => { const q = t * 4 + i * 2 * PI / 3; m.position.set(.46 * cos(q), .25 + .5 * max(0, sin(q)), 0); m.scale.setScalar(k); });
  }

  render() { this.renderer.render(this.scene, this.camera); }
}
export { STATES, GESTURES, SKINS, FEELINGS, POSES };
