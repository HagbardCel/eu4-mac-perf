#version 120
attribute vec2 in_POSITION;
attribute vec3 in_TINT;
attribute vec4 in_CONST;
uniform float u_Scale;
varying vec2 v_uv;
varying vec3 v_tint;
varying vec4 v_const;
void main() {
    v_uv = in_POSITION * 0.5 + 0.5;
    v_tint = in_TINT;
    v_const = in_CONST;
    gl_Position = vec4(in_POSITION, 0.0, 1.0);
}
