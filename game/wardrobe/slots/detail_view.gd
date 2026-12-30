## A private world for the fitting room. Drive the same runner pose as in-game.
extends SubViewport

const RunnerPose := preload("res://game/runner/pose/runner-pose.gd")
const Locomotion := preload("res://game/runner/runner-control.gd")
const FULL := 1.80
const CENTER := .79

class PreviewBody extends CharacterBody3D:
	var tread_depth := .32

	func on_walkable_ground() -> bool:
		return true

var _body := PreviewBody.new()
var _facing := Node3D.new()
var _camera := Camera3D.new()
var _driver: RunnerPose
var _control := Locomotion.new()
var _mode := 0
var _yaw := 0.
var span := FULL
var center := CENTER


func _ready() -> void:
	own_world_3d = true
	msaa_3d = Viewport.MSAA_4X
	render_target_update_mode = SubViewport.UPDATE_ALWAYS
	handle_input_locally = false
	physics_object_picking = false
	add_child(_body)
	_body.add_child(_facing)
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color("eff7fd")
	_camera.environment = environment
	_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	_camera.size = FULL
	add_child(_camera)
	_camera.current = true
	_frame()


func show_model(model: Node3D) -> bool:
	_facing.add_child(model)
	var rig := model.find_children("*", "Skeleton3D", true, false)[0] as Skeleton3D
	var driver := RunnerPose.new()
	if not driver.bind(rig, _facing, model):
		return false
	_driver = driver
	return true


func reset() -> void:
	_yaw = 0.
	span = FULL
	center = CENTER
	_frame()


func zoom(closer: bool, fraction: float) -> void:
	var next := clampf(span * (.8 if closer else 1.25), .58, FULL)
	var margin := (FULL - next) * .5
	center = clampf(center + (.5 - fraction) * (span - next), CENTER - margin, CENTER + margin)
	span = next
	_frame()


func rotate_model(distance: float) -> void:
	_yaw -= distance * .012
	_frame()


func match_view(previous: SubViewport) -> void:
	_yaw = previous._yaw
	span = previous.span
	center = previous.center
	_frame()


func motion(index: int) -> void:
	_mode = clampi(index, 0, 2)


func _frame() -> void:
	_camera.size = span
	_camera.position = _body.position + Vector3(sin(_yaw) * 4., center, cos(_yaw) * 4.)
	_camera.rotation.y = _yaw


func _physics_process(delta: float) -> void:
	if not _driver:
		return
	var running := _mode == 2
	var gait := Locomotion.Gait.RUN if running else Locomotion.Gait.WALK
	var speed := Locomotion.SPEEDS[gait] if _mode else 0.
	var travel := Vector3.BACK * speed * delta
	_body.position += travel
	_body.velocity = Vector3.BACK * speed
	_driver.ground(_body, travel, 0., 0., 0., 0., delta, gait, _control, running)
	_frame()
