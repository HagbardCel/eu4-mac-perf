#version 120
attribute vec2 in_POSITION;
attribute vec3 in_TINT;
varying vec3 v_TINT;
void main() {
    v_TINT = in_TINT;
    gl_Position = vec4(in_POSITION, 0.0, 1.0);
}
