extends Node3D
var globe: MeshInstance3D
var mat := StandardMaterial3D.new()
var hud: Label
var compressed := false
var elapsed := 0.0
var payload := 0
var metrics := ""
var baseline := -1.0
var settle := 2.0
var gain: Label
var gauge: ProgressBar
var samples: Array[float] = []
func _ready():
	var camera := Camera3D.new()
	add_child(camera)
	camera.position = Vector3(0,0,3.5)
	camera.current = true
	var sun := DirectionalLight3D.new()
	add_child(sun)
	sun.rotation_degrees = Vector3(-30,-35,0)
	sun.light_energy = 1.6
	globe = MeshInstance3D.new()
	var sphere := SphereMesh.new()
	sphere.radius = 1.0
	sphere.height = 2.0
	sphere.radial_segments = 128
	sphere.rings = 64
	globe.mesh = sphere
	globe.material_override = mat
	mat.roughness = 0.9
	add_child(globe)
	var canvas := CanvasLayer.new()
	add_child(canvas)
	var panel := VBoxContainer.new()
	canvas.add_child(panel)
	panel.position = Vector2(20,20)
	var toggle := CheckButton.new()
	toggle.text = "NeuroVRAM compression ON / OFF"
	panel.add_child(toggle)
	toggle.toggled.connect(switch_texture)
	hud = Label.new()
	panel.add_child(hud)
	gain = Label.new()
	panel.add_child(gain)
	gauge = ProgressBar.new()
	gauge.custom_minimum_size = Vector2(320,24)
	gauge.max_value = 100
	panel.add_child(gauge)
	metrics = FileAccess.get_file_as_string("res://metrics.txt")
	switch_texture(false)
func switch_texture(on: bool):
	var path := "res://earth.bc1" if on else "res://earth.bc7"
	var raw := FileAccess.get_file_as_bytes(path)
	var expected := 524288 if on else 1048576
	if raw.size() != expected:
		push_error("Missing or invalid texture: " + path)
		return
	var fmt := Image.FORMAT_DXT1 if on else Image.FORMAT_BPTC_RGBA
	var image := Image.create_from_data(1024,1024,false,fmt,raw)
	var tex := ImageTexture.create_from_image(image)
	if tex == null:
		return
	mat.albedo_texture = tex
	compressed = on
	payload = raw.size()
	settle = 2.0
	samples.clear()
	if not on:
		baseline = -1.0
func _process(delta):
	globe.rotate_y(delta * 0.35)
	elapsed += delta
	settle -= delta
	if elapsed < 0.25:
		return
	elapsed = 0.0
	var texture_mem := Performance.get_monitor(Performance.RENDER_TEXTURE_MEM_USED)
	if settle <= 0.0:
		samples.append(float(texture_mem))
		if samples.size() > 8:
			samples.pop_front()
		if samples.size() == 8 and not compressed:
			baseline = float(samples.reduce(func(a,b): return a+b,0.0))/8.0
	var reduction := 100.0*(1048576-payload)/1048576.0
	gauge.value = reduction
	gain.text = "Encoded payload reduction: %.1f%% | %.0f KiB saved" % [reduction,(1048576-payload)/1024.0]
	if baseline > 0 and samples.size() == 8:
		var avg := float(samples.reduce(func(a,b): return a+b,0.0))/8.0
		gain.text += "\nRenderer texture delta vs OFF: %+.2f MiB (%.2f%%)" % [(baseline-avg)/1048576.0,100.0*(baseline-avg)/baseline]
	else:
		gain.text += "\nMeasuring renderer memory; wait 4 seconds in OFF first."
	var video_mem := Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED)
	hud.text = "NeuroVRAM Earth | Vulkan renderer\nFormat: %s\nTexture payload: %.0f KiB\nPayload saved: %.0f KiB\nFPS: %d | Frame: %.2f ms\nRenderer texture memory: %.2f MiB\nRenderer video memory: %.2f MiB\n\nEncoder log:\n%s" % ["BC1" if compressed else "BC7",payload/1024.0,(1048576-payload)/1024.0,Engine.get_frames_per_second(),1000.0/maxf(1,Engine.get_frames_per_second()),texture_mem/1048576.0,video_mem/1048576.0,metrics]
