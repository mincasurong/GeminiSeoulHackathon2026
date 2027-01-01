"use client";

import { useState, useEffect, useCallback } from "react";
import NodeCaptureComponent from "./components/NodeCaptureComponent";
import CommandBarComponent from "./components/CommandBarComponent";
import InteriorMapComponent from "./components/InteriorMapComponent";
import SemanticGraph from "./components/SemanticGraph";
import GraphVisualizerComponent from "./components/GraphVisualizerComponent";
import DigitalTwin from "./components/DigitalTwin";
import BenchmarkEvaluatorPanel from "./components/BenchmarkEvaluatorPanel";
import RobotSettingsModal from "./components/RobotSettingsModal";
import GoogleAuthModal from "./components/GoogleAuthModal";
import AdminConsoleModal from "./components/AdminConsoleModal";
import SaasHeaderBar, { AppStage } from "./components/SaasHeaderBar";
import OpeningScreen from "./components/OpeningScreen";
import AuthScreen from "./components/AuthScreen";
import IntroScreen from "./components/IntroScreen";
import { useSpatialWorkspace, type ViewMode } from "./lib/useSpatialWorkspace";
import type { ExportFormat } from "./lib/api";
import {
  Locale,
  LOCALE_STORAGE_KEY,
  TRANSLATIONS,
  detectPreferredLocale,
} from "./lib/i18n";
import {
  Download,
  Camera,
  Layers,
  MessageSquare,
  Coffee,
  Sparkles,
} from "lucide-react";

type MainWorkspaceTab = "VIEWPORT" | "SCAN" | "CHAT";

const CHAT_EXPORT_FORMATS: readonly ExportFormat[] = [
  "svg",
  "dxf",
  "ply",
  "splat",
  "nerf_grid",
  "ros2",
  "json",
];

export default function Home() {
  const [locale, setLocale] = useState<Locale>("ko");
  const [stage, setStage] = useState<AppStage>("opening");
  const [mainTab, setMainTab] = useState<MainWorkspaceTab>("VIEWPORT");
  const t = TRANSLATIONS[locale];

  const handleChangeLocale = useCallback((nextLocale: Locale) => {
    setLocale(nextLocale);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(LOCALE_STORAGE_KEY, nextLocale);
      } catch {
        // ignore storage errors
      }
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.resolve().then(() => {
      if (cancelled) return;
      const detected = detectPreferredLocale();
      setLocale((prev) => (prev === detected ? prev : detected));
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (typeof document !== "undefined") {
      document.documentElement.lang = locale;
    }
  }, [locale]);

  const {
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
    canShowPaymentWindow,
    recordAppUsage,
    systemLogs,
    setIsBusy,
    addSystemLog,
    handleTierChange,
    handleBillingSuccess,
    handleAnalysisComplete,
    handleSelectFleetNode,
    handleExport,
  } = useSpatialWorkspace("default");

  const viewportTabs: { key: ViewMode; label: string }[] = [
    { key: "MAP", label: t.view2DMap },
    { key: "TWIN", label: t.view3DTwin },
    { key: "GRAPH", label: t.viewGraph },
    { key: "FLEET", label: t.viewFleet },
    { key: "BENCH", label: t.viewBenchmark },
  ];

  if (stage === "opening") {
    return (
      <OpeningScreen
        locale={locale}
        onChangeLocale={handleChangeLocale}
        onTryNow={() => {
          setMainTab("VIEWPORT");
          setStage("main");
        }}
        onStartScan={() => {
          setMainTab("SCAN");
          setStage("main");
        }}
        onNext={() => setStage("auth")}
      />
    );
  }

  return (
    <div className="grid-bg min-h-[100dvh] w-full max-w-full overflow-x-clip flex flex-col text-sm">
      <SaasHeaderBar
        locale={locale}
        onChangeLocale={handleChangeLocale}
        currentStage={stage}
        onChangeStage={setStage}
        selectedEngine={selectedEngine}
        onSelectEngine={setSelectedEngine}
        workspaceInfo={workspaceInfo}
        userProfile={userProfile}
        onOpenAuthModal={handleTriggerGoogleLogin}
        onOpenAdminModal={() => setIsAdminModalOpen(true)}
        onLogout={handleLogout}
        availableNodes={availableNodes}
        activeNodeName={topology?.node_name}
        onSelectNode={handleSelectFleetNode}
        theme={theme}
        onToggleTheme={() => setTheme(theme === "dark" ? "light" : "dark")}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      {stage === "auth" && (
        <AuthScreen
          locale={locale}
          userProfile={userProfile}
          onGoogleLogin={async () => {
            await handleTriggerGoogleLogin();
            setStage("intro");
          }}
          onContinue={() => setStage("intro")}
          onBack={() => setStage("opening")}
        />
      )}

      {stage === "intro" && (
        <IntroScreen
          locale={locale}
          onEnterMain={() => {
            recordAppUsage();
            setStage("main");
          }}
          onBack={() => setStage("auth")}
        />
      )}

      {stage === "main" && (
        <main className="max-w-6xl w-full min-w-0 mx-auto px-3 sm:px-6 py-4 sm:py-6 flex-1 flex flex-col gap-4 sm:gap-5">
          <div className="grid grid-cols-3 gap-1.5 sm:gap-2 p-1.5 bg-slate-900/90 rounded-2xl border-2 border-slate-800 max-w-xl mx-auto w-full">
            <button
              type="button"
              onClick={() => setMainTab("VIEWPORT")}
              className={`py-2 px-2 sm:py-2.5 sm:px-3 rounded-xl font-extrabold text-[11px] sm:text-sm flex items-center justify-center gap-1.5 sm:gap-2 transition-all cursor-pointer truncate ${
                mainTab === "VIEWPORT"
                  ? "bg-amber-400 text-amber-950 shadow-sm"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Layers className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{t.mainTabViewport}</span>
            </button>

            <button
              type="button"
              onClick={() => setMainTab("SCAN")}
              className={`py-2 px-2 sm:py-2.5 sm:px-3 rounded-xl font-extrabold text-[11px] sm:text-sm flex items-center justify-center gap-1.5 sm:gap-2 transition-all cursor-pointer truncate ${
                mainTab === "SCAN"
                  ? "bg-amber-400 text-amber-950 shadow-sm"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Camera className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{t.mainTabScan}</span>
            </button>

            <button
              type="button"
              onClick={() => setMainTab("CHAT")}
              className={`py-2 px-2 sm:py-2.5 sm:px-3 rounded-xl font-extrabold text-[11px] sm:text-sm flex items-center justify-center gap-1.5 sm:gap-2 transition-all cursor-pointer truncate ${
                mainTab === "CHAT"
                  ? "bg-amber-400 text-amber-950 shadow-sm"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 sm:w-4 sm:h-4 shrink-0" aria-hidden="true" />
              <span className="truncate">{t.mainTabChat}</span>
            </button>
          </div>

          {sampleScenes.length > 0 && (mainTab === "VIEWPORT" || mainTab === "SCAN") && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 sm:px-4 py-2.5 rounded-2xl bg-slate-900/75 border border-slate-800 w-full min-w-0">
              <div className="flex items-center gap-1.5 text-xs font-mono text-emerald-300 font-bold">
                <Sparkles className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>1-Click Sample Rooms:</span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
                {sampleScenes.map((scene) => {
                  const isActive = topology?.node_name === scene.name;
                  const isLoading = loadingSceneId === scene.id;
                  return (
                    <button
                      key={scene.id}
                      type="button"
                      disabled={loadingSceneId !== null}
                      onClick={async () => {
                        const loaded = await handleLoadSampleScene(scene.id);
                        if (loaded) {
                          setMainTab("VIEWPORT");
                        }
                      }}
                      title={`${scene.description} (${scene.dimensions})`}
                      className={`px-2.5 py-1.5 rounded-xl text-[11px] sm:text-xs font-bold border transition-all cursor-pointer disabled:opacity-50 ${
                        isActive
                          ? "bg-emerald-400 text-slate-950 border-emerald-300 shadow-sm"
                          : "bg-slate-950 hover:bg-slate-800 text-slate-200 border-slate-700"
                      }`}
                    >
                      {isLoading ? "Loading..." : scene.name}
                      <span
                        className={`ml-1 text-[10px] font-mono hidden sm:inline ${
                          isActive ? "text-slate-900/80" : "text-slate-400"
                        }`}
                      >
                        {scene.dimensions}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {mainTab === "VIEWPORT" && (
            <div className="hud-card rounded-3xl overflow-hidden flex flex-col min-h-[500px] sm:min-h-[540px] relative w-full min-w-0">
              <div className="px-3 sm:px-5 py-3 flex flex-wrap items-center justify-between gap-2.5 border-b border-slate-800 bg-slate-950/80">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className="font-extrabold text-xs sm:text-sm text-white truncate max-w-[200px] sm:max-w-none">
                    {topology?.node_name || "Spatial Blueprint"}
                  </span>
                  {topology?.room_geometry?.approx_dimensions && (
                    <span className="font-mono text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                      {topology.room_geometry.approx_dimensions}
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5 sm:gap-2 w-full sm:w-auto justify-between sm:justify-end">
                  <div className="flex flex-wrap bg-slate-900 border border-slate-800 rounded-xl p-1 gap-1">
                    {viewportTabs.map((tab) => (
                      <button
                        key={tab.key}
                        type="button"
                        onClick={() => {
                          setViewMode(tab.key);
                          recordAppUsage();
                        }}
                        className={`px-2 sm:px-3 py-1 rounded-lg font-bold text-[11px] sm:text-xs transition-all cursor-pointer ${
                          viewMode === tab.key
                            ? "bg-emerald-400 text-slate-950"
                            : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>

                  {topology && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleExport("dxf")}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-xl font-mono font-bold text-xs bg-slate-900 text-sky-300 hover:bg-slate-800 border border-slate-700 cursor-pointer"
                        title="AutoCAD .DXF Download"
                      >
                        <Download className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>.DXF</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleExport("ply")}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-xl font-mono font-bold text-xs bg-slate-900 text-emerald-300 hover:bg-slate-800 border border-slate-700 cursor-pointer"
                        title={t.twinDownloadPly}
                      >
                        <Download className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>.PLY</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => handleExport("splat")}
                        className="flex items-center gap-1 px-2.5 py-1.5 rounded-xl font-mono font-bold text-xs bg-slate-900 text-cyan-300 hover:bg-slate-800 border border-slate-700 cursor-pointer"
                        title={t.twinDownloadSplat}
                      >
                        <Download className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>.SPLAT</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>

              <div className="relative w-full min-h-[580px] sm:min-h-[640px] flex-1 bg-slate-950">
                {topology && viewMode === "MAP" && mapImage && (
                  <InteriorMapComponent
                    mapImage={mapImage}
                    parametricSvg={parametricSvg}
                    locations={locations}
                    topology={topology}
                    sourceImages={sourceImages}
                    selectedObjectId={selectedObjectId}
                    onSelectObject={setSelectedObjectId}
                    theme={theme}
                    robotApiUrl={robotApiUrl}
                    workspaceId={workspaceId}
                    onAddSystemLog={addSystemLog}
                  />
                )}
                {topology && viewMode === "GRAPH" && <SemanticGraph data={topology} />}
                {topology && viewMode === "FLEET" && (
                  <GraphVisualizerComponent
                    workspaceId={workspaceId}
                    activeNodeName={topology.node_name}
                    activeTopology={topology}
                    onNodeSelect={handleSelectFleetNode}
                  />
                )}
                {topology && viewMode === "TWIN" && mapImage && (
                  <DigitalTwin
                    mapImage={mapImage}
                    locations={locations}
                    topology={topology}
                    selectedObjectId={selectedObjectId}
                    onSelectObject={setSelectedObjectId}
                    workspaceId={workspaceId}
                    sourceImages={sourceImages}
                    onExportFormat={handleExport}
                  />
                )}
                {topology && viewMode === "BENCH" && (
                  <BenchmarkEvaluatorPanel
                    topology={topology}
                    locations={locations}
                    workspaceId={workspaceId}
                  />
                )}
              </div>
            </div>
          )}

          {mainTab === "SCAN" && (
            <div className="hud-card rounded-3xl p-4 sm:p-8 max-w-xl mx-auto w-full min-w-0 space-y-4">
              <div className="text-center space-y-1">
                <h2 className="text-lg font-extrabold text-white">
                  {t.scanTitle}
                </h2>
                <p className="text-xs text-slate-400">{t.scanSubtitle}</p>
              </div>

              <NodeCaptureComponent
                onAnalysisComplete={(newTopo, newMap, newLocs, newSvg) => {
                  handleAnalysisComplete(newTopo, newMap, newLocs, newSvg);
                  setMainTab("VIEWPORT");
                }}
                onBusyChange={setIsBusy}
                selectedEngine={selectedEngine}
                workspaceId={workspaceId}
              />
            </div>
          )}

          {mainTab === "CHAT" && (
            <div className="space-y-4">
              <div className="hud-card rounded-3xl overflow-hidden">
                <CommandBarComponent
                  topology={topology}
                  systemLogs={systemLogs}
                  selectedEngine={selectedEngine}
                  workspaceId={workspaceId}
                  onAddSystemLog={addSystemLog}
                  onQueryExecuted={recordAppUsage}
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 p-4 rounded-2xl bg-slate-900/80 border border-slate-800">
                <div className="flex items-center gap-2 text-xs text-slate-300">
                  <Coffee className="w-4 h-4 text-amber-400 shrink-0" aria-hidden="true" />
                  <span>
                    {t.currentPlanLabel}{" "}
                    <strong>
                      {workspaceInfo?.tier && workspaceInfo.tier !== "free"
                        ? workspaceInfo.plan_name
                        : t.communityFreePlanName}
                    </strong>
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {CHAT_EXPORT_FORMATS.map((fmt) => (
                    <button
                      key={fmt}
                      type="button"
                      onClick={() => handleExport(fmt)}
                      className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-mono font-bold uppercase text-emerald-300 border border-slate-700 cursor-pointer"
                    >
                      .{fmt} {t.downloadLabel}
                    </button>
                  ))}
                  {canShowPaymentWindow && (
                    <button
                      type="button"
                      onClick={() => setIsSettingsOpen(true)}
                      className="px-3.5 py-1.5 rounded-xl bg-[#FFDD00] hover:bg-[#f5d200] text-slate-950 text-xs font-black inline-flex items-center gap-1.5 cursor-pointer"
                    >
                      <Coffee className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{t.manageBillingBtn}</span>
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}
        </main>
      )}

      <footer className="py-4 border-t border-slate-800/80 bg-slate-950/90 mt-auto">
        <div className="max-w-5xl mx-auto px-6 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-400 gap-2">
          <span>{t.footerTagline}</span>
          <div className="flex flex-wrap items-center gap-3 font-mono">
            <a
              href="https://mincasurong.github.io"
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-300 hover:text-emerald-400 transition-colors"
            >
              Portfolio
            </a>
            <span className="text-slate-700">&middot;</span>
            <a
              href="https://opic.mincasurong.com"
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-300 hover:text-emerald-400 transition-colors"
            >
              OPIc
            </a>
            <span className="text-slate-700">&middot;</span>
            <a
              href="https://jplt.mincasurong.com"
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-300 hover:text-emerald-400 transition-colors"
            >
              JLPT
            </a>
            <span className="text-slate-700">&middot;</span>
            <a
              href="https://sim.mincasurong.com"
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-300 hover:text-emerald-400 transition-colors"
            >
              Sim
            </a>
            <span className="text-slate-700">&middot;</span>
            <a
              href="https://tamp.mincasurong.com"
              target="_blank"
              rel="noopener noreferrer"
              className="text-slate-300 hover:text-emerald-400 transition-colors"
            >
              TAMP
            </a>
          </div>
        </div>
      </footer>

      <RobotSettingsModal
        isOpen={isSettingsOpen && canShowPaymentWindow}
        onClose={() => setIsSettingsOpen(false)}
        locale={locale}
        apiUrl={robotApiUrl}
        onSave={setRobotApiUrl}
        workspaceInfo={workspaceInfo}
        userProfile={userProfile}
        onSelectTier={handleTierChange}
        onBillingSuccess={handleBillingSuccess}
        onRequestGoogleLogin={handleTriggerGoogleLogin}
      />

      <GoogleAuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
        onSuccess={handleGoogleAuthSuccess}
      />

      {userProfile?.is_admin && (
        <AdminConsoleModal
          isOpen={isAdminModalOpen}
          onClose={() => setIsAdminModalOpen(false)}
          adminEmail={userProfile.email}
          onWorkspaceUpdated={refreshWorkspaceAndGraph}
        />
      )}
    </div>
  );
}
