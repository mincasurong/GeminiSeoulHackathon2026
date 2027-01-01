'use client';

import React, {
    useMemo,
    useEffect,
    useState,
    useRef,
    useCallback,
    type ComponentRef,
} from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { OrbitControls, Text, AdaptiveDpr, AdaptiveEvents, Grid } from '@react-three/drei';
import * as THREE from 'three';
import {
    api,
    type SpatialNode,
    type ObjectLocation,
    type ExportFormat,
    type SpatialReconstructionResponse,
} from '../lib/api';
import {
    type TwinRenderMode,
    type PointColorMode,
    type DecodedPointCloud,
    type DecodedSplatBuffer,
    type DecodedNerfVolume,
    type LaserMeasurement,
    type RoomMetricDims,
    parseRoomMetricDims,
    pctToWorldXZ,
    decodePointCloudBuffer,
    decodeSplatBuffer,
    decodeNerfVolumeBuffer,
} from './twin/twinTypes';
import PointCloudLayer from './twin/PointCloudLayer';
import GaussianSplatLayer from './twin/GaussianSplatLayer';
import NeuralRadianceLayer from './twin/NeuralRadianceLayer';
import Panorama360Layer from './twin/Panorama360Layer';
import SlamFrustumAndRaycastLayer from './twin/SlamFrustumAndRaycastLayer';

export interface DigitalTwinProps {
    mapImage: string;
    locations: ObjectLocation[];
    topology: SpatialNode;
    selectedObjectId?: string | null;
    onSelectObject?: (id: string | null) => void;
    workspaceId?: string;
    sourceImages?: string[];
    onExportFormat?: (fmt: ExportFormat) => void;
}

interface DecodedReconstructionState {
    key: string;
    reconstruction: SpatialReconstructionResponse | null;
    pointCloud: DecodedPointCloud | null;
    splats: DecodedSplatBuffer | null;
    nerfVolume: DecodedNerfVolume | null;
    error: string | null;
}

interface CameraGoal {
    position: [number, number, number];
    target: [number, number, number];
    nonce: number;
}

type OrbitControlsHandle = ComponentRef<typeof OrbitControls>;

const VOXEL_GRID_X = 96;

const RENDER_MODE_PILLS: { mode: TwinRenderMode; label: string }[] = [
    { mode: 'HYBRID', label: 'HYBRID' },
    { mode: 'SPLATS', label: '3DGS SPLATS' },
    { mode: 'NERF', label: 'NeRF VOL' },
    { mode: 'POINT_CLOUD', label: 'POINT CLOUD' },
    { mode: 'PANORAMA_360', label: '360° DOME' },
];

const POINT_COLOR_PILLS: { mode: PointColorMode; label: string }[] = [
    { mode: 'RGB', label: 'RGB' },
    { mode: 'ELEVATION', label: 'ELEV' },
    { mode: 'SEMANTIC', label: 'SEMANTIC' },
];

function computeIsoCamera(dims: RoomMetricDims): {
    position: [number, number, number];
    target: [number, number, number];
} {
    const span = Math.max(dims.widthM, dims.depthM);
    return {
        position: [span * 0.62, Math.max(dims.heightM * 1.9, span * 0.72), span * 0.88],
        target: [0, Math.min(dims.heightM * 0.35, 1.0), 0],
    };
}

function computeTopCamera(dims: RoomMetricDims): {
    position: [number, number, number];
    target: [number, number, number];
} {
    const span = Math.max(dims.widthM, dims.depthM);
    return {
        position: [0, Math.max(8.5, span * 1.38), 0.01],
        target: [0, 0, 0],
    };
}

function computeEyeCamera(dims: RoomMetricDims): {
    position: [number, number, number];
    target: [number, number, number];
} {
    return {
        position: [0, dims.cameraHeightM, 0.08],
        target: [0, dims.cameraHeightM, 0],
    };
}

function VoxelMap({
    mapImage,
    dims,
    subtle = false,
}: {
    mapImage: string;
    dims: RoomMetricDims;
    subtle?: boolean;
}) {
    const [voxelGrid, setVoxelGrid] = useState<{
        voxels: { position: [number, number, number]; color: THREE.Color; scaleY: number }[];
        gridX: number;
        gridZ: number;
    }>({ voxels: [], gridX: VOXEL_GRID_X, gridZ: VOXEL_GRID_X });

    useEffect(() => {
        if (!mapImage) return;
        let cancelled = false;
        const img = new Image();
        img.crossOrigin = 'Anonymous';
        img.onload = () => {
            if (cancelled) return;
            const gridX = VOXEL_GRID_X;
            const gridZ = Math.max(
                24,
                Math.min(128, Math.round(gridX * (dims.depthM / Math.max(1, dims.widthM))))
            );

            const canvas = document.createElement('canvas');
            canvas.width = gridX;
            canvas.height = gridZ;
            const ctx = canvas.getContext('2d', { willReadFrequently: true });
            if (!ctx) return;

            ctx.drawImage(img, 0, 0, gridX, gridZ);
            const imageData = ctx.getImageData(0, 0, gridX, gridZ).data;

            const voxels: {
                position: [number, number, number];
                color: THREE.Color;
                scaleY: number;
            }[] = [];
            const voxelWidth = dims.widthM / gridX;
            const voxelDepth = dims.depthM / gridZ;

            for (let y = 0; y < gridZ; y++) {
                for (let x = 0; x < gridX; x++) {
                    const idx = (y * gridX + x) * 4;
                    const r = imageData[idx];
                    const g = imageData[idx + 1];
                    const b = imageData[idx + 2];

                    const brightness = (r + g + b) / 3;
                    const darkness = 1.0 - brightness / 255;
                    const baseHeight = subtle
                        ? darkness > 0.78
                            ? 0.08
                            : 0.02 + darkness * 0.03
                        : darkness > 0.78
                        ? 0.22
                        : 0.04 + darkness * 0.07;

                    const px = (x / gridX - 0.5) * dims.widthM + voxelWidth / 2;
                    const pz = (y / gridZ - 0.5) * dims.depthM + voxelDepth / 2;
                    const py = baseHeight / 2;

                    voxels.push({
                        position: [px, py, pz],
                        color: new THREE.Color(
                            `rgb(${Math.max(12, r)},${Math.max(18, g)},${Math.max(28, b)})`
                        ),
                        scaleY: baseHeight,
                    });
                }
            }
            if (!cancelled) {
                setVoxelGrid({ voxels, gridX, gridZ });
            }
        };
        img.src = mapImage;
        return () => {
            cancelled = true;
        };
    }, [mapImage, dims.widthM, dims.depthM, subtle]);

    const meshRef = useRef<THREE.InstancedMesh | null>(null);
    const dummy = useMemo(() => new THREE.Object3D(), []);

    useEffect(() => {
        const mesh = meshRef.current;
        if (!mesh || voxelGrid.voxels.length === 0) return;

        const voxelWidth = dims.widthM / voxelGrid.gridX;
        const voxelDepth = dims.depthM / voxelGrid.gridZ;

        voxelGrid.voxels.forEach((voxel, i) => {
            dummy.position.set(...voxel.position);
            dummy.scale.set(voxelWidth * 0.92, voxel.scaleY, voxelDepth * 0.92);
            dummy.updateMatrix();
            mesh.setMatrixAt(i, dummy.matrix);
            mesh.setColorAt(i, voxel.color);
        });
        mesh.instanceMatrix.needsUpdate = true;
        if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }, [voxelGrid, dims.widthM, dims.depthM, dummy]);

    if (voxelGrid.voxels.length === 0) return null;

    return (
        <instancedMesh
            key={`voxels-${voxelGrid.voxels.length}`}
            ref={meshRef}
            args={[undefined, undefined, voxelGrid.voxels.length]}
            receiveShadow
        >
            <boxGeometry args={[1, 1, 1]} />
            <meshStandardMaterial
                roughness={0.85}
                metalness={0.12}
                transparent={subtle}
                opacity={subtle ? 0.62 : 0.95}
            />
        </instancedMesh>
    );
}

function ParametricPerimeterWalls({
    topology,
    dims,
}: {
    topology: SpatialNode;
    dims: RoomMetricDims;
}) {
    const wallSegments = useMemo(() => {
        let poly = topology?.room_geometry?.polygon_points;
        if (!poly || poly.length < 3) {
            const kps = topology?.seam_keypoints || [];
            if (kps.length >= 3) {
                const sorted = [...kps].sort((a, b) => a.bearing_degrees - b.bearing_degrees);
                poly = sorted.map((kp) => {
                    const rad = ((kp.bearing_degrees - 90) * Math.PI) / 180;
                    const distPct = Math.min(44, 28 + ((kp.estimated_distance_m || 3.8) / 5.0) * 14);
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

        const segments: { cx: number; cz: number; len: number; angle: number }[] = [];
        for (let i = 0; i < poly.length; i++) {
            const p1 = poly[i];
            const p2 = poly[(i + 1) % poly.length];
            const [x1, z1] = pctToWorldXZ(p1[0], p1[1], dims);
            const [x2, z2] = pctToWorldXZ(p2[0], p2[1], dims);
            const dx = x2 - x1;
            const dz = z2 - z1;
            const len = Math.hypot(dx, dz);
            if (len < 0.08) continue;
            segments.push({
                cx: (x1 + x2) / 2,
                cz: (z1 + z2) / 2,
                len,
                angle: -Math.atan2(dz, dx),
            });
        }
        return segments;
    }, [topology, dims]);

    return (
        <group>
            {wallSegments.map((seg, i) => (
                <mesh
                    key={`wall-${i}`}
                    position={[seg.cx, dims.heightM / 2, seg.cz]}
                    rotation={[0, seg.angle, 0]}
                    castShadow
                    receiveShadow
                >
                    <boxGeometry args={[seg.len, dims.heightM, 0.12]} />
                    <meshStandardMaterial
                        color="#38bdf8"
                        transparent
                        opacity={0.16}
                        roughness={0.25}
                        metalness={0.55}
                        depthWrite={false}
                    />
                </mesh>
            ))}
        </group>
    );
}

function MetricBoundingFrame({
    dims,
    nerfVolume,
}: {
    dims: RoomMetricDims;
    nerfVolume: DecodedNerfVolume | null;
}) {
    const { center, size } = useMemo(() => {
        if (nerfVolume) {
            const [minX, minY, minZ] = nerfVolume.aabbMin;
            const [maxX, maxY, maxZ] = nerfVolume.aabbMax;
            return {
                center: [
                    (minX + maxX) / 2,
                    (minY + maxY) / 2,
                    (minZ + maxZ) / 2,
                ] as [number, number, number],
                size: [
                    Math.max(0.5, maxX - minX),
                    Math.max(0.5, maxY - minY),
                    Math.max(0.5, maxZ - minZ),
                ] as [number, number, number],
            };
        }
        return {
            center: [0, dims.heightM / 2, 0] as [number, number, number],
            size: [dims.widthM, dims.heightM, dims.depthM] as [number, number, number],
        };
    }, [dims, nerfVolume]);

    const edgesGeom = useMemo(() => {
        const box = new THREE.BoxGeometry(size[0], size[1], size[2]);
        const edges = new THREE.EdgesGeometry(box);
        box.dispose();
        return edges;
    }, [size]);

    useEffect(() => {
        return () => {
            edgesGeom.dispose();
        };
    }, [edgesGeom]);

    return (
        <lineSegments position={center} geometry={edgesGeom}>
            <lineBasicMaterial color="#38BDF8" transparent opacity={0.55} />
        </lineSegments>
    );
}

function SemanticEntityBoxes({
    locations,
    topology,
    dims,
    selectedObjectId,
    onSelectObject,
    wireframeOnly = false,
    interactive = true,
}: {
    locations: ObjectLocation[];
    topology: SpatialNode;
    dims: RoomMetricDims;
    selectedObjectId: string | null;
    onSelectObject?: (id: string | null) => void;
    wireframeOnly?: boolean;
    interactive?: boolean;
}) {
    const staticAnchorsMap = useMemo(() => {
        const m = new Map<string, { height_m?: number; elevation_m?: number }>();
        topology?.static_anchors?.forEach((a) =>
            m.set(a.anchor_id, { height_m: a.height_m, elevation_m: a.elevation_m })
        );
        return m;
    }, [topology]);

    const dynamicObjectsMap = useMemo(() => {
        const m = new Map<string, { height_m?: number; elevation_m?: number }>();
        topology?.dynamic_objects?.forEach((d) =>
            m.set(d.object_id, { height_m: d.height_m, elevation_m: d.elevation_m })
        );
        return m;
    }, [topology]);

    const effectiveLocations = useMemo<ObjectLocation[]>(() => {
        if (locations && locations.length > 0) return locations;
        const fallback: ObjectLocation[] = [];
        topology?.static_anchors?.forEach((a) => {
            if (Array.isArray(a.bbox) && a.bbox.length === 4) {
                fallback.push({
                    object_id: a.anchor_id,
                    ymin: a.bbox[0],
                    xmin: a.bbox[1],
                    ymax: a.bbox[2],
                    xmax: a.bbox[3],
                });
            }
        });
        topology?.dynamic_objects?.forEach((d) => {
            if (Array.isArray(d.bbox) && d.bbox.length === 4) {
                fallback.push({
                    object_id: d.object_id,
                    ymin: d.bbox[0],
                    xmin: d.bbox[1],
                    ymax: d.bbox[2],
                    xmax: d.bbox[3],
                });
            }
        });
        return fallback;
    }, [locations, topology]);

    return (
        <group>
            {effectiveLocations.map((loc) => {
                const isStatic = staticAnchorsMap.has(loc.object_id);
                const isSelected = selectedObjectId === loc.object_id;
                const meta = isStatic
                    ? staticAnchorsMap.get(loc.object_id)
                    : dynamicObjectsMap.get(loc.object_id);

                const w = Math.max(0.32, ((loc.xmax - loc.xmin) / 100) * dims.widthM);
                const d = Math.max(0.32, ((loc.ymax - loc.ymin) / 100) * dims.depthM);
                const h = meta?.height_m
                    ? Math.max(0.35, Math.min(dims.heightM, meta.height_m))
                    : isStatic
                    ? Math.min(2.1, dims.heightM * 0.78)
                    : 1.05;
                const elev = meta?.elevation_m ?? 0;

                const cxPct = (loc.xmin + loc.xmax) / 2;
                const cyPct = (loc.ymin + loc.ymax) / 2;
                const [x, z] = pctToWorldXZ(cxPct, cyPct, dims);
                const y = elev + h / 2;
                const color = isSelected ? '#00FF9D' : isStatic ? '#10b981' : '#f59e0b';

                return (
                    <group key={loc.object_id} position={[x, y, z]}>
                        <mesh
                            onClick={(e) => {
                                if (!interactive) return;
                                e.stopPropagation();
                                onSelectObject?.(isSelected ? null : loc.object_id);
                            }}
                            onPointerOver={(e) => {
                                if (!interactive) return;
                                e.stopPropagation();
                                document.body.style.cursor = 'pointer';
                            }}
                            onPointerOut={(e) => {
                                if (!interactive) return;
                                e.stopPropagation();
                                document.body.style.cursor = 'auto';
                            }}
                        >
                            <boxGeometry args={[w, h, d]} />
                            <meshStandardMaterial
                                color={color}
                                transparent
                                opacity={
                                    wireframeOnly
                                        ? isSelected
                                            ? 0.92
                                            : 0.55
                                        : isSelected
                                        ? 0.72
                                        : 0.32
                                }
                                wireframe={wireframeOnly}
                                roughness={0.22}
                                metalness={0.45}
                                depthWrite={false}
                            />
                        </mesh>

                        <Text
                            position={[0, h / 2 + 0.24, 0]}
                            fontSize={0.22}
                            color={isSelected ? '#00FF9D' : '#f8fafc'}
                            anchorX="center"
                            anchorY="middle"
                            outlineWidth={0.035}
                            outlineColor="#020617"
                        >
                            {loc.object_id}
                        </Text>
                    </group>
                );
            })}
        </group>
    );
}

function CameraTransitionRig({
    controlsRef,
    cameraGoal,
    cancelTokenRef,
}: {
    controlsRef: React.RefObject<OrbitControlsHandle | null>;
    cameraGoal: CameraGoal | null;
    cancelTokenRef: React.MutableRefObject<number>;
}) {
    const activeNonceRef = useRef<number>(-1);
    const goalPosRef = useRef<THREE.Vector3>(new THREE.Vector3());
    const goalTargetRef = useRef<THREE.Vector3>(new THREE.Vector3());

    useEffect(() => {
        if (!cameraGoal) return;
        activeNonceRef.current = cameraGoal.nonce;
        goalPosRef.current.set(...cameraGoal.position);
        goalTargetRef.current.set(...cameraGoal.target);
    }, [cameraGoal]);

    useFrame((_, delta) => {
        const ctrl = controlsRef.current;
        if (!ctrl || activeNonceRef.current < 0) return;
        if (cancelTokenRef.current >= activeNonceRef.current) {
            activeNonceRef.current = -1;
            return;
        }

        const alpha = 1 - Math.exp(-Math.min(delta, 0.1) * 7.5);
        ctrl.object.position.lerp(goalPosRef.current, alpha);
        ctrl.target.lerp(goalTargetRef.current, alpha);
        ctrl.update();

        const posDist = ctrl.object.position.distanceTo(goalPosRef.current);
        const tgtDist = ctrl.target.distanceTo(goalTargetRef.current);
        if (posDist < 0.015 && tgtDist < 0.015) {
            ctrl.object.position.copy(goalPosRef.current);
            ctrl.target.copy(goalTargetRef.current);
            ctrl.update();
            activeNonceRef.current = -1;
        }
    });

    return null;
}

interface SceneProps {
    mapImage: string;
    locations: ObjectLocation[];
    topology: SpatialNode;
    dims: RoomMetricDims;
    renderMode: TwinRenderMode;
    selectedObjectId: string | null;
    onSelectObject?: (id: string | null) => void;
    reconstruction: SpatialReconstructionResponse | null;
    pointCloud: DecodedPointCloud | null;
    splats: DecodedSplatBuffer | null;
    nerfVolume: DecodedNerfVolume | null;
    panoramaUrl: string;
    splatScale: number;
    splatOpacity: number;
    showSemanticWireframes: boolean;
    nerfDensityGain: number;
    nerfIsoThreshold: number;
    nerfSliceHeight: number;
    pointSize: number;
    pointColorMode: PointColorMode;
    showFrustums: boolean;
    measureActive: boolean;
    measurement: LaserMeasurement | null;
    onMeasurementChange: (m: LaserMeasurement | null) => void;
    controlsRef: React.RefObject<OrbitControlsHandle | null>;
    cameraGoal: CameraGoal | null;
    cancelTokenRef: React.MutableRefObject<number>;
}

function Scene({
    mapImage,
    locations,
    topology,
    dims,
    renderMode,
    selectedObjectId,
    onSelectObject,
    reconstruction,
    pointCloud,
    splats,
    nerfVolume,
    panoramaUrl,
    splatScale,
    splatOpacity,
    showSemanticWireframes,
    nerfDensityGain,
    nerfIsoThreshold,
    nerfSliceHeight,
    pointSize,
    pointColorMode,
    showFrustums,
    measureActive,
    measurement,
    onMeasurementChange,
    controlsRef,
    cameraGoal,
    cancelTokenRef,
}: SceneProps) {
    useEffect(() => {
        return () => {
            document.body.style.cursor = 'auto';
        };
    }, []);

    const gridSpan = Math.max(dims.widthM, dims.depthM) + 6;
    const isPanoramaMode = renderMode === 'PANORAMA_360';
    const hasSplats = Boolean(splats && splats.count > 0);

    return (
        <>
            <ambientLight intensity={0.85} />
            <hemisphereLight args={['#e2e8f0', '#0f172a', 0.9]} />
            <directionalLight
                position={[dims.widthM, dims.heightM * 4, dims.depthM]}
                intensity={1.3}
                castShadow
                shadow-mapSize={[1024, 1024]}
            />
            <pointLight position={[0, dims.heightM * 2.4, 0]} intensity={0.55} color="#38bdf8" />

            <CameraTransitionRig
                controlsRef={controlsRef}
                cameraGoal={cameraGoal}
                cancelTokenRef={cancelTokenRef}
            />

            {!isPanoramaMode && (
                <Grid
                    position={[0, -0.015, 0]}
                    args={[gridSpan, gridSpan]}
                    cellSize={0.5}
                    cellThickness={0.45}
                    cellColor="#1e293b"
                    sectionSize={2}
                    sectionThickness={0.9}
                    sectionColor="#0ea5e9"
                    fadeDistance={Math.max(24, gridSpan * 1.6)}
                    fadeStrength={1}
                />
            )}

            {renderMode === 'HYBRID' && (
                <>
                    <VoxelMap mapImage={mapImage} dims={dims} subtle={hasSplats} />
                    <GaussianSplatLayer
                        data={splats}
                        splatScale={splatScale}
                        opacityGain={splatOpacity}
                        visible={hasSplats}
                    />
                    <ParametricPerimeterWalls topology={topology} dims={dims} />
                    <SemanticEntityBoxes
                        locations={locations}
                        topology={topology}
                        dims={dims}
                        selectedObjectId={selectedObjectId}
                        onSelectObject={onSelectObject}
                        wireframeOnly={false}
                        interactive={!measureActive}
                    />
                    {panoramaUrl && (
                        <Panorama360Layer
                            panoramaUrl={panoramaUrl}
                            dims={dims}
                            opacity={0.16}
                            topology={topology}
                            locations={locations}
                            showHotspots={false}
                        />
                    )}
                </>
            )}

            {renderMode === 'SPLATS' && (
                <>
                    <GaussianSplatLayer
                        data={splats}
                        splatScale={splatScale}
                        opacityGain={splatOpacity}
                        visible
                    />
                    {!hasSplats && <ParametricPerimeterWalls topology={topology} dims={dims} />}
                    {showSemanticWireframes && (
                        <SemanticEntityBoxes
                            locations={locations}
                            topology={topology}
                            dims={dims}
                            selectedObjectId={selectedObjectId}
                            onSelectObject={onSelectObject}
                            wireframeOnly
                            interactive={!measureActive}
                        />
                    )}
                </>
            )}

            {renderMode === 'NERF' && (
                <>
                    <NeuralRadianceLayer
                        data={nerfVolume}
                        densityGain={nerfDensityGain}
                        isoThreshold={nerfIsoThreshold}
                        sliceHeight={nerfSliceHeight}
                        visible
                    />
                    <MetricBoundingFrame dims={dims} nerfVolume={nerfVolume} />
                </>
            )}

            {renderMode === 'POINT_CLOUD' && (
                <PointCloudLayer
                    data={pointCloud}
                    colorMode={pointColorMode}
                    pointSize={pointSize}
                    maxHeightM={dims.heightM}
                    opacity={0.96}
                    visible
                />
            )}

            {renderMode === 'PANORAMA_360' && (
                <Panorama360Layer
                    panoramaUrl={panoramaUrl}
                    dims={dims}
                    opacity={1.0}
                    topology={topology}
                    locations={locations}
                    selectedObjectId={selectedObjectId}
                    onSelectObject={onSelectObject}
                    showHotspots={!measureActive}
                />
            )}

            <SlamFrustumAndRaycastLayer
                dims={dims}
                topology={topology}
                locations={locations}
                cameraPoses={reconstruction?.camera_poses}
                selectedObjectId={selectedObjectId}
                showFrustums={showFrustums}
                measureActive={measureActive}
                measurement={measurement}
                onMeasurementChange={onMeasurementChange}
            />
        </>
    );
}

export default function DigitalTwin({
    mapImage,
    locations,
    topology,
    selectedObjectId = null,
    onSelectObject,
    workspaceId = 'default',
    sourceImages,
    onExportFormat,
}: DigitalTwinProps) {
    const controlsRef = useRef<OrbitControlsHandle | null>(null);
    const goalCounterRef = useRef<number>(0);
    const cancelTokenRef = useRef<number>(-1);

    const [renderMode, setRenderMode] = useState<TwinRenderMode>('HYBRID');
    const [showFrustums, setShowFrustums] = useState<boolean>(true);
    const [measureActive, setMeasureActive] = useState<boolean>(false);
    const [measurement, setMeasurement] = useState<LaserMeasurement | null>(null);

    const [splatScale, setSplatScale] = useState<number>(1.05);
    const [splatOpacity, setSplatOpacity] = useState<number>(1.0);
    const [showSemanticWireframes, setShowSemanticWireframes] = useState<boolean>(true);

    const [nerfDensityGain, setNerfDensityGain] = useState<number>(2.1);
    const [nerfIsoThreshold, setNerfIsoThreshold] = useState<number>(0.06);
    const [nerfSliceHeight, setNerfSliceHeight] = useState<number>(1.0);

    const [pointSize, setPointSize] = useState<number>(4.2);
    const [pointColorMode, setPointColorMode] = useState<PointColorMode>('RGB');
    const [mobileDrawerOpen, setMobileDrawerOpen] = useState<boolean>(false);

    const [cameraGoal, setCameraGoal] = useState<CameraGoal | null>(null);

    const [decodedState, setDecodedState] = useState<DecodedReconstructionState>({
        key: '',
        reconstruction: null,
        pointCloud: null,
        splats: null,
        nerfVolume: null,
        error: null,
    });

    const nodeName = topology?.node_name ?? '';
    const requestKey = `${workspaceId}::${nodeName}`;
    const isDecoding = Boolean(nodeName) && decodedState.key !== requestKey;
    const activeRecon = decodedState.key === requestKey ? decodedState : null;

    useEffect(() => {
        if (!nodeName) return;
        let cancelled = false;

        const loadReconstruction = async () => {
            try {
                const recon = await api.getNodeReconstruction(nodeName, workspaceId);
                if (cancelled) return;
                const [pc, sp, nf] = await Promise.all([
                    decodePointCloudBuffer(recon.point_cloud_b64),
                    decodeSplatBuffer(recon.splat_binary_b64),
                    decodeNerfVolumeBuffer(
                        recon.nerf_grid_b64,
                        recon.stats?.nerf_grid_shape ?? [64, 32, 64],
                        recon.nerf_aabb_m ?? []
                    ),
                ]);
                if (cancelled) return;
                setDecodedState({
                    key: requestKey,
                    reconstruction: recon,
                    pointCloud: pc,
                    splats: sp,
                    nerfVolume: nf,
                    error: null,
                });
            } catch (err: unknown) {
                if (cancelled) return;
                const msg = err instanceof Error ? err.message : 'Offline CAD fallback active';
                setDecodedState({
                    key: requestKey,
                    reconstruction: null,
                    pointCloud: null,
                    splats: null,
                    nerfVolume: null,
                    error: msg,
                });
            }
        };

        void loadReconstruction();
        return () => {
            cancelled = true;
        };
    }, [nodeName, workspaceId, requestKey]);

    const dims = useMemo<RoomMetricDims>(
        () => parseRoomMetricDims(topology, activeRecon?.reconstruction?.stats?.room_dimensions_m),
        [topology, activeRecon?.reconstruction?.stats?.room_dimensions_m]
    );

    const panoramaUrl = useMemo(() => {
        const raw = activeRecon?.reconstruction?.panorama_equirect_b64;
        if (raw) {
            return raw.startsWith('data:') ? raw : `data:image/jpeg;base64,${raw}`;
        }
        return sourceImages && sourceImages.length > 0 ? sourceImages[0] : '';
    }, [activeRecon?.reconstruction?.panorama_equirect_b64, sourceImages]);

    const initialCamera = useMemo(() => computeIsoCamera(dims), [dims]);

    const moveCameraTo = useCallback(
        (preset: 'iso' | 'top' | 'eye') => {
            const pose =
                preset === 'top'
                    ? computeTopCamera(dims)
                    : preset === 'eye'
                    ? computeEyeCamera(dims)
                    : computeIsoCamera(dims);
            const nextNonce = goalCounterRef.current + 1;
            goalCounterRef.current = nextNonce;
            setCameraGoal({
                position: pose.position,
                target: pose.target,
                nonce: nextNonce,
            });
        },
        [dims]
    );

    const handleModeSelect = useCallback(
        (nextMode: TwinRenderMode) => {
            setRenderMode(nextMode);
            if (nextMode === 'PANORAMA_360') {
                moveCameraTo('eye');
            } else if (renderMode === 'PANORAMA_360') {
                moveCameraTo('iso');
            }
        },
        [moveCameraTo, renderMode]
    );

    const handleDirectExport = useCallback(
        (fmt: ExportFormat) => {
            if (onExportFormat) {
                onExportFormat(fmt);
                return;
            }
            if (!nodeName) return;
            const url = api.getExportUrl(nodeName, fmt, workspaceId);
            window.open(url, '_blank');
        },
        [onExportFormat, nodeName, workspaceId]
    );

    const stats = activeRecon?.reconstruction?.stats ?? null;
    const nerfShapeLabel =
        stats?.nerf_grid_shape && stats.nerf_grid_shape.length >= 3
            ? `${stats.nerf_grid_shape[0]}×${stats.nerf_grid_shape[1]}×${stats.nerf_grid_shape[2]}`
            : '64×32×64';

    const isPanoramaMode = renderMode === 'PANORAMA_360';
    const maxOrbitDist = Math.max(24, Math.max(dims.widthM, dims.depthM) * 3.2);

    return (
        <div
            className="w-full h-[540px] sm:h-[640px] bg-[#030712] relative overflow-hidden select-none"
        >
            {/* Top Responsive HUD Bar: 5-Mode Switcher + Camera/Tool Controls */}
            <div className="absolute top-2.5 inset-x-2.5 z-20 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-1.5 pointer-events-none">
                <div className="flex flex-col items-start gap-1.5 pointer-events-auto max-w-full">
                    <div className="flex flex-wrap items-center gap-1 p-1 rounded-xl bg-[#030712]/88 backdrop-blur-md border border-slate-700/80 shadow-xl max-w-full">
                        {RENDER_MODE_PILLS.map((pill) => {
                            const active = renderMode === pill.mode;
                            return (
                                <button
                                    key={pill.mode}
                                    type="button"
                                    onClick={() => handleModeSelect(pill.mode)}
                                    className={`px-2 py-1 rounded-lg font-mono text-[10px] sm:text-[11px] font-bold tracking-wide transition-all cursor-pointer ${
                                        active
                                            ? 'bg-[#00FF9D] text-slate-950 shadow-[0_0_12px_rgba(0,255,157,0.45)]'
                                            : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
                                    }`}
                                >
                                    {pill.label}
                                </button>
                            );
                        })}
                    </div>

                    {isDecoding && (
                        <div className="flex items-center gap-2 px-2.5 py-1 rounded-lg bg-slate-950/85 backdrop-blur-md border border-[#38BDF8]/50 text-[#38BDF8] font-mono text-[10px] shadow-lg">
                            <span className="w-2 h-2 rounded-full bg-[#00FF9D] animate-ping" />
                            <span>DECODING 3DGS / NeRF / 360° TWIN...</span>
                        </div>
                    )}

                    {!isDecoding && activeRecon?.error && (
                        <div className="px-2.5 py-1 rounded-lg bg-slate-950/85 backdrop-blur-md border border-amber-500/40 text-amber-300 font-mono text-[10px] shadow-lg">
                            CAD METRIC FALLBACK · {activeRecon.error}
                        </div>
                    )}
                </div>

                {/* Camera Presets, Tools & 3D Export */}
                <div className="flex flex-wrap items-center gap-1 sm:justify-end pointer-events-auto max-w-full">
                    <button
                        type="button"
                        onClick={() => moveCameraTo('iso')}
                        className="px-2 py-1 rounded-lg bg-[#030712]/88 hover:bg-slate-800 text-[#00FF9D] border border-[#00FF9D]/40 font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md"
                    >
                        ISO FIT
                    </button>
                    <button
                        type="button"
                        onClick={() => moveCameraTo('top')}
                        className="px-2 py-1 rounded-lg bg-[#030712]/88 hover:bg-slate-800 text-[#38BDF8] border border-[#38BDF8]/40 font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md"
                    >
                        TOP 90°
                    </button>
                    <button
                        type="button"
                        onClick={() => moveCameraTo('eye')}
                        className="px-2 py-1 rounded-lg bg-[#030712]/88 hover:bg-slate-800 text-[#38BDF8] border border-[#38BDF8]/40 font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md"
                    >
                        360° EYE
                    </button>
                    <button
                        type="button"
                        onClick={() => setShowFrustums((prev) => !prev)}
                        className={`px-2 py-1 rounded-lg font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md border transition-colors ${
                            showFrustums
                                ? 'bg-[#38BDF8]/20 text-[#38BDF8] border-[#38BDF8]/70'
                                : 'bg-[#030712]/88 text-slate-400 border-slate-700 hover:text-slate-200'
                        }`}
                    >
                        FRUSTUMS
                    </button>
                    <button
                        type="button"
                        onClick={() => setMeasureActive((prev) => !prev)}
                        className={`px-2 py-1 rounded-lg font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md border transition-colors ${
                            measureActive
                                ? 'bg-[#00FF9D]/20 text-[#00FF9D] border-[#00FF9D]/80'
                                : 'bg-[#030712]/88 text-slate-400 border-slate-700 hover:text-slate-200'
                        }`}
                    >
                        MEASURE
                    </button>
                    <button
                        type="button"
                        onClick={() => handleDirectExport('ply')}
                        className="px-2 py-1 rounded-lg bg-[#030712]/88 hover:bg-slate-800 text-emerald-300 border border-slate-700 hover:border-[#00FF9D]/60 font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md"
                        title="Download Metric Point Cloud (.PLY)"
                    >
                        .PLY
                    </button>
                    <button
                        type="button"
                        onClick={() => handleDirectExport('splat')}
                        className="px-2 py-1 rounded-lg bg-[#030712]/88 hover:bg-slate-800 text-sky-300 border border-slate-700 hover:border-[#38BDF8]/60 font-mono text-[10px] font-bold cursor-pointer shadow-lg backdrop-blur-md"
                        title="Download 3D Gaussian Splat (.SPLAT)"
                    >
                        .SPLAT
                    </button>
                </div>
            </div>

            {/* 3D WebGL2 Canvas */}
            <Canvas
                style={{ width: '100%', height: '100%', display: 'block' }}
                camera={{ position: initialCamera.position, fov: 52, near: 0.05, far: 160 }}
                shadows
                dpr={[1, 1.75]}
                gl={{ antialias: true, powerPreference: 'high-performance' }}
            >
                <React.Suspense fallback={null}>
                    <Scene
                        mapImage={mapImage}
                        locations={locations}
                        topology={topology}
                        dims={dims}
                        renderMode={renderMode}
                        selectedObjectId={selectedObjectId}
                        onSelectObject={onSelectObject}
                        reconstruction={activeRecon?.reconstruction ?? null}
                        pointCloud={activeRecon?.pointCloud ?? null}
                        splats={activeRecon?.splats ?? null}
                        nerfVolume={activeRecon?.nerfVolume ?? null}
                        panoramaUrl={panoramaUrl}
                        splatScale={splatScale}
                        splatOpacity={splatOpacity}
                        showSemanticWireframes={showSemanticWireframes}
                        nerfDensityGain={nerfDensityGain}
                        nerfIsoThreshold={nerfIsoThreshold}
                        nerfSliceHeight={nerfSliceHeight}
                        pointSize={pointSize}
                        pointColorMode={pointColorMode}
                        showFrustums={showFrustums}
                        measureActive={measureActive}
                        measurement={measurement}
                        onMeasurementChange={setMeasurement}
                        controlsRef={controlsRef}
                        cameraGoal={cameraGoal}
                        cancelTokenRef={cancelTokenRef}
                    />
                    <AdaptiveDpr pixelated />
                    <AdaptiveEvents />
                </React.Suspense>
                <OrbitControls
                    ref={controlsRef}
                    makeDefault
                    enableDamping
                    dampingFactor={0.08}
                    minPolarAngle={isPanoramaMode ? 0.08 : 0}
                    maxPolarAngle={isPanoramaMode ? Math.PI - 0.08 : Math.PI / 2 - 0.03}
                    minDistance={isPanoramaMode ? 0.05 : 0.6}
                    maxDistance={isPanoramaMode ? 2.5 : maxOrbitDist}
                    target={initialCamera.target}
                    onStart={() => {
                        cancelTokenRef.current = goalCounterRef.current;
                    }}
                />
            </Canvas>

            {/* Bottom Responsive HUD & Collapsible Mobile Drawer */}
            <div className="absolute bottom-2.5 inset-x-2.5 z-20 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-2 pointer-events-none">
                <div className="flex flex-col gap-1.5 pointer-events-auto w-full sm:w-auto sm:max-w-[280px]">
                    <button
                        type="button"
                        onClick={() => setMobileDrawerOpen((v) => !v)}
                        className="sm:hidden self-start px-2.5 py-1 rounded-lg bg-[#030712]/90 border border-slate-700 text-[#00FF9D] font-mono text-[10px] font-bold cursor-pointer shadow-lg"
                    >
                        {mobileDrawerOpen ? 'HIDE SHADER CONTROLS ▼' : 'SHADER CONTROLS ▲'}
                    </button>
                    <div className={`${mobileDrawerOpen ? 'flex' : 'hidden'} sm:flex flex-col gap-2`}>
                {measureActive && (
                    <div className="bg-[#030712]/90 backdrop-blur-md border border-[#00FF9D]/50 rounded-xl p-2.5 font-mono text-[10px] text-slate-200 shadow-xl space-y-1">
                        <div className="flex items-center justify-between gap-2">
                            <span className="text-[#00FF9D] font-bold tracking-wider">
                                LASER RAYCAST METER
                            </span>
                            {measurement && (
                                <button
                                    type="button"
                                    onClick={() => setMeasurement(null)}
                                    className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[9px] font-bold cursor-pointer"
                                >
                                    CLEAR
                                </button>
                            )}
                        </div>
                        {!measurement && (
                            <div className="text-slate-400">
                                Click Point A then Point B on any floor, wall, or object.
                            </div>
                        )}
                        {measurement && (
                            <div className="space-y-0.5">
                                <div className="text-slate-300">
                                    A: ({measurement.pointA.map((v) => v.toFixed(2)).join(', ')}) m
                                </div>
                                {measurement.pointB ? (
                                    <>
                                        <div className="text-slate-300">
                                            B: ({measurement.pointB.map((v) => v.toFixed(2)).join(', ')}) m
                                        </div>
                                        <div className="text-[#00FF9D] font-bold text-[11px]">
                                            DIST: {(measurement.distanceM ?? 0).toFixed(3)} m
                                        </div>
                                        {measurement.deltaXYZ && (
                                            <div className="text-[#38BDF8]">
                                                ΔX {Math.abs(measurement.deltaXYZ[0]).toFixed(2)}m · ΔY{' '}
                                                {Math.abs(measurement.deltaXYZ[1]).toFixed(2)}m · ΔZ{' '}
                                                {Math.abs(measurement.deltaXYZ[2]).toFixed(2)}m
                                            </div>
                                        )}
                                    </>
                                ) : (
                                    <div className="text-amber-300">Select Point B to lock span...</div>
                                )}
                            </div>
                        )}
                    </div>
                )}

                <div className="bg-[#030712]/88 backdrop-blur-md border border-slate-700/80 rounded-xl p-3 font-mono text-[10px] text-slate-200 shadow-xl space-y-2">
                    {(renderMode === 'HYBRID' || renderMode === 'SPLATS') && (
                        <>
                            <div className="flex items-center justify-between">
                                <span className="text-[#00FF9D] font-bold tracking-wider">
                                    3DGS EWA SHADER
                                </span>
                                {renderMode === 'SPLATS' && (
                                    <button
                                        type="button"
                                        onClick={() => setShowSemanticWireframes((prev) => !prev)}
                                        className={`px-1.5 py-0.5 rounded text-[9px] font-bold cursor-pointer border ${
                                            showSemanticWireframes
                                                ? 'bg-[#00FF9D]/20 text-[#00FF9D] border-[#00FF9D]/50'
                                                : 'bg-slate-900 text-slate-400 border-slate-700'
                                        }`}
                                    >
                                        BBOX {showSemanticWireframes ? 'ON' : 'OFF'}
                                    </button>
                                )}
                            </div>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Splat Scale</span>
                                    <span className="text-[#38BDF8]">{splatScale.toFixed(2)}×</span>
                                </div>
                                <input
                                    type="range"
                                    min={0.5}
                                    max={1.8}
                                    step={0.05}
                                    value={splatScale}
                                    onChange={(e) => setSplatScale(Number.parseFloat(e.target.value))}
                                    className="w-full accent-[#00FF9D] cursor-pointer"
                                />
                            </label>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Opacity Gain</span>
                                    <span className="text-[#38BDF8]">{splatOpacity.toFixed(2)}</span>
                                </div>
                                <input
                                    type="range"
                                    min={0.4}
                                    max={1.4}
                                    step={0.05}
                                    value={splatOpacity}
                                    onChange={(e) => setSplatOpacity(Number.parseFloat(e.target.value))}
                                    className="w-full accent-[#38BDF8] cursor-pointer"
                                />
                            </label>
                        </>
                    )}

                    {renderMode === 'NERF' && (
                        <>
                            <div className="text-[#00FF9D] font-bold tracking-wider">
                                NeRF RAY-MARCH VOLUME
                            </div>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Density Gain</span>
                                    <span className="text-[#38BDF8]">{nerfDensityGain.toFixed(2)}</span>
                                </div>
                                <input
                                    type="range"
                                    min={0.4}
                                    max={3.0}
                                    step={0.05}
                                    value={nerfDensityGain}
                                    onChange={(e) =>
                                        setNerfDensityGain(Number.parseFloat(e.target.value))
                                    }
                                    className="w-full accent-[#00FF9D] cursor-pointer"
                                />
                            </label>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Isosurface Cutoff</span>
                                    <span className="text-[#38BDF8]">
                                        {nerfIsoThreshold.toFixed(2)}
                                    </span>
                                </div>
                                <input
                                    type="range"
                                    min={0.0}
                                    max={0.75}
                                    step={0.02}
                                    value={nerfIsoThreshold}
                                    onChange={(e) =>
                                        setNerfIsoThreshold(Number.parseFloat(e.target.value))
                                    }
                                    className="w-full accent-[#38BDF8] cursor-pointer"
                                />
                            </label>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Y-Slice Cutaway</span>
                                    <span className="text-[#38BDF8]">
                                        {(nerfSliceHeight * dims.heightM).toFixed(2)} m
                                    </span>
                                </div>
                                <input
                                    type="range"
                                    min={0.15}
                                    max={1.0}
                                    step={0.02}
                                    value={nerfSliceHeight}
                                    onChange={(e) =>
                                        setNerfSliceHeight(Number.parseFloat(e.target.value))
                                    }
                                    className="w-full accent-[#00FF9D] cursor-pointer"
                                />
                            </label>
                        </>
                    )}

                    {renderMode === 'POINT_CLOUD' && (
                        <>
                            <div className="text-[#00FF9D] font-bold tracking-wider">
                                METRIC POINT CLOUD
                            </div>
                            <label className="flex flex-col gap-1">
                                <div className="flex justify-between text-slate-300">
                                    <span>Point Size</span>
                                    <span className="text-[#38BDF8]">{pointSize.toFixed(1)} px</span>
                                </div>
                                <input
                                    type="range"
                                    min={1.5}
                                    max={8.0}
                                    step={0.25}
                                    value={pointSize}
                                    onChange={(e) => setPointSize(Number.parseFloat(e.target.value))}
                                    className="w-full accent-[#00FF9D] cursor-pointer"
                                />
                            </label>
                            <div className="flex items-center gap-1 pt-0.5">
                                {POINT_COLOR_PILLS.map((pill) => (
                                    <button
                                        key={pill.mode}
                                        type="button"
                                        onClick={() => setPointColorMode(pill.mode)}
                                        className={`flex-1 py-1 rounded font-mono text-[9px] font-bold cursor-pointer border transition-colors ${
                                            pointColorMode === pill.mode
                                                ? 'bg-[#38BDF8] text-slate-950 border-[#38BDF8]'
                                                : 'bg-slate-900 text-slate-300 border-slate-700 hover:border-slate-500'
                                        }`}
                                    >
                                        {pill.label}
                                    </button>
                                ))}
                            </div>
                        </>
                    )}

                    {renderMode === 'PANORAMA_360' && (
                        <div className="space-y-1">
                            <div className="text-[#00FF9D] font-bold tracking-wider">
                                360° EQUIRECTANGULAR DOME
                            </div>
                            <div className="text-slate-400 leading-relaxed">
                                Drag inside sphere to inspect 360° room view · Click neon hotspots to
                                select SLAM anchors.
                            </div>
                        </div>
                    )}
                </div>
                    </div>
                </div>

                {/* Live Telemetry Strip */}
                <div className="pointer-events-auto bg-[#030712]/88 backdrop-blur-md border border-slate-700/80 rounded-xl px-2.5 py-1.5 font-mono text-[10px] text-slate-300 shadow-xl flex flex-wrap items-center gap-x-2.5 gap-y-1 w-full sm:w-auto sm:max-w-[56%] justify-between sm:justify-end">
                <span>
                    PTS{' '}
                    <strong className="text-[#00FF9D]">
                        {(activeRecon?.pointCloud?.count ?? stats?.point_count ?? 0).toLocaleString()}
                    </strong>
                </span>
                <span>
                    3DGS{' '}
                    <strong className="text-[#38BDF8]">
                        {(activeRecon?.splats?.count ?? stats?.splat_count ?? 0).toLocaleString()}
                    </strong>
                </span>
                <span>
                    NeRF <strong className="text-slate-100">{nerfShapeLabel}</strong>
                </span>
                <span>
                    LOOP{' '}
                    <strong className="text-[#00FF9D]">
                        {stats ? `${stats.loop_closure_residual_deg.toFixed(2)}°` : '—'}
                    </strong>
                </span>
                <span>
                    ENV{' '}
                    <strong className="text-[#38BDF8]">
                        {dims.widthM.toFixed(1)}×{dims.depthM.toFixed(1)}×{dims.heightM.toFixed(1)}m
                    </strong>
                </span>
                <span>
                    SYNTH{' '}
                    <strong className="text-slate-100">
                        {stats ? `${Math.round(stats.synthesis_ms)}ms` : '—'}
                    </strong>
                </span>
                </div>
            </div>
        </div>
    );
}
