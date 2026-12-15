"use client";

import React, { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import type { DecodedPointCloud, PointColorMode } from "./twinTypes";

export interface PointCloudLayerProps {
    data?: DecodedPointCloud | null;
    pointCloud?: DecodedPointCloud | null;
    colorMode?: PointColorMode;
    pointSize?: number;
    maxHeightM?: number;
    opacity?: number;
    visible?: boolean;
}

const VERTEX_SHADER = /* glsl */ `
attribute vec3 aColor;
attribute float aSemantic;

uniform float uPointSize;
uniform int uColorMode;
uniform float uMaxHeight;

varying vec3 vColor;

vec3 elevationRamp(float t) {
    float c = clamp(t, 0.0, 1.0);
    vec3 c0 = vec3(0.05, 0.45, 0.88);
    vec3 c1 = vec3(0.00, 1.00, 0.62);
    vec3 c2 = vec3(0.96, 0.62, 0.04);
    vec3 c3 = vec3(0.93, 0.28, 0.60);
    if (c < 0.33) {
        return mix(c0, c1, c / 0.33);
    } else if (c < 0.66) {
        return mix(c1, c2, (c - 0.33) / 0.33);
    }
    return mix(c2, c3, (c - 0.66) / 0.34);
}

vec3 semanticPalette(float sem) {
    int s = int(floor(sem + 0.5));
    if (s == 0) return vec3(0.28, 0.36, 0.48); // 0: floor
    if (s == 1) return vec3(0.22, 0.74, 0.97); // 1: wall
    if (s == 2) return vec3(0.45, 0.53, 0.64); // 2: ceiling
    if (s == 3) return vec3(0.00, 1.00, 0.62); // 3: static_anchor
    return vec3(0.96, 0.62, 0.04);             // 4: dynamic_object
}

void main() {
    vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mvPosition;

    float dist = max(-mvPosition.z, 0.35);
    gl_PointSize = clamp(uPointSize * (28.0 / dist), 1.5, 42.0);

    if (uColorMode == 1) {
        float hNorm = clamp(position.y / max(uMaxHeight, 0.5), 0.0, 1.0);
        vColor = mix(aColor * 0.25, elevationRamp(hNorm), 0.82);
    } else if (uColorMode == 2) {
        vColor = mix(aColor * 0.30, semanticPalette(aSemantic), 0.78);
    } else {
        vColor = aColor;
    }
}
`;

const FRAGMENT_SHADER = /* glsl */ `
uniform float uOpacity;
varying vec3 vColor;

void main() {
    vec2 cxy = 2.0 * gl_PointCoord - 1.0;
    float r2 = dot(cxy, cxy);
    if (r2 > 1.0) {
        discard;
    }

    float z = sqrt(max(0.0, 1.0 - r2));
    float shade = 0.80 + 0.28 * z;
    float rim = smoothstep(0.55, 0.96, r2) * 0.14;
    float edgeAlpha = 1.0 - smoothstep(0.66, 1.0, r2);
    float alpha = clamp(edgeAlpha * uOpacity, 0.0, 1.0);
    if (alpha < 0.01) {
        discard;
    }

    gl_FragColor = vec4(vColor * shade + vec3(rim), alpha);
}
`;

function colorModeToInt(mode: PointColorMode): number {
    if (mode === "ELEVATION") return 1;
    if (mode === "SEMANTIC") return 2;
    return 0;
}

export function PointCloudLayer({
    data,
    pointCloud,
    colorMode = "RGB",
    pointSize = 4.2,
    maxHeightM = 2.8,
    opacity = 0.95,
    visible = true,
}: PointCloudLayerProps) {
    const cloud = data ?? pointCloud ?? null;
    const materialRef = useRef<THREE.ShaderMaterial | null>(null);

    const geometry = useMemo<THREE.BufferGeometry | null>(() => {
        if (!cloud || cloud.count <= 0) {
            return null;
        }
        const geom = new THREE.BufferGeometry();
        geom.setAttribute("position", new THREE.BufferAttribute(cloud.positions, 3));
        geom.setAttribute("aColor", new THREE.BufferAttribute(cloud.colors, 3));

        const semFloat = new Float32Array(cloud.count);
        for (let i = 0; i < cloud.count; i++) {
            semFloat[i] = cloud.semantics[i];
        }
        geom.setAttribute("aSemantic", new THREE.BufferAttribute(semFloat, 1));
        geom.computeBoundingSphere();
        return geom;
    }, [cloud]);

    const initialUniforms = useMemo(
        () => ({
            uPointSize: { value: 4.2 },
            uColorMode: { value: 0 },
            uMaxHeight: { value: 2.8 },
            uOpacity: { value: 0.95 },
        }),
        []
    );

    useEffect(() => {
        const mat = materialRef.current;
        if (!mat) return;
        mat.uniforms.uPointSize.value = pointSize;
        mat.uniforms.uColorMode.value = colorModeToInt(colorMode);
        mat.uniforms.uMaxHeight.value = Math.max(0.5, maxHeightM);
        mat.uniforms.uOpacity.value = Math.min(1.0, Math.max(0.05, opacity));
    }, [geometry, visible, pointSize, colorMode, maxHeightM, opacity]);

    useEffect(() => {
        return () => {
            if (geometry) {
                geometry.dispose();
            }
        };
    }, [geometry]);

    if (!visible || !geometry) {
        return null;
    }

    return (
        <points geometry={geometry} frustumCulled={false}>
            <shaderMaterial
                ref={materialRef}
                vertexShader={VERTEX_SHADER}
                fragmentShader={FRAGMENT_SHADER}
                uniforms={initialUniforms}
                transparent
                depthWrite
                depthTest
            />
        </points>
    );
}

export default PointCloudLayer;
