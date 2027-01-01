uniform vec4 spectrum[3];
uniform vec3 amplitudes = vec3(0.0);
uniform float horizontal = 0.65;
uniform float wave_range = 480.0;
uniform float wave_time = 0.0;

void gerstner(inout vec3 p, inout vec3 n, vec2 mask, vec3 eye, float seconds) {
    float gain = mask.x * (1.0 - smoothstep(0.55 * wave_range, wave_range, distance(p, eye)));
    if (gain > 0.0 && mask.y > 0.0) {
        vec3 dx = vec3(1.0, 0.0, 0.0);
        vec3 dz = vec3(0.0, 0.0, 1.0);
        vec2 origin = p.xz;
        for (int i = 0; i < 3; i++) {
            if (i == 2 && mask.y <= 0.75) { break; }
            vec4 w = spectrum[i];
            float phase = w.z * dot(w.xy, origin) - w.w * seconds;
            float a = amplitudes[i] * gain;
            float c = cos(phase);
            float s = sin(phase);
            p += a * vec3(horizontal * w.x * c, s, horizontal * w.y * c);
            vec3 derivative = a * w.z * vec3(-horizontal * w.x * s, c, -horizontal * w.y * s);
            dx += derivative * w.x;
            dz += derivative * w.y;
        }
        n = normalize(cross(dz, dx));
    }
}
