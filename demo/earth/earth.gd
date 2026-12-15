extends Node3D
var globe: MeshInstance3D
var mat := StandardMaterial3D.new()
var hud: Label
var compressed := false
var elapsed := 0.0
var payload := 0
var metrics := ""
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
func _process(delta):
	globe.rotate_y(delta * 0.35)
	elapsed += delta
	if elapsed < 0.25:
		return
	elapsed = 0.0
	var texture_mem := Performance.get_monitor(Performance.RENDER_TEXTURE_MEM_USED)
	var video_mem := Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED)
	hud.text = "NeuroVRAM Earth | Vulkan renderer\nFormat: %s\nTexture payload: %.0f KiB\nPayload saved: %.0f KiB\nFPS: %d | Frame: %.2f ms\nRenderer texture memory: %.2f MiB\nRenderer video memory: %.2f MiB\n\nEncoder log:\n%s" % ["BC1" if compressed else "BC7",payload/1024.0,(1048576-payload)/1024.0,Engine.get_frames_per_second(),1000.0/maxf(1,Engine.get_frames_per_second()),texture_mem/1048576.0,video_mem/1048576.0,metrics]
