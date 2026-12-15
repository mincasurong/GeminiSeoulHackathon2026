"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import * as THREE from "three";
import type { DecodedSplatBuffer } from "./twinTypes";

export interface GaussianSplatLayerProps {
    data?: DecodedSplatBuffer | null;
    splats?: DecodedSplatBuffer | null;
    splatScale?: number;
    opacityGain?: number;
    opacity?: number;
    visible?: boolean;
}

interface SortWorkspace {
    count: number;
    depthsInt: Uint16Array;
    counts: Uint32Array;
    sortedIndices: Uint32Array;
    sortedCenters: Float32Array;
    sortedCovA: Float32Array;
    sortedCovB: Float32Array;
    sortedRgba: Float32Array;
    centerAttr: THREE.InstancedBufferAttribute;
    covAAttr: THREE.InstancedBufferAttribute;
    covBAttr: THREE.InstancedBufferAttribute;
    colorAttr: THREE.InstancedBufferAttribute;
    hasSortedOnce: boolean;
}

const SPLAT_VERTEX_SHADER = /* glsl */ `
attribute vec3 aCenter;
attribute vec3 aCovA;
attribute vec3 aCovB;
attribute vec4 aColor;

uniform vec2 uViewport;
uniform vec2 uFocal;
uniform float uSplatScale;

varying vec2 vCoord;
varying vec4 vColor;

void main() {
    vec4 camPos = modelViewMatrix * vec4(aCenter, 1.0);
    if (camPos.z > -0.15) {
        gl_Position = vec4(0.0, 0.0, 2.0, 1.0);
        return;
    }

    mat3 Vrk = mat3(
        aCovA.x, aCovA.y, aCovA.z,
        aCovA.y, aCovB.x, aCovB.y,
        aCovA.z, aCovB.y, aCovB.z
    );

    float invZ = 1.0 / camPos.z;
    float invZ2 = invZ * invZ;

    float limX = 1.3 * (0.5 * uViewport.x / max(uFocal.x, 1.0));
    float limY = 1.3 * (0.5 * uViewport.y / max(uFocal.y, 1.0));
    float txtX = clamp(camPos.x * invZ, -limX, limX) * camPos.z;
    float txtY = clamp(camPos.y * invZ, -limY, limY) * camPos.z;

    mat3 J = mat3(
        uFocal.x * invZ, 0.0, -(uFocal.x * txtX) * invZ2,
        0.0, uFocal.y * invZ, -(uFocal.y * txtY) * invZ2,
        0.0, 0.0, 0.0
    );

    mat3 W_R = transpose(mat3(modelViewMatrix));
    mat3 T = W_R * J;
    mat3 cov2D = transpose(T) * Vrk * T;

    float c00 = cov2D[0][0] + 0.3;
    float c01 = cov2D[0][1];
    float c11 = cov2D[1][1] + 0.3;

    float mid = 0.5 * (c00 + c11);
    float halfDelta = 0.5 * (c00 - c11);
    float radius = length(vec2(halfDelta, c01));

    float lambda1 = max(0.1, mid + radius);
    float lambda2 = max(0.1, mid - radius);

    vec2 diagVec = vec2(c01, lambda1 - c00);
    float diagLen = length(diagVec);
    vec2 v1Dir = diagLen > 1e-5 ? (diagVec / diagLen) : vec2(1.0, 0.0);
    vec2 v2Dir = vec2(v1Dir.y, -v1Dir.x);

    float r1 = min(uSplatScale * 3.0 * sqrt(lambda1), 180.0);
    float r2 = min(uSplatScale * 3.0 * sqrt(lambda2), 180.0);

    vec2 v1 = r1 * v1Dir;
    vec2 v2 = r2 * v2Dir;

    vec4 clipCenter = projectionMatrix * camPos;
    vec2 screenOffset = position.x * v1 + position.y * v2;
    vec2 ndcOffset = (screenOffset / max(uViewport, vec2(1.0))) * 2.0;

    vCoord = position.xy;
    vColor = aColor;
    gl_Position = vec4(clipCenter.xy + ndcOffset * clipCenter.w, clipCenter.z, clipCenter.w);
}
`;

const SPLAT_FRAGMENT_SHADER = /* glsl */ `
uniform float uOpacityGain;

varying vec2 vCoord;
varying vec4 vColor;

void main() {
    vec2 scaled = vCoord * 3.0;
    float A = dot(scaled, scaled);
    if (A > 9.0) {
        discard;
    }

    float falloff = exp(-0.5 * A);
    float alpha = clamp(vColor.a * uOpacityGain * falloff, 0.0, 1.0);
    if (alpha < (1.0 / 255.0)) {
        discard;
    }

    gl_FragColor = vec4(vColor.rgb, alpha);
}
`;

export function GaussianSplatLayer({
    data,
    splats,
    splatScale = 1.0,
    opacityGain,
    opacity,
    visible = true,
}: GaussianSplatLayerProps) {
    const buffer = data ?? splats ?? null;
    const effectiveOpacityGain = opacityGain ?? opacity ?? 1.0;

    const materialRef = useRef<THREE.ShaderMaterial | null>(null);
    const workspaceRef = useRef<SortWorkspace | null>(null);
    const lastCamPosRef = useRef<THREE.Vector3>(new THREE.Vector3(1e9, 1e9, 1e9));
    const lastCamDirRef = useRef<THREE.Vector3>(new THREE.Vector3(0, 0, -1));
    const tempDirRef = useRef<THREE.Vector3>(new THREE.Vector3());

    const geometry = useMemo<THREE.InstancedBufferGeometry | null>(() => {
        if (!buffer || buffer.count <= 0) {
            return null;
        }
        const count = buffer.count;
        const geom = new THREE.InstancedBufferGeometry();

        const quadVerts = new Float32Array([
            -1.0, -1.0, 0.0,
             1.0, -1.0, 0.0,
             1.0,  1.0, 0.0,
            -1.0,  1.0, 0.0,
        ]);
        const quadIndices = new Uint16Array([0, 1, 2, 0, 2, 3]);

        geom.setAttribute("position", new THREE.BufferAttribute(quadVerts, 3));
        geom.setIndex(new THREE.BufferAttribute(quadIndices, 1));

        const sortedCenters = new Float32Array(buffer.centers);
        const sortedCovA = new Float32Array(buffer.covA);
        const sortedCovB = new Float32Array(buffer.covB);
        const sortedRgba = new Float32Array(buffer.rgba);

        const centerAttr = new THREE.InstancedBufferAttribute(sortedCenters, 3);
        const covAAttr = new THREE.InstancedBufferAttribute(sortedCovA, 3);
        const covBAttr = new THREE.InstancedBufferAttribute(sortedCovB, 3);
        const colorAttr = new THREE.InstancedBufferAttribute(sortedRgba, 4);

        centerAttr.setUsage(THREE.DynamicDrawUsage);
        covAAttr.setUsage(THREE.DynamicDrawUsage);
        covBAttr.setUsage(THREE.DynamicDrawUsage);
        colorAttr.setUsage(THREE.DynamicDrawUsage);

        geom.setAttribute("aCenter", centerAttr);
        geom.setAttribute("aCovA", covAAttr);
        geom.setAttribute("aCovB", covBAttr);
        geom.setAttribute("aColor", colorAttr);
        geom.instanceCount = count;

        return geom;
    }, [buffer]);

    useEffect(() => {
        if (!buffer || buffer.count <= 0 || !geometry) {
            workspaceRef.current = null;
            return;
        }
        const count = buffer.count;
        const centerAttr = geometry.getAttribute("aCenter") as THREE.InstancedBufferAttribute;
        const covAAttr = geometry.getAttribute("aCovA") as THREE.InstancedBufferAttribute;
        const covBAttr = geometry.getAttribute("aCovB") as THREE.InstancedBufferAttribute;
        const colorAttr = geometry.getAttribute("aColor") as THREE.InstancedBufferAttribute;

        workspaceRef.current = {
            count,
            depthsInt: new Uint16Array(count),
            counts: new Uint32Array(65536),
            sortedIndices: new Uint32Array(count),
            sortedCenters: centerAttr.array as Float32Array,
            sortedCovA: covAAttr.array as Float32Array,
            sortedCovB: covBAttr.array as Float32Array,
            sortedRgba: colorAttr.array as Float32Array,
            centerAttr,
            covAAttr,
            covBAttr,
            colorAttr,
            hasSortedOnce: false,
        };
    }, [buffer, geometry]);

    const initialUniforms = useMemo(
        () => ({
            uViewport: { value: new THREE.Vector2(1280, 720) },
            uFocal: { value: new THREE.Vector2(900, 900) },
            uSplatScale: { value: 1.0 },
            uOpacityGain: { value: 1.0 },
        }),
        []
    );

    useEffect(() => {
        const mat = materialRef.current;
        if (!mat) return;
        mat.uniforms.uSplatScale.value = Math.max(0.1, splatScale);
        mat.uniforms.uOpacityGain.value = Math.max(0.05, effectiveOpacityGain);
    }, [splatScale, effectiveOpacityGain]);

    useFrame(({ camera, size }) => {
        const ws = workspaceRef.current;
        const mat = materialRef.current;
        if (!ws || !buffer || !visible || ws.count <= 0 || !mat) {
            return;
        }

        const w = Math.max(1, size.width);
        const h = Math.max(1, size.height);
        const proj = camera.projectionMatrix.elements;
        const fx = 0.5 * w * Math.abs(proj[0]);
        const fy = 0.5 * h * Math.abs(proj[5]);

        (mat.uniforms.uViewport.value as THREE.Vector2).set(w, h);
        (mat.uniforms.uFocal.value as THREE.Vector2).set(fx, fy);
        mat.uniforms.uSplatScale.value = Math.max(0.1, splatScale);
        mat.uniforms.uOpacityGain.value = Math.max(0.05, effectiveOpacityGain);

        const currDir = camera.getWorldDirection(tempDirRef.current);
        const dot = lastCamDirRef.current.dot(currDir);
        const distSq = lastCamPosRef.current.distanceToSquared(camera.position);

        if (ws.hasSortedOnce && dot >= 0.998 && distSq <= 0.015) {
            return;
        }

        lastCamPosRef.current.copy(camera.position);
        lastCamDirRef.current.copy(currDir);
        ws.hasSortedOnce = true;

        const viewMat = camera.matrixWorldInverse.elements;
        const m2 = viewMat[2];
        const m6 = viewMat[6];
        const m10 = viewMat[10];
        const m14 = viewMat[14];

        const srcCenters = buffer.centers;
        const srcCovA = buffer.covA;
        const srcCovB = buffer.covB;
        const srcRgba = buffer.rgba;
        const n = ws.count;

        let minDepth = Infinity;
        let maxDepth = -Infinity;
        for (let i = 0; i < n; i++) {
            const i3 = i * 3;
            const d = -(m2 * srcCenters[i3] + m6 * srcCenters[i3 + 1] + m10 * srcCenters[i3 + 2] + m14);
            if (d < minDepth) minDepth = d;
            if (d > maxDepth) maxDepth = d;
        }

        const counts = ws.counts;
        const depthsInt = ws.depthsInt;
        const sortedIndices = ws.sortedIndices;
        counts.fill(0);

        const invRange = 65535.0 / Math.max(1e-5, maxDepth - minDepth);
        for (let i = 0; i < n; i++) {
            const i3 = i * 3;
            const d = -(m2 * srcCenters[i3] + m6 * srcCenters[i3 + 1] + m10 * srcCenters[i3 + 2] + m14);
            let bucket = ((maxDepth - d) * invRange) | 0;
            if (bucket < 0) bucket = 0;
            else if (bucket > 65535) bucket = 65535;
            depthsInt[i] = bucket;
            counts[bucket]++;
        }

        let total = 0;
        for (let b = 0; b < 65536; b++) {
            const c = counts[b];
            counts[b] = total;
            total += c;
        }

        for (let i = 0; i < n; i++) {
            const bucket = depthsInt[i];
            sortedIndices[counts[bucket]++] = i;
        }

        const dstCenters = ws.sortedCenters;
        const dstCovA = ws.sortedCovA;
        const dstCovB = ws.sortedCovB;
        const dstRgba = ws.sortedRgba;

        for (let outIdx = 0; outIdx < n; outIdx++) {
            const srcIdx = sortedIndices[outIdx];
            const s3 = srcIdx * 3;
            const d3 = outIdx * 3;
            dstCenters[d3] = srcCenters[s3];
            dstCenters[d3 + 1] = srcCenters[s3 + 1];
            dstCenters[d3 + 2] = srcCenters[s3 + 2];

            dstCovA[d3] = srcCovA[s3];
            dstCovA[d3 + 1] = srcCovA[s3 + 1];
            dstCovA[d3 + 2] = srcCovA[s3 + 2];

            dstCovB[d3] = srcCovB[s3];
            dstCovB[d3 + 1] = srcCovB[s3 + 1];
            dstCovB[d3 + 2] = srcCovB[s3 + 2];

            const s4 = srcIdx * 4;
            const d4 = outIdx * 4;
            dstRgba[d4] = srcRgba[s4];
            dstRgba[d4 + 1] = srcRgba[s4 + 1];
            dstRgba[d4 + 2] = srcRgba[s4 + 2];
            dstRgba[d4 + 3] = srcRgba[s4 + 3];
        }

        ws.centerAttr.needsUpdate = true;
        ws.covAAttr.needsUpdate = true;
        ws.covBAttr.needsUpdate = true;
        ws.colorAttr.needsUpdate = true;
    });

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
        <mesh geometry={geometry} frustumCulled={false}>
            <shaderMaterial
                ref={materialRef}
                vertexShader={SPLAT_VERTEX_SHADER}
                fragmentShader={SPLAT_FRAGMENT_SHADER}
                uniforms={initialUniforms}
                transparent
                depthWrite={false}
                depthTest
                blending={THREE.NormalBlending}
                side={THREE.DoubleSide}
            />
        </mesh>
    );
}

export default GaussianSplatLayer;
