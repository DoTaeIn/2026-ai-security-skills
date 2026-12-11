(() => {
  "use strict";

  const ASSETS = {
    crude: { en: "Crude storage", ko: "원유 저장", point: [-9.6, 2.8, 0.4], order: 0 },
    preheat: { en: "Preheat / desalter", ko: "예열·탈염", point: [-4.9, 2.3, -.2], order: 1 },
    heater: { en: "Fired heater", ko: "가열로", point: [-.3, 2.7, .2], order: 2 },
    distill: { en: "Distillation", ko: "상압증류", point: [4.6, 5.45, -.45], order: 3 },
    product: { en: "Product storage", ko: "제품 저장", point: [9.6, 2.7, .5], order: 4 },
    control: { en: "Control room", ko: "제어실", point: [-6.8, 1.25, 4.12] },
    collector: { en: "Collector", ko: "수집기", point: [.2, 1.35, 4.12] },
    safety: { en: "Safety systems", ko: "안전계통", point: [6.9, 1.3, 4.12] },
  };
  const STATUS = {
    CAUTION: { en: "Hold for review", ko: "검토 보류", color: "#8f4c05", fill: "#fff0d0", symbol: "!" },
    ATTACK: { en: "Urgent alert", ko: "긴급 경보", color: "#a12c26", fill: "#ffe3de", symbol: "!" },
    ERROR: { en: "No telemetry", ko: "텔레메트리 없음", color: "#205e88", fill: "#dcefff", symbol: "×" },
  };
  const COPY = {
    en: {
      view: "Interactive 3D refinery", tools: "Plant camera controls", services: "Service locations",
      left: "Rotate left", right: "Rotate right", close: "Zoom in", far: "Zoom out",
      reset: "Reset view", drag: "Drag to orbit · Shift + drag to pan",
    },
    ko: {
      view: "인터랙티브 3D 정유공장", tools: "공장 카메라 조작", services: "관제·안전 설비",
      left: "왼쪽으로 회전", right: "오른쪽으로 회전", close: "확대", far: "축소",
      reset: "시점 초기화", drag: "드래그로 회전 · Shift + 드래그로 이동",
    },
  };

  const MAT = {
    ground: [.74, .81, .76], edge: [.53, .64, .59],
    pad: [.68, .76, .69], inset: [.81, .87, .80], grid: [.65, .74, .70],
    steel: [.76, .822, .808], darkSteel: [.50, .63, .61],
    bright: [.91, .91, .84], rail: [.48, .64, .59], trim: [.33, .51, .49],
    pump: [.27, .65, .54], brass: [.67, .43, .18], flow: [1, .83, .42],
    brick: [.73, .48, .322], roof: [.88, .70, .50], rust: [.52, .31, .23],
    building: [.68, .765, .72], glass: [.23, .57, .57],
    safety: [.84, .39, .34], shadow: [.19, .26, .24, .135],
    light: [.5, .83, .73], marker: [.45, .61, .55],
  };

  const add = (a, b) => a.map((value, index) => value + b[index]);
  const sub = (a, b) => a.map((value, index) => value - b[index]);
  const mul = (a, scale) => a.map(value => value * scale);
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [
    a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0],
  ];
  const unit = a => mul(a, 1 / (Math.hypot(...a) || 1));
  const clamp = (value, lower, upper) => Math.min(upper, Math.max(lower, value));

  function makeModel() {
    const solid = [];
    const shadow = [];
    let asset = null;

    function triangle(a, b, c, color, metal = .1, normals = null, target = solid) {
      const normal = unit(cross(sub(b, a), sub(c, a)));
      target.push({ points: [a, b, c], normals: normals || [normal, normal, normal], color, metal, asset });
    }

    function quad(a, b, c, d, color, metal = .1, normals = null) {
      triangle(a, b, c, color, metal, normals && [normals[0], normals[1], normals[2]]);
      triangle(a, c, d, color, metal, normals && [normals[0], normals[2], normals[3]]);
    }

    function box(x, y, z, w, h, d, material, metal = .2, roof = material) {
      const [left, right] = [x - w / 2, x + w / 2];
      const [base, top] = [y, y + h];
      const [rear, front] = [z - d / 2, z + d / 2];
      const a = [left, base, rear], b = [right, base, rear];
      const c = [right, base, front], e = [left, base, front];
      const f = [left, top, rear], g = [right, top, rear];
      const j = [right, top, front], k = [left, top, front];
      quad(f, k, j, g, roof, metal);
      quad(a, f, g, b, material, metal);
      quad(e, c, j, k, material, metal);
      quad(a, e, k, f, material, metal);
      quad(b, g, j, c, material, metal);
    }

    function lathe(origin, axis, profile, color, sides = 20, metal = .64) {
      const vertical = unit(axis);
      const tangent = unit(cross(vertical, Math.abs(vertical[1]) > .8 ? [1, 0, 0] : [0, 1, 0]));
      const bitangent = cross(vertical, tangent);
      const circle = Array.from({ length: sides }, (_, i) => {
        const theta = i * Math.PI * 2 / sides;
        return add(mul(tangent, Math.cos(theta)), mul(bitangent, Math.sin(theta)));
      });
      const rings = profile.map(([offset, radius]) =>
        circle.map(normal => add(add(origin, mul(vertical, offset)), mul(normal, radius))));
      for (let ring = 1; ring < rings.length; ring++) {
        const [bottom, bottomRadius] = profile[ring - 1];
        const [top, topRadius] = profile[ring];
        const slope = (bottomRadius - topRadius) / (top - bottom);
        for (let i = 0; i < sides; i++) {
          const next = (i + 1) % sides;
          const n0 = unit(add(circle[i], mul(vertical, slope)));
          const n1 = unit(add(circle[next], mul(vertical, slope)));
          quad(rings[ring - 1][i], rings[ring - 1][next], rings[ring][next], rings[ring][i],
            color, metal, [n0, n1, n1, n0]);
        }
      }
      const center = add(origin, mul(vertical, profile.at(-1)[0]));
      for (let i = 0; i < sides; i++) {
        const next = (i + 1) % sides;
        triangle(center, rings.at(-1)[i], rings.at(-1)[next], color, metal,
          [vertical, vertical, vertical]);
      }
    }

    function pipe(points, radius, color = MAT.steel, sides = 8) {
      const joins = [points[0]];
      for (let i = 1; i < points.length - 1; i++) {
        const before = points[i - 1], corner = points[i], after = points[i + 1];
        const towardBefore = sub(before, corner), towardAfter = sub(after, corner);
        const reach = Math.min(radius * 2.3, Math.hypot(...towardBefore) / 3, Math.hypot(...towardAfter) / 3);
        const start = add(corner, mul(unit(towardBefore), reach));
        const end = add(corner, mul(unit(towardAfter), reach));
        joins.push(start, add(mul(corner, .5), mul(add(start, end), .25)), end);
      }
      joins.push(points.at(-1));
      for (let i = 1; i < joins.length; i++) {
        const delta = sub(joins[i], joins[i - 1]);
        const length = Math.hypot(...delta);
        if (length > .0001) lathe(joins[i - 1], delta, [[-.012, radius], [length + .012, radius]], color, sides);
      }
    }

    function shadowEllipse(x, z, radiusX, radiusZ) {
      const y = .153;
      const center = [x + .25, y, z - .19];
      for (let layer = 3; layer > 0; layer--) {
        const size = .65 + layer * .18;
        const opacity = .047 + (3 - layer) * .023;
        const shade = [...MAT.shadow.slice(0, 3), opacity];
        for (let i = 0; i < 16; i++) {
          const a = i * Math.PI / 8, b = (i + 1) * Math.PI / 8;
          triangle(center, [center[0] + Math.cos(a) * radiusX * size, y, center[2] + Math.sin(a) * radiusZ * size],
            [center[0] + Math.cos(b) * radiusX * size, y, center[2] + Math.sin(b) * radiusZ * size],
            shade, 0, [[0, 1, 0], [0, 1, 0], [0, 1, 0]], shadow);
        }
      }
    }

    function ladder(x, y0, y1, z, w = .22, material = MAT.rail) {
      box(x - w / 2, y0, z, .036, y1 - y0, .035, material);
      box(x + w / 2, y0, z, .036, y1 - y0, .035, material);
      for (let y = y0 + .16; y < y1; y += .19) box(x, y, z, w, .025, .04, material);
    }

    function platform(x, y, z, w, d, side = 1) {
      box(x, y, z, w, .13, d, MAT.darkSteel, .44, MAT.bright);
      const front = z + side * (d / 2 - .025);
      for (const dx of [-.46, 0, .46]) box(x + w * dx, y + .12, front, .032, .29, .036, MAT.rail);
      for (const dy of [.255, .408]) box(x, y + dy, front, w, .034, .04, MAT.rail);
    }

    function paintPipeFlow(x, direction = 1) {
      const y = .405, z = 2.45;
      // A flush gold arrow identifies material direction on the pipe rather than a control signal.
      triangle([x - .13 * direction, y, z - .14], [x + .14 * direction, y, z],
        [x - .13 * direction, y, z + .14], MAT.flow, 0,
        [[0, 1, 0], [0, 1, 0], [0, 1, 0]]);
    }

    function plantPad(x, w, z = -.65, d = 4.3) {
      box(x, .003, z, w, .13, d, MAT.pad, .1, MAT.inset);
      box(x, .139, z + d / 2 - .16, w - .36, .012, .045, MAT.marker);
    }

    function tote(x, z, radius, h, material = MAT.steel) {
      shadowEllipse(x, z, radius * 1.35, radius * 1.23);
      lathe([x, .135, z], [0, 1, 0], [[0, radius + .08], [.14, radius + .08]], MAT.trim);
      lathe([x, .24, z], [0, 1, 0], [[0, radius], [h * .82, radius], [h * .89, radius * .96],
        [h * .95, radius * .58], [h, .045]], material, 24);
      for (const height of [.21, h * .82]) {
        lathe([x, .24 + height, z], [0, 1, 0], [[0, radius + .022], [.032, radius + .022]], MAT.rail, 24, .33);
      }
      ladder(x + radius * .43, .17, h * .86, z + radius * .92);
      lathe([x, h + .23, z], [0, 1, 0], [[0, .12], [.15, .12]], MAT.darkSteel, 12);
    }

    function pump(x, z, color = MAT.pump) {
      box(x, .16, z, .74, .14, .53, MAT.darkSteel);
      lathe([x - .33, .46, z], [1, 0, 0], [[0, .215], [.17, .215], [.21, .17], [.65, .17]], color, 12);
      lathe([x + .19, .46, z], [1, 0, 0], [[0, .19], [.12, .19]], MAT.bright, 12);
      for (const pos of [.03, .095, .16]) {
        lathe([x + pos, .46, z], [1, 0, 0], [[0, .18], [.024, .18]], MAT.trim, 12);
      }
    }

    function vault(x, z, width, depth, color, roof = MAT.darkSteel) {
      shadowEllipse(x, z, width * .64, depth * .7);
      box(x, .125, z, width, .83, depth, color, .25);
      box(x, .955, z, width + .17, .11, depth + .15, roof, .5);
      box(x, 1.065, z - .13, width * .5, .12, .46, MAT.trim, .45);
      box(x + width * .29, .15, z + depth / 2 + .013, .24, .62, .028, MAT.darkSteel);
      for (let dx = -width / 2 + .21; dx < width * .19; dx += .29) {
        box(x + dx, .48, z + depth / 2 + .024, .22, .25, .048, MAT.glass, .44);
      }
    }

    // Site plinth, process decks and visible edge stripes.
    box(0, -.61, .39, 25.2, .36, 10.9, MAT.edge, .18, MAT.inset);
    box(0, -.25, .39, 25.02, .267, 10.72, MAT.ground, .12);
    for (let x = -12; x <= 12; x += .6) box(x, .0172, .39, .016, .006, 10.4, MAT.grid, 0);
    for (let z = -4.7; z <= 5.7; z += .6) box(0, .0172, z, 24.72, .006, .016, MAT.grid, 0);
    for (const z of [-4.78, 5.55]) box(0, .024, z, 24.6, .018, .035, MAT.marker, 0);
    for (const x of [-12.25, 12.25]) box(x, .024, .39, .036, .018, 10.35, MAT.marker, 0);
    for (const x of [-9.7, -4.9, -.3, 4.6, 9.7]) plantPad(x, x === -.3 ? 4.12 : 4.42);
    for (const x of [-6.8, .2, 6.9]) plantPad(x, 3.32, 4.13, 1.63);
    const terrain = solid.length;

    pipe([[-11.6, .27, 2.45], [11.45, .27, 2.45], [11.45, .43, 1.48]], .111, MAT.brass);
    for (const x of [-8, -3.3, 1.5, 6.3, 10.8]) paintPipeFlow(x);
    for (const x of [-11, -7.8, -4, -.7, 2.6, 5.6, 8.1, 11]) {
      box(x, .018, 2.45, .18, .14, .37, MAT.trim);
      lathe([x - .045, .27, 2.45], [1, 0, 0], [[0, .14], [.084, .14]], MAT.bright, 10);
    }
    pipe([[-6.8, .095, 3.75], [-6.8, .095, 3.25], [.2, .095, 3.25],
      [.2, .095, 3.52]], .034, MAT.pump);
    pipe([[.2, .09, 3.7], [.2, .09, 2.84], [-.3, .09, 2.84], [-.3, .09, 1.56]], .035, MAT.pump);

    asset = "crude";
    tote(-10.4, -1.14, 1.02, 2.08);
    tote(-8.73, -.53, .79, 1.77, MAT.bright);
    tote(-10.40, .77, .65, 1.25, MAT.darkSteel);
    pump(-9.43, 1.09);
    pipe([[-10.4, .63, -.35], [-10.4, .63, 1.04], [-9.37, .63, 1.04],
      [-9.37, .33, 2.45]], .082, MAT.bright);

    asset = "preheat";
    shadowEllipse(-4.85, -.62, 1.75, 1.45);
    for (const z of [-1.33, .03]) {
      box(-5.5, .17, z, .29, .78, .62, MAT.darkSteel);
      box(-4.46, .17, z, .29, .78, .62, MAT.darkSteel);
      lathe([-6.14, 1.13, z], [1, 0, 0], [[0, .16], [.15, .43], [.38, .49], [1.96, .49],
        [2.19, .37], [2.34, .12]], z < 0 ? MAT.darkSteel : MAT.bright, 20);
      for (const x of [-5.79, -4.16]) lathe([x, 1.13, z], [1, 0, 0], [[0, .53], [.053, .53]], MAT.steel);
    }
    platform(-4.87, 1.74, -.69, 2.17, .45);
    ladder(-5.73, .18, 1.95, -.42);
    pump(-5.8, .92, MAT.pump);
    pipe([[-6.18, 1.13, -.03], [-6.43, 1.13, -.03], [-6.43, 1.13, -1.33],
      [-5.96, 1.13, -1.33]], .095, MAT.brass);
    pipe([[-4.14, 1.1, -.01], [-3.66, 1.1, -.01], [-3.66, .33, 1.1], [-4.43, .33, 2.45]], .102);

    asset = "heater";
    shadowEllipse(-.34, -.74, 1.65, 1.4);
    box(-.31, .135, -.67, 2.66, .21, 2.3, MAT.trim);
    box(-.31, .345, -.72, 2.21, 1.65, 1.8, MAT.brick, .19, MAT.roof);
    box(-.31, 2.005, -.72, 2.48, .15, 2.03, MAT.rust, .35, MAT.roof);
    box(-.46, 2.09, -.79, 1.67, .228, 1.54, MAT.roof, .1);
    for (const x of [-1.18, -.72, -.29, .14, .58]) {
      box(x, .42, .205, .085, 1.6, .058, MAT.darkSteel, .34);
      box(x, .88, .24, .17, .19, .056, MAT.brass, .28);
    }
    box(-.29, .38, .267, 2.14, .18, .13, MAT.rust, .24);
    box(-.28, .59, .273, 1.99, .055, .13, MAT.flow, .35);
    lathe([.48, 2.15, -.83], [0, 1, 0], [[0, .24], [.33, .24], [.47, .15], [1.35, .15]], MAT.darkSteel);
    lathe([.48, 3.48, -.83], [0, 1, 0], [[0, .197], [.075, .197]], MAT.bright, 16);
    platform(-.72, 1.32, .445, 1.65, .44);
    ladder(-1.49, .17, 1.49, .686);
    pipe([[-.18, .47, .2], [-.18, .47, 1.28], [-.8, .47, 1.28], [-.8, .29, 2.45]], .109, MAT.brass);
    pipe([[.8, 1.62, -.72], [1.12, 1.62, -.72], [1.12, 1.62, -2], [2.02, 1.62, -2]], .125);
    for (const x of [-1.94, -1.73, -1.52, -1.31, -1.1, -.89, -.68, -.47]) {
      box(x, .148, 1.31, .10, .014, .105, MAT.brass);
    }

    asset = "distill";
    shadowEllipse(4.65, -.84, 1.9, 1.32);
    lathe([4.54, .13, -.74], [0, 1, 0], [[0, .74], [.22, .74]], MAT.trim, 22);
    lathe([4.54, .31, -.74], [0, 1, 0], [[0, .51], [.35, .61], [4.6, .61], [4.8, .46],
      [5.03, .23], [5.12, .048]], MAT.steel, 24);
    for (const h of [.72, 1.54, 2.38, 3.23, 4.05, 4.83]) {
      lathe([4.54, h, -.74], [0, 1, 0], [[0, .643], [.038, .643]], MAT.rail, 24);
    }
    for (const h of [1.36, 2.65, 3.91]) {
      platform(4.55, h, -.60, 1.57, 1.42);
      pipe([[5.06, h + .41, -.60], [5.4, h + .41, -.60], [5.4, h + .41, -.08]], .023, MAT.rail, 6);
    }
    ladder(4.14, .22, 4.67, -.015, .2);
    lathe([5.86, .17, -.31], [0, 1, 0], [[0, .29], [.22, .38], [2.6, .38], [2.73, .21],
      [2.81, .05]], MAT.darkSteel, 20);
    platform(5.87, 2, -.31, .92, .8);
    for (const y of [1.23, 2.42, 3.66]) {
      pipe([[4.92, y, -.87], [5.7, y, -.87], [5.7, y, -1.09], [6.31, y, -1.09],
        [6.31, .32, -1.09], [6.31, .32, 2.45]], .065);
    }
    pipe([[4.5, 5.35, -.74], [4.5, 5.62, -.74], [3.84, 5.62, -.74], [3.84, 4.23, -.74],
      [3.84, 4.23, -1.68], [4.51, 4.23, -1.68]], .071);
    pump(3.86, .71);

    asset = "product";
    tote(8.93, -.77, .83, 1.98);
    tote(10.54, -1.06, .87, 2.17, MAT.bright);
    tote(10.14, .62, .65, 1.52, MAT.darkSteel);
    pump(8.65, .70);
    pipe([[8.63, .62, -.18], [8.63, .62, .63], [9.35, .62, .63], [9.35, .32, 2.45]], .087);
    pipe([[10.15, .55, .9], [10.15, .55, 1.17], [11.3, .55, 1.17], [11.3, .55, 2.01]], .073, MAT.brass);

    asset = "control";
    vault(-6.80, 4.12, 2.18, 1.19, MAT.building);
    asset = "collector";
    vault(.21, 4.12, 1.65, 1.2, MAT.darkSteel, MAT.pump);
    box(.21, 1.15, 4.07, .07, .34, .07, MAT.light);
    asset = "safety";
    vault(6.89, 4.12, 2.13, 1.19, MAT.building, MAT.rust);
    box(7.36, 1.12, 4.17, .12, .18, .13, MAT.safety);
    return { solid, shadow, terrain };
  }

  const SUN = unit([-.42, .87, .38]);
  const CAMERA_HOME = { azimuth: -.19, pitch: .44, zoom: 1, dx: 0, dy: 0 };
  const CAMERA_BOUNDS = [
    ...[-12.6, 12.6].flatMap(x => [-5.07, 5.84].map(z => [x, -.61, z])),
    [4.54, 5.65, -.74], [-.30, 3.56, -.83], [-10.4, 2.49, -1.1], [10.54, 2.56, -1.08],
  ];

  function projection(camera, width, height) {
    const cos = Math.cos(camera.azimuth), sin = Math.sin(camera.azimuth);
    const ce = Math.cos(camera.pitch), se = Math.sin(camera.pitch);
    const right = [cos, 0, -sin], up = [-sin * se, ce, -cos * se];
    const view = [sin * ce, se, cos * ce];
    const horizontal = CAMERA_BOUNDS.map(point => dot(right, point));
    const vertical = CAMERA_BOUNDS.map(point => dot(up, point));
    const left = Math.min(...horizontal), farRight = Math.max(...horizontal);
    const bottom = Math.min(...vertical), top = Math.max(...vertical);
    const paddingX = width < 590 ? 28 : 53;
    const availableY = Math.max(height * .84, height - 53);
    const scale = camera.zoom * Math.min(
      Math.max(width - paddingX, width * .77) / (farRight - left), availableY / (top - bottom),
    );
    const centerX = width / 2 + camera.dx - (left + farRight) * scale / 2;
    const centerY = height / 2 + camera.dy + (top + bottom) * scale / 2 + 8;

    return {
      right, up, view, scale, centerX, centerY,
      point(item) {
        return [centerX + dot(item, right) * scale, centerY - dot(item, up) * scale, dot(item, view)];
      },
    };
  }

  function rendererGL(canvas, scene) {
    const gl = canvas.getContext("webgl", { alpha: true, antialias: true });
    if (!gl) return null;
    const vertex = `
      attribute vec3 aPosition;
      attribute vec3 aNormal;
      attribute vec4 aColor;
      attribute float aMetal;
      uniform vec3 uRight, uUp;
      uniform mediump vec3 uView;
      uniform vec4 uTransform;
      varying mediump vec3 vNormal;
      varying mediump vec4 vColor;
      varying mediump float vMetal;
      void main() {
        gl_Position = vec4(
          dot(aPosition, uRight) * uTransform.x + uTransform.z,
          dot(aPosition, uUp) * uTransform.y + uTransform.w,
          -dot(aPosition, uView) / 42.0, 1.0
        );
        vNormal = aNormal;
        vColor = aColor;
        vMetal = aMetal;
      }
    `;
    const fragment = `
      precision mediump float;
      uniform mediump vec3 uView, uSun;
      uniform bool uShadow;
      varying mediump vec3 vNormal;
      varying mediump vec4 vColor;
      varying mediump float vMetal;
      void main() {
        if (uShadow) {
          gl_FragColor = vColor;
        } else {
          vec3 normal = normalize(vNormal);
          float diffuse = max(dot(normal, uSun), 0.0);
          float sky = (normal.y + 1.0) * 0.5;
          float highlight = pow(max(dot(normal, normalize(uSun + uView)), 0.0), 17.0) * vMetal;
          vec3 shaded = vColor.rgb * (0.59 + 0.26 * diffuse + 0.17 * sky);
          shaded += vec3(0.032, 0.054, 0.062) * sky + vec3(0.28, 0.27, 0.23) * highlight;
          gl_FragColor = vec4(shaded, 1.0);
        }
      }
    `;

    function compile(type, code) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, code);
      gl.compileShader(shader);
      if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) return null;
      return shader;
    }

    const program = gl.createProgram();
    for (const [type, code] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = compile(type, code);
      if (!shader) return null;
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
    gl.useProgram(program);
    const attributes = ["aPosition", "aNormal", "aColor", "aMetal"].map(name => gl.getAttribLocation(program, name));
    const uniforms = Object.fromEntries(
      ["uRight", "uUp", "uView", "uSun", "uTransform", "uShadow"].map(name => [name, gl.getUniformLocation(program, name)]),
    );
    const buffer = gl.createBuffer();
    const row = 11;
    const faces = [...scene.solid, ...scene.shadow];
    const data = new Float32Array(faces.length * 3 * row);
    let index = 0;
    faces.forEach(({ points, normals, color, metal }) => {
      points.forEach((point, i) => {
        data.set(point, index);
        data.set(normals[i], index + 3);
        data.set(color, index + 6);
        data[index + 9] = color[3] ?? 1;
        data[index + 10] = metal;
        index += row;
      });
    });
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    let offset = 0;
    [3, 3, 4, 1].forEach((size, i) => {
      gl.enableVertexAttribArray(attributes[i]);
      gl.vertexAttribPointer(attributes[i], size, gl.FLOAT, false, row * 4, offset * 4);
      offset += size;
    });
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.uniform3fv(uniforms.uSun, SUN);

    return {
      name: "webgl",
      draw(view, width, height) {
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.uniform3fv(uniforms.uRight, view.right);
        gl.uniform3fv(uniforms.uUp, view.up);
        gl.uniform3fv(uniforms.uView, view.view);
        gl.uniform4f(uniforms.uTransform, 2 * view.scale / width, 2 * view.scale / height,
          2 * view.centerX / width - 1, 1 - 2 * view.centerY / height);
        gl.uniform1i(uniforms.uShadow, 0);
        gl.drawArrays(gl.TRIANGLES, 0, scene.solid.length * 3);
        gl.uniform1i(uniforms.uShadow, 1);
        gl.depthMask(false);
        gl.drawArrays(gl.TRIANGLES, scene.solid.length * 3, scene.shadow.length * 3);
        gl.depthMask(true);
      },
    };
  }

  function rendererCanvas(canvas, scene) {
    const ctx = canvas.getContext("2d");
    return {
      name: "canvas",
      draw(view, width, height) {
        if (!ctx) return;
        ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
        ctx.clearRect(0, 0, width, height);
        for (const batch of [scene.solid.slice(0, scene.terrain), scene.shadow, scene.solid.slice(scene.terrain)]) {
          const projected = batch.map(face => {
            const points = face.points.map(view.point);
            return { face, points, depth: points.reduce((sum, point) => sum + point[2], 0) / 3 };
          });
          projected.sort((a, b) => a.depth - b.depth);
          for (const { face, points } of projected) {
            const norm = face.normals[0];
            const light = .64 + .23 * Math.max(0, dot(SUN, norm)) + .16 * (norm[1] + 1) / 2;
            const rgb = face.color.slice(0, 3).map(channel => Math.round(Math.min(1, channel * light + .027) * 255));
            ctx.fillStyle = `rgba(${rgb.join(",")},${face.color[3] ?? 1})`;
            ctx.beginPath();
            ctx.moveTo(...points[0].slice(0, 2));
            ctx.lineTo(...points[1].slice(0, 2));
            ctx.lineTo(...points[2].slice(0, 2));
            ctx.closePath();
            ctx.fill();
          }
        }
      },
    };
  }

  const STYLE = `
.rw-plant { width: 100%; height: 100%; min-height: 240px; display: grid; grid-template-rows: minmax(0, 1fr) auto;
  position: relative; overflow: hidden; background: radial-gradient(ellipse at 51% 23%, #fbfcf8 0%, #eaf1ed 68%, #dae6e2 100%);
  color: #1d302a; font-family: inherit; isolation: isolate; }
.rw-plant *, .rw-plant *::before, .rw-plant *::after { box-sizing: border-box; }
.rw-plant__stage { position: relative; min-height: 0; }
.rw-plant__art, .rw-plant__leader, .rw-plant__labels { position: absolute; inset: 0; width: 100%; height: 100%; }
.rw-plant__art { display: block; cursor: grab; touch-action: none; }
.rw-plant__art:active { cursor: grabbing; }
.rw-plant__leader, .rw-plant__labels { pointer-events: none; }
.rw-plant__asset { position: absolute; transform: translate(-50%, -50%); display: grid; place-items: center; gap: 2px;
  max-width: 200px; min-height: 30px; padding: 4px 8px;
  pointer-events: auto; white-space: nowrap; color: #20362d; background: #fffffff6;
  border: 1px solid #849e90; border-radius: 5px; box-shadow: 0 2px 4px #364e4121;
  font-family: inherit; font-size: clamp(12px, 1.2vw, 18px); font-weight: 700; line-height: 1.08; }
.rw-plant__asset:focus-visible, .rw-plant__button:focus-visible, .rw-plant__service:focus-visible { outline: 2px solid #215b46; outline-offset: 2px; }
.rw-plant__asset:hover, .rw-plant__asset[aria-pressed="true"] { border-color: #42745e; color: #183b2d; background: #e8f4eb; }
.rw-plant__asset[data-alarm="true"] { z-index: 2; color: var(--rw-alarm); border-color: var(--rw-alarm); background: var(--rw-fill); }
.rw-plant__urgency { font-weight: 800; font-size: .87em; color: var(--rw-alarm); }
.rw-plant__urgency:empty { display: none; }
.rw-plant__beacon { z-index: 1; display: grid; place-items: center; position: absolute; top: 0; left: 0;
  width: 20px; height: 20px; border: 2px solid var(--rw-alarm); border-radius: 50%; transform: translate(-50%, -50%);
  box-shadow: 0 0 0 4px var(--rw-fill); background: var(--rw-fill); color: var(--rw-alarm);
  font: 850 13px/1 system-ui, sans-serif; pointer-events: none; }
.rw-plant[data-playing="true"] .rw-plant__beacon { animation: rw-plant-pulse 2.3s ease-in-out infinite; }
@keyframes rw-plant-pulse { 50% { box-shadow: 0 0 0 7px var(--rw-fill); } }
.rw-plant__stage [hidden] { display: none !important; }
.rw-plant__hint { position: absolute; top: 9px; left: 12px; padding: 3px 6px; color: #3f6153;
  background: #f6fbf5d9; border: 1px solid #cbded2; border-radius: 4px; font-size: 10px; line-height: 1.1; pointer-events: none; }
.rw-plant__toolbar { position: relative; display: flex; justify-content: space-between; align-items: center; gap: 4px 8px;
  flex-wrap: wrap; padding: 4px 8px 6px; border-top: 1px solid #b8ccbf; background: #f4f9f4; }
.rw-plant__tools, .rw-plant__services { display: flex; gap: 3px; align-items: center; flex-wrap: wrap; }
.rw-plant__button, .rw-plant__service { border: 1px solid #9bb4a6; color: #223a30; background: #fff; min-height: 25px;
  padding: 3px 7px; border-radius: 4px; font: 650 12px/1.1 system-ui, sans-serif; }
.rw-plant__button { min-width: 29px; font-weight: 750; }
.rw-plant__button:hover, .rw-plant__service:hover, .rw-plant__service[aria-pressed="true"] { background: #e0eee3; border-color: #4f816a; }
.rw-plant__service[data-alarm="true"] { color: var(--rw-alarm); border-color: var(--rw-alarm); background: var(--rw-fill); }
.rw-plant__services-all { display: contents; }
.rw-plant__services-mobile { display: none; }
.rw-plant[data-tight="true"] .rw-plant__services-mobile { display: contents; }
.rw-plant[data-tight="true"] .rw-plant__asset { font-size: 12px; padding: 4px 6px; }
.rw-plant[data-tight="true"] .rw-plant__button, .rw-plant[data-tight="true"] .rw-plant__service { padding-inline: 6px; font-size: 11px; min-height: 25px; }
@media (prefers-reduced-motion: reduce) { .rw-plant[data-playing="true"] .rw-plant__beacon { animation: none; } }
`;

  const tag = (name, className, parent) => {
    const element = document.createElement(name);
    element.className = className;
    parent?.append(element);
    return element;
  };

  function alertFor(verdict) {
    const state = String(verdict || "").toUpperCase();
    if (state === "OUTAGE" || state === "NO_DATA" || state === "UNAVAILABLE") return STATUS.ERROR;
    return STATUS[state] || null;
  }

  function rectangularOverlap(a, b) {
    return a.left < b.right + 5 && a.right + 5 > b.left && a.top < b.bottom + 5 && a.bottom + 5 > b.top;
  }

  function nearestHit(faces, view, x, y) {
    let winner = null;
    let closest = -Infinity;
    for (const face of faces) {
      const p = face.points.map(view.point);
      if (x < Math.min(p[0][0], p[1][0], p[2][0]) || x > Math.max(p[0][0], p[1][0], p[2][0]) ||
        y < Math.min(p[0][1], p[1][1], p[2][1]) || y > Math.max(p[0][1], p[1][1], p[2][1])) continue;
      const [a, b, c] = p;
      const area = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
      if (Math.abs(area) < .00001) continue;
      const wa = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / area;
      const wb = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / area;
      const wc = 1 - wa - wb;
      const depth = wa * a[2] + wb * b[2] + wc * c[2];
      if (wa >= 0 && wb >= 0 && wc >= 0 && depth > closest) {
        winner = face.asset;
        closest = depth;
      }
    }
    return winner;
  }

  function mount(host, options = {}) {
    if (!(host instanceof HTMLElement)) throw new TypeError("A refinery plant host element is required.");
    if (!document.getElementById("rw-plant-style")) {
      const style = tag("style", "", document.head);
      style.id = "rw-plant-style";
      style.textContent = STYLE;
    }

    const scene = makeModel();
    const assets = Object.entries(ASSETS);
    const pickable = scene.solid.filter(face => face.asset);
    const root = tag("div", "rw-plant");
    root.setAttribute("role", "region");
    host.replaceChildren(root);
    const stage = tag("div", "rw-plant__stage", root);
    let artwork = tag("canvas", "rw-plant__art", stage);
    let renderer = rendererGL(artwork, scene);
    if (!renderer) {
      const fallback = tag("canvas", "rw-plant__art");
      artwork.replaceWith(fallback);
      artwork = fallback;
      renderer = rendererCanvas(artwork, scene);
    }
    artwork.setAttribute("aria-hidden", "true");
    root.dataset.renderer = renderer.name;
    const leader = tag("canvas", "rw-plant__leader", stage);
    leader.setAttribute("aria-hidden", "true");
    const ll = leader.getContext("2d");
    const labels = tag("div", "rw-plant__labels", stage);
    const hint = tag("div", "rw-plant__hint", stage);
    const beacon = tag("span", "rw-plant__beacon", stage);
    beacon.hidden = true;
    beacon.setAttribute("aria-hidden", "true");
    const toolbar = tag("div", "rw-plant__toolbar", root);
    const services = tag("div", "rw-plant__services", toolbar);
    services.setAttribute("role", "group");
    const serviceSlots = tag("div", "rw-plant__services-all", services);
    const tightSlots = tag("div", "rw-plant__services-mobile", services);
    const tools = tag("div", "rw-plant__tools", toolbar);
    tools.setAttribute("role", "group");

    let camera = { ...CAMERA_HOME };
    let state = { asset: null, selected: null, verdict: "NORMAL", lang: "en", playing: false };
    let dimensions, view, frame = 0, pointer = null;

    function choose(key) {
      state.selected = key;
      schedule();
      if (typeof options.onSelect === "function") options.onSelect(key);
    }

    const buttons = Object.fromEntries(assets.map(([key, data]) => {
      const button = tag("button", "rw-plant__asset", labels);
      button.type = "button";
      button.dataset.unit = key;
      const name = tag("span", "", button);
      const urgency = tag("span", "rw-plant__urgency", button);
      const chip = tag("button", "rw-plant__service", data.order === undefined ? serviceSlots : tightSlots);
      chip.type = "button";
      chip.dataset.unit = key;
      button.addEventListener("click", () => choose(key));
      chip.addEventListener("click", () => choose(key));
      return [key, { button, name, urgency, chip }];
    }));

    function control(key, symbol, action) {
      const button = tag("button", "rw-plant__button", tools);
      button.type = "button";
      button.dataset.control = key;
      button.textContent = symbol;
      button.addEventListener("click", () => {
        action();
        schedule();
      });
      return button;
    }

    const zoom = amount => { camera.zoom = clamp(camera.zoom * amount, .72, 2.35); };
    const controls = {
      left: control("left", "↺", () => { camera.azimuth -= .27; }),
      right: control("right", "↻", () => { camera.azimuth += .27; }),
      far: control("far", "−", () => zoom(.88)),
      close: control("close", "+", () => zoom(1.13)),
      reset: control("reset", "", () => { camera = { ...CAMERA_HOME }; }),
    };

    function schedule() {
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; draw(); });
    }

    function resizeCanvas(canvas, width, height, ratio) {
      const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
      if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
      }
    }

    function draw() {
      const width = stage.clientWidth, height = stage.clientHeight;
      if (!width || !height) return;
      const tight = width < 565;
      if (root.dataset.tight !== String(tight)) root.dataset.tight = String(tight);
      dimensions = [width, height];
      const ratio = Math.min(devicePixelRatio || 1, 2);
      resizeCanvas(artwork, width, height, ratio);
      resizeCanvas(leader, width, height, ratio);
      view = projection(camera, width, height);
      renderer.draw(view, width, height);
      if (ll) {
        ll.setTransform(ratio, 0, 0, ratio, 0, 0);
        ll.clearRect(0, 0, width, height);
      }
      const lang = state.lang, wording = COPY[lang];
      const alarm = ASSETS[state.asset] && alertFor(state.verdict);
      root.setAttribute("aria-label", wording.view);
      root.dataset.playing = Boolean(state.playing);
      tools.setAttribute("aria-label", wording.tools);
      services.setAttribute("aria-label", wording.services);
      hint.textContent = wording.drag;
      hint.hidden = tight;
      for (const [key, controlButton] of Object.entries(controls)) {
        controlButton.setAttribute("aria-label", wording[key]);
        controlButton.title = wording[key];
      }
      controls.reset.textContent = wording.reset;
      const occupied = [];
      // Active alarms place their label first so a selected equipment label cannot cover one.
      const ranked = [...assets].sort(([a], [b]) => rank(b) - rank(a));
      function rank(key) { return (alarm && state.asset === key ? 2 : 0) + (state.selected === key ? 1 : 0); }

      for (const [key, data] of ranked) {
        const { button, name, urgency, chip } = buttons[key];
        const isAlarm = Boolean(alarm && state.asset === key);
        const selected = state.selected === key;
        name.textContent = data[lang];
        chip.textContent = data[lang];
        urgency.textContent = isAlarm ? alarm[lang] : "";
        button.setAttribute("aria-pressed", String(selected));
        chip.setAttribute("aria-pressed", String(selected));
        chip.setAttribute("aria-label", isAlarm ? `${data[lang]} · ${alarm[lang]}` : data[lang]);
        for (const element of [button, chip]) element.dataset.alarm = isAlarm;
        const hidden = tight ? !selected && !isAlarm : data.order === undefined && !selected && !isAlarm;
        button.hidden = hidden;
        if (hidden) continue;
        const [x, y] = view.point(data.point);
        const buttonWidth = button.offsetWidth, buttonHeight = button.offsetHeight;
        const halfW = buttonWidth / 2, halfH = buttonHeight / 2;
        const alarmWays = y < 74 && !tight ?
          [[halfW + 24, 5], [-halfW - 24, 5], [0, 42]] :
          [[0, -43], [halfW + 22, -14], [-halfW - 22, -14], [0, 43]];
        const labelWays = [[0, -32], [-20, -61], [27, -63], [-42, -72], [-33, -34], [33, -34], [0, 36],
          [0, 59], [-67, -43], [67, -43]];
        const ways = isAlarm ? alarmWays : labelWays;
        const choices = ways.map(([dx, dy]) => {
          const cx = clamp(x + dx, halfW + 8, width - halfW - 8);
          const cy = clamp(y + dy, halfH + 12, height - halfH - 7);
          return { cx, cy, left: cx - halfW, right: cx + halfW, top: cy - halfH, bottom: cy + halfH };
        });
        const place = choices.find(candidate => occupied.every(used => !rectangularOverlap(candidate, used))) || choices[0];
        occupied.push(place);
        button.style.left = `${place.cx}px`;
        button.style.top = `${place.cy}px`;
        if (ll) {
          const yy = clamp(y, place.top, place.bottom);
          const xx = clamp(x, place.left, place.right);
          ll.strokeStyle = isAlarm ? alarm.color : selected ? "#235d44" : "#648577";
          ll.lineWidth = isAlarm ? 1.5 : 1;
          ll.beginPath();
          ll.moveTo(xx, yy);
          ll.lineTo(x, y);
          ll.stroke();
          if (!isAlarm && x > 4 && x < width - 4 && y > 4 && y < height - 4) {
            ll.fillStyle = "#426e59";
            ll.beginPath();
            ll.arc(x, y, 2.1, 0, Math.PI * 2);
            ll.fill();
          }
        }
      }

      beacon.hidden = true;
      if (alarm) {
        root.style.setProperty("--rw-alarm", alarm.color);
        root.style.setProperty("--rw-fill", alarm.fill);
        const [x, y] = view.point(ASSETS[state.asset].point);
        if (x > 3 && x < width - 3 && y > 3 && y < height - 3) {
          beacon.style.top = `${y}px`;
          beacon.style.left = `${x}px`;
          beacon.textContent = alarm.symbol;
          beacon.hidden = false;
        }
      }
    }

    artwork.addEventListener("pointerdown", event => {
      if (event.button !== 0) return;
      pointer = { x: event.clientX, y: event.clientY, ax: event.clientX, ay: event.clientY,
        id: event.pointerId, shift: event.shiftKey, moved: false };
      artwork.setPointerCapture(event.pointerId);
    });
    artwork.addEventListener("pointermove", event => {
      if (!pointer || pointer.id !== event.pointerId) return;
      const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y;
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      pointer.moved ||= Math.hypot(event.clientX - pointer.ax, event.clientY - pointer.ay) > 4;
      if (!pointer.moved) return;
      if (pointer.shift) {
        camera.dx = clamp(camera.dx + dx, -dimensions[0] * .34, dimensions[0] * .34);
        camera.dy = clamp(camera.dy + dy, -dimensions[1] * .37, dimensions[1] * .37);
      } else {
        camera.azimuth += dx * .010;
        camera.pitch = clamp(camera.pitch + dy * .008, .27, 1.17);
      }
      schedule();
    });
    artwork.addEventListener("pointerup", event => {
      if (!pointer || pointer.id !== event.pointerId) return;
      if (!pointer.moved && view) {
        const rect = artwork.getBoundingClientRect();
        const hit = nearestHit(pickable, view, event.clientX - rect.left, event.clientY - rect.top);
        if (hit) choose(hit);
      }
      pointer = null;
    });
    artwork.addEventListener("pointercancel", () => { pointer = null; });
    if (typeof ResizeObserver === "function") {
      const observer = new ResizeObserver(schedule);
      observer.observe(stage);
    } else {
      addEventListener("resize", schedule);
    }
    schedule();

    return {
      update(next = {}) {
        state = { ...state, ...next, lang: (next.lang ?? state.lang) === "ko" ? "ko" : "en" };
        schedule();
      },
    };
  }

  window.RefineryPlant = { mount };
})();
