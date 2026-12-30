// KK texture colours are display-referred. Recover that palette, shade it in
// sRGB, then encode it for either the neutral preview or the optional game camera.
shader_type spatial;
render_mode unshaded, cull_disabled, fog_disabled;

uniform sampler2D atlas : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D gloss : source_color, hint_default_black, filter_linear_mipmap, repeat_enable;
uniform sampler2D coverage : hint_default_white, filter_linear, repeat_enable;
uniform vec4 tint : source_color = vec4(1.0);
uniform int family = 0;
uniform float cutoff = 0.;
uniform bool game_view = false;
uniform vec2 channels = vec2(0.);
uniform vec2 cuffs = vec2(0.);
uniform vec2 sports_layer = vec2(0.);

vec3 from_linear(vec3 c) {
	return mix(c*12.92,1.055*pow(max(c,vec3(.0)),vec3(.41666667))-.055,step(vec3(.0031308),c));
}

vec3 to_linear(vec3 c) {
	return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(vec3(.04045),c));
}

// Per-channel inverse for the v1 camera (Filmic, exposure 0.82).
// Fitted on a synthetic 512-step sweep. No map or character image is sampled.
vec3 display_input(vec3 c) {
	vec3 t = to_linear(clamp(c, 0., 1.));
	if (!game_view) {
		return t;
	}
	vec3 linear = .9515143 - 7.8391368 * t;
	vec3 quadratic = 15.8264143 - 9.5228723 * t;
	return (2. * t) / (linear + sqrt(linear * linear + 4. * quadratic * t));
}

vec3 surface_color(vec3 c, vec3 normal, vec3 view, vec2 zone) {
	float luma = dot(c,vec3(.299,.587,.114));
	float d = dot(normal,normalize(vec3(-.24,.40,.89)));
	float facing = abs(dot(normal,view));
	float shade = 1. - smoothstep(.21,.32,d);
	vec3 dark = vec3(.66,.72,.92);
	if (family == 1 || family == 2) {
		if (family == 1 && max(zone.r,zone.g) >= .5) {
			c = mix(vec3(.121,.19,.33),vec3(.88,.92,1.),smoothstep(.5,.56,zone.r));
			dark = vec3(.73,.78,.86);
		} else {
			if (family == 1) {
				c = c*vec3(1.01,.972,.927);
			} else {
				c = c*vec3(1.045,.976,.964);
				float brows = 1.-smoothstep(.5,.73,luma);
				c = mix(c,c*vec3(.84,.26,.15),brows);
				shade *= .26;
			}
			dark = vec3(.975,.82,.745);
		}
	} else if (family == 3) {
		float light = smoothstep(.60,.98,luma);
		vec3 auburn = (c-vec3(.5))*vec3(1.32,1.52,1.45)+vec3(.385,.265,.263);
		c = mix(auburn,c*vec3(1.045,1.015,1.01),light);
		dark = vec3(.69,.49,.57);
	} else if (family == 4) {
		return (c-.35)*1.11+.4;
	} else if (family == 8) {
		// Stock hair has card-dyed gradients. Keep the hue of the dye.
		float neutral = 1. - smoothstep(.03,.21,max(max(c.r,c.g),c.b)-min(min(c.r,c.g),c.b));
		c = pow(clamp(c,vec3(0.),vec3(1.)),vec3(1.63));
		c *= mix(vec3(.97,.86,.88),vec3(.965,.904,1.074),neutral);
		dark = vec3(.69,.62,.78);
	} else if (family == 9) {
		return c * vec3(.79,.65,.65);
	} else if (family == 10) {
		return mix(vec3(.68,.32,.26),c,.12);
	} else if (family == 11) {
		c *= vec3(1.,.89,.88);
		dark = vec3(.85,.61,.69);
	} else if (family == 5) {
		float blue = smoothstep(.05,.18,c.b-c.r);
		vec3 pale = mix(vec3(luma),c,1.13)*vec3(1.094,1.077,1.086);
		vec3 fabric = mix(vec3(luma),c,1.36)*vec3(1.10,1.035,1.145);
		vec3 lift = mix(vec3(.095,.029,.070),vec3(.135,.087,-.049),smoothstep(.30,.43,luma));
		lift = mix(lift,vec3(.099,.089,-.026),smoothstep(.5,.71,luma));
		vec3 neutral = luma*vec3(1.105,1.09,1.103);
		c = mix(mix(neutral,pale,smoothstep(.01,.085,abs(c.r-c.b))),fabric+lift,blue);
		dark = vec3(.57,.64,.94);
	} else if (family == 6) {
		c *= vec3(1.105,1.092,1.14);
		dark = vec3(.81,.83,.93);
	} else if (family == 7) {
		c = mix(vec3(luma),c,1.3)*vec3(1.22,.83,.9);
	} else {
		// Keep dyes in range. The preset jacket, red ties and coloured
		// zipmod accessories use the same stock camera response.
		c = mix(vec3(luma),c,1.12)*vec3(.99,.997,1.078);
		c.r *= 1.-.25*smoothstep(.05,.13,c.b-c.r)*(1.-smoothstep(.25,.77,luma));
	}
	c *= mix(vec3(1.),dark,shade);
	float edge = 1.-smoothstep(.04,.13,facing);
	return c * (1.-edge*.20);
}

void fragment() {
	float x = COLOR.b * 2. - 1.;
	if (abs(x) < (x < 0. ? cuffs.x : cuffs.y)) {
		discard;
	}
	vec4 texel = texture(atlas,UV)*tint;
	if (texel.a < cutoff) {
		discard;
	}
	if (channels.x+channels.y > .0) {
		vec2 m = texture(coverage,UV).rg;
		if (max((1.-m.r)*channels.x,(1.-m.g)*channels.y) > .5) {
			discard;
		}
	}
	vec3 n = normalize(NORMAL) * (FRONT_FACING ? 1. : -1.);
	vec3 rgb = surface_color(from_linear(texel.rgb),n,VIEW,COLOR.rg*sports_layer);
	if (family == 8) {
		vec2 gloss_uv = UV2 + vec2(0.,.085);
		float shine = pow(max(texture(gloss,gloss_uv).r,0.),.32);
		rgb = mix(rgb,vec3(1.,.925,.94),.63*shine);
	}
	ALBEDO = display_input(rgb);
}
