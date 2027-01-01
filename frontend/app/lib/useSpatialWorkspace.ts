"use client";

import { useState, useEffect, useCallback } from "react";
import {
  SpatialNode,
  ObjectLocation,
  EngineType,
  SubscriptionTier,
  WorkspaceInfo,
  ExportFormat,
  GraphNodeSummary,
  SampleSceneSummary,
  api,
} from "./api";
import {
  UserProfile,
  getSavedUserProfile,
  clearSavedUserProfile,
  triggerGoogleOAuthLogin,
  completeGoogleRedirectIfNeeded,
  refreshBackendSessionFromFirebase,
  PAYMENT_PROMPT_USAGE_THRESHOLD,
  getAppUsageCount,
  incrementAppUsageCount,
  hasAutoShownPaymentModal,
  markAutoShownPaymentModal,
} from "./googleAuth";

export type ViewMode = "MAP" | "TWIN" | "GRAPH" | "FLEET" | "BENCH";
export type { GraphNodeSummary };

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  if (typeof err === "object" && err !== null && "message" in err) {
    const msg = (err as { message?: unknown }).message;
    if (typeof msg === "string" && msg) return msg;
  }
  return fallback;
}

interface WorkspaceSnapshot {
  workspace: WorkspaceInfo | null;
  nodes: GraphNodeSummary[];
  latestNode: GraphNodeSummary | null;
  sourceImages: string[];
  offlineFallback: {
    topology: SpatialNode;
    locations: ObjectLocation[];
  } | null;
}

async function fetchWorkspaceSnapshot(targetWorkspaceId: string): Promise<WorkspaceSnapshot> {
  try {
    const [ws, graph] = await Promise.all([
      api.getWorkspace(targetWorkspaceId),
      api.getGraph(targetWorkspaceId),
    ]);
    const nodes = graph?.nodes ?? [];
    const latestNode = nodes.length > 0 ? nodes[nodes.length - 1] : null;

    let hydratedImages: string[] = [];
    if (latestNode) {
      try {
        const imgRes = await api.getNodeImages(latestNode.id, targetWorkspaceId);
        if (Array.isArray(imgRes?.images)) {
          hydratedImages = imgRes.images;
        }
      } catch {
        hydratedImages = [];
      }
    }

    return {
      workspace: ws && ws.workspace_id ? ws : null,
      nodes,
      latestNode,
      sourceImages: hydratedImages,
      offlineFallback: null,
    };
  } catch {
    try {
      const res = await fetch("/topology.json");
      if (res.ok) {
        const sample: SpatialNode = await res.json();
        const fallbackLocs: ObjectLocation[] = [
          ...(sample.static_anchors || [])
            .filter((a) => Array.isArray(a.bbox) && a.bbox.length === 4)
            .map((a) => ({
              object_id: a.anchor_id,
              ymin: a.bbox![0],
              xmin: a.bbox![1],
              ymax: a.bbox![2],
              xmax: a.bbox![3],
            })),
          ...(sample.dynamic_objects || [])
            .filter((d) => Array.isArray(d.bbox) && d.bbox.length === 4)
            .map((d) => ({
              object_id: d.object_id,
              ymin: d.bbox![0],
              xmin: d.bbox![1],
              ymax: d.bbox![2],
              xmax: d.bbox![3],
            })),
        ];
        return {
          workspace: null,
          nodes: [],
          latestNode: null,
          sourceImages: [],
          offlineFallback: {
            topology: sample,
            locations: fallbackLocs,
          },
        };
      }
    } catch (offlineErr) {
      void offlineErr;
    }

    return {
      workspace: null,
      nodes: [],
      latestNode: null,
      sourceImages: [],
      offlineFallback: null,
    };
  }
}

export function useSpatialWorkspace(initialWorkspaceId = "default") {
  const [topology, setTopology] = useState<SpatialNode | null>(null);
  const [mapImage, setMapImage] = useState<string | null>(null);
  const [parametricSvg, setParametricSvg] = useState<string | null>(null);
  const [locations, setLocations] = useState<ObjectLocation[]>([]);
  const [sourceImages, setSourceImages] = useState<string[]>([]);
  const [availableNodes, setAvailableNodes] = useState<GraphNodeSummary[]>([]);
  const [sampleScenes, setSampleScenes] = useState<SampleSceneSummary[]>([]);
  const [loadingSceneId, setLoadingSceneId] = useState<string | null>(null);
  const [selectedObjectId, setSelectedObjectId] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<ViewMode>("MAP");
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [fontSize, setFontSize] = useState<"S" | "M" | "L">("M");
  const [selectedEngine, setSelectedEngine] = useState<EngineType>("gemini-flash");
  const [workspaceId, setWorkspaceId] = useState<string>(initialWorkspaceId);
  const [workspaceInfo, setWorkspaceInfo] = useState<WorkspaceInfo | null>(null);
  const [userProfile, setUserProfile] = useState<UserProfile | null>(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [isAdminModalOpen, setIsAdminModalOpen] = useState(false);
  const [robotApiUrl, setRobotApiUrl] = useState("http://localhost:8080/nav2/follow_waypoints");
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [appUsageCount, setAppUsageCount] = useState<number>(0);
  const [systemLogs, setSystemLogs] = useState<string[]>([]);
  const [isBusy, setIsBusy] = useState(false);

  const addSystemLog = useCallback((msg: string) => {
    setSystemLogs((prev) => [...prev, msg]);
  }, []);

  const applySnapshot = useCallback((snapshot: WorkspaceSnapshot) => {
    if (snapshot.workspace) {
      setWorkspaceInfo(snapshot.workspace);
    }
    if (snapshot.nodes.length > 0 && snapshot.latestNode) {
      setAvailableNodes(snapshot.nodes);
      const latest = snapshot.latestNode;
      setTopology((prev) => prev || latest.vla || null);
      setMapImage((prev) => prev || latest.map_image || "/default_blueprint.png");
      setParametricSvg((prev) => prev || latest.parametric_svg || null);
      setLocations((prev) => (prev.length > 0 ? prev : latest.locations || []));
      if (snapshot.sourceImages.length > 0) {
        setSourceImages((prev) => (prev.length > 0 ? prev : snapshot.sourceImages));
      }
      return;
    }
    if (snapshot.offlineFallback) {
      const { topology: sample, locations: fallbackLocs } = snapshot.offlineFallback;
      setTopology((prev) => prev || sample);
      setMapImage((prev) => prev || "/default_blueprint.png");
      if (fallbackLocs.length > 0) {
        setLocations((prev) => (prev.length > 0 ? prev : fallbackLocs));
      }
    }
  }, []);

  const canShowPaymentWindow = true;

  const recordAppUsage = useCallback(() => {
    const nextCount = incrementAppUsageCount();
    setAppUsageCount(nextCount);
    if (nextCount >= PAYMENT_PROMPT_USAGE_THRESHOLD && !hasAutoShownPaymentModal()) {
      markAutoShownPaymentModal();
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const applyProfile = (profile: UserProfile) => {
      setUserProfile(profile);
      if (profile.workspace_id) {
        setWorkspaceId(profile.workspace_id);
      }
      if (profile.is_admin) {
        setSelectedEngine("gemini-pro");
      }
    };
    const hydrateSession = async () => {
      if (typeof window === "undefined") return;
      setAppUsageCount(getAppUsageCount());
      const saved = getSavedUserProfile();
      if (saved) {
        applyProfile(saved);
      }
      const redirectProfile = await completeGoogleRedirectIfNeeded();
      if (cancelled) return;
      if (redirectProfile) {
        applyProfile(redirectProfile);
        return;
      }
      const refreshedProfile = await refreshBackendSessionFromFirebase();
      if (cancelled) return;
      if (refreshedProfile) {
        applyProfile(refreshedProfile);
      }
    };
    void hydrateSession();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const refreshWorkspaceAndGraph = useCallback(async () => {
    const snapshot = await fetchWorkspaceSnapshot(workspaceId);
    applySnapshot(snapshot);
  }, [workspaceId, applySnapshot]);

  useEffect(() => {
    let cancelled = false;
    const hydrate = async () => {
      const snapshot = await fetchWorkspaceSnapshot(workspaceId);
      if (cancelled) return;
      applySnapshot(snapshot);
      try {
        const scenesRes = await api.getSampleScenes();
        if (!cancelled && Array.isArray(scenesRes.scenes)) {
          setSampleScenes(scenesRes.scenes);
        }
      } catch {
        // ignore if offline
      }
    };
    void hydrate();
    return () => {
      cancelled = true;
    };
  }, [workspaceId, applySnapshot]);

  const handleGoogleAuthSuccess = useCallback(
    (profile: UserProfile) => {
      // Never show the payment ("결제") window right after Google login
      setIsSettingsOpen(false);
      setUserProfile(profile);
      if (profile.workspace_id) {
        setWorkspaceId(profile.workspace_id);
      }
      if (profile.is_admin) {
        setSelectedEngine("gemini-pro");
      } else {
        setSelectedEngine("gemini-flash");
      }
      addSystemLog(
        `[AUTH] Signed in via Google OAuth as ${profile.name} (${profile.email})${
          profile.is_admin ? " [ADMIN]" : ""
        }`
      );
    },
    [addSystemLog]
  );

  const handleTriggerGoogleLogin = useCallback(() => {
    triggerGoogleOAuthLogin(
      (profile) => {
        handleGoogleAuthSuccess(profile);
      },
      () => {
        setIsAuthModalOpen(true);
      }
    );
  }, [handleGoogleAuthSuccess]);

  const handleLogout = useCallback(() => {
    clearSavedUserProfile();
    setUserProfile(null);
    setIsAdminModalOpen(false);
    setWorkspaceId("default");
    setSelectedEngine("gemini-flash");
    addSystemLog("[AUTH] Signed out of Google account; reverted to default free workspace.");
  }, [addSystemLog]);

  const handleTierChange = async (newTier: SubscriptionTier) => {
    try {
      const updated = await api.setWorkspaceTier(
        newTier,
        workspaceId,
        userProfile?.email
      );
      setWorkspaceInfo(updated);
      if (newTier === "free" && !userProfile?.is_admin && selectedEngine === "gemini-pro") {
        setSelectedEngine("gemini-flash");
      } else if (newTier !== "free") {
        setSelectedEngine("gemini-pro");
      }
      addSystemLog(`[SAAS] Switched workspace '${workspaceId}' to ${updated.plan_name}`);
    } catch (err: unknown) {
      addSystemLog(
        `[BILLING] ${getErrorMessage(err, "Subscription checkout required to upgrade plan.")}`
      );
    }
  };

  const handleBillingSuccess = useCallback(
    (updatedWorkspace: WorkspaceInfo, orderId: string) => {
      setWorkspaceInfo(updatedWorkspace);
      if (updatedWorkspace.tier === "free" && !userProfile?.is_admin) {
        setSelectedEngine("gemini-flash");
        addSystemLog(
          `[BILLING] Subscription canceled (${orderId}) — reverted to ${updatedWorkspace.plan_name}`
        );
      } else {
        setSelectedEngine("gemini-pro");
        addSystemLog(
          `[BILLING] Subscription payment completed (${orderId}) — unlocked ${updatedWorkspace.plan_name}`
        );
      }
    },
    [addSystemLog, userProfile?.is_admin]
  );

  const handleAnalysisComplete = async (
    newTopology: SpatialNode,
    newMapImage: string,
    newLocations: ObjectLocation[],
    newParametricSvg?: string
  ) => {
    setTopology(newTopology);
    setMapImage(newMapImage);
    setParametricSvg(newParametricSvg || newMapImage);
    setLocations(newLocations);
    recordAppUsage();
    addSystemLog(
      `[VLA] Synthesized room node '${newTopology.node_name}' with ${newLocations.length} grounded objects.`
    );
    try {
      const [imgData, wsData, graphData] = await Promise.all([
        api.getNodeImages(newTopology.node_name, workspaceId),
        api.getWorkspace(workspaceId),
        api.getGraph(workspaceId),
      ]);
      setSourceImages(imgData.images || []);
      if (wsData?.workspace_id) setWorkspaceInfo(wsData);
      if (graphData?.nodes) setAvailableNodes(graphData.nodes);
    } catch (err: unknown) {
      console.error("Failed to fetch post-analysis metadata:", err);
    }
  };

  const handleSelectFleetNode = async (
    nodeId: string,
    nodeDataObj: Partial<GraphNodeSummary>
  ) => {
    const vla = nodeDataObj?.vla;
    if (vla) {
      setTopology(vla);
      if (nodeDataObj.map_image) setMapImage(nodeDataObj.map_image);
      if (nodeDataObj.parametric_svg) setParametricSvg(nodeDataObj.parametric_svg);
      if (nodeDataObj.locations) setLocations(nodeDataObj.locations);
      setSelectedObjectId(null);
      addSystemLog(`[FLEET] Switched active room node to '${nodeId}'`);
      try {
        const imgData = await api.getNodeImages(nodeId, workspaceId);
        setSourceImages(imgData.images || []);
      } catch {
        setSourceImages([]);
      }
    }
  };

  const handleLoadSampleScene = async (sceneId: string) => {
    setLoadingSceneId(sceneId);
    try {
      const loaded = await api.loadSampleScene(sceneId, workspaceId);
      setTopology(loaded.topology);
      setMapImage(loaded.map_image);
      setParametricSvg(loaded.parametric_svg);
      setLocations(loaded.locations);
      setSourceImages([]);
      setSelectedObjectId(null);
      addSystemLog(
        `[SHOWCASE] Loaded 1-click preset '${loaded.node_name}' (${sceneId}) — 0 photos required.`
      );
      try {
        const graphData = await api.getGraph(workspaceId);
        setAvailableNodes(graphData.nodes || []);
      } catch {
        // ignore transient refresh failure
      }
      return loaded;
    } catch (err: unknown) {
      addSystemLog(
        `[ERROR] Failed to load sample scene '${sceneId}': ${getErrorMessage(err, "unknown error")}`
      );
      return null;
    } finally {
      setLoadingSceneId(null);
    }
  };

  const handleExport = (format: ExportFormat) => {
    if (!topology) return;
    recordAppUsage();
    if (format === "json") {
      const json = JSON.stringify({ topology, locations }, null, 2);
      const blob = new Blob([json], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.setAttribute(
        "download",
        `topology_${topology.node_name.replace(/[^a-zA-Z0-9]/g, "_")}.json`
      );
      a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      return;
    }
    const url = api.getExportUrl(topology.node_name, format, workspaceId);
    addSystemLog(
      `[EXPORT] Downloading ${format.toUpperCase()} artifact for '${topology.node_name}'`
    );
    window.open(url, "_blank");
  };

  return {
    topology,
    mapImage,
    parametricSvg,
    locations,
    sourceImages,
    availableNodes,
    sampleScenes,
    loadingSceneId,
    handleLoadSampleScene,
    selectedObjectId,
    setSelectedObjectId,
    viewMode,
    setViewMode,
    theme,
    setTheme,
    fontSize,
    setFontSize,
    selectedEngine,
    setSelectedEngine,
    workspaceId,
    workspaceInfo,
    userProfile,
    isAuthModalOpen,
    setIsAuthModalOpen,
    isAdminModalOpen,
    setIsAdminModalOpen,
    handleTriggerGoogleLogin,
    handleGoogleAuthSuccess,
    handleLogout,
    refreshWorkspaceAndGraph,
    robotApiUrl,
    setRobotApiUrl,
    isSettingsOpen,
    setIsSettingsOpen,
    appUsageCount,
    canShowPaymentWindow,
    recordAppUsage,
    systemLogs,
    isBusy,
    setIsBusy,
    addSystemLog,
    handleTierChange,
    handleBillingSuccess,
    handleAnalysisComplete,
    handleSelectFleetNode,
    handleExport,
    handleExportArtifact: handleExport,
  };
}
