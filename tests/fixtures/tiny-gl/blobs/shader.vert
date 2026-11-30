#version 120
attribute vec2 in_POSITION;
void main() {
    gl_Position = vec4(in_POSITION, 0.0, 1.0);
}
