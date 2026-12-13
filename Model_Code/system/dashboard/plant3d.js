

const PLACES = { 
  'Tank farm': { pad: [-12.7, -5.3, 15, 13.4], at: [-13.5, 8.2, -7] },
  'Process unit': { pad: [3.2, -5.3, 14.6, 13.4], at: [3.6, 15.2, -9.5] },
  'Control room': { pad: [16, -5.3, 9, 13.4], at: [15.6, 6.6, -7] },
  'Loading bay': { pad: [-10.2, 8.8, 20, 9.2], at: [-13, 5.6, 8] },
  'Substation': { pad: [10.9, 8.8, 19.2, 9.2], at: [12, 4.6, 8.6] }
};
const SPOT = { 
  'gas-sensor': [-13.4, 1.6, -5.6], 'flame-sensor': [-9.3, 6.4, -9], 'ultrasonic-sensor': [-16.6, 6.4, -9], 'water-sensor': [-6.2, 1.2, -3.4],
  'soil-sensor': [-19.5, 1.2, -5.4], 'weather-sensor': [-5.8, 5.2, -11.2], 'blurams-camera': [-19.5, 4.2, .6],
  'steam-sensor': [5, 4, -3], 'vibration-sensor': [-2.4, 2, -1.4], 'sound-sensor': [9.4, 2.6, -.6], 'accelerometer-sensor': [-.6, 11, -9], 'geeni-camera': [-3.2, 4.4, -5.2],
  'router': [18.4, 4.7, -8.6], 'switch': [13.4, 4.1, -4.9], 'ap': [19.4, 9.2, -10.8], 'edge1': [16, 4.7, -6.6], 'mqtt-broker': [12.9, 4.7, -9.2], 'yi-camera': [19.4, 4, -3],
  'rfid-sensor': [-18.6, 2, 12.2], 'motion-sensor': [-13, 1.5, 12.6], 'proximity-collision-sensor': [-11.4, 2, 5.4], 'light-sensor': [-5.4, 5.8, 5.2],
  'wisenet-camera': [-19.4, 4.4, 8.4], 'dekco-camera': [-9.6, 5, 11.6], 'myq-camera': [-2.6, 4.6, 9.2]
};
['plug-all-cameras', 'plug-all-sensors', 'plug-all-rpb', 'plug-cameras-dekco-blurams', 'plug-cameras-geeni', 'plug-cameras-yi', 'plug-edge1',
  'plug-mqtt', 'plug-flame', 'plug-motion', 'plug-proximity', 'plug-rfid', 'plug-vibration']
  .forEach((d, i) => SPOT[d] = [3.2 + (i % 7) * 2.1, 3, i < 7 ? 6.6 : 11]);

function Plant(canvas, ids, still) {
  let gl=null, cpu=null, surface=canvas;
  try { gl=canvas.getContext('webgl',{antialias:true,stencil:true,alpha:true}); } catch(e) { console.warn(e); }
  function useCPU() {
    if(cpu) return;
    if(gl) {
      // A WebGL canvas cannot be rebound to a 2D context. Keep it for pointer events.
      surface=document.createElement('canvas');
      surface.style.cssText='position:absolute;inset:0;width:100%;height:100%;pointer-events:none';
      canvas.after(surface);
      canvas.style.opacity='0';
    }
    gl=null;
    cpu=surface.getContext('2d');
    canvas.dataset.renderer='software';
  }
  if(!gl) { useCPU(); if(!cpu) return null; }
  else canvas.dataset.renderer='webgl';
  const L = (() => { const v = [.5, .78, .42], n = Math.hypot(...v); return v.map(x => x / n) })();
  const rgb = h => [h >> 16 & 255, h >> 8 & 255, h & 255].map(x => x / 255);
  let buf = [];
  const put = (p, n, c) => buf.push(p[0], p[1], p[2], n[0], n[1], n[2], c[0], c[1], c[2]);
  const quad = (a, b, c, d, na, nb, col) => { put(a, na, col); put(b, nb, col); put(c, nb, col); put(a, na, col); put(c, nb, col); put(d, na, col) };
  
  function lathe(x, y, z, profile, hex, seg = 28) {
    const col = rgb(hex);
    for (let j = 0; j < profile.length - 1; j++) {
      const [r0, h0] = profile[j], [r1, h1] = profile[j + 1], len = Math.hypot(h1 - h0, r1 - r0) || 1, nr = (h1 - h0) / len, ny = (r0 - r1) / len;
      for (let i = 0; i < seg; i++) {
        const a = i / seg * 2 * Math.PI, b = (i + 1) / seg * 2 * Math.PI, ca = Math.cos(a), sa = Math.sin(a), cb = Math.cos(b), sb = Math.sin(b);
        quad([x + r0 * ca, y + h0, z + r0 * sa], [x + r0 * cb, y + h0, z + r0 * sb], [x + r1 * cb, y + h1, z + r1 * sb], [x + r1 * ca, y + h1, z + r1 * sa],
          [nr * ca, ny, nr * sa], [nr * cb, ny, nr * sb], col);
      }
    }
  }
  function box(x, y, z, w, h, d, hex) {
    const c = rgb(hex), X = [x - w / 2, x + w / 2], Y = [y, y + h], Z = [z - d / 2, z + d / 2];
    const f = (a, b, e, g, n) => quad(a, b, e, g, n, n, c);
    f([X[0], Y[1], Z[0]], [X[1], Y[1], Z[0]], [X[1], Y[1], Z[1]], [X[0], Y[1], Z[1]], [0, 1, 0]);
    f([X[0], Y[0], Z[1]], [X[1], Y[0], Z[1]], [X[1], Y[1], Z[1]], [X[0], Y[1], Z[1]], [0, 0, 1]);
    f([X[0], Y[0], Z[0]], [X[1], Y[0], Z[0]], [X[1], Y[1], Z[0]], [X[0], Y[1], Z[0]], [0, 0, -1]);
    f([X[1], Y[0], Z[0]], [X[1], Y[0], Z[1]], [X[1], Y[1], Z[1]], [X[1], Y[1], Z[0]], [1, 0, 0]);
    f([X[0], Y[0], Z[0]], [X[0], Y[0], Z[1]], [X[0], Y[1], Z[1]], [X[0], Y[1], Z[0]], [-1, 0, 0]);
  }
  function rod(p, q, r, hex, seg = 10, cap = false) {
    const c = rgb(hex), d = q.map((v, i) => v - p[i]), n = Math.hypot(...d), w = d.map(v => v / n), up = Math.abs(w[1]) > .9 ? [1, 0, 0] : [0, 1, 0];
    const X = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    let u = X(w, up); const m = Math.hypot(...u); u = u.map(v => v / m); const v = X(w, u);
    const at = (o, N, k = r) => o.map((x, i) => x + N[i] * k);
    for (let i = 0; i < seg; i++) {
      const N = [i, i + 1].map(j => { const a = j / seg * 2 * Math.PI; return u.map((x, t) => x * Math.cos(a) + v[t] * Math.sin(a)) });
      quad(at(p, N[0]), at(p, N[1]), at(q, N[1]), at(q, N[0]), N[0], N[1], c);
      if (cap) for (const [o, s] of [[p, -1], [q, 1]]) { 
        const tip = o.map((x, t) => x + w[t] * s * r * .7), mid = N.map(k => o.map((x, t) => x + k[t] * r * .75 + w[t] * s * r * .45)), W = w.map(x => x * s);
        quad(at(o, N[0]), at(o, N[1]), mid[1], mid[0], N[0], N[1], c); put(mid[0], W, c); put(mid[1], W, c); put(tip, W, c);
      }
    }
  }
  const mesh = draw => { buf = []; draw(); const vertices = new Float32Array(buf); if (!gl) return {vertices}; const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, vertices, gl.STATIC_DRAW); return { b, vertices, n: buf.length / 9 } };

  
  const WHITE = 0xe6ebe8, STEEL = 0x9fb0b5, DARK = 0x3d5059, TEAL = 0x158f84, YEL = 0xe0ab3a, RED = 0xc9553f, BLD = 0x6f858d, GLASS = 0x7fd8d2, CONC = 0x55666d;
  const rail = (x, y, z, r) => { lathe(x, y, z, [[r - .3, 0], [r, 0], [r, .1], [r - .3, .1]], DARK); for (const h of [.35, .62]) lathe(x, y + h, z, [[r - .03, 0], [r + .03, 0], [r + .03, .06], [r - .03, .06]], YEL);
    for (let i = 0; i < 10; i++) { const a = i / 5 * Math.PI; rod([x + r * Math.cos(a), y, z + r * Math.sin(a)], [x + r * Math.cos(a), y + .65, z + r * Math.sin(a)], .03, YEL, 4) } };
  const tank = (x, z, r, h) => { lathe(x, 0, z, [[r + .35, 0], [r + .35, .18], [r, .18], [r, h], [r * .5, h + r * .16], [0, h + r * .2]], WHITE, 40);
    for (const k of [.33, .66]) lathe(x, h * k, z, [[r, 0], [r + .05, 0], [r + .05, .08], [r, .08]], STEEL, 40);
    rail(x, h - .05, z, r + .08);
    for (let i = 0; i < 22; i++) { const a = .5 + i * .1; box(x + (r + .28) * Math.cos(a), .3 + i * (h - .4) / 22, z + (r + .28) * Math.sin(a), .42, .07, .42, YEL) } };
  const column = (x, z, r, h, decks) => { lathe(x, 0, z, [[r + .25, 0], [r + .25, .9], [r, .9], [r, h], [r * .8, h + r * .45], [r * .35, h + r * .72], [0, h + r * .78]], WHITE, 32);
    for (const k of decks) { rail(x, h * k, z, r + .55); lathe(x, h * k - .5, z, [[r, 0], [r + .04, 0], [r + .04, .3], [r, .3]], TEAL) } rod([x + r + .2, 0, z], [x + r + .2, h, z], .12, TEAL) };
  const stack = (x, z, h) => { for (let i = 0; i < 6; i++) lathe(x, h * i / 6, z, [[.62 - i * .04, 0], [.58 - i * .04, h / 6]], i % 2 ? WHITE : RED, 20); lathe(x, h, z, [[.36, 0], [.44, .1], [.44, .3], [.3, .3]], DARK, 20) };
  const pole = (x, y, z) => { rod([x, 0, z], [x, y, z], .07, STEEL, 6); box(x, 0, z, .5, .12, .5, CONC) };
  const truck = (x, z) => { box(x, .55, z, 7, .2, 1.5, DARK); rod([x - 3, 1.65, z], [x + 1.6, 1.65, z], .95, STEEL, 20, true); for (const k of [-2.4, -.7, 1]) lathe(x + k, 1.6, z, [[.3, .9], [.3, 1.15], [0, 1.15]], DARK, 10);
    box(x + 3.35, .6, z, 1.2, 1.7, 1.5, TEAL); box(x + 3.75, 1.4, z, .45, .6, 1.35, GLASS); for (const k of [-2.7, -1.9, 1.2, 3.2]) for (const s of [-1, 1]) rod([x + k, .45, z + s * .55], [x + k, .45, z + s * .85], .43, 0x1b272d, 14, true) };

  const ground = mesh(() => box(0, -.9, 1, 42, .9, 26.4, 0x9fb9c6));
  const scene = mesh(() => {
    for (const p of Object.values(PLACES)) { const [x, z, w, d] = p.pad; 
      for (const s of [-1, 1]) { box(x, .01, z + s * d / 2, w, .05, .12, 0xe2eef2); box(x + s * w / 2, .01, z, .12, .05, d, 0xe2eef2) } }
    tank(-16.6, -9, 3, 5.2); tank(-9.3, -9, 3, 5.2); tank(-16.4, -2, 2.3, 4); tank(-10, -2, 2.3, 4);
    pole(-5.8, 4.9, -11.2); box(-5.8, 4.4, -11.2, 1, .06, .06, STEEL); pole(-19.5, 3.9, .6); pole(-19.5, .9, -5.4); pole(-13.4, 1.3, -5.6); pole(-6.2, .9, -3.4);
    
    column(-.6, -9, 1.15, 9.2, [.45, .95]); column(3.4, -9.4, 1.5, 12, [.35, .65, .96]); column(7.1, -9, 1.05, 7.6, [.5, .94]);
    rod([-.6, 9.9, -9], [3.4, 9.9, -9.4], .16, TEAL); rod([3.4, 7, -9.4], [7.1, 7, -9], .16, YEL); rod([7.1, 5, -9], [7.1, 5, -4], .14, TEAL); rod([7.1, 5, -4], [7.1, 3, -3], .14, TEAL);
    for (const x of [2.4, 7]) box(x, 0, -3, .7, 1.1, 2.6, CONC); rod([1.4, 2.2, -3], [8, 2.2, -3], 1.35, STEEL, 28, true); for (const x of [2.6, 4.7, 6.8]) rod([x, 2.2, -3], [x + .14, 2.2, -3], 1.4, TEAL, 28);
    stack(9.6, -6.4, 9.5); stack(9.6, -8.8, 9.5); box(9.4, 0, -3.6, 1.5, 1.8, 1.8, RED);
    for (const x of [-2.4, -.4]) { box(x, 0, -1.4, 1.3, .25, .9, CONC); rod([x - .5, .7, -1.4], [x + .5, .7, -1.4], .42, TEAL, 16, true); rod([x, 1, -1.4], [x, 1.7, -1.4], .13, YEL) } pole(-3.2, 4.1, -5.2); pole(9.4, 2.3, -.6);
    
    box(16, 0, -7.4, 7.8, 3.2, 6.6, BLD); box(16, 3.2, -7.4, 8.1, .25, 6.9, 0xa9b9bd); box(16, 1.3, -4.05, 6.8, 1.1, .1, GLASS); box(12.05, 1.3, -7.4, .1, 1.1, 5, GLASS); box(14, 3.45, -9, 1.6, .7, 1.3, STEEL); box(17.6, 3.45, -6.4, 1.2, .5, 1.2, STEEL);
    rod([19.4, 0, -10.8], [19.4, 8.8, -10.8], .1, RED, 6); for (const y of [2, 4, 6, 8]) box(19.4, y, -10.8, .8 - y * .06, .06, .8 - y * .06, WHITE); box(13.4, 0, -3.2 - .9, 1, 1, .02, DARK); pole(19.4, 3.7, -3); for (const x of [13.2, 14.6]) box(x, 0, -2, 1, 1.7, .9, DARK);
    
    for (let x = -19; x <= 20; x += 3.9) { box(x, 0, 2.2, .18, 2.2, .18, STEEL); box(x, 0, 3.6, .18, 2.2, .18, STEEL); box(x, 2.1, 2.9, .2, .16, 1.8, STEEL) }
    [TEAL, YEL, WHITE, TEAL].forEach((c, i) => rod([-19.6, 2.45, 2.35 + i * .37], [20, 2.45, 2.35 + i * .37], .13, c));
    for (const x of [-16.4, -10]) rod([x, .5, .4], [x, 2.4, 2.4], .14, TEAL); rod([3, 2.4, 2.4], [3, 1, -1.6], .14, YEL);
    
    truck(-14.6, 8.6); truck(-8, 10.4 - 3.6); for (const x of [-17.5, -11.5]) for (const z of [7.2, 10]) pole(x, 3.6, z); box(-14.5, 3.6, 8.6, 7, .2, 3.6, 0x84989f);
    box(-2.8, 0, 10, 4.2, 3.4, 5.4, BLD); box(-2.8, 3.4, 10, 4.5, .25, 5.7, 0xa9b9bd); box(-4.95, 0, 10, .08, 2.4, 2.6, STEEL); pole(-5.4, 5.5, 5.2); pole(-9.6, 4.7, 11.6); pole(-19.4, 4.1, 8.4); pole(-13, 1.2, 12.6); pole(-11.4, 1.7, 5.4);
    box(-18.6, 0, 12.2, .8, 1.6, .8, YEL); for (let i = 0; i < 6; i++) box(-17.8 + i * .6, 1.05, 12.2, .6, .13, .13, i % 2 ? WHITE : RED);
    
    for (let i = 0; i < 13; i++) { const x = 3.2 + (i % 7) * 2.1, z = i < 7 ? 6.6 : 11; box(x, 0, z, 1.35, 2.1, 1, BLD); box(x, .3, z + .51, 1.05, 1.5, .03, 0x87a0a8); box(x - .35, 1.45, z + .53, .16, .16, .03, YEL) }
    for (const z of [6.8, 10.6]) { box(18.6, 0, z, 2, 1.7, 1.8, CONC); for (let i = -2; i <= 2; i++) box(18.6 + i * .42, .2, z, .1, 1.3, 2.2, STEEL); for (const s of [-.5, 0, .5]) lathe(18.6 + s, 1.7, z, [[.12, 0], [.16, .3], [.08, .6], [0, .62]], WHITE, 8) }
    rod([18.6, 2.3, 6.8], [18.6, 2.3, 10.6], .05, YEL, 5); rod([3.2, .12, 8.8], [17.6, .12, 8.8], .1, YEL, 6);
    // Raised transfer manifold, pipe bridge braces and isolation valves.
    for (let x=-19; x<18; x+=3.9) {
      rod([x,0,3.6],[x+3.9,2.1,3.6],.06,STEEL,5);
      rod([x,2.1,3.6],[x+3.9,0,3.6],.06,STEEL,5);
      for(const z of [2.35,2.72,3.09,3.46])rod([x-.12,2.45,z],[x+.12,2.45,z],.17,DARK,10,true)
    }
    for(const [x,z] of [[-16.4,.4],[-10,.4],[3,-1.6],[-8,6.8]]){
      rod([x,.35,z],[x,3.15,z],.15,0xb57522);
      rod([x,3.15,z],[x,3.15,2.35],.16,0xb57522);
      rod([x,2.45,2.35],[x,3.15,2.35],.16,0xb57522);
      for(const y of [2.65,2.87])lathe(x,y,z,[[.26,0],[.26,.09]],STEEL,12);
      lathe(x,3.4,z,[[.3,0],[.3,.09]],RED,14);
      rod([x,3.12,z],[x,3.43,z],.055,DARK);
    }
    for(const [x,z,r,h] of [[-.6,-9,1.15,9.2],[3.4,-9.4,1.5,12],[7.1,-9,1.05,7.6]]){
      for(const side of [-.24,.24])rod([x+side,0,z+r+.29],[x+side,h+.15,z+r+.29],.044,YEL,5);
      for(let y=.35;y<h;y+=.46)rod([x-.24,y,z+r+.29],[x+.24,y,z+r+.29],.035,STEEL,5);
      for(const q of [.18,.49,.8])lathe(x,h*q,z,[[r+.04,0],[r+.04,.1]],STEEL,24);
      rod([x,h+.6,z],[x,h+1.2,z],.1,RED)
    }
    for (const [x,z] of [[-16.6,-9],[-9.3,-9],[-16.4,-2],[-10,-2]]){
      const y=z===-9?5.8:4.46;
      lathe(x,y,z,[[.56,0],[.56,.2],[.35,.23],[.35,.54],[0,.54]],STEEL,16);
      for(let i=0;i<10;i++){const a=i*Math.PI/5,r=z===-9?2.9:2.25;rod([x,y,z],[x+Math.sin(a)*r,y-.41,z+Math.cos(a)*r],.029,0xa7b6bc,4)}
    }
    for(let x=13;x<19.4;x+=1.1)box(x,1.28,-3.97,.075,1.18,.12,STEEL);
    for(let x=13.3;x<19;x+=1.65){
      box(x,3.46,-5.4,1.25,.38,1.25,WHITE);
      lathe(x,3.84,-5.4,[[.49,0],[.49,.08],[0,.08]],DARK,16)
    }
    for(let i=0;i<13;i++){const x=3.2+(i%7)*2.1,z=i<7?6.6:11;
      for(let j=0;j<4;j++)box(x,.44+j*.16,z+.55,.78,.06,.04,DARK);
      box(x+.33,1.5,z+.55,.14,.15,.05,0x12b595)}
    for(let i=0;i<19;i++)box(-19.6+i*2.15,.021,4.96,1.2,.029,.09,WHITE);
    for(let x=-19;x<20;x+=3.8){box(x,0,-11.95,.08,1.2,.08,STEEL);rod([x,1.15,-11.95],[x+3.8,1.15,-11.95],.04,STEEL,4)}
  });
  const ball = mesh(() => lathe(0, 0, 0, Array.from({ length: 9 }, (_, i) => [Math.sin(i / 8 * Math.PI), -Math.cos(i / 8 * Math.PI)]), 0xffffff, 16));
  const tube = mesh(() => lathe(0, 0, 0, [[1, 0], [1, 1]], 0xffffff, 16)), slab = mesh(() => box(0, 0, 0, 1, 1, 1, 0xffffff));
  let grid, U={}, A;
  if (gl) try {
  grid = (() => { const a = []; for (let i = -60; i <= 60; i += 4) a.push(i, 0, -60, i, 0, 60, -60, 0, i, 60, 0, i); const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b);
    const v = []; for (let i = 0; i < a.length; i += 3) v.push(a[i], -.95, a[i + 2], 0, 1, 0, .45, .7, .76); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(v), gl.STATIC_DRAW); return { b, n: v.length / 9 } })();

  const sh = (t, s) => { const o = gl.createShader(t); gl.shaderSource(o, s); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw gl.getShaderInfoLog(o); return o };
  const P = gl.createProgram();
  gl.attachShader(P, sh(gl.VERTEX_SHADER, `attribute vec3 p,n,c;uniform mat4 V;uniform vec3 O,K;uniform mediump vec3 L;uniform float S;varying mediump vec3 N,C,W;
    void main(){vec3 w=p*K+O;if(S>.5)w=vec3(w.x-L.x/L.y*w.y,.015,w.z-L.z/L.y*w.y);W=w;N=n;C=c;gl_Position=V*vec4(w,1.);}`));
  gl.attachShader(P, sh(gl.FRAGMENT_SHADER, `precision mediump float;varying mediump vec3 N,C,W;uniform mediump vec3 L;uniform vec3 E;uniform vec4 T;uniform float M;
    void main(){if(M>2.5){float a=.3*clamp(1.-length(W.xz)/52.,0.,1.);gl_FragColor=vec4(C*a,a);return;}
    if(M>1.5){float a=T.a*(1.-W.y/22.);gl_FragColor=vec4(T.rgb*a,a);return;}
    if(M>.5){gl_FragColor=vec4(T.rgb*T.a,T.a);return;}
    vec3 n=normalize(N),v=normalize(E-W);float d=max(dot(n,L),0.),s=pow(max(dot(n,normalize(L+v)),0.),36.);
    vec3 c=C*(vec3(.2,.27,.33)+vec3(.1,.13,.15)*n.y+vec3(.78,.74,.66)*d)+s*.16;gl_FragColor=vec4(c,1.);}`));
  gl.linkProgram(P); if (!gl.getProgramParameter(P, gl.LINK_STATUS)) throw gl.getProgramInfoLog(P); gl.useProgram(P);
  for (const k of 'V,O,K,L,S,E,T,M'.split(',')) U[k] = gl.getUniformLocation(P, k);
  A = ['p', 'n', 'c'].map(k => gl.getAttribLocation(P, k)); A.forEach(a => gl.enableVertexAttribArray(a));
  gl.uniform3fv(U.L, L); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.clearColor(0, 0, 0, 0);
  } catch(e) { console.warn(e); useCPU(); if(!cpu) return null; }
  function go(m, { o = [0, 0, 0], k = [1, 1, 1], mode = 0, tint = [0, 0, 0, 1], flat = 0, prim = gl.TRIANGLES } = {}) {
    gl.bindBuffer(gl.ARRAY_BUFFER, m.b); A.forEach((a, i) => gl.vertexAttribPointer(a, 3, gl.FLOAT, false, 36, i * 12));
    gl.uniform3fv(U.O, o); gl.uniform3fv(U.K, k); gl.uniform1f(U.M, mode); gl.uniform4fv(U.T, tint); gl.uniform1f(U.S, flat); gl.drawArrays(prim, 0, m.n) }

  
  const HOME = { yaw: .37, pitch: .54, dist: 72, x: 1, y: 1.1, z: .6 };
  const cam = { ...HOME }, goal = { ...HOME }; let VP = null, W = 1, H = 1, dirty = true, st = [], pads = {};
  function view() {
    const far = Math.max(1, 1.75 / (W / H)), r = cam.dist * far, cp = Math.cos(cam.pitch), e = [cam.x + r * cp * Math.sin(cam.yaw), cam.y + r * Math.sin(cam.pitch), cam.z + r * cp * Math.cos(cam.yaw)];
    const nrm = v => { const n = Math.hypot(...v); return v.map(x => x / n) }, X = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const f = nrm([e[0] - cam.x, e[1] - cam.y, e[2] - cam.z]), s = nrm(X([0, 1, 0], f)), u = X(f, s), q = 1 / Math.tan(.24), a = W / H, n = 4, F = 400;
    const v = [s[0], u[0], f[0], 0, s[1], u[1], f[1], 0, s[2], u[2], f[2], 0, -dot(s, e), -dot(u, e), -dot(f, e), 1], p = [q / a, 0, 0, 0, 0, q, 0, 0, 0, 0, (F + n) / (n - F), -1, 0, 0, 2 * F * n / (n - F), 0];
    VP = new Float32Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let t = 0; for (let k = 0; k < 4; k++) t += p[k * 4 + j] * v[i * 4 + k]; VP[i * 4 + j] = t }
    if(gl){gl.uniformMatrix4fv(U.V, false, VP); gl.uniform3fv(U.E, e)} }
  const proj = p => { const m = VP, w = m[3] * p[0] + m[7] * p[1] + m[11] * p[2] + m[15]; return [(1 + (m[0] * p[0] + m[4] * p[1] + m[8] * p[2] + m[12]) / w) * W / 2, (1 - (m[1] * p[0] + m[5] * p[1] + m[9] * p[2] + m[13]) / w) * H / 2] };
  const spots = ids.map(i => SPOT[i]);
  const TINT = { quiet: [.45, .55, .6, 1], on: [.36, .86, .8, 1], atk: [1, .72, .3, 1], recent: [1, .62, .28, 1], det: [1, .3, .27, 1] };

  // Software path uses the same 3D vertices, camera, depth and device coordinates.
  // Cache the static geometry between camera moves. Only indicators change on replay.
  let cached = null;
  function softwareFrame() {
    const width = surface.width, height = surface.height;
    const key = [width,height,...VP].join(',');
    if (!cached || cached.key !== key) {
      const image = cpu.createImageData(width, height), rgba = image.data;
      const depth = new Float32Array(width * height);
      const sx = width / 2, sy = height / 2, m = VP;
      const px = new Float64Array(3), py = new Float64Array(3), iw = new Float64Array(3);
      for (const mesh of [ground, scene]) {
        const a = mesh.vertices;
        for (let i=0; i<a.length; i+=27) {
          let shade = 0;
          for (let j=0; j<3; ++j) {
            const k=i+9*j, x=a[k], y=a[k+1], z=a[k+2];
            iw[j] = 1/(m[3]*x+m[7]*y+m[11]*z+m[15]);
            px[j] = sx*(1+(m[0]*x+m[4]*y+m[8]*z+m[12])*iw[j]);
            py[j] = sy*(1-(m[1]*x+m[5]*y+m[9]*z+m[13])*iw[j]);
            shade += Math.max(0,a[k+3]*L[0]+a[k+4]*L[1]+a[k+5]*L[2]);
          }
          if (iw[0]<=0 || iw[1]<=0 || iw[2]<=0) continue;
          const left=Math.max(0,Math.ceil(Math.min(px[0],px[1],px[2]))), right=Math.min(width-1,Math.floor(Math.max(px[0],px[1],px[2])));
          const top=Math.max(0,Math.ceil(Math.min(py[0],py[1],py[2]))), bottom=Math.min(height-1,Math.floor(Math.max(py[0],py[1],py[2])));
          if(left>right || top>bottom) continue;
          const ax=px[1]-px[0], ay=py[1]-py[0], bx=px[2]-px[0], by=py[2]-py[0];
          const area=ax*by-ay*bx;
          if(Math.abs(area)<1e-7) continue;
          const lum=.27+.10*a[i+4]+.74*shade/3;
          const r=255*a[i+6]*(lum-.03), g=255*a[i+7]*lum, b=255*a[i+8]*(lum+.045);
          for(let y=top; y<=bottom; ++y) for(let x=left; x<=right; ++x) {
            const u=((x-px[0])*by-(y-py[0])*bx)/area, v=((y-py[0])*ax-(x-px[0])*ay)/area;
            if(u<0||v<0||u+v>1) continue;
            const at=y*width+x, d=iw[0]*(1-u-v)+iw[1]*u+iw[2]*v;
            if(d<=depth[at]) continue;
            depth[at]=d;
            const o=at*4; rgba[o]=r; rgba[o+1]=g; rgba[o+2]=b; rgba[o+3]=255;
          }
        }
      }
      cached={key,image};
    }
    cpu.putImageData(cached.image,0,0);
    cpu.save(); cpu.scale(width/W,height/H);
    for (const [zone,status] of Object.entries(pads)) {
      const [x,z,w,d]=PLACES[zone].pad;
      cpu.beginPath();
      for(const [a,b] of [[-1,-1],[1,-1],[1,1],[-1,1]]) {
        const p=proj([x+a*w/2,.1,z+b*d/2]); cpu.lineTo(p[0],p[1]);
      }
      cpu.closePath(); cpu.strokeStyle=status==='det'?'#ff7268':'#66d9c7';cpu.lineWidth=1.5;cpu.stroke();
    }
    for(const highlighted of [false,true]) st.forEach((state,i)=>{
      if((state.k==='det')!==highlighted) return;
      const [x,y]=proj(spots[i]), tint=TINT[state.k];
      const color='rgb('+tint.map(v=>Math.round(255*v)).join(',')+')';
      if(highlighted) {
        const beam=cpu.createLinearGradient(x,y,x,y-130);
        beam.addColorStop(0,'rgba(255,76,65,.85)');beam.addColorStop(1,'rgba(255,76,65,0)');
        cpu.fillStyle=beam;cpu.fillRect(x-5,y-130,10,130);
      }
      cpu.beginPath();cpu.arc(x,y,highlighted?7:state.pick?6:4,0,2*Math.PI);
      cpu.fillStyle=color;cpu.fill();cpu.strokeStyle=state.pick||highlighted?'white':'#0b2b37';cpu.lineWidth=1.4;cpu.stroke();
    });
    cpu.restore();return true;
  }

  canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();useCPU();dirty=true});
  function frame(ms) {
    let move = false; for (const k in goal) { const d = goal[k] - cam[k]; if (Math.abs(d) > .002) { cam[k] += (still || cpu) ? d : d * .14; move = true } }
    const hot = st.some(s => s.k === 'det');
    if (!move && !dirty && (!hot || still || cpu)) return false;
    const w=canvas.clientWidth, h=canvas.clientHeight;
    if (!w || !h) { dirty=true; return false; }
    dirty=false;
    const dpr=Math.min(devicePixelRatio || 1, 2, cpu?Math.sqrt(1500000/(w*h)):2);
    W = w; H = h; if (surface.width !== (w * dpr | 0) || surface.height !== (h * dpr | 0)) { surface.width = w * dpr | 0; surface.height = h * dpr | 0 }
    if (cpu) { view(); return softwareFrame(); }
    gl.viewport(0, 0, canvas.width, canvas.height); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT); view();
    const pulse = still ? .6 : .5 + .5 * Math.sin(ms / 170);
    gl.enable(gl.DEPTH_TEST); go(grid, { mode: 3, prim: gl.LINES });
    gl.enable(gl.STENCIL_TEST); gl.stencilFunc(gl.ALWAYS, 1, 255); gl.stencilOp(gl.KEEP, gl.KEEP, gl.REPLACE); go(ground);
    gl.depthMask(false);
    for (const z in PLACES) { const c = pads[z]; if (!c) continue; const [x, y, w, d] = PLACES[z].pad; go(slab, { o: [x, .005, y], k: [w, .001, d], mode: 1, tint: c === 'det' ? [.95, .25, .22, .16 + .16 * pulse] : [.3, .8, .75, .16] }) }
    gl.stencilFunc(gl.EQUAL, 1, 255); gl.stencilOp(gl.KEEP, gl.KEEP, gl.INCR); gl.enable(gl.POLYGON_OFFSET_FILL); gl.polygonOffset(-2, -2); go(scene, { mode: 1, flat: 1, tint: [.02, .06, .09, .42] });
    gl.disable(gl.POLYGON_OFFSET_FILL); gl.disable(gl.STENCIL_TEST); gl.depthMask(true); go(scene);
    
    const dots = a => st.forEach((s, i) => { const p = spots[i], big = s.k === 'det' ? .5 + .12 * pulse : s.k === 'atk' || s.k === 'recent' ? .42 : .3, c = TINT[s.k]; go(ball, { o: p, k: [big, big, big], mode: 1, tint: [c[0], c[1], c[2], a] }) });
    gl.disable(gl.DEPTH_TEST); dots(.28); gl.enable(gl.DEPTH_TEST); dots(1); gl.depthMask(false);
    st.forEach((s, i) => { const p = spots[i];
      if (s.k === 'det') { go(tube, { o: [p[0], 0, p[2]], k: [.34, 19, .34], mode: 2, tint: [1, .33, .3, .34] }); go(ball, { o: p, k: Array(3).fill(.85 + .45 * pulse), mode: 1, tint: [1, .3, .27, .26] }) }
      if (s.pick) go(ball, { o: p, k: [.85, .85, .85], mode: 1, tint: [1, 1, 1, .34] }) });
    gl.depthMask(true); return true }

  const wrap = () => { const a = Math.PI * 2; while (goal.yaw - cam.yaw > Math.PI) goal.yaw -= a; while (cam.yaw - goal.yaw > Math.PI) goal.yaw += a };
  return {
    frame, spots, point:proj, get ready(){return VP!==null}, project: i => proj(spots[i]), label: z => proj(PLACES[z].at), touch: () => dirty = true,
    set(states, zones) { st = states; pads = zones; dirty = true },
    turn(dx, dy) { goal.yaw -= dx * .006; goal.pitch = Math.min(1.35, Math.max(.2, goal.pitch + dy * .005)); cam.yaw = goal.yaw; cam.pitch = goal.pitch; dirty = true },
    zoom(f) { goal.dist = Math.min(90, Math.max(20, goal.dist * f)) },
    focus(z) { const [x, y, w, d] = PLACES[z].pad; Object.assign(goal, { x, z: y, y: 2, dist: Math.max(w, d) * 2.1 }); wrap() },
    look(i) { const p = spots[i]; Object.assign(goal, { x: p[0], z: p[2], y: 2.4, dist: 30 }); wrap() },
    reset() { Object.assign(goal, HOME); wrap() },
    pick(x, y, r = 16) { let b = -1, m = r; spots.forEach((p, i) => { const q = proj(p), d = Math.hypot(q[0] - x, q[1] - y); if (d < m) { m = d; b = i } }); return b }
  };
}
