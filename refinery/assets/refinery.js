// Generic presentation model. Coordinates describe the illustration only.
(() => {
    "use strict";
    const TAU = Math.PI * 2;
    const add = (a, b) => a.map((v, i) => v + b[i]);
    const sub = (a, b) => a.map((v, i) => v - b[i]);
    const mul = (a, s) => a.map(v => v * s);
    const dot = (a, b) => a.reduce((sum, v, i) => sum + v * b[i], 0);
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    const unit = a => mul(a, 1 / (Math.hypot(...a) || 1));
    const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
    const C = Object.fromEntries(Object.entries({
        slab: "#677b81", rim: "#35484e", pad: "#a2aaa7", road: "#48585c", mark: "#c9b77e",
        pale: "#d6dfdc", white: "#e9ede7", silver: "#b4c5c3", steel: "#8fa5a7", dark: "#536a70", iron: "#3b5259",
        teal: "#328f8b", deep: "#296967", mint: "#77b4aa", ochre: "#ce994e", gold: "#edbd63",
        brick: "#ba6e51", window: "#316471", blue: "#637f8d", rubber: "#293d41"
    }).map(([k, v]) => [k, rgb(v)]));
    class Mesh {
        constructor() { this.data = []; }
        tri(a, b, c, color, normals) {
            const n = normals || Array(3).fill(unit(cross(sub(b, a), sub(c, a))));
            [a, b, c].forEach((p, i) => this.data.push(...p, ...n[i], ...color));
        }
        quad(a, b, c, d, col, n) {
            this.tri(a, b, c, col, n && [n[0], n[1], n[2]]);
            this.tri(a, c, d, col, n && [n[0], n[2], n[3]]);
        }
        box(x, y, z, w, h, d, col) {
            const v = [[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1], [-1, 1, -1], [1, 1, -1], [1, 1, 1], [-1, 1, 1]]
                .map(([a, b, c]) => [x + a * w / 2, y + b * h / 2, z + c * d / 2]);
            [[0, 1, 2, 3], [4, 7, 6, 5], [3, 2, 6, 7], [1, 0, 4, 5], [2, 1, 5, 6], [0, 3, 7, 4]].forEach(q => this.quad(...q.map(i => v[i]), col));
        }
        tube(start, end, r, col, n = 10, rEnd = r) {
            const axis = unit(sub(end, start));
            const u = unit(cross(axis, Math.abs(axis[1]) < .9 ? [0, 1, 0] : [1, 0, 0])), v = cross(axis, u);
            const slope = (r - rEnd) / Math.max(.0001, Math.hypot(...sub(end, start)));
            const ring = i => add(mul(u, Math.cos(i * TAU / n)), mul(v, Math.sin(i * TAU / n)));
            for (let i = 0; i < n; i++) {
                const a = ring(i), b = ring(i + 1), na = unit(add(a, mul(axis, slope))), nb = unit(add(b, mul(axis, slope)));
                const p = add(start, mul(a, r)), q = add(start, mul(b, r)), s = add(end, mul(b, rEnd)), t = add(end, mul(a, rEnd));
                this.quad(p, q, s, t, col, [na, nb, nb, na]);
                this.tri(end, t, s, col, [axis, axis, axis]);
                const back = mul(axis, -1);
                this.tri(start, q, p, col, [back, back, back]);
            }
        }
        cylinder(x, z, y, r, h, color, n = 28, top = r) { this.tube([x, y, z], [x, y + h, z], r, color, n, top); }
        pipe(points, r, col, n = 9) { for (let i = 1; i < points.length; i++)
            this.tube(points[i - 1], points[i], r, col, n); }
        ring(x, y, z, r, t, col, n = 24) {
            const pts = Array.from({ length: n + 1 }, (_, i) => [x + r * Math.cos(TAU * i / n), y, z + r * Math.sin(TAU * i / n)]);
            this.pipe(pts, t, col, 5);
        }
    }
    function buildModel(continuous) {
        const site = new Mesh(), m = new Mesh(), grid = new Mesh();
        const slab = (x, z, w, d) => site.box(x, .035, z, w, .12, d, C.pad);
        site.box(0, -.35, 0, 22.8, .36, 12.7, C.rim);
        site.box(0, -.13, 0, 22.8, .18, 12.7, C.slab);
        site.box(0, -.018, 0, 22.48, .06, 12.38, C.road);
        slab(-6.8, -1.1, 7.8, 9.25);
        slab(1.3, -1.7, 7.45, 8.05);
        slab(8.1, -1.0, 4.7, 9.5);
        slab(1.3, 4.45, 15.2, 2.75);
        for (let x = -10.8; x < 11; x += 1.15)
            site.box(x, .026, 3.0, .57, .014, .045, C.mark);
        for (let z = -5.85; z < 3; z += .92)
            site.box(-2.64, .026, z, .045, .014, .44, C.mark);
        for (let x = -10.8; x < 11; x += 1.3)
            site.box(x, -.345, 6.366, .34, .07, .025, C.steel);
        for (let v = -50; v <= 50; v += 1.65) {
            const col = rgb("#45646b");
            for (const p of [[v, -.56, -55], [v, -.56, 55], [-55, -.56, v], [55, -.56, v]])
                grid.data.push(...p, 0, 1, 0, ...col);
        }
        function ladder(x, z, h, y = .19) {
            for (const a of [-.115, .115])
                m.tube([x + a, y, z], [x + a, y + h, z], .026, C.gold, 5);
            for (let k = .14; k < h; k += .29)
                m.tube([x - .12, y + k, z], [x + .12, y + k, z], .022, C.gold, 5);
        }
        function railing(x, z, y, r, col = C.gold, n = 14) {
            m.ring(x, y + .27, z, r, .024, col, 24);
            for (let i = 0; i < n; i++) {
                const a = i * TAU / n, px = x + Math.cos(a) * r, pz = z + Math.sin(a) * r;
                m.tube([px, y, pz], [px, y + .28, pz], .024, col, 5);
            }
        }
        function tank(x, z, r, h) {
            const base = .12;
            m.cylinder(x, z, base, r * 1.06, .14, C.steel);
            m.cylinder(x, z, base + .14, r, h, C.pale, 36);
            m.cylinder(x, z, base + .18, r * 1.004, h * .16, C.teal, 36);
            for (let s = 1; s <= 3; s++)
                m.cylinder(x, z, base + .16 + h * s / 4, r * 1.012, .035, C.steel, 36);
            const y = base + .14 + h;
            m.cylinder(x, z, y, r * 1.015, .08, C.silver, 36);
            m.cylinder(x, z, y + .08, r, .26, C.white, 36, r * .29);
            m.cylinder(x, z, y + .34, r * .29, .06, C.silver);
            m.cylinder(x + .14, z, y + .38, .105, .12, C.dark, 12);
            railing(x, z, y + .08, r * .97, C.gold, 12);
            ladder(x + .15, z + r + .05, h + .29);
            m.pipe([[x + r * .75, .45, z + r * .62], [x + r + .27, .45, z + r * .62], [x + r + .27, .45, z + 1.8]], .085, C.teal);
        }
        tank(-8.7, -3.4, 1.34, 2.10);
        tank(-5.35, -3.35, 1.44, 2.45);
        tank(-8.55, .65, 1.58, 2.45);
        tank(-5.1, .75, 1.28, 2.04);
        function tower(x, z, h, r, nDecks) {
            m.cylinder(x, z, .13, r * 1.52, .23, C.steel);
            m.cylinder(x, z, .36, r * 1.14, .63, C.dark, 24, r);
            m.cylinder(x, z, .98, r, h - .98, C.silver, 24);
            m.cylinder(x, z, h, r, .27, C.pale, 24, r * .50);
            m.cylinder(x, z, h + .27, r * .50, .1, C.steel, 18);
            for (let k = 1; k <= nDecks; k++) {
                const y = .65 + (h - .94) * k / nDecks;
                m.cylinder(x, z, y, r * 1.37, .10, C.dark, 24);
                m.cylinder(x, z, y + .08, r * 1.37, .04, C.ochre, 24);
                railing(x, z, y + .12, r * 1.30, C.gold, 9);
            }
            ladder(x, z + r * 1.05, h - .08);
            m.pipe([[x - r * .8, h - .55, z], [x - r - .24, h - .55, z], [x - r - .24, .72, z], [x - r - .24, .72, z + 1]], .07, C.deep, 8);
            m.cylinder(x + .06, z, h + .32, .08, .43, C.dark, 12);
        }
        tower(-.65, -3.05, 5.05, .62, 4);
        tower(1.40, -3.30, 6.15, .65, 5);
        tower(3.42, -3.2, 4.43, .57, 3);
        // Lattice supports and overhead service lines behind the columns.
        for (const x of [-1.7, .05, 1.8, 3.55]) {
            for (const z of [-4.62, -4.05])
                m.box(x, 1.72, z, .09, 3.19, .09, C.dark);
            m.box(x, 3.31, -4.34, .15, .12, .82, C.steel);
            if (x < 3.5) {
                for (const y of [.21, 1.74]) {
                    m.tube([x, y, -4.62], [x + 1.75, y + 1.50, -4.62], .037, C.steel, 5);
                    m.tube([x + 1.75, y, -4.62], [x, y + 1.50, -4.62], .037, C.steel, 5);
                }
            }
        }
        for (let i = 0; i < 3; i++) {
            const z = -4.64 + i * .27;
            m.pipe([[-1.95, 1.15, -2.53], [-1.95, 3.55 + i * .035, -2.53], [-1.95, 3.55 + i * .035, z],
                [3.83 + i * .18, 3.55 + i * .035, z], [3.83 + i * .18, .58, z]], .083, [C.silver, C.ochre, C.teal][i]);
        }
        // Processing deck with exposed bracing, pressure vessels and pipe headers.
        for (const x of [-.55, 1.25, 3.05]) {
            for (const z of [-.66, 1.4])
                m.box(x, .85, z, .12, 1.48, .12, C.iron);
            m.tube([x, .15, -.66], [x, 1.53, 1.4], .047, C.steel, 5);
        }
        m.box(1.25, 1.58, .37, 4.10, .15, 2.36, C.dark);
        for (const x of [-.05, 1.21, 2.46]) {
            m.cylinder(x, .29, 1.68, .43, 1.30, C.teal, 24);
            m.cylinder(x, .29, 2.98, .43, .23, C.mint, 24, .20);
            m.cylinder(x, .29, 1.84, .45, .1, C.silver);
            m.cylinder(x, .29, 2.76, .45, .07, C.silver);
            m.pipe([[x, 3.23, .29], [x, 3.42, .29], [x, 3.42, -.49], [x, 2.65, -.49]], .064, C.pale);
        }
        for (const z of [-.77, 1.53]) {
            m.tube([-.75, 1.99, z], [3.25, 1.99, z], .035, C.gold, 6);
            for (let x = -.75; x < 3.4; x += .8)
                m.box(x, 1.81, z, .046, .4, .046, C.gold);
        }
        for (let i = 0; i < 9; i++)
            m.box(3.47 + i * .16, 1.51 - i * .155, 1.11, .21, .10, .69, C.steel);
        for (const z of [.75, 1.46]) {
            m.tube([3.43, 1.87, z], [4.83, .55, z], .033, C.gold, 6);
            for (const i of [0, 4, 8])
                m.box(3.47 + i * .16, 1.69 - i * .155, z, .04, .40, .04, C.gold);
        }
        function building(x, z, w, d, h) {
            m.box(x, h / 2 + .12, z, w, h, d, C.mint);
            m.box(x, h * .44 + .1, z + d / 2 + .012, w * .94, h * .39, .04, C.deep);
            for (let a = -w * .39; a < w * .43; a += .46)
                m.box(x + a, h * .44 + .11, z + d / 2 + .04, .33, h * .27, .03, C.window);
            m.box(x, h + .15, z, w + .23, .13, d + .2, C.silver);
            for (let i = -w / 2 + .1; i < w / 2; i += .24)
                m.box(x + i, h + .225, z, .045, .025, d + .10, C.steel);
            for (let i = 0; i < 2; i++) {
                const px = x - w * .23 + i * w * .38;
                m.box(px, h + .40, z, .65, .30, .64, C.blue);
                m.cylinder(px, z, h + .55, .21, .045, C.dark, 16);
            }
        }
        building(7.8, -4.18, 3.55, 2.25, 1.36);
        for (let x = -10.55; x < -3.35; x += 1.00)
            m.box(x, .25, 2.61, .88, .27, .11, C.silver);
        for (let z = -5.22; z < 2.65; z += .98)
            m.box(-10.49, .25, z, .11, .27, .88, C.silver);
        function stack(x, z, h) {
            m.box(x, .26, z, .91, .32, .89, C.dark);
            for (let j = 0; j < 6; j++)
                m.cylinder(x, z, .42 + (h / 6) * j, .295 - .012 * j, h / 6, j % 2 ? C.pale : C.brick, 20, .283 - .012 * j);
            m.cylinder(x, z, h + .42, .26, .12, C.dark, 16);
            m.cylinder(x, z, h * .63, .43, .075, C.dark, 20);
            railing(x, z, h * .63 + .08, .41, C.gold, 7);
        }
        stack(8.92, -1.40, 5.57);
        stack(7.3, -1.40, 4.6);
        function exchanger(x, z) {
            for (const dz of [-.55, .55])
                m.box(x, .38, z + dz, .83, .52, .18, C.dark);
            m.tube([x, .93, z - .99], [x, .93, z + .99], .47, C.pale, 20);
            for (const dz of [-.93, -.53, .53, .93])
                m.tube([x, .93, z + dz - .035], [x, .93, z + dz + .035], .495, C.steel, 20);
            m.pipe([[x, .96, z + 1], [x, 1.08, z + 1.22], [x, 1.35, z + 1.22]], .1, C.ochre);
        }
        exchanger(6.6, 1.46);
        exchanger(8.25, 1.46);
        if (continuous) {
            slab(8.2, 4.50, 5.25, 2.99);
            tank(7.38, 4.90, .90, 1.34);
            tank(9.63, 4.69, 1.03, 1.63);
            m.box(9.82, .71, -.27, 1.48, 1.18, 1.62, C.brick);
            m.box(9.82, 1.35, -.27, 1.58, .15, 1.72, C.dark);
            m.pipe([[9.82, 1.43, -.27], [9.82, 1.70, -.27], [8.92, 1.70, -.27], [8.92, 1.70, -1.40]], .12, C.iron);
            m.pipe([[9.63, .39, 3.67], [7.38, .39, 3.67], [7.38, .39, 4.06]], .08, C.deep);
        }
        // An elevated rack ties together the separate illustrative equipment pads.
        for (let x = -7.6; x <= 8; x += 1.7) {
            for (const z of [3.64, 4.52])
                m.box(x, .77, z, .115, 1.31, .115, C.dark);
            m.box(x, 1.38, 4.08, .18, .13, 1.18, C.silver);
            m.tube([x, .28, 3.64], [x, 1.32, 4.52], .045, C.steel, 5);
        }
        for (let i = 0; i < 4; i++) {
            const z = 3.72 + i * .23;
            m.pipe([[-8.36, .36, 2.25], [-8.36, 1.58, 2.25], [-8.36, 1.58, z], [6.6 + i * .27, 1.58, z], [6.6 + i * .27, 1.58, 2.48]], i === 0 ? .113 : .083, [C.teal, C.ochre, C.pale, C.steel][i]);
        }
        for (let i = 0; i < 3; i++) {
            const x = 4.28 + i * .26;
            m.pipe([[x, .47, 3.63], [x, .47, 1.85], [x, 2.2, 1.85], [x, 2.2, -2.94], [3.54, 2.2, -2.94]], .072, [C.ochre, C.teal, C.silver][i]);
        }
        // A small pump skid along the front edge.
        [-4.8, -3.6, -2.4].forEach(x => {
            m.box(x, .22, 5.22, .87, .17, .62, C.iron);
            m.tube([x - .34, .49, 5.22], [x + .27, .49, 5.22], .21, C.deep, 14);
            m.cylinder(x + .24, 5.22, .45, .15, .27, C.ochre, 12);
        });
        return { site, plant: m, grid };
    }
    const vertexShader = `
    precision highp float;
    precision mediump int;
    attribute vec3 aPosition,aNormal,aColor;
    uniform vec3 uRight,uUp,uFront,uCenter;
    uniform vec2 uScale;
    uniform int uMode;
    varying vec3 vColor,vNormal,vPos;
    void main(){
      vec3 p=aPosition;
      if(uMode==1){ p.x+=p.y*.47; p.z-=p.y*.28; p.y=.12; }
      vec3 rel=p-uCenter;
      gl_Position=vec4(dot(rel,uRight)*uScale.x,dot(rel,uUp)*uScale.y,-dot(rel,uFront)/95.,1.);
      vNormal=aNormal;vColor=aColor;vPos=aPosition;
    }`;
    const fragmentShader = `
    precision highp float;
    precision mediump int;
    uniform int uMode;
    uniform vec3 uFront;
    varying vec3 vColor,vNormal,vPos;
    void main(){
      if(uMode==1){gl_FragColor=vec4(.055,.13,.15,.35);return;}
      if(uMode==2){gl_FragColor=vec4(vColor,.37*max(.0,1.-length(vPos.xz)/35.));return;}
      vec3 n=normalize(vNormal);vec3 light=normalize(vec3(-.48,.95,.45));
      float diffuse=max(dot(n,light),0.);
      float spec=pow(max(dot(n,normalize(light+uFront)),0.),26.)*.15;
      vec3 fill=vec3(.60,.68,.73)+vec3(.44,.41,.34)*diffuse;
      float contact=.91+.09*smoothstep(.12,1.8,vPos.y);
      gl_FragColor=vec4(vColor*fill*contact+spec,1.);
    }`;
    function webRenderer(gl, model) {
        function shader(type, src) {
            const s = gl.createShader(type);
            gl.shaderSource(s, src);
            gl.compileShader(s);
            if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
                throw new Error(gl.getShaderInfoLog(s));
            return s;
        }
        const program = gl.createProgram();
        gl.attachShader(program, shader(gl.VERTEX_SHADER, vertexShader));
        gl.attachShader(program, shader(gl.FRAGMENT_SHADER, fragmentShader));
        gl.linkProgram(program);
        if (!gl.getProgramParameter(program, gl.LINK_STATUS))
            throw new Error(gl.getProgramInfoLog(program));
        gl.useProgram(program);
        const attrs = ["aPosition", "aNormal", "aColor"].map(n => gl.getAttribLocation(program, n));
        const u = Object.fromEntries(["Right", "Up", "Front", "Center", "Scale", "Mode"].map(s => [s, gl.getUniformLocation(program, "u" + s)]));
        const buffers = {};
        for (const [name, mesh] of Object.entries(model)) {
            const buffer = gl.createBuffer();
            gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
            gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(mesh.data), gl.STATIC_DRAW);
            buffers[name] = { buffer, count: mesh.data.length / 9 };
        }
        function draw(name, mode, primitive) {
            const b = buffers[name];
            gl.bindBuffer(gl.ARRAY_BUFFER, b.buffer);
            attrs.forEach((a, i) => { gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 3, gl.FLOAT, false, 36, i * 12); });
            gl.uniform1i(u.Mode, mode);
            gl.drawArrays(primitive, 0, b.count);
        }
        return cam => {
            gl.viewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
            gl.clearColor(0, 0, 0, 0);
            gl.stencilMask(255);
            gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
            gl.uniform3fv(u.Right, cam.right);
            gl.uniform3fv(u.Up, cam.up);
            gl.uniform3fv(u.Front, cam.front);
            gl.uniform3fv(u.Center, cam.center);
            gl.uniform2f(u.Scale, cam.scale * 2 / cam.w, cam.scale * 2 / cam.h);
            gl.enable(gl.DEPTH_TEST);
            gl.enable(gl.BLEND);
            gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
            draw("grid", 2, gl.LINES);
            draw("site", 0, gl.TRIANGLES);
            if (gl.getContextAttributes().stencil) {
                gl.disable(gl.DEPTH_TEST);
                gl.enable(gl.STENCIL_TEST);
                gl.stencilFunc(gl.EQUAL, 0, 255);
                gl.stencilOp(gl.KEEP, gl.KEEP, gl.INCR);
                draw("plant", 1, gl.TRIANGLES);
                gl.disable(gl.STENCIL_TEST);
                gl.enable(gl.DEPTH_TEST);
            }
            draw("plant", 0, gl.TRIANGLES);
        };
    }
    // The same geometry remains navigable on machines where WebGL is disabled.
    function softwareRenderer(canvas, model) {
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        const light = unit([-.48, .95, .45]);
        // A depth buffer keeps large ground faces and overlapping pipes in the proper order.
        return cam => {
            const width = canvas.width, height = canvas.height, pixel = width / cam.w;
            ctx.setTransform(pixel, 0, 0, pixel, 0, 0);
            ctx.clearRect(0, 0, cam.w, cam.h);
            ctx.lineWidth = .65;
            ctx.strokeStyle = "#48606470";
            ctx.beginPath();
            for (let i = 0; i < model.grid.data.length; i += 18) {
                const p = project(model.grid.data.slice(i, i + 3), cam), q = project(model.grid.data.slice(i + 9, i + 12), cam);
                ctx.moveTo(...p);
                ctx.lineTo(...q);
            }
            ctx.stroke();
            const image = ctx.getImageData(0, 0, width, height), rgba = image.data;
            const depth = new Float32Array(width * height).fill(-Infinity), shadowed = new Uint8Array(width * height);
            const scale = cam.scale * pixel, half = unit(add(light, cam.front)), points = new Float64Array(9);
            const offsetX = width / 2 - dot(cam.center, cam.right) * scale, offsetY = height / 2 + dot(cam.center, cam.up) * scale;
            function draw(mesh, shadow) {
                const data = mesh.data;
                for (let i = 0; i < data.length; i += 27) {
                    for (let j = 0; j < 3; j++) {
                        const k = i + j * 9, idx = j * 3;
                        let x = data[k], y = data[k + 1], z = data[k + 2];
                        if (shadow) {
                            x += y * .47;
                            z -= y * .28;
                            y = .12;
                        }
                        points[idx] = offsetX + scale * (x * cam.right[0] + z * cam.right[2]);
                        points[idx + 1] = offsetY - scale * (x * cam.up[0] + y * cam.up[1] + z * cam.up[2]);
                        points[idx + 2] = x * cam.front[0] + y * cam.front[1] + z * cam.front[2];
                    }
                    const [ax, ay, az, bx, by, bz, cx, cy, cz] = points;
                    const det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
                    if (Math.abs(det) < .04)
                        continue;
                    const left = Math.max(0, Math.ceil(Math.min(ax, bx, cx) - .5)), right = Math.min(width - 1, Math.floor(Math.max(ax, bx, cx) - .5));
                    const top = Math.max(0, Math.ceil(Math.min(ay, by, cy) - .5)), bottom = Math.min(height - 1, Math.floor(Math.max(ay, by, cy) - .5));
                    if (left > right || top > bottom)
                        continue;
                    const da = (by - cy) / det, db = (cy - ay) / det, dyA = (cx - bx) / det, dyB = (ax - cx) / det;
                    const nx = (data[i + 3] + data[i + 12] + data[i + 21]) / 3, ny = (data[i + 4] + data[i + 13] + data[i + 22]) / 3, nz = (data[i + 5] + data[i + 14] + data[i + 23]) / 3;
                    const diffuse = Math.max(0, nx * light[0] + ny * light[1] + nz * light[2]);
                    const shine = 255 * .15 * Math.pow(Math.max(0, nx * half[0] + ny * half[1] + nz * half[2]), 26);
                    const red = data[i + 6] * 255 * (.60 + .44 * diffuse) + shine;
                    const green = data[i + 7] * 255 * (.68 + .41 * diffuse) + shine;
                    const blue = data[i + 8] * 255 * (.73 + .34 * diffuse) + shine;
                    for (let y = top; y <= bottom; y++) {
                        let a = da * (left + .5 - cx) + dyA * (y + .5 - cy), b = db * (left + .5 - cx) + dyB * (y + .5 - cy);
                        for (let x = left; x <= right; x++, a += da, b += db) {
                            if (a < 0 || b < 0 || a + b > 1)
                                continue;
                            const pos = y * width + x, k = pos * 4;
                            if (shadow) {
                                if (!shadowed[pos] && depth[pos] > -Infinity) {
                                    rgba[k] = rgba[k] * .67 + 4;
                                    rgba[k + 1] = rgba[k + 1] * .67 + 9;
                                    rgba[k + 2] = rgba[k + 2] * .67 + 11;
                                    shadowed[pos] = 1;
                                }
                            }
                            else {
                                const z = cz + a * (az - cz) + b * (bz - cz);
                                if (z < depth[pos])
                                    continue;
                                depth[pos] = z;
                                rgba[k] = red;
                                rgba[k + 1] = green;
                                rgba[k + 2] = blue;
                                rgba[k + 3] = 255;
                            }
                        }
                    }
                }
            }
            draw(model.site, false);
            draw(model.plant, true);
            draw(model.plant, false);
            ctx.putImageData(image, 0, 0);
        };
    }
    function project(p, cam) {
        const rel = sub(p, cam.center);
        return [cam.w / 2 + dot(rel, cam.right) * cam.scale, cam.h / 2 - dot(rel, cam.up) * cam.scale];
    }
    const anchors = { A: [-8.55, 3.51, .65], B: [1.25, 3.58, .3], C: [7.75, 1.79, 1.48] };
    const processAnchors = {
        crude: { position: [-8.55, 3.24, .65], radius: 1.16 },
        preheat: { position: [1.21, 3.43, .29], radius: .72 },
        heating: { position: [8.92, 6.09, -1.40], radius: .60 },
        distillation: { position: [1.4, 6.90, -3.30], radius: .74 },
        product: { position: [9.63, 2.13, 4.69], radius: .82 },
        control: { position: [7.8, 1.94, -4.18], radius: .83 }
    };
    window.createRefinery = function (canvas, positionMarkers, { continuous = false } = {}) {
        const defaultYaw = continuous ? .44 : .57, defaultPitch = continuous ? .51 : .49;
        let yaw = defaultYaw, pitch = defaultPitch, zoom = 1, frame = 0;
        const model = buildModel(continuous), options = { alpha: true, antialias: true, stencil: true, premultipliedAlpha: true };
        let gl = canvas.getContext("webgl", options), render;
        function fallback() {
            if (gl) {
                const alt = canvas.cloneNode(false);
                canvas.replaceWith(alt);
                canvas = alt;
                gl = null;
            }
            render = softwareRenderer(canvas, model);
            canvas.dataset.renderer = "canvas-3d";
        }
        if (gl) {
            try {
                render = webRenderer(gl, model);
                canvas.dataset.renderer = "webgl";
            }
            catch (error) {
                console.warn("Using the 3D software renderer:", error.message);
                fallback();
            }
        }
        else
            fallback();
        canvas.addEventListener("webglcontextlost", e => e.preventDefault());
        canvas.addEventListener("webglcontextrestored", () => { render = webRenderer(gl, model); schedule(); });
        function paint() {
            frame = 0;
            const w = canvas.clientWidth, h = canvas.clientHeight;
            if (!w || !h)
                return;
            const dpr = Math.min(window.devicePixelRatio || 1, continuous && !gl ? 1 : 2);
            const width = Math.round(w * dpr), height = Math.round(h * dpr);
            if (canvas.width !== width || canvas.height !== height) {
                canvas.width = width;
                canvas.height = height;
            }
            const sy = Math.sin(yaw), cy = Math.cos(yaw), sp = Math.sin(pitch), cp = Math.cos(pitch);
            const cam = { w, h, scale: 1, center: [0, 1.12, 0], right: [cy, 0, -sy], up: [-sy * sp, cp, -cy * sp], front: [sy * cp, sp, cy * cp] };
            const bounds = [[-11.4, -.56, -6.35], [-11.4, -.56, 6.35], [11.4, -.56, -6.35], [11.4, -.56, 6.35],
                [1.4, 6.9, -3.3], [8.92, 6.1, -1.4], [-8.6, 3.5, -3.4], [-.65, 5.9, -3.05]].map(p => project(p, cam));
            const xs = bounds.map(p => p[0]), ys = bounds.map(p => p[1]);
            const yMin = Math.min(...ys), yMax = Math.max(...ys);
            const scale = Math.min((w - 34) / (Math.max(...xs) - Math.min(...xs)), (h - (continuous ? 55 : 48)) / (yMax - yMin));
            cam.center = add(cam.center, mul(cam.up, h / 2 - (yMax + yMin) / 2));
            cam.scale = scale * zoom;
            render(cam);
            const targets = {};
            const pinPositions = continuous ? processAnchors : Object.fromEntries(Object.entries(anchors)
                .map(([id, position]) => [id, { position, radius: id === "A" ? .80 : .50 }]));
            for (const [id, { position: anchor, radius }] of Object.entries(pinPositions)) {
                const ring = [];
                for (let i = 0; i < 36; i++) {
                    const angle = TAU * i / 36;
                    ring.push(project([anchor[0] + Math.cos(angle) * radius, anchor[1] - .22, anchor[2] + Math.sin(angle) * radius], cam));
                }
                targets[id] = { point: project(anchor, cam), ring };
            }
            positionMarkers(targets, w, h);
        }
        function schedule() { if (!frame)
            frame = requestAnimationFrame(paint); }
        const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
        function changeZoom(v) { zoom = clamp(zoom * v, .68, 1.9); schedule(); }
        const pointers = new Map();
        let pinch = 0;
        canvas.addEventListener("pointerdown", e => {
            canvas.setPointerCapture(e.pointerId);
            pointers.set(e.pointerId, [e.clientX, e.clientY]);
            if (pointers.size === 2) {
                const [a, b] = pointers.values();
                pinch = Math.hypot(a[0] - b[0], a[1] - b[1]);
            }
        });
        canvas.addEventListener("pointermove", e => {
            const last = pointers.get(e.pointerId);
            if (!last)
                return;
            pointers.set(e.pointerId, [e.clientX, e.clientY]);
            if (pointers.size === 2) {
                const [a, b] = pointers.values(), d = Math.hypot(a[0] - b[0], a[1] - b[1]);
                if (pinch > 0 && d > 0)
                    changeZoom(d / pinch);
                pinch = d;
            }
            else {
                yaw -= (e.clientX - last[0]) * .009;
                pitch = clamp(pitch + (e.clientY - last[1]) * .006, .23, .99);
                schedule();
            }
        });
        for (const event of ["pointerup", "pointercancel", "lostpointercapture"])
            canvas.addEventListener(event, e => { pointers.delete(e.pointerId); pinch = 0; });
        canvas.addEventListener("wheel", e => { e.preventDefault(); changeZoom(Math.exp(-clamp(e.deltaY, -100, 100) * .0025)); }, { passive: false });
        new ResizeObserver(schedule).observe(canvas);
        schedule();
        return { refresh: schedule, zoomIn: () => changeZoom(1.17), zoomOut: () => changeZoom(1 / 1.17),
            rotate: () => { yaw += Math.PI / 6; schedule(); }, reset: () => { yaw = defaultYaw; pitch = defaultPitch; zoom = 1; schedule(); } };
    };
})();
