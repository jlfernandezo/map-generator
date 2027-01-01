shader_type spatial;
render_mode world_vertex_coords, cull_back, depth_draw_never, specular_schlick_ggx;

uniform sampler2D waves : hint_normal, repeat_enable, filter_linear_mipmap;
#if CURRENT_RENDERER == RENDERER_FORWARD_PLUS
uniform sampler2D scene_depth : hint_depth_texture, repeat_disable, filter_nearest;
#endif
uniform vec4 tint : source_color;
uniform float roughness = 0.16;
uniform vec2 drift = vec2(0.013, 0.006);
uniform float depth_scale = 1.0;
uniform float chop = 0.65;

#include "res://addons/mapgen/gerstner.gdshaderinc"

void vertex() {
    gerstner(VERTEX, NORMAL, UV2, CAMERA_POSITION_WORLD, wave_time);
}

void fragment() {
    vec2 flow = wave_time * drift;
    vec2 a = texture(waves, UV + flow).xy * 2.0 - 1.0;
    vec2 b = texture(waves, UV * 2.31 + flow.yx * vec2(-0.51, 0.79)).xy * 2.0 - 1.0;
    vec2 ripple = (a + b * 0.48) * chop;
    NORMAL_MAP = normalize(vec3(ripple, 1.0)) * 0.5 + 0.5;
    SPECULAR = 0.32;
#if CURRENT_RENDERER == RENDERER_FORWARD_PLUS
    float depth = textureLod(scene_depth, SCREEN_UV, 0.0).r;
    vec3 ndc = vec3(SCREEN_UV * 2.0 - 1.0, mix(CLIP_SPACE_FAR, 1.0, depth));
    vec4 floor_pos = INV_PROJECTION_MATRIX * vec4(ndc, 1.0);
    float gap = max(0.0, VERTEX.z - floor_pos.z / max(floor_pos.w, 0.00001));
    float deep = 1.0 - exp(-gap * depth_scale);
    float fresnel = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 5.0);
    float foam = (1.0 - smoothstep(0.025, 0.22, gap)) * smoothstep(0.025, 0.24, length(ripple));
    ALBEDO = mix(tint.rgb * COLOR.rgb * mix(1.6, 0.9, deep), vec3(0.75, 0.85, 0.88), foam * 0.52);
    ROUGHNESS = roughness + foam * 0.32;
    ALPHA = mix(0.62, 1.0, max(deep, fresnel));
#else
    ALBEDO = tint.rgb * COLOR.rgb;
    ROUGHNESS = roughness;
    ALPHA = 0.9;
#endif
}
