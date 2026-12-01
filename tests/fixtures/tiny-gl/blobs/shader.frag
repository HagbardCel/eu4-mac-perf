#version 120
varying vec3 v_TINT;
void main() {
    gl_FragColor = vec4(0.0, v_TINT.g, 1.0, 1.0);
}
