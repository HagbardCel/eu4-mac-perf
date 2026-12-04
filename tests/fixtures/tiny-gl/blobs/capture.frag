#version 120
uniform sampler2D MapSampler;
uniform sampler2D OtherSampler;
uniform float u_Scale;
varying vec2 v_uv;
varying vec3 v_tint;
varying vec4 v_const;
void main() {
    vec3 first = texture2D(MapSampler, v_uv).rgb;
    vec3 second = texture2D(OtherSampler, v_uv).rgb;
    gl_FragColor = vec4(v_tint * first * second * u_Scale * v_const.rgb,
                        u_Scale * 0.5);
}
