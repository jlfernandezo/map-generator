## Version-independent comparison on identical synthetic approaches.
extends "road_flow.gd"


func run() -> void:
	var file := FileAccess.open(OS.get_cmdline_user_args()[0], FileAccess.WRITE)
	file.store_line("seconds,kmh,distance_m,bus_m")
	var approach := make_flow("right", "traffic_signals")
	colour = "Green"
	approach.data.edges[1].maxspeed = 18
	var car := approach.spawn(row(20))
	var service := make_flow("right", "bus_stop")
	var vehicle := row(20)
	vehicle.merge({"kind":"bus","length":12,"speed":0}, true)
	var bus := service.spawn(vehicle)
	var over := 0
	var dwell := 0
	for i in 440:
		approach.advance(0.05)
		service.advance(0.05)
		if car.lane.x == 1 and car.v > 5.01:
			over += 1
		if bus.lane.x == 0 and bus.v < 0.1 and bus.d > 83:
			dwell += 1
		file.store_csv_line(PackedStringArray([str((i+1)*0.05),str(car.v*3.6),
			str(car.d + car.lane.x*100),str(bus.d + bus.lane.x*100)]))
	print("overspeed_s=",over*0.05," dwell_s=",dwell*0.05)
	quit()
