extends SceneTree
const COUNT = 128
const WARMUP = 5.0
const DURATION = 15.0
var world: Node3D
var textures: Array[ImageTexture] = []
var frames: Array[float] = []
var mode := false
var elapsed := 0.0
var results := []
var meshes: Array[MeshInstance3D] = []
var camera: Camera3D
func _initialize():
	call_deferred("setup")
func setup():
	world = Node3D.new()
	root.add_child(world)
	camera = Camera3D.new()
	world.add_child(camera)
	camera.position = Vector3(0,0,25)
	camera.current = true
	var light := DirectionalLight3D.new()
	world.add_child(light)
	light.rotation_degrees = Vector3(-30,-25,0)
	light.light_energy = 1.5
	var sphere := SphereMesh.new()
	sphere.radius = 0.65
	sphere.height = 1.3
	sphere.radial_segments = 32
	sphere.rings = 16
	for i in range(COUNT):
		var m := MeshInstance3D.new()
		m.mesh = sphere
		m.position = Vector3((i%16-7.5)*1.55,(i/16-3.5)*1.55,0)
		world.add_child(m)
		meshes.append(m)
	load_mode(false)
func load_mode(on: bool):
	mode = on
	elapsed = 0.0
	frames.clear()
	textures.clear()
	var path := "res://earth.bc1" if on else "res://earth.bc7"
	var raw := FileAccess.get_file_as_bytes(path)
	if raw.size() != (524288 if on else 1048576):
		push_error("Missing benchmark texture: "+path)
		quit(1)
		return
	for i in range(COUNT):
		var img := Image.create_from_data(1024,1024,false,Image.FORMAT_DXT1 if on else Image.FORMAT_BPTC_RGBA,raw)
		var tex := ImageTexture.create_from_image(img)
		textures.append(tex)
		var mat := StandardMaterial3D.new()
		mat.albedo_texture = tex
		mat.roughness = 0.9
		meshes[i].material_override = mat
	print("Benchmark mode: ", "BC1" if on else "BC7")
func _process(delta: float) -> bool:
	if world == null or textures.size() != COUNT:
		return false
	elapsed += delta
	for m in meshes:
		m.rotate_y(delta*0.35)
	if elapsed >= WARMUP:
		frames.append(delta*1000.0)
	if elapsed >= WARMUP+DURATION:
		frames.sort()
		var total := 0.0
		for f in frames:
			total += f
		var n := frames.size()
		var row := {"mode":"BC1" if mode else "BC7","textures":COUNT,"payload_bytes":COUNT*(524288 if mode else 1048576),"fps":1000.0*n/total,"p99_frame_ms":frames[mini(n-1,int(n*0.99))],"texture_memory_bytes":Performance.get_monitor(Performance.RENDER_TEXTURE_MEM_USED),"video_memory_bytes":Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED)}
		results.append(row)
		print(JSON.stringify(row))
		if not mode:
			load_mode(true)
		else:
			var report := {"runs":results,"texture_memory_saved_bytes":results[0].texture_memory_bytes-results[1].texture_memory_bytes,"video_memory_saved_bytes":results[0].video_memory_bytes-results[1].video_memory_bytes,"payload_saved_bytes":COUNT*524288,"fps_change_percent":100.0*(results[1].fps/results[0].fps-1.0)}
			var f := FileAccess.open("user://benchmark.json",FileAccess.WRITE)
			if f:
				f.store_string(JSON.stringify(report,"  "))
			print(JSON.stringify(report,"  "))
			print("Report: ",ProjectSettings.globalize_path("user://benchmark.json"))
			quit()
	return false
