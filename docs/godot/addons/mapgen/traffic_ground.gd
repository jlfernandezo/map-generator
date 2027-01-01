## Centimetre samples from Mapgen's triangulated heightfield, in map space.
extends RefCounted

var origin: Vector2
var cell: Vector2
var nx: int
var ny: int
var cm: PackedInt32Array


func _init(grid: Dictionary) -> void:
	if grid.is_empty():
		return
	nx = grid.nx
	ny = grid.ny
	origin = Vector2(grid.x, grid.y)
	cell = Vector2(grid.dx, grid.dy)
	if nx >= 2 and ny >= 2 and cell.x > 0 and cell.y > 0 and grid.cm.size() == nx * ny:
		cm = PackedInt32Array(grid.cm)


func height(p: Vector3) -> float:
	var q := ((Vector2(p.x, -p.z) - origin) / cell).clamp(Vector2.ZERO, Vector2(nx-1, ny-1))
	var i := mini(int(q.x), nx-2)
	var j := mini(int(q.y), ny-2)
	var k := j * nx + i
	var u := q.x - i
	var v := q.y - j
	var z := float(cm[k])
	if u >= v:
		z += u * (cm[k+1] - cm[k]) + v * (cm[k+nx+1] - cm[k+1])
	else:
		z += u * (cm[k+nx+1] - cm[k+nx]) + v * (cm[k+nx] - cm[k])
	return z * 0.01 + 0.05


func seat(pose: Transform3D, half: float) -> Transform3D:
	var p := pose.origin
	var longitudinal := Vector3(pose.basis.x.x, 0, pose.basis.x.z).normalized()
	var side := longitudinal.cross(Vector3.UP)
	var axle := longitudinal * (half * 0.61)
	var front := height(p + axle)
	var rear := height(p - axle)
	var across := height(p + side * 0.8) - height(p - side * 0.8)
	longitudinal.y = (front - rear) / (1.22 * half)
	side.y = across / 1.6
	p.y = (front + rear) * 0.5 + 0.01
	return Transform3D(Basis(longitudinal, side.cross(longitudinal), side).orthonormalized(), p)
