"use client";

import React, { useMemo, useState } from "react";
import { Line, Text } from "@react-three/drei";
import { ThreeEvent } from "@react-three/fiber";
import * as THREE from "three";
import { CameraPose, ObjectLocation, SpatialNode } from "../../lib/api";
import { LaserMeasurement, RoomMetricDims, pctToWorldXZ } from "./twinTypes";

export interface SlamFrustumAndRaycastLayerProps {
    dims: RoomMetricDims;
    topology?: SpatialNode | null;
    locations?: ObjectLocation[];
    cameraPoses?: CameraPose[];
    selectedObjectId?: string | null;
    showFrustums?: boolean;
    measureActive?: boolean;
    measurement?: LaserMeasurement | null;
    onMeasurementChange?: (measurement: LaserMeasurement | null) => void;
}

const DEFAULT_SECTOR_LABELS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

interface FrustumGeometryData {
    sectorIndex: number;
    label: string;
    yawDeg: number;
    origin: [number, number, number];
    tl: [number, number, number];
    tr: [number, number, number];
    br: [number, number, number];
    bl: [number, number, number];
    labelPos: [number, number, number];
}

interface ColliderWall {
    cx: number;
    cz: number;
    len: number;
    angle: number;
}

interface ColliderBox {
    id: string;
    position: [number, number, number];
    size: [number, number, number];
}

function buildDefaultPoses(cameraHeightM: number): CameraPose[] {
    return DEFAULT_SECTOR_LABELS.map((label, idx) => ({
        sector_index: idx,
        label,
        nominal_yaw_deg: idx * 45,
        adjusted_yaw_deg: idx * 45,
        fov_h_deg: 58,
        fov_v_deg: 44,
        position_m: [0, cameraHeightM, 0],
        seam_ncc_confidence: 1.0,
        gain_rgb: [1, 1, 1],
    }));
}

export default function SlamFrustumAndRaycastLayer({
    dims,
    topology,
    locations,
    cameraPoses,
    selectedObjectId = null,
    showFrustums = true,
    measureActive = false,
    measurement: controlledMeasurement,
    onMeasurementChange,
}: SlamFrustumAndRaycastLayerProps) {
    const [localMeasurement, setLocalMeasurement] = useState<LaserMeasurement | null>(null);
    const [hoverPoint, setHoverPoint] = useState<[number, number, number] | null>(null);

    const activeMeasurement =
        controlledMeasurement !== undefined ? controlledMeasurement : localMeasurement;

    const highlightedSectors = useMemo(() => {
        const set = new Set<number>();
        if (!selectedObjectId || !topology) return set;

        const anchor = topology.static_anchors?.find(
            (a) => a.anchor_id === selectedObjectId
        );
        anchor?.image_indices?.forEach((idx) => set.add(idx));

        const dyn = topology.dynamic_objects?.find(
            (d) => d.object_id === selectedObjectId
        );
        dyn?.image_indices?.forEach((idx) => set.add(idx));

        const kp = topology.seam_keypoints?.find(
            (k) => k.keypoint_id === selectedObjectId
        );
        kp?.adjacent_pair?.forEach((idx) => set.add(idx));

        return set;
    }, [selectedObjectId, topology]);

    const effectivePoses = useMemo<CameraPose[]>(() => {
        if (cameraPoses && cameraPoses.length > 0) return cameraPoses;
        return buildDefaultPoses(dims.cameraHeightM);
    }, [cameraPoses, dims.cameraHeightM]);

    const frustums = useMemo<FrustumGeometryData[]>(() => {
        if (!showFrustums) return [];

        return effectivePoses.map((pose) => {
            const isHighlighted = highlightedSectors.has(pose.sector_index);
            const len = isHighlighted ? 1.65 : 1.25;
            const yawDeg = Number.isFinite(pose.adjusted_yaw_deg)
                ? pose.adjusted_yaw_deg
                : pose.nominal_yaw_deg;
            const yawRad = (yawDeg * Math.PI) / 180;

            const ox = pose.position_m?.[0] ?? 0;
            const oy = pose.position_m?.[1] ?? dims.cameraHeightM;
            const oz = pose.position_m?.[2] ?? 0;
            const origin: [number, number, number] = [ox, oy, oz];

            const fx = Math.sin(yawRad);
            const fz = -Math.cos(yawRad);
            const rx = Math.cos(yawRad);
            const rz = Math.sin(yawRad);

            const fovH = Math.min(110, Math.max(25, pose.fov_h_deg || 58));
            const fovV = Math.min(90, Math.max(20, pose.fov_v_deg || 44));
            const hw = len * Math.tan((fovH * Math.PI) / 360);
            const hh = len * Math.tan((fovV * Math.PI) / 360);

            const cx = ox + fx * len;
            const cy = oy;
            const cz = oz + fz * len;

            const tl: [number, number, number] = [cx - rx * hw, cy + hh, cz - rz * hw];
            const tr: [number, number, number] = [cx + rx * hw, cy + hh, cz + rz * hw];
            const br: [number, number, number] = [cx + rx * hw, cy - hh, cz + rz * hw];
            const bl: [number, number, number] = [cx - rx * hw, cy - hh, cz - rz * hw];
            const labelPos: [number, number, number] = [
                ox + fx * (len + 0.25),
                cy + hh + 0.16,
                oz + fz * (len + 0.25),
            ];

            const cleanLabel = pose.label.includes(":")
                ? pose.label
                : `${pose.sector_index}:${pose.label}`;

            return {
                sectorIndex: pose.sector_index,
                label: cleanLabel,
                yawDeg,
                origin,
                tl,
                tr,
                br,
                bl,
                labelPos,
            };
        });
    }, [showFrustums, effectivePoses, highlightedSectors, dims.cameraHeightM]);

    const loopClosureArc = useMemo<{
        points: [number, number, number][];
        badgePos: [number, number, number];
        verified: boolean;
    } | null>(() => {
        if (!showFrustums || frustums.length < 2) return null;

        const pose0 =
            frustums.find((f) => f.sectorIndex === 0) ?? frustums[0];
        const pose7 =
            frustums.find((f) => f.sectorIndex === 7) ?? frustums[frustums.length - 1];

        const startDeg = pose7.yawDeg;
        let endDeg = pose0.yawDeg;
        if (endDeg <= startDeg) endDeg += 360;

        const arcRadius = 1.65;
        const steps = 18;
        const pts: [number, number, number][] = [];
        for (let i = 0; i <= steps; i++) {
            const deg = startDeg + ((endDeg - startDeg) * i) / steps;
            const rad = (deg * Math.PI) / 180;
            pts.push([
                arcRadius * Math.sin(rad),
                dims.cameraHeightM + 0.04,
                -arcRadius * Math.cos(rad),
            ]);
        }

        const midDeg = (startDeg + endDeg) / 2;
        const midRad = (midDeg * Math.PI) / 180;
        const badgePos: [number, number, number] = [
            (arcRadius + 0.28) * Math.sin(midRad),
            dims.cameraHeightM + 0.22,
            -(arcRadius + 0.28) * Math.cos(midRad),
        ];

        return {
            points: pts,
            badgePos,
            verified: topology?.loop_closure?.closure_verified ?? true,
        };
    }, [showFrustums, frustums, dims.cameraHeightM, topology]);

    const wallColliders = useMemo<ColliderWall[]>(() => {
        if (!measureActive) return [];

        let poly = topology?.room_geometry?.polygon_points;
        if (!poly || poly.length < 3) {
            const kps = topology?.seam_keypoints || [];
            if (kps.length >= 3) {
                const sorted = [...kps].sort(
                    (a, b) => a.bearing_degrees - b.bearing_degrees
                );
                poly = sorted.map((kp) => {
                    const rad = ((kp.bearing_degrees - 90) * Math.PI) / 180;
                    const distPct = Math.min(
                        44,
                        28 + ((kp.estimated_distance_m || 3.8) / 5.0) * 14
                    );
                    return [50 + distPct * Math.cos(rad), 50 + distPct * Math.sin(rad)];
                });
            } else {
                poly = [
                    [5, 5],
                    [95, 5],
                    [95, 95],
                    [5, 95],
                ];
            }
        }

        const segments: ColliderWall[] = [];
        for (let i = 0; i < poly.length; i++) {
            const p1 = poly[i];
            const p2 = poly[(i + 1) % poly.length];
            const [x1, z1] = pctToWorldXZ(p1[0], p1[1], dims);
            const [x2, z2] = pctToWorldXZ(p2[0], p2[1], dims);
            const dx = x2 - x1;
            const dz = z2 - z1;
            const len = Math.hypot(dx, dz);
            if (len < 0.1) continue;
            segments.push({
                cx: (x1 + x2) / 2,
                cz: (z1 + z2) / 2,
                len,
                angle: -Math.atan2(dz, dx),
            });
        }
        return segments;
    }, [measureActive, topology, dims]);

    const entityColliders = useMemo<ColliderBox[]>(() => {
        if (!measureActive) return [];

        const anchorMeta = new Map<
            string,
            { height_m?: number; elevation_m?: number }
        >();
        topology?.static_anchors?.forEach((a) =>
            anchorMeta.set(a.anchor_id, {
                height_m: a.height_m,
                elevation_m: a.elevation_m,
            })
        );

        const dynMeta = new Map<
            string,
            { height_m?: number; elevation_m?: number }
        >();
        topology?.dynamic_objects?.forEach((d) =>
            dynMeta.set(d.object_id, {
                height_m: d.height_m,
                elevation_m: d.elevation_m,
            })
        );

        const effectiveLocs: ObjectLocation[] =
            locations && locations.length > 0 ? [...locations] : [];

        if (effectiveLocs.length === 0 && topology) {
            topology.static_anchors?.forEach((a) => {
                if (Array.isArray(a.bbox) && a.bbox.length === 4) {
                    effectiveLocs.push({
                        object_id: a.anchor_id,
                        ymin: a.bbox[0],
                        xmin: a.bbox[1],
                        ymax: a.bbox[2],
                        xmax: a.bbox[3],
                    });
                }
            });
            topology.dynamic_objects?.forEach((d) => {
                if (Array.isArray(d.bbox) && d.bbox.length === 4) {
                    effectiveLocs.push({
                        object_id: d.object_id,
                        ymin: d.bbox[0],
                        xmin: d.bbox[1],
                        ymax: d.bbox[2],
                        xmax: d.bbox[3],
                    });
                }
            });
        }

        return effectiveLocs.map((loc) => {
            const isStatic = anchorMeta.has(loc.object_id);
            const meta = isStatic
                ? anchorMeta.get(loc.object_id)
                : dynMeta.get(loc.object_id);

            const w = Math.max(0.35, ((loc.xmax - loc.xmin) / 100) * dims.widthM);
            const d = Math.max(0.35, ((loc.ymax - loc.ymin) / 100) * dims.depthM);
            const h = Math.max(0.35, meta?.height_m ?? (isStatic ? 2.1 : 1.1));
            const elev = meta?.elevation_m ?? 0;

            const cxPct = (loc.xmin + loc.xmax) / 2;
            const cyPct = (loc.ymin + loc.ymax) / 2;
            const [wx, wz] = pctToWorldXZ(cxPct, cyPct, dims);

            return {
                id: loc.object_id,
                position: [wx, elev + h / 2, wz],
                size: [w, h, d],
            };
        });
    }, [measureActive, locations, topology, dims]);

    const commitMeasurement = (next: LaserMeasurement | null) => {
        if (controlledMeasurement === undefined) {
            setLocalMeasurement(next);
        }
        onMeasurementChange?.(next);
    };

    const handleRaycastClick = (e: ThreeEvent<MouseEvent>) => {
        if (!measureActive) return;
        e.stopPropagation();

        const hit: [number, number, number] = [
            Number(e.point.x.toFixed(3)),
            Number(e.point.y.toFixed(3)),
            Number(e.point.z.toFixed(3)),
        ];

        if (!activeMeasurement || activeMeasurement.pointB !== null) {
            commitMeasurement({
                pointA: hit,
                pointB: null,
                distanceM: null,
                deltaXYZ: null,
            });
            setHoverPoint(hit);
            return;
        }

        const dx = hit[0] - activeMeasurement.pointA[0];
        const dy = hit[1] - activeMeasurement.pointA[1];
        const dz = hit[2] - activeMeasurement.pointA[2];
        const dist = Math.hypot(dx, dy, dz);

        commitMeasurement({
            pointA: activeMeasurement.pointA,
            pointB: hit,
            distanceM: Number(dist.toFixed(3)),
            deltaXYZ: [
                Number(dx.toFixed(3)),
                Number(dy.toFixed(3)),
                Number(dz.toFixed(3)),
            ],
        });
        setHoverPoint(null);
    };

    const handleRaycastMove = (e: ThreeEvent<PointerEvent>) => {
        if (!measureActive) return;
        if (!activeMeasurement || activeMeasurement.pointB !== null) return;
        e.stopPropagation();
        setHoverPoint([
            Number(e.point.x.toFixed(3)),
            Number(e.point.y.toFixed(3)),
            Number(e.point.z.toFixed(3)),
        ]);
    };

    const laserEndPoint =
        activeMeasurement?.pointB ??
        (measureActive && activeMeasurement ? hoverPoint : null);

    const laserReadout = useMemo(() => {
        if (!activeMeasurement || !laserEndPoint) return null;
        const a = activeMeasurement.pointA;
        const b = laserEndPoint;
        const dx = b[0] - a[0];
        const dy = b[1] - a[1];
        const dz = b[2] - a[2];
        const dist = activeMeasurement.distanceM ?? Math.hypot(dx, dy, dz);
        const mid: [number, number, number] = [
            (a[0] + b[0]) / 2,
            Math.max(a[1], b[1]) + 0.32,
            (a[2] + b[2]) / 2,
        ];
        return {
            midpoint: mid,
            text: `${dist.toFixed(2)} m | ΔX ${Math.abs(dx).toFixed(2)} ΔY ${Math.abs(dy).toFixed(2)} ΔZ ${Math.abs(dz).toFixed(2)}`,
        };
    }, [activeMeasurement, laserEndPoint]);

    return (
        <group>
            {showFrustums && (
                <group>
                    <mesh position={[0, dims.cameraHeightM, 0]}>
                        <sphereGeometry args={[0.09, 16, 16]} />
                        <meshBasicMaterial color="#00FF9D" />
                    </mesh>

                    {frustums.map((f) => {
                        const isHighlighted = highlightedSectors.has(f.sectorIndex);
                        const strokeColor = isHighlighted ? "#00FF9D" : "#38BDF8";
                        const lineW = isHighlighted ? 2.2 : 1.1;

                        return (
                            <group key={`frustum-${f.sectorIndex}`}>
                                <Line
                                    points={[f.origin, f.tl]}
                                    color={strokeColor}
                                    lineWidth={lineW}
                                    transparent
                                    opacity={isHighlighted ? 0.95 : 0.45}
                                />
                                <Line
                                    points={[f.origin, f.tr]}
                                    color={strokeColor}
                                    lineWidth={lineW}
                                    transparent
                                    opacity={isHighlighted ? 0.95 : 0.45}
                                />
                                <Line
                                    points={[f.origin, f.br]}
                                    color={strokeColor}
                                    lineWidth={lineW}
                                    transparent
                                    opacity={isHighlighted ? 0.95 : 0.45}
                                />
                                <Line
                                    points={[f.origin, f.bl]}
                                    color={strokeColor}
                                    lineWidth={lineW}
                                    transparent
                                    opacity={isHighlighted ? 0.95 : 0.45}
                                />
                                <Line
                                    points={[f.tl, f.tr, f.br, f.bl, f.tl]}
                                    color={strokeColor}
                                    lineWidth={lineW}
                                    transparent
                                    opacity={isHighlighted ? 1.0 : 0.55}
                                />

                                <Text
                                    position={f.labelPos}
                                    fontSize={isHighlighted ? 0.24 : 0.18}
                                    color={isHighlighted ? "#00FF9D" : "#bae6fd"}
                                    anchorX="center"
                                    anchorY="middle"
                                    outlineWidth={0.03}
                                    outlineColor="#020617"
                                >
                                    {f.label}
                                </Text>
                            </group>
                        );
                    })}

                    {loopClosureArc && (
                        <group>
                            <Line
                                points={loopClosureArc.points}
                                color={loopClosureArc.verified ? "#00FF9D" : "#38BDF8"}
                                lineWidth={2.2}
                                dashed
                                dashSize={0.14}
                                gapSize={0.08}
                            />
                            <Text
                                position={loopClosureArc.badgePos}
                                fontSize={0.19}
                                color={loopClosureArc.verified ? "#00FF9D" : "#38BDF8"}
                                anchorX="center"
                                anchorY="middle"
                                outlineWidth={0.03}
                                outlineColor="#020617"
                            >
                                7:NW ↔ 0:N
                            </Text>
                        </group>
                    )}
                </group>
            )}

            {measureActive && (
                <group>
                    <mesh
                        position={[0, 0.002, 0]}
                        rotation={[-Math.PI / 2, 0, 0]}
                        onClick={handleRaycastClick}
                        onPointerMove={handleRaycastMove}
                    >
                        <planeGeometry args={[dims.widthM + 4, dims.depthM + 4]} />
                        <meshBasicMaterial
                            transparent
                            opacity={0}
                            depthWrite={false}
                            side={THREE.DoubleSide}
                        />
                    </mesh>

                    {wallColliders.map((wall, idx) => (
                        <mesh
                            key={`measure-wall-${idx}`}
                            position={[wall.cx, dims.heightM / 2, wall.cz]}
                            rotation={[0, wall.angle, 0]}
                            onClick={handleRaycastClick}
                            onPointerMove={handleRaycastMove}
                        >
                            <boxGeometry args={[wall.len, dims.heightM, 0.18]} />
                            <meshBasicMaterial transparent opacity={0} depthWrite={false} />
                        </mesh>
                    ))}

                    {entityColliders.map((box) => (
                        <mesh
                            key={`measure-box-${box.id}`}
                            position={box.position}
                            onClick={handleRaycastClick}
                            onPointerMove={handleRaycastMove}
                        >
                            <boxGeometry args={box.size} />
                            <meshBasicMaterial transparent opacity={0} depthWrite={false} />
                        </mesh>
                    ))}
                </group>
            )}

            {activeMeasurement && (
                <group>
                    <mesh position={activeMeasurement.pointA}>
                        <sphereGeometry args={[0.08, 16, 16]} />
                        <meshBasicMaterial color="#00FF9D" />
                    </mesh>

                    {laserEndPoint && (
                        <>
                            <mesh position={laserEndPoint}>
                                <sphereGeometry args={[0.08, 16, 16]} />
                                <meshBasicMaterial color="#00FF9D" />
                            </mesh>

                            <Line
                                points={[activeMeasurement.pointA, laserEndPoint]}
                                color="#00FF9D"
                                lineWidth={3}
                            />

                            {laserReadout && (
                                <Text
                                    position={laserReadout.midpoint}
                                    fontSize={0.26}
                                    color="#00FF9D"
                                    anchorX="center"
                                    anchorY="middle"
                                    outlineWidth={0.04}
                                    outlineColor="#020617"
                                >
                                    {laserReadout.text}
                                </Text>
                            )}
                        </>
                    )}
                </group>
            )}
        </group>
    );
}
