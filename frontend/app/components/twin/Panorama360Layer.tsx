"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Text } from "@react-three/drei";
import * as THREE from "three";
import { ObjectLocation, SpatialNode } from "../../lib/api";
import { RoomMetricDims, pctToWorldXZ } from "./twinTypes";

export interface Panorama360LayerProps {
    panoramaUrl: string;
    dims: RoomMetricDims;
    opacity?: number;
    radius?: number;
    topology?: SpatialNode | null;
    locations?: ObjectLocation[];
    selectedObjectId?: string | null;
    onSelectObject?: (id: string | null) => void;
    showHotspots?: boolean;
}

interface DomeHotspot {
    id: string;
    label: string;
    kind: "static" | "dynamic" | "seam";
    position: [number, number, number];
    bearingDeg?: number;
}

export default function Panorama360Layer({
    panoramaUrl,
    dims,
    opacity = 1.0,
    radius,
    topology,
    locations,
    selectedObjectId = null,
    onSelectObject,
    showHotspots = true,
}: Panorama360LayerProps) {
    const sphereRadius = useMemo(
        () => radius ?? Math.max(12.0, Math.max(dims.widthM, dims.depthM) * 1.45),
        [radius, dims.widthM, dims.depthM]
    );

    const [loadedTexture, setLoadedTexture] = useState<{
        url: string;
        texture: THREE.Texture;
    } | null>(null);

    useEffect(() => {
        if (!panoramaUrl) return;
        let cancelled = false;
        let createdTexture: THREE.Texture | null = null;
        const loader = new THREE.TextureLoader();
        loader.setCrossOrigin("anonymous");

        loader.load(
            panoramaUrl,
            (tex) => {
                if (cancelled) {
                    tex.dispose();
                    return;
                }
                tex.colorSpace = THREE.SRGBColorSpace;
                tex.wrapS = THREE.RepeatWrapping;
                tex.wrapT = THREE.ClampToEdgeWrapping;
                tex.needsUpdate = true;
                createdTexture = tex;
                setLoadedTexture({ url: panoramaUrl, texture: tex });
            },
            undefined,
            () => {
                // Wireframe fallback dome remains active when texture fails to load
            }
        );

        return () => {
            cancelled = true;
            if (createdTexture) {
                createdTexture.dispose();
                createdTexture = null;
            }
        };
    }, [panoramaUrl]);

    useEffect(() => {
        return () => {
            document.body.style.cursor = "auto";
        };
    }, []);

    const activeTexture =
        panoramaUrl && loadedTexture?.url === panoramaUrl ? loadedTexture.texture : null;

    const hotspots = useMemo<DomeHotspot[]>(() => {
        if (!showHotspots) return [];

        const anchorMeta = new Map<
            string,
            { height_m?: number; elevation_m?: number; type?: string }
        >();
        topology?.static_anchors?.forEach((a) => {
            anchorMeta.set(a.anchor_id, {
                height_m: a.height_m,
                elevation_m: a.elevation_m,
                type: a.type,
            });
        });

        const objectMeta = new Map<
            string,
            { height_m?: number; elevation_m?: number; type?: string }
        >();
        topology?.dynamic_objects?.forEach((d) => {
            objectMeta.set(d.object_id, {
                height_m: d.height_m,
                elevation_m: d.elevation_m,
                type: d.type,
            });
        });

        const effectiveLocations: ObjectLocation[] =
            locations && locations.length > 0 ? [...locations] : [];

        if (effectiveLocations.length === 0 && topology) {
            topology.static_anchors?.forEach((a) => {
                if (Array.isArray(a.bbox) && a.bbox.length === 4) {
                    effectiveLocations.push({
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
                    effectiveLocations.push({
                        object_id: d.object_id,
                        ymin: d.bbox[0],
                        xmin: d.bbox[1],
                        ymax: d.bbox[2],
                        xmax: d.bbox[3],
                    });
                }
            });
        }

        const entityDist = sphereRadius * 0.86;
        const seamDist = sphereRadius * 0.90;
        const items: DomeHotspot[] = [];

        effectiveLocations.forEach((loc) => {
            const cxPct = (loc.xmin + loc.xmax) / 2;
            const cyPct = (loc.ymin + loc.ymax) / 2;
            const [wx, wz] = pctToWorldXZ(cxPct, cyPct, dims);

            const isStatic = anchorMeta.has(loc.object_id);
            const meta = isStatic
                ? anchorMeta.get(loc.object_id)
                : objectMeta.get(loc.object_id);
            const elev = meta?.elevation_m ?? 0;
            const heightM = meta?.height_m ?? (isStatic ? 2.0 : 1.0);
            const entityCenterY = elev + heightM * 0.5;

            const vx = wx;
            const vy = entityCenterY - dims.cameraHeightM;
            const vz = wz;
            const len = Math.hypot(vx, vy, vz);
            if (len < 1e-4) return;

            items.push({
                id: loc.object_id,
                label: loc.object_id,
                kind: isStatic ? "static" : "dynamic",
                position: [
                    (vx / len) * entityDist,
                    (vy / len) * entityDist,
                    (vz / len) * entityDist,
                ],
            });
        });

        topology?.seam_keypoints?.forEach((kp) => {
            const rad = (kp.bearing_degrees * Math.PI) / 180;
            const dx = Math.sin(rad);
            const dz = -Math.cos(rad);
            items.push({
                id: kp.keypoint_id,
                label: `${kp.keypoint_id} (${Math.round(kp.bearing_degrees)}°)`,
                kind: "seam",
                position: [dx * seamDist, 0, dz * seamDist],
                bearingDeg: kp.bearing_degrees,
            });
        });

        return items;
    }, [showHotspots, locations, topology, dims, sphereRadius]);

    const clampedOpacity = Math.max(0, Math.min(1, opacity));
    const isTranslucent = clampedOpacity < 0.99;

    return (
        <group position={[0, dims.cameraHeightM, 0]}>
            <mesh scale={[-1, 1, 1]}>
                <sphereGeometry args={[sphereRadius, 64, 48]} />
                <meshBasicMaterial
                    map={activeTexture ?? undefined}
                    color={activeTexture ? "#ffffff" : "#0b1220"}
                    side={THREE.BackSide}
                    transparent={isTranslucent}
                    opacity={clampedOpacity}
                    depthWrite={!isTranslucent}
                    toneMapped={false}
                />
            </mesh>

            {!activeTexture && (
                <mesh scale={[-1, 1, 1]}>
                    <sphereGeometry args={[sphereRadius * 0.995, 32, 24]} />
                    <meshBasicMaterial
                        color="#1e293b"
                        wireframe
                        transparent
                        opacity={Math.min(0.4, clampedOpacity)}
                        depthWrite={false}
                    />
                </mesh>
            )}

            {hotspots.map((spot) => {
                const isSelected = selectedObjectId === spot.id;
                const baseColor = isSelected
                    ? "#00FF9D"
                    : spot.kind === "static"
                    ? "#10b981"
                    : spot.kind === "dynamic"
                    ? "#f59e0b"
                    : "#38BDF8";

                return (
                    <group key={`${spot.kind}-${spot.id}`} position={spot.position}>
                        <mesh
                            onClick={(e) => {
                                e.stopPropagation();
                                onSelectObject?.(isSelected ? null : spot.id);
                            }}
                            onPointerOver={(e) => {
                                e.stopPropagation();
                                document.body.style.cursor = "pointer";
                            }}
                            onPointerOut={(e) => {
                                e.stopPropagation();
                                document.body.style.cursor = "auto";
                            }}
                        >
                            <octahedronGeometry args={[isSelected ? 0.34 : 0.24, 0]} />
                            <meshBasicMaterial
                                color={baseColor}
                                transparent
                                opacity={isSelected ? 1.0 : 0.85}
                            />
                        </mesh>

                        <mesh rotation={[Math.PI / 2, 0, 0]}>
                            <ringGeometry args={[0.36, 0.44, 24]} />
                            <meshBasicMaterial
                                color={baseColor}
                                side={THREE.DoubleSide}
                                transparent
                                opacity={isSelected ? 0.95 : 0.55}
                            />
                        </mesh>

                        <Text
                            position={[0, 0.58, 0]}
                            fontSize={0.34}
                            color={isSelected ? "#00FF9D" : "#f8fafc"}
                            anchorX="center"
                            anchorY="middle"
                            outlineWidth={0.05}
                            outlineColor="#020617"
                        >
                            {spot.label}
                        </Text>
                    </group>
                );
            })}
        </group>
    );
}
