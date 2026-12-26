// The living orb: a small WebGL shader. It follows the state classes on #Orb and the
// microphone level in window.orbLevel (0 to 1, set by the mic meter in main.js).
document.addEventListener("DOMContentLoaded", function () {
  const orb = document.getElementById("Orb");
  const canvas = document.getElementById("OrbCanvas");
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, antialias: false });
  if (!gl) return; // the CSS gradient behind the canvas stays visible

  const VERTEX = "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }";
  const FRAGMENT = `
    precision highp float;
    uniform vec2 size;
    uniform float time, level, heat;

    float hash(vec3 p) {
      p = fract(p * 0.3183099 + 0.1);
      p *= 17.0;
      return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
    }
    float noise(vec3 x) {
      vec3 i = floor(x), f = fract(x);
      f = f * f * (3.0 - 2.0 * f);
      return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y),
                 mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z);
    }
    float fbm(vec3 p) { return noise(p) * 0.68 + noise(p * 2.05) * 0.32; }

    void main() {
      vec2 uv = (gl_FragCoord.xy * 2.0 - size) / size.y;
      float r = length(uv);
      vec2 dir = uv / max(r, 0.001);
      // the outline ripples with the voice
      float R = 0.66 + 0.012 * sin(time * 1.3) + 0.05 * level
              + (0.012 + 0.09 * level) * (noise(vec3(dir * 1.7, time * 1.4)) - 0.5);

      vec3 red = vec3(1.0, 0.13, 0.27), gold = vec3(1.0, 0.62, 0.2), blue = vec3(0.25, 0.32, 1.0);
      vec3 col = vec3(0.0);
      float edge = 3.0 / size.y;
      float inside = 1.0 - smoothstep(R - edge, R + edge, r);

      if (inside > 0.0) {
        vec2 s = uv / R;
        float z = sqrt(max(0.0, 1.0 - dot(s, s)));
        float c = cos(time * 0.22), k = sin(time * 0.22);
        vec3 n = vec3(s.x * c + z * k, s.y, z * c - s.x * k) * 1.05;
        float a = fbm(n + vec3(0.0, time * 0.18, 0.0));
        float b = fbm(n + 1.7 * a + time * 0.12);
        float d = fbm(n * 0.9 + 2.1 * b - time * 0.1);
        col = vec3(0.05, 0.01, 0.05);
        col = mix(col, red, smoothstep(0.25, 0.68, b));
        col = mix(col, blue, smoothstep(0.42, 0.74, a) * 0.9);
        col = mix(col, gold, smoothstep(0.55, 0.85, d) * (0.75 + 0.25 * heat));
        float thread = pow(1.0 - abs(2.0 * d - 1.0), 6.0);
        col += vec3(1.0, 0.8, 0.78) * thread * (0.28 + 0.35 * heat + 0.6 * level);
        // glass: darker towards the back, bright rim, a soft highlight
        col *= 0.55 + 0.6 * z;
        float rim = pow(1.0 - z, 2.6);
        col += mix(blue, red, smoothstep(-0.7, 0.7, s.x - s.y * 0.5)) * rim * 1.15;
        col += vec3(1.0) * pow(max(0.0, dot(normalize(vec3(s, z)), normalize(vec3(-0.5, 0.65, 0.65)))), 22.0) * 0.5;
      }
      float glow = exp(-max(r - R, 0.0) * 5.5) * (1.0 - smoothstep(0.75, 1.0, r)) * (0.3 + 0.25 * heat + 0.5 * level);
      vec3 halo = mix(blue, red, smoothstep(-0.6, 0.6, dir.x - dir.y * 0.3)) * glow;
      gl_FragColor = vec4(mix(halo, col, inside), mix(glow, 1.0, inside));
    }`;

  function shader(type, source) {
    const s = gl.createShader(type);
    gl.shaderSource(s, source);
    gl.compileShader(s);
    return s;
  }
  const program = gl.createProgram();
  gl.attachShader(program, shader(gl.VERTEX_SHADER, VERTEX));
  gl.attachShader(program, shader(gl.FRAGMENT_SHADER, FRAGMENT));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.warn("Orb shader failed:", gl.getProgramInfoLog(program));
    return;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "p");
  gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
  const at = (name) => gl.getUniformLocation(program, name);
  const uniforms = { size: at("size"), time: at("time"), level: at("level"), heat: at("heat") };

  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let time = 20, level = 0, heat = 0, last = 0, drawn = 0;
  let quality = 1, slow = 0; // drops on laptops that cannot keep up

  function draw() {
    const px = Math.max(64, Math.round(canvas.clientWidth * Math.min(devicePixelRatio || 1, 1.5) * quality));
    if (canvas.width !== px) canvas.width = canvas.height = px;
    gl.viewport(0, 0, px, px);
    gl.uniform2f(uniforms.size, px, px);
    gl.uniform1f(uniforms.time, time);
    gl.uniform1f(uniforms.level, level);
    gl.uniform1f(uniforms.heat, heat);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }

  function frame(now) {
    requestAnimationFrame(frame);
    if (document.hidden || document.body.classList.contains("is-welcoming")) {
      last = now;
      return;
    }
    const listening = orb.classList.contains("is-listening");
    const thinking = orb.classList.contains("is-thinking");
    const speaking = orb.classList.contains("is-speaking");
    if (!listening && !thinking && !speaking && level < 0.02 && now - drawn < 30) return; // half speed when idle saves battery

    const gap = now - last;
    const dt = Math.min(gap, 100) / 1000;
    last = drawn = now;
    slow = gap > 60 ? slow + 1 : Math.max(0, slow - 1);
    if (slow > 12 && quality > 0.4) {
      quality *= 0.7;
      slow = 0;
    }
    const ease = 1 - Math.exp(-dt * 7);
    level += ((listening ? 0.12 + (window.orbLevel || 0) * 0.88 : speaking ? 0.3 + 0.2 * Math.sin(now / 130) * Math.sin(now / 310) : 0) - level) * ease;
    heat += ((thinking ? 1 : listening || speaking ? 0.55 : 0) - heat) * ease;
    time += dt * (1 + heat * 2.2);
    draw();
  }
  if (still) {
    draw();
    addEventListener("resize", draw);
  } else {
    requestAnimationFrame(frame);
  }
});
