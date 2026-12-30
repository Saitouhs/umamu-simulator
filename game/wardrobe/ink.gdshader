// Very thin inverted hull for inked silhouettes, in the same rest space as the
// garment. A distance cap prevents the line expanding across the campus.
shader_type spatial;
render_mode unshaded, cull_front, fog_disabled, shadows_disabled;

uniform sampler2D atlas : source_color, filter_linear_mipmap, repeat_enable;
uniform sampler2D coverage : hint_default_white, filter_linear, repeat_enable;
uniform vec2 channels = vec2(0.);
uniform vec2 cuffs = vec2(0.);
uniform float cutoff = 0.;
uniform int family = 0;

void vertex() {
	float z = -(MODELVIEW_MATRIX*vec4(VERTEX,1.)).z;
	float width = clamp(z*.00049,.0004,.00165);
	if (family == 11) {
		width *= .50;
	}
	VERTEX += NORMAL*width;
}

void fragment() {
	float x = COLOR.b * 2. - 1.;
	if (abs(x) < (x < 0. ? cuffs.x : cuffs.y)) {
		discard;
	}
	vec4 base = texture(atlas,UV);
	if (base.a<cutoff) {
		discard;
	}
	if (channels.x+channels.y>0.) {
		vec2 m = texture(coverage,UV).rg;
		if (max((1.-m.r)*channels.x,(1.-m.g)*channels.y)>.5) {
			discard;
		}
	}
	vec3 ink = vec3(.016,.016,.059)+.046*base.rgb;
	if (family==1 || family==2) {
		ink = vec3(.269,.060,.012);
	} else if (family==3) {
		ink = vec3(.049,.009,.013);
	} else if (family==11) {
		ink = base.rgb*vec3(.51,.18,.21);
	}
	ALBEDO = ink;
}
