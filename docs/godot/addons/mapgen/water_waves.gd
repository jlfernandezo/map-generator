@tool
extends RefCounted
## Shared Gerstner field in Godot world metres (+Y up, east +X, north -Z).
## Pass the same absolute seconds to set_time() and sample() for deterministic replay.

# Maximum vertical excursion (m), dominant wavelength (m), direction (degrees X toward Z).
const PROFILES := {
	"WaterSea": Vector3(0.62, 34.0, 28.0),
	"WaterCoast": Vector3(0.32, 29.0, 28.0),
	"WaterPort": Vector3(0.095, 25.0, 28.0),
	"WaterLake": Vector3(0.16, 24.0, 14.0),
	"WaterRiver": Vector3(0.045, 22.0, 0.0),
	"WaterCanal": Vector3(0.012, 21.0, 0.0),
}
const WEIGHTS := Vector3(0.55, 0.30, 0.15)
const RENDER_OFFSET := 0.12
const HORIZONTAL := 0.65
const PERIOD := 3600.0


static func configure(mat: ShaderMaterial, kind: String, strength := 1.0, angle_deg := NAN, reach := 480.0) -> void:
	var profile: Vector3 = PROFILES.get(kind.trim_suffix("Blend"), Vector3(0, 30, 0))
	var angle := deg_to_rad(profile.z if is_nan(angle_deg) else angle_deg)
	var waves := PackedVector4Array()
	for i in 3:
		var direction := Vector2.from_angle(angle + [0.0, 0.81, -1.12][i])
		var k: float = TAU / (profile.y * [1.0, 0.76, 0.59][i])
		# Deep-water dispersion, rounded to wrap with Godot's default TIME rollover.
		var omega := roundf(sqrt(9.81 * k) * PERIOD / TAU) * TAU / PERIOD
		waves.append(Vector4(direction.x, direction.y, k, omega))
	mat.set_shader_parameter("spectrum", waves)
	mat.set_shader_parameter("amplitudes", WEIGHTS * profile.x * clampf(strength, 0.0, 1.5))
	mat.set_shader_parameter("horizontal", HORIZONTAL)
	mat.set_shader_parameter("wave_range", maxf(reach, 1.0))


static func set_time(mat: ShaderMaterial, seconds: float) -> void:
	mat.set_shader_parameter("wave_time", fposmod(seconds, PERIOD))


static func sample(mat: ShaderMaterial, rest: Vector3, seconds: float, mask: Vector2, eye: Vector3) -> Dictionary:
	# The same material, undeformed position, UV2 and camera as the vertex shader.
	if mat == null or mat.get_shader_parameter("spectrum") == null:
		return {"position": rest, "height": rest.y, "normal": Vector3.UP}
	var displacement := Vector3.ZERO
	var dx := Vector3.RIGHT
	var dz := Vector3.BACK
	var waves: PackedVector4Array = mat.get_shader_parameter("spectrum")
	var amplitudes: Vector3 = mat.get_shader_parameter("amplitudes")
	var reach: float = mat.get_shader_parameter("wave_range")
	var horizontal: float = mat.get_shader_parameter("horizontal")
	var gain := mask.x * (1.0 - smoothstep(0.55 * reach, reach, rest.distance_to(eye)))
	var t := fposmod(seconds, PERIOD)
	if gain > 0.0 and mask.y > 0.0:
		for i in (3 if mask.y > 0.75 else 2):
			var w := waves[i]
			var phase := w.z * (w.x * rest.x + w.y * rest.z) - w.w * t
			var a := amplitudes[i] * gain
			var c := cos(phase)
			var s := sin(phase)
			displacement += a * Vector3(horizontal * w.x * c, s, horizontal * w.y * c)
			var derivative := a * w.z * Vector3(-horizontal * w.x * s, c, -horizontal * w.y * s)
			dx += derivative * w.x
			dz += derivative * w.y
	var position := rest + displacement
	return {"position": position, "height": position.y, "normal": dz.cross(dx).normalized()}


static func sample_at(mat: ShaderMaterial, xz: Vector2, level: float, seconds: float, mask: Vector2, eye: Vector3) -> Dictionary:
	# Invert horizontal displacement at a fixed probe. Never integrate offsets.
	# level is the hydrological elevation at xz, not the lifted GLB surface.
	var rest := Vector3(xz.x, level + RENDER_OFFSET, xz.y)
	if mat == null or mat.get_shader_parameter("spectrum") == null:
		return {"height": level, "render_height": rest.y, "normal": Vector3.UP}
	var result: Dictionary
	for i in 6:
		result = sample(mat, rest, seconds, mask, eye)
		var p: Vector3 = result.position
		rest.x += xz.x - p.x
		rest.z += xz.y - p.z
	return {"height": result.height - RENDER_OFFSET, "render_height": result.height,
		"normal": result.normal}


static func sample_triangle(mat: ShaderMaterial, xz: Vector2, vertices: PackedVector3Array,
		masks: PackedVector2Array, seconds: float, eye: Vector3) -> Dictionary:
	# Exact visible facet at a fixed world XZ, including the slope of a river.
	# Call with neighboring triangles too: horizontal displacement can move an
	# edge past the probe. An empty result means the probe misses this face.
	var p := PackedVector3Array()
	var normals := PackedVector3Array()
	for i in 3:
		var v := sample(mat, vertices[i], seconds, masks[i], eye)
		p.append(v.position)
		normals.append(v.normal)
	var a := Vector2(p[0].x, p[0].z)
	var u := Vector2(p[1].x, p[1].z) - a
	var v := Vector2(p[2].x, p[2].z) - a
	var area := u.cross(v)
	if absf(area) < 1e-8:
		return {}
	var b := (xz - a).cross(v) / area
	var c := u.cross(xz - a) / area
	var w := 1.0 - b - c
	if minf(w, minf(b, c)) < -0.00001:
		return {}
	var y := w * p[0].y + b * p[1].y + c * p[2].y
	return {"height": y - RENDER_OFFSET, "render_height": y,
		"normal": (w * normals[0] + b * normals[1] + c * normals[2]).normalized(),
		"face_normal": (p[2] - p[0]).cross(p[1] - p[0]).normalized() * signf(area)}
