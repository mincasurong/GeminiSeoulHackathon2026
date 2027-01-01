import type { SpatialNode } from "../../lib/api";

export type TwinRenderMode = "HYBRID" | "SPLATS" | "NERF" | "POINT_CLOUD" | "PANORAMA_360";

export type PointColorMode = "RGB" | "ELEVATION" | "SEMANTIC";

export interface DecodedPointCloud {
    count: number;
    positions: Float32Array;
    colors: Float32Array;
    semantics: Uint8Array;
}

export interface DecodedSplatBuffer {
    count: number;
    centers: Float32Array;
    covA: Float32Array;
    covB: Float32Array;
    rgba: Float32Array;
}

export interface DecodedNerfVolume {
    dims: [number, number, number];
    data: Uint8Array;
    aabbMin: [number, number, number];
    aabbMax: [number, number, number];
}

export interface LaserMeasurement {
    pointA: [number, number, number];
    pointB: [number, number, number] | null;
    distanceM: number | null;
    deltaXYZ: [number, number, number] | null;
}

export interface RoomMetricDims {
    widthM: number;
    heightM: number;
    depthM: number;
    cameraHeightM: number;
}

const DEFAULT_WIDTH_M = 8.0;
const DEFAULT_HEIGHT_M = 2.8;
const DEFAULT_DEPTH_M = 6.0;
const DEFAULT_CAMERA_HEIGHT_M = 1.55;

function isPositiveFinite(val: number | null | undefined): val is number {
    return typeof val === "number" && Number.isFinite(val) && val > 0;
}

function clamp(val: number, min: number, max: number): number {
    return Math.min(max, Math.max(min, val));
}

export function parseRoomMetricDims(
    topology: SpatialNode | null | undefined,
    statsDims?: number[]
): RoomMetricDims {
    let widthM = DEFAULT_WIDTH_M;
    let heightM = DEFAULT_HEIGHT_M;
    let depthM = DEFAULT_DEPTH_M;
    let cameraHeightM = DEFAULT_CAMERA_HEIGHT_M;

    const geom = topology?.room_geometry;
    if (geom?.approx_dimensions) {
        const matches = geom.approx_dimensions.match(/\d+(?:\.\d+)?/g);
        if (matches && matches.length >= 2) {
            const d0 = Number.parseFloat(matches[0]);
            const d1 = Number.parseFloat(matches[1]);
            if (isPositiveFinite(d0)) widthM = d0;
            if (isPositiveFinite(d1)) depthM = d1;
            if (matches.length >= 3) {
                const d2 = Number.parseFloat(matches[2]);
                if (isPositiveFinite(d2)) heightM = d2;
            }
        }
    }

    if (isPositiveFinite(geom?.room_width_m)) widthM = geom.room_width_m;
    if (isPositiveFinite(geom?.room_depth_m)) depthM = geom.room_depth_m;
    if (isPositiveFinite(geom?.ceiling_height_m)) heightM = geom.ceiling_height_m;
    if (isPositiveFinite(geom?.camera_height_m)) cameraHeightM = geom.camera_height_m;

    if (Array.isArray(statsDims) && statsDims.length >= 3) {
        if (isPositiveFinite(statsDims[0])) widthM = statsDims[0];
        if (isPositiveFinite(statsDims[1])) heightM = statsDims[1];
        if (isPositiveFinite(statsDims[2])) depthM = statsDims[2];
    }

    widthM = clamp(widthM, 2.0, 60.0);
    depthM = clamp(depthM, 2.0, 60.0);
    heightM = clamp(heightM, 1.8, 12.0);
    cameraHeightM = clamp(cameraHeightM, 0.5, Math.min(3.5, heightM - 0.15));

    return { widthM, heightM, depthM, cameraHeightM };
}

export function pctToWorldXZ(
    xPct: number,
    yPct: number,
    dims: RoomMetricDims
): [number, number] {
    const worldX = ((xPct - 50.0) / 100.0) * dims.widthM;
    const worldZ = ((yPct - 50.0) / 100.0) * dims.depthM;
    return [worldX, worldZ];
}

export async function inflateZlibBase64(b64: string): Promise<Uint8Array> {
    if (!b64) {
        return new Uint8Array(0);
    }
    const clean = b64.includes(",") ? b64.slice(b64.indexOf(",") + 1) : b64;
    if (!clean) {
        return new Uint8Array(0);
    }
    const binary = atob(clean);
    const compressed = new Uint8Array(new ArrayBuffer(binary.length));
    for (let i = 0; i < binary.length; i++) {
        compressed[i] = binary.charCodeAt(i);
    }
    if (compressed.byteLength === 0) {
        return new Uint8Array(0);
    }

    // Standard zlib header (RFC 1950, 0x78 ..) maps to WHATWG "deflate" stream.
    const ds = new DecompressionStream("deflate");
    const stream = new Blob([compressed]).stream().pipeThrough(ds);
    const decompressedBuffer = await new Response(stream).arrayBuffer();
    return new Uint8Array(decompressedBuffer);
}

export async function decodePointCloudBuffer(b64: string): Promise<DecodedPointCloud> {
    const raw = await inflateZlibBase64(b64);
    const stride = 16;
    const count = Math.floor(raw.byteLength / stride);
    const positions = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);
    const semantics = new Uint8Array(count);

    if (count === 0) {
        return { count: 0, positions, colors, semantics };
    }

    const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
    for (let i = 0; i < count; i++) {
        const base = i * stride;
        const idx3 = i * 3;
        positions[idx3] = view.getFloat32(base, true);
        positions[idx3 + 1] = view.getFloat32(base + 4, true);
        positions[idx3 + 2] = view.getFloat32(base + 8, true);

        colors[idx3] = raw[base + 12] / 255.0;
        colors[idx3 + 1] = raw[base + 13] / 255.0;
        colors[idx3 + 2] = raw[base + 14] / 255.0;
        semantics[i] = raw[base + 15];
    }

    return { count, positions, colors, semantics };
}

export async function decodeSplatBuffer(b64: string): Promise<DecodedSplatBuffer> {
    const raw = await inflateZlibBase64(b64);
    const stride = 32;
    const count = Math.floor(raw.byteLength / stride);
    const centers = new Float32Array(count * 3);
    const covA = new Float32Array(count * 3);
    const covB = new Float32Array(count * 3);
    const rgba = new Float32Array(count * 4);

    if (count === 0) {
        return { count: 0, centers, covA, covB, rgba };
    }

    const view = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
    for (let i = 0; i < count; i++) {
        const base = i * stride;
        const idx3 = i * 3;
        const idx4 = i * 4;

        centers[idx3] = view.getFloat32(base, true);
        centers[idx3 + 1] = view.getFloat32(base + 4, true);
        centers[idx3 + 2] = view.getFloat32(base + 8, true);

        const sx = view.getFloat32(base + 12, true);
        const sy = view.getFloat32(base + 16, true);
        const sz = view.getFloat32(base + 20, true);

        rgba[idx4] = raw[base + 24] / 255.0;
        rgba[idx4 + 1] = raw[base + 25] / 255.0;
        rgba[idx4 + 2] = raw[base + 26] / 255.0;
        rgba[idx4 + 3] = raw[base + 27] / 255.0;

        let qw = (raw[base + 28] - 128) / 128;
        let qx = (raw[base + 29] - 128) / 128;
        let qy = (raw[base + 30] - 128) / 128;
        let qz = (raw[base + 31] - 128) / 128;
        const qLen = Math.hypot(qw, qx, qy, qz);
        if (qLen > 1e-6) {
            qw /= qLen;
            qx /= qLen;
            qy /= qLen;
            qz /= qLen;
        } else {
            qw = 1.0;
            qx = 0.0;
            qy = 0.0;
            qz = 0.0;
        }

        const r00 = 1.0 - 2.0 * (qy * qy + qz * qz);
        const r01 = 2.0 * (qx * qy - qw * qz);
        const r02 = 2.0 * (qx * qz + qw * qy);
        const r10 = 2.0 * (qx * qy + qw * qz);
        const r11 = 1.0 - 2.0 * (qx * qx + qz * qz);
        const r12 = 2.0 * (qy * qz - qw * qx);
        const r20 = 2.0 * (qx * qz - qw * qy);
        const r21 = 2.0 * (qy * qz + qw * qx);
        const r22 = 1.0 - 2.0 * (qx * qx + qy * qy);

        const m00 = r00 * sx;
        const m01 = r01 * sy;
        const m02 = r02 * sz;
        const m10 = r10 * sx;
        const m11 = r11 * sy;
        const m12 = r12 * sz;
        const m20 = r20 * sx;
        const m21 = r21 * sy;
        const m22 = r22 * sz;

        covA[idx3] = m00 * m00 + m01 * m01 + m02 * m02;
        covA[idx3 + 1] = m00 * m10 + m01 * m11 + m02 * m12;
        covA[idx3 + 2] = m00 * m20 + m01 * m21 + m02 * m22;

        covB[idx3] = m10 * m10 + m11 * m11 + m12 * m12;
        covB[idx3 + 1] = m10 * m20 + m11 * m21 + m12 * m22;
        covB[idx3 + 2] = m20 * m20 + m21 * m21 + m22 * m22;
    }

    return { count, centers, covA, covB, rgba };
}

function toVec3(arr: number[] | undefined, fallback: [number, number, number]): [number, number, number] {
    if (!Array.isArray(arr) || arr.length < 3) {
        return fallback;
    }
    return [
        Number.isFinite(arr[0]) ? arr[0] : fallback[0],
        Number.isFinite(arr[1]) ? arr[1] : fallback[1],
        Number.isFinite(arr[2]) ? arr[2] : fallback[2],
    ];
}

export async function decodeNerfVolumeBuffer(
    b64: string,
    shape: number[],
    aabb: number[][]
): Promise<DecodedNerfVolume> {
    const raw = await inflateZlibBase64(b64);
    const w = Math.max(1, Math.floor(Number.isFinite(shape[0]) ? shape[0] : 1));
    const h = Math.max(1, Math.floor(Number.isFinite(shape[1]) ? shape[1] : 1));
    const d = Math.max(1, Math.floor(Number.isFinite(shape[2]) ? shape[2] : 1));
    const dims: [number, number, number] = [w, h, d];

    const expectedLength = w * h * d * 4;
    let data: Uint8Array;
    if (raw.byteLength === expectedLength) {
        data = raw;
    } else if (raw.byteLength > expectedLength) {
        data = raw.subarray(0, expectedLength);
    } else {
        data = new Uint8Array(expectedLength);
        data.set(raw);
    }

    const aabbMin = toVec3(aabb?.[0], [-DEFAULT_WIDTH_M / 2, 0.0, -DEFAULT_DEPTH_M / 2]);
    const aabbMax = toVec3(aabb?.[1], [DEFAULT_WIDTH_M / 2, DEFAULT_HEIGHT_M, DEFAULT_DEPTH_M / 2]);

    return { dims, data, aabbMin, aabbMax };
}
