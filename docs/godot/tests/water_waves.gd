extends SceneTree
## Run with a real renderer. Magnify CPU–GPU residuals before RGB8 quantization.
const Waves = preload("res://addons/mapgen/water_waves.gd")
const Import = preload("res://addons/mapgen/view_ranges.gd")


func _initialize() -> void:
	run.call_deferred()


func run() -> void:
	var rect := ColorRect.new()
	rect.size = root.size
	root.add_child(rect)
	var mat := ShaderMaterial.new()
	mat.shader = Shader.new()
	mat.shader.code = """
shader_type canvas_item;
#include "res://addons/mapgen/gerstner.gdshaderinc"
uniform vec3 reference_p;
uniform vec3 reference_n;
uniform vec3 rest;
uniform vec3 eye;
uniform vec2 mask;
void fragment(){
    vec3 p = rest;
    vec3 n = vec3(0.0, 1.0, 0.0);
    gerstner(p, n, mask, eye, wave_time);
    COLOR = vec4(0.5 + 64.0 * (UV.x < 0.5 ? p - reference_p : n - reference_n), 1.0);
}
"""
	rect.material = mat
	var worst := 0.0
	var count := 0
	for kind in Waves.PROFILES:
		Waves.configure(mat, kind + "Blend")
		for j in 5:
			var rest := Vector3(17.2 - j, 4, -24.1 + j)
			var eye := rest + Vector3(0, 1, [40, 300, 35, 12, 500][j])
			var mask := Vector2([1.0, 0.7, 1.0, 0.0, 1.0][j], 0.5 if j == 0 else 1.0)
			var seconds := [3.25, 13.0, 3601.7, 2.1, 2.2][j] as float
			Waves.set_time(mat, seconds)
			mat.set_shader_parameter("rest", rest)
			mat.set_shader_parameter("eye", eye)
			mat.set_shader_parameter("mask", mask)
			var sample := Waves.sample(mat, rest, seconds, mask, eye)
			mat.set_shader_parameter("reference_p", sample.position)
			mat.set_shader_parameter("reference_n", sample.normal)
			await RenderingServer.frame_post_draw
			var image := root.get_texture().get_image()
			for side in 2:
				var pixel := image.get_pixel(int(image.get_width() * (0.25 + side * 0.5)), 8)
				var error := ((Vector3(pixel.r, pixel.g, pixel.b) - Vector3.ONE * 0.5) / 64.0).abs()
				worst = maxf(worst, maxf(error.x, maxf(error.y, error.z)))
			count += 1
	print("samples=", count, " max_component_error=", worst)
	quit(0 if worst <= 0.0001 else 1)
