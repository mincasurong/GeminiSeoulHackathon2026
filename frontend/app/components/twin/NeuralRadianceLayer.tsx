"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import type { DecodedNerfVolume } from "./twinTypes";

export interface NeuralRadianceLayerProps {
    data?: DecodedNerfVolume | null;
    volume?: DecodedNerfVolume | null;
    densityGain?: number;
    isoThreshold?: number;
    sliceHeight?: number;
    visible?: boolean;
}

const NERF_VERTEX_SHADER = /* glsl */ `
out vec3 vWorldPos;

void main() {
    vec4 worldPosition = modelMatrix * vec4(position, 1.0);
    vWorldPos = worldPosition.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPosition;
}
`;

const NERF_FRAGMENT_SHADER = /* glsl */ `
precision highp float;
precision highp sampler3D;

in vec3 vWorldPos;
out vec4 fragColor;

uniform sampler3D uVolumeTex;
uniform vec3 uAabbMin;
uniform vec3 uAabbMax;
uniform vec3 uCameraPos;
uniform float uDensityGain;
uniform float uIsoThreshold;
uniform float uSliceHeight;

vec2 intersectAABB(vec3 ro, vec3 rd, vec3 boxMin, vec3 boxMax) {
    vec3 invRd = 1.0 / ( sign(rd) * max(abs(rd), vec3(1e-6)) );
    vec3 t0 = (boxMin - ro) * invRd;
    vec3 t1 = (boxMax - ro) * invRd;
    vec3 tSmaller = min(t0, t1);
    vec3 tBigger = max(t0, t1);
    float tNear = max(max(tSmaller.x, tSmaller.y), tSmaller.z);
    float tFar = min(min(tBigger.x, tBigger.y), tBigger.z);
    return vec2(tNear, tFar);
}

void main() {
    float sliceFrac = clamp(uSliceHeight, 0.02, 1.0);
    vec3 slicedMax = vec3(
        uAabbMax.x,
        mix(uAabbMin.y + 0.05, uAabbMax.y, sliceFrac),
        uAabbMax.z
    );

    vec3 ro = uCameraPos;
    vec3 rayVec = vWorldPos - uCameraPos;
    float rayLen = length(rayVec);
    if (rayLen < 1e-4) {
        discard;
    }
    vec3 rd = rayVec / rayLen;

    vec2 tHit = intersectAABB(ro, rd, uAabbMin, slicedMax);
    float tNear = max(tHit.x, 0.02);
    float tFar = tHit.y;
    if (tFar <= tNear) {
        discard;
    }

    const int MAX_STEPS = 96;
    float span = tFar - tNear;
    float dt = span / float(MAX_STEPS);

    float hashJitter = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
    float t = tNear + hashJitter * dt;

    vec3 boxExtent = max(uAabbMax - uAabbMin, vec3(1e-3));
    vec3 texStep = vec3(1.0 / 64.0, 1.0 / 32.0, 1.0 / 64.0);
    vec3 lightDir = normalize(vec3(0.42, 0.82, 0.38));

    vec3 accumRadiance = vec3(0.0);
    float transmittance = 1.0;

    for (int i = 0; i < MAX_STEPS; i++) {
        if (t > tFar || transmittance < 0.01) {
            break;
        }

        vec3 samplePos = ro + rd * t;
        vec3 uvw = clamp((samplePos - uAabbMin) / boxExtent, vec3(0.001), vec3(0.999));
        vec4 voxel = texture(uVolumeTex, uvw);

        float rawSigma = voxel.a;
        float effSigma = max(0.0, rawSigma - uIsoThreshold) / max(1.0 - uIsoThreshold, 1e-3);

        if (effSigma > 0.003) {
            vec3 gradSigma = vec3(
                texture(uVolumeTex, clamp(uvw + vec3(texStep.x, 0.0, 0.0), 0.0, 1.0)).a -
                texture(uVolumeTex, clamp(uvw - vec3(texStep.x, 0.0, 0.0), 0.0, 1.0)).a,
                texture(uVolumeTex, clamp(uvw + vec3(0.0, texStep.y, 0.0), 0.0, 1.0)).a -
                texture(uVolumeTex, clamp(uvw - vec3(0.0, texStep.y, 0.0), 0.0, 1.0)).a,
                texture(uVolumeTex, clamp(uvw + vec3(0.0, 0.0, texStep.z), 0.0, 1.0)).a -
                texture(uVolumeTex, clamp(uvw - vec3(0.0, 0.0, texStep.z), 0.0, 1.0)).a
            );

            float gradMag = length(gradSigma);
            vec3 normal = gradMag > 1e-3 ? (-gradSigma / gradMag) : vec3(0.0, 1.0, 0.0);

            float ndl = max(0.0, dot(normal, lightDir));
            float rim = pow(1.0 - max(0.0, dot(normal, -rd)), 2.0) * 0.18;
            float isosurfaceBoost = 1.0 + smoothstep(0.02, 0.25, gradMag) * 0.35;

            vec3 shadedColor = voxel.rgb * (0.68 + 0.42 * ndl) * isosurfaceBoost + vec3(0.0, 0.9, 0.65) * rim;

            float sigma = effSigma * uDensityGain * 2.25;
            float stepTrans = exp(-sigma * dt);
            float weight = transmittance * (1.0 - stepTrans);

            accumRadiance += weight * shadedColor;
            transmittance *= stepTrans;
        }

        t += dt;
    }

    float finalAlpha = clamp(1.0 - transmittance, 0.0, 1.0);
    if (finalAlpha < 0.005) {
        discard;
    }

    fragColor = vec4(accumRadiance / max(finalAlpha, 1e-4), finalAlpha);
}
`;

export function NeuralRadianceLayer({
    data,
    volume,
    densityGain = 2.4,
    isoThreshold = 0.04,
    sliceHeight = 1.0,
    visible = true,
}: NeuralRadianceLayerProps) {
    const activeVolume = data ?? volume ?? null;
    const materialRef = useRef<THREE.ShaderMaterial | null>(null);

    const texture3D = useMemo<THREE.Data3DTexture | null>(() => {
        if (!activeVolume || activeVolume.data.byteLength === 0) {
            return null;
        }
        const [w, h, d] = activeVolume.dims;
        const tex = new THREE.Data3DTexture(activeVolume.data, w, h, d);
        tex.format = THREE.RGBAFormat;
        tex.type = THREE.UnsignedByteType;
        tex.minFilter = THREE.LinearFilter;
        tex.magFilter = THREE.LinearFilter;
        tex.wrapS = THREE.ClampToEdgeWrapping;
        tex.wrapT = THREE.ClampToEdgeWrapping;
        tex.wrapR = THREE.ClampToEdgeWrapping;
        tex.unpackAlignment = 1;
        tex.needsUpdate = true;
        return tex;
    }, [activeVolume]);

    const boxGeometry = useMemo<THREE.BoxGeometry | null>(() => {
        if (!activeVolume) {
            return null;
        }
        const [minX, minY, minZ] = activeVolume.aabbMin;
        const [maxX, maxY, maxZ] = activeVolume.aabbMax;
        const sizeX = Math.max(0.5, maxX - minX);
        const sizeY = Math.max(0.5, maxY - minY);
        const sizeZ = Math.max(0.5, maxZ - minZ);

        const geom = new THREE.BoxGeometry(sizeX, sizeY, sizeZ);
        geom.translate(
            0.5 * (minX + maxX),
            0.5 * (minY + maxY),
            0.5 * (minZ + maxZ)
        );
        return geom;
    }, [activeVolume]);

    const initialUniforms = useMemo(
        () => ({
            uVolumeTex: { value: null as THREE.Data3DTexture | null },
            uAabbMin: { value: new THREE.Vector3(-5.0, 0.0, -3.75) },
            uAabbMax: { value: new THREE.Vector3(5.0, 2.8, 3.75) },
            uCameraPos: { value: new THREE.Vector3(0.0, 4.0, 6.0) },
            uDensityGain: { value: 2.4 },
            uIsoThreshold: { value: 0.04 },
            uSliceHeight: { value: 1.0 },
        }),
        []
    );

    useEffect(() => {
        const mat = materialRef.current;
        if (!mat) return;
        mat.uniforms.uVolumeTex.value = texture3D;
        if (activeVolume) {
            (mat.uniforms.uAabbMin.value as THREE.Vector3).set(
                activeVolume.aabbMin[0],
                activeVolume.aabbMin[1],
                activeVolume.aabbMin[2]
            );
            (mat.uniforms.uAabbMax.value as THREE.Vector3).set(
                activeVolume.aabbMax[0],
                activeVolume.aabbMax[1],
                activeVolume.aabbMax[2]
            );
        }
    }, [texture3D, activeVolume, visible]);

    useEffect(() => {
        const mat = materialRef.current;
        if (!mat) return;
        mat.uniforms.uDensityGain.value = Math.max(0.1, densityGain);
        mat.uniforms.uIsoThreshold.value = Math.min(0.95, Math.max(0.0, isoThreshold));
        mat.uniforms.uSliceHeight.value = Math.min(1.0, Math.max(0.02, sliceHeight));
    }, [visible, densityGain, isoThreshold, sliceHeight]);

    useFrame(({ camera }) => {
        const mat = materialRef.current;
        if (!visible || !mat) return;
        mat.uniforms.uVolumeTex.value = texture3D;
        (mat.uniforms.uCameraPos.value as THREE.Vector3).copy(camera.position);
        mat.uniforms.uDensityGain.value = Math.max(0.1, densityGain);
        mat.uniforms.uIsoThreshold.value = Math.min(0.95, Math.max(0.0, isoThreshold));
        mat.uniforms.uSliceHeight.value = Math.min(1.0, Math.max(0.02, sliceHeight));
    });

    useEffect(() => {
        return () => {
            if (texture3D) {
                texture3D.dispose();
            }
        };
    }, [texture3D]);

    useEffect(() => {
        return () => {
            if (boxGeometry) {
                boxGeometry.dispose();
            }
        };
    }, [boxGeometry]);

    if (!visible || !texture3D || !boxGeometry) {
        return null;
    }

    return (
        <mesh geometry={boxGeometry} frustumCulled={false}>
            <shaderMaterial
                ref={materialRef}
                glslVersion={THREE.GLSL3}
                vertexShader={NERF_VERTEX_SHADER}
                fragmentShader={NERF_FRAGMENT_SHADER}
                uniforms={initialUniforms}
                side={THREE.BackSide}
                transparent
                depthWrite={false}
                depthTest
            />
        </mesh>
    );
}

export default NeuralRadianceLayer;
