export type Locale = "en" | "ko" | "ja" | "zh" | "es";

export const LOCALE_OPTIONS: { code: Locale; label: string; native: string }[] = [
  { code: "ko", label: "KO", native: "한국어" },
  { code: "en", label: "EN", native: "English" },
  { code: "ja", label: "JA", native: "日本語" },
  { code: "zh", label: "ZH", native: "中文" },
  { code: "es", label: "ES", native: "Español" },
];

export const LOCALE_STORAGE_KEY = "spatial_os_locale_v1";

export function detectPreferredLocale(): Locale {
  if (typeof window === "undefined") return "ko";
  try {
    const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    if (saved === "ko" || saved === "en" || saved === "ja" || saved === "zh" || saved === "es") {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  const langs = Array.isArray(navigator.languages) && navigator.languages.length > 0
    ? navigator.languages
    : [navigator.language || "ko"];
  for (const raw of langs) {
    const code = raw.toLowerCase().split("-")[0];
    if (code === "ko" || code === "en" || code === "ja" || code === "zh" || code === "es") {
      return code;
    }
  }
  return "ko";
}

export interface TranslationStrings {
  openingBadge: string;
  openingTitle: string;
  openingSubtitle: string;
  openingInstantHint: string;
  openingPreviewCaption: string;
  openingCta: string;
  openingUploadCta: string;
  openingAccountGuide: string;
  stageOpening: string;
  stageAuth: string;
  stageIntro: string;
  stageMain: string;
  authStepBadge: string;
  authTitle: string;
  authSubtitle: string;
  authContinueAccount: string;
  authGoogleSignIn: string;
  authSigningIn: string;
  authContinueFreeGuest: string;
  authFooterNote: string;
  introStepBadge: string;
  introTitle: string;
  introSubtitle: string;
  introStep1Title: string;
  introStep1Desc: string;
  introStep2Title: string;
  introStep2Desc: string;
  introStep3Title: string;
  introStep3Desc: string;
  introEnterMain: string;
  introShowcaseLink: string;
  headerFreeMode: string;
  headerGoogleLogin: string;
  headerLogoutTitle: string;
  mainTabViewport: string;
  mainTabScan: string;
  mainTabChat: string;
  view2DMap: string;
  view3DTwin: string;
  viewGraph: string;
  viewFleet: string;
  viewBenchmark: string;
  scanTitle: string;
  scanSubtitle: string;
  currentPlanLabel: string;
  communityFreePlanName: string;
  downloadLabel: string;
  manageBillingBtn: string;
  supportButtonLabel: string;
  footerTagline: string;
  twinModeHybrid: string;
  twinModeSplats: string;
  twinModeNerf: string;
  twinModePointCloud: string;
  twinModePanorama: string;
  twinFrustumsLabel: string;
  twinMeasureLabel: string;
  twinDownloadPly: string;
  twinDownloadSplat: string;
  twinDownloadNerf: string;
  twinStep4Label: string;
}

export const TRANSLATIONS: Record<Locale, TranslationStrings> = {
  en: {
    openingBadge: "1st Place Spatial Intelligence AI",
    openingTitle: "GeminiSpace · SPATIAL_OS",
    openingSubtitle:
      "Upload 8 smartphone room photos to automatically create an interactive 3D space you can rotate, a 2D floor plan, and robot navigation paths.",
    openingInstantHint: "No sign-in required · Start with a ready-made lobby sample or your own photos",
    openingPreviewCaption:
      "Clicking Try opens the pre-loaded Building Lobby 2D blueprint, 3D viewer, and AI Q&A studio immediately.",
    openingCta: "Try 3D Studio Free Now",
    openingUploadCta: "Upload 8 Room Photos Directly",
    openingAccountGuide: "Google Sign-In & Quick Guide",
    stageOpening: "1. Opening",
    stageAuth: "2. Sign In",
    stageIntro: "3. Guide",
    stageMain: "4. Studio",
    authStepBadge: "STEP 1 / 2 · ACCOUNT",
    authTitle: "Start with Google Account",
    authSubtitle:
      "Sign in with your Google Account to automatically save your spatial blueprints and workspace records to Google Cloud DB.",
    authContinueAccount: "Continue with this Account",
    authGoogleSignIn: "Sign in with Google",
    authSigningIn: "Connecting to Google OAuth...",
    authContinueFreeGuest: "Continue in Free Mode without Sign-In",
    authFooterNote: "Individual users start safely in Free mode by default",
    introStepBadge: "STEP 2 / 2 · QUICK GUIDE",
    introTitle: "Spatial Intelligence in 3 Simple Steps",
    introSubtitle:
      "Designed for effortless spatial mapping without complex menus.",
    introStep1Title: "1. Explore Sample Space or Upload 8 Photos",
    introStep1Desc:
      "Inspect the pre-loaded lobby blueprint right away, or upload 8 clockwise photos (N → NW) taken from a room center.",
    introStep2Title: "2. Switch 2D Map · 3D Twin · SLAM Graph Instantly",
    introStep2Desc:
      "Use the top view switcher to inspect the 2D orthographic blueprint, 3D voxel twin, and spatial relation mesh.",
    introStep3Title: "3. Ask Spatial AI & Export CAD / ROS2 Paths",
    introStep3Desc:
      "Ask natural-language questions about the room and download AutoCAD (.DXF), .SVG blueprints, and ROS2 waypoints.",
    introEnterMain: "Enter Main Studio",
    introShowcaseLink: "Explore Interactive Showcase Demo (/scholar)",
    headerFreeMode: "Free Mode",
    headerGoogleLogin: "Google Sign-In",
    headerLogoutTitle: "Sign out of Google Account",
    mainTabViewport: "2D Map & 3D Twin",
    mainTabScan: "Scan New Room (8 Photos)",
    mainTabChat: "AI Q&A & Route",
    view2DMap: "2D Map",
    view3DTwin: "3D Twin",
    viewGraph: "SLAM Graph",
    viewFleet: "Multi-Room",
    viewBenchmark: "Benchmark",
    scanTitle: "360° 8-Sector Room Photo Upload",
    scanSubtitle:
      "Select 8 photos captured clockwise (N → NW) from the center of a room to synthesize its 2D blueprint and 3D twin.",
    currentPlanLabel: "Current Plan:",
    communityFreePlanName: "100% Free · Community Supported",
    downloadLabel: "Download",
    manageBillingBtn: "Buy Me a Coffee",
    supportButtonLabel: "Buy Me a Coffee",
    footerTagline: "SPATIAL_OS Studio · 2D CAD & 3D Digital Twin",
    twinModeHybrid: "Hybrid Twin",
    twinModeSplats: "3DGS Splats",
    twinModeNerf: "NeRF Volume",
    twinModePointCloud: "Point Cloud",
    twinModePanorama: "360° Dome",
    twinFrustumsLabel: "SLAM Frustums",
    twinMeasureLabel: "Laser Measure",
    twinDownloadPly: "Download .PLY",
    twinDownloadSplat: "Download .SPLAT",
    twinDownloadNerf: "Download NeRF Grid",
    twinStep4Label: "4. 3DGS, NeRF & 360° Spatial Twin Synthesis",
  },
  ko: {
    openingBadge: "1st Place 공간 지능 AI",
    openingTitle: "GeminiSpace 스튜디오",
    openingSubtitle:
      "스마트폰으로 찍은 방 사진 8장만 올리면, 실제 방처럼 돌려 보는 3D 공간 모델과 2D 평면도·로봇 이동 경로를 자동으로 만들어 드립니다.",
    openingInstantHint: "로그인 없이 바로 무료 체험 · 준비된 샘플 공간 또는 내 방 사진으로 시작",
    openingPreviewCaption:
      "체험 버튼을 누르면 미리 준비된 건물 로비 샘플의 2D 평면도 · 3D 공간 뷰어 · AI 질문 화면이 바로 열립니다.",
    openingCta: "로그인 없이 3D 스튜디오 바로 체험하기",
    openingUploadCta: "내 방 사진 8장 바로 업로드하기",
    openingAccountGuide: "Google 로그인 · 이용 안내 보기",
    stageOpening: "1. 오프닝",
    stageAuth: "2. 로그인",
    stageIntro: "3. 안내",
    stageMain: "4. 메인",
    authStepBadge: "STEP 1 / 2 · 계정 연결",
    authTitle: "Google 계정으로 시작하기",
    authSubtitle:
      "Google 계정으로 로그인하면 생성한 공간 도면과 워크스페이스 기록이 Google Cloud DB에 자동 저장됩니다.",
    authContinueAccount: "이 계정으로 계속하기",
    authGoogleSignIn: "Google 계정으로 로그인",
    authSigningIn: "Google 인증 연결 중...",
    authContinueFreeGuest: "로그인 없이 무료 모드로 둘러보기",
    authFooterNote: "개인 사용자는 기본 무료(Free) 모드로 안전하게 시작됩니다",
    introStepBadge: "STEP 2 / 2 · 이용 안내",
    introTitle: "3단계로 끝내는 공간 지능 스튜디오",
    introSubtitle: "복잡한 메뉴 없이 누구나 직관적으로 사용할 수 있도록 구성했습니다.",
    introStep1Title: "1. 기본 샘플 공간 체험 또는 8방향 사진 업로드",
    introStep1Desc:
      "준비된 로비 샘플 도면을 바로 둘러보거나, 방 중앙에서 찍은 8장의 사진을 업로드해 새 공간을 생성합니다.",
    introStep2Title: "2. 2D 평면도 · 3D 디지털 트윈 · SLAM 그래프 전환",
    introStep2Desc:
      "상단 탭 버튼 하나로 2D 직교 도면, 3D 복셀 공간, 객체 관계도를 한눈에 확인하고 클릭해 탐색합니다.",
    introStep3Title: "3. AI 공간 채팅 & CAD / ROS2 경로 내보내기",
    introStep3Desc:
      "AI에게 공간 구조나 경로를 질문하고 AutoCAD(.DXF), .SVG 도면, ROS2 로봇 좌표를 즉시 다운로드합니다.",
    introEnterMain: "메인 스튜디오로 입장하기",
    introShowcaseLink: "인터랙티브 쇼케이스 데모 (/scholar) 먼저 보기",
    headerFreeMode: "Free 모드",
    headerGoogleLogin: "Google 로그인",
    headerLogoutTitle: "Google 계정 로그아웃",
    mainTabViewport: "공간 도면 & 3D",
    mainTabScan: "새 방 스캔 (8장)",
    mainTabChat: "AI 질문 & 경로",
    view2DMap: "2D 도면",
    view3DTwin: "3D 트윈",
    viewGraph: "관계도",
    viewFleet: "멀티룸",
    viewBenchmark: "벤치마크",
    scanTitle: "360° 8방향 방 사진 업로드",
    scanSubtitle:
      "방 중앙에서 시계방향(N → NW)으로 촬영한 8장의 사진을 선택하면 자동으로 2D 도면과 3D 트윈이 생성됩니다.",
    currentPlanLabel: "이용 안내:",
    communityFreePlanName: "100% 무료 · 커뮤니티 후원 운영",
    downloadLabel: "다운로드",
    manageBillingBtn: "커피 한 잔 후원",
    supportButtonLabel: "커피 한 잔 후원",
    footerTagline: "SPATIAL_OS Studio · 2D CAD & 3D Digital Twin",
    twinModeHybrid: "하이브리드 트윈",
    twinModeSplats: "3DGS 스플랫",
    twinModeNerf: "NeRF 볼륨",
    twinModePointCloud: "포인트 클라우드",
    twinModePanorama: "360° 파노라마",
    twinFrustumsLabel: "SLAM 카메라 프러스텀",
    twinMeasureLabel: "레이저 거리 측정",
    twinDownloadPly: ".PLY 다운로드",
    twinDownloadSplat: ".SPLAT 다운로드",
    twinDownloadNerf: "NeRF 그리드 다운로드",
    twinStep4Label: "4. 3DGS, NeRF & 360° 공간 트윈 합성",
  },
  ja: {
    openingBadge: "第1位 空間知能 AI",
    openingTitle: "GeminiSpace スタジオ",
    openingSubtitle:
      "スマホで撮った室内写真8枚を上げるだけで、自由に回転して見られる3D空間モデル・2D平面図・ロボット移動経路を自動作成します。",
    openingInstantHint: "ログイン不要ですぐ無料体験 · サンプル空間または自分の写真で開始",
    openingPreviewCaption:
      "体験ボタンを押すと、用意されたロビー空間の2D平面図・3Dビューア・AI質問画面がすぐ開きます。",
    openingCta: "ログインなしで3Dスタジオをすぐ体験",
    openingUploadCta: "室内写真8枚を直接アップロード",
    openingAccountGuide: "Googleログイン・ご利用ガイド",
    stageOpening: "1. オープニング",
    stageAuth: "2. ログイン",
    stageIntro: "3. ガイド",
    stageMain: "4. スタジオ",
    authStepBadge: "STEP 1 / 2 · アカウント連携",
    authTitle: "Googleアカウントで開始",
    authSubtitle:
      "Googleアカウントでログインすると、生成した空間図面やワークスペース履歴がGoogle Cloud DBに自動保存されます。",
    authContinueAccount: "このアカウントで続行",
    authGoogleSignIn: "Googleアカウントでログイン",
    authSigningIn: "Google認証に接続中...",
    authContinueFreeGuest: "ログインせずに無料モードで体験",
    authFooterNote: "個人ユーザーはデフォルトで安全な無料(Free)モードから開始します",
    introStepBadge: "STEP 2 / 2 · ご利用ガイド",
    introTitle: "3ステップで使える空間知能スタジオ",
    introSubtitle: "複雑な設定なしで直感的に操作できるように設計されています。",
    introStep1Title: "1. サンプル空間の体験または8方向の写真アップロード",
    introStep1Desc:
      "用意されたロビー図面をすぐ確認するか、部屋の中央から撮影した8枚の写真をアップロードします。",
    introStep2Title: "2. 2D平面図・3Dツイン・SLAMグラフをワンクリック切替",
    introStep2Desc:
      "上部タブから2D正投影図、3Dボクセル空間、オブジェクト関係グラフを瞬時に切り替えます。",
    introStep3Title: "3. AI空間チャット＆CAD / ROS2経路エクスポート",
    introStep3Desc:
      "AIに空間構造や経路を質問し、AutoCAD(.DXF)、.SVG図面、ROS2座標を即座にダウンロードできます。",
    introEnterMain: "メインスタジオに入る",
    introShowcaseLink: "インタラクティブデモ (/scholar) を見る",
    headerFreeMode: "Free モード",
    headerGoogleLogin: "Google ログイン",
    headerLogoutTitle: "Googleアカウントからログアウト",
    mainTabViewport: "2D図面 & 3Dツイン",
    mainTabScan: "新規スキャン (8枚)",
    mainTabChat: "AI質問 & 経路",
    view2DMap: "2D図面",
    view3DTwin: "3Dツイン",
    viewGraph: "関係グラフ",
    viewFleet: "マルチルーム",
    viewBenchmark: "ベンチマーク",
    scanTitle: "360° 8方向 室内写真アップロード",
    scanSubtitle:
      "部屋の中央から時計回り(N → NW)に撮影した8枚の写真を選択すると、自動的に2D図面と3Dツインが生成されます。",
    currentPlanLabel: "ご利用プラン:",
    communityFreePlanName: "100%無料・コミュニティ支援",
    downloadLabel: "ダウンロード",
    manageBillingBtn: "コーヒー1杯で応援",
    supportButtonLabel: "コーヒー1杯で応援",
    footerTagline: "SPATIAL_OS Studio · 2D CAD & 3D Digital Twin",
    twinModeHybrid: "ハイブリッドツイン",
    twinModeSplats: "3DGS スプラット",
    twinModeNerf: "NeRF ボリューム",
    twinModePointCloud: "点群 (Point Cloud)",
    twinModePanorama: "360° パノラマ",
    twinFrustumsLabel: "SLAM 視錐台",
    twinMeasureLabel: "レーザー計測",
    twinDownloadPly: ".PLY ダウンロード",
    twinDownloadSplat: ".SPLAT ダウンロード",
    twinDownloadNerf: "NeRF グリッド出力",
    twinStep4Label: "4. 3DGS・NeRF・360°空間ツイン合成",
  },
  zh: {
    openingBadge: "第一名 空间智能 AI",
    openingTitle: "GeminiSpace 工作室",
    openingSubtitle:
      "只需上传8张手机拍摄的房间照片，即可自动生成可自由旋转查看的3D空间模型、2D平面图与机器人路线。",
    openingInstantHint: "无需登录即可免费体验 · 立即浏览样板空间或上传自己的照片",
    openingPreviewCaption:
      "点击体验按钮将直接打开预设大厅样板的 2D 平面图、3D 空间视图与 AI 问答工作台。",
    openingCta: "免登录立即体验 3D 工作室",
    openingUploadCta: "直接上传 8 张房间照片",
    openingAccountGuide: "Google 登录与使用指南",
    stageOpening: "1. 欢迎页",
    stageAuth: "2. 登录",
    stageIntro: "3. 指南",
    stageMain: "4. 工作室",
    authStepBadge: "STEP 1 / 2 · 账号连接",
    authTitle: "使用 Google 账号开始",
    authSubtitle:
      "登录 Google 账号后，您生成的空间蓝图与工作区记录将自动保存在 Google Cloud 数据库中。",
    authContinueAccount: "使用此账号继续",
    authGoogleSignIn: "使用 Google 账号登录",
    authSigningIn: "正在连接 Google 认证...",
    authContinueFreeGuest: "免登录以免费模式体验",
    authFooterNote: "个人用户默认以安全的免费 (Free) 模式启动",
    introStepBadge: "STEP 2 / 2 · 使用指南",
    introTitle: "3步掌握空间智能工作室",
    introSubtitle: "无需复杂配置，核心功能一目了然。",
    introStep1Title: "1. 体验默认样板空间或上传8方向照片",
    introStep1Desc:
      "立即浏览预设大厅平面图，或上传从房间中心顺时针拍摄的8张照片（N → NW）。",
    introStep2Title: "2. 一键切换 2D平面图 · 3D孪生 · SLAM关系图",
    introStep2Desc:
      "通过顶部按钮即可在2D正交蓝图、3D体素孪生与空间拓扑关系图之间自由切换。",
    introStep3Title: "3. AI空间问答与 CAD / ROS2 路径导出",
    introStep3Desc:
      "向 AI 询问空间布局或导航路线，一键下载 AutoCAD(.DXF)、.SVG 图纸与 ROS2 航点。",
    introEnterMain: "进入主工作室",
    introShowcaseLink: "查看交互式演示实验室 (/scholar)",
    headerFreeMode: "Free 免费版",
    headerGoogleLogin: "Google 登录",
    headerLogoutTitle: "退出 Google 账号",
    mainTabViewport: "2D蓝图 & 3D孪生",
    mainTabScan: "扫描新房间 (8张)",
    mainTabChat: "AI问答 & 路径",
    view2DMap: "2D蓝图",
    view3DTwin: "3D孪生",
    viewGraph: "拓扑图",
    viewFleet: "多房间",
    viewBenchmark: "基准评测",
    scanTitle: "360° 8方向室内照片上传",
    scanSubtitle:
      "选择从房间中心顺时针（N → NW）拍摄的8张照片，系统将自动合成2D平面图与3D数字孪生。",
    currentPlanLabel: "当前模式:",
    communityFreePlanName: "100% 免费 · 社区赞助支持",
    downloadLabel: "下载",
    manageBillingBtn: "请喝一杯咖啡",
    supportButtonLabel: "请喝一杯咖啡",
    footerTagline: "SPATIAL_OS Studio · 2D CAD & 3D Digital Twin",
    twinModeHybrid: "混合数字孪生",
    twinModeSplats: "3DGS 高斯泼溅",
    twinModeNerf: "NeRF 神经辐射场",
    twinModePointCloud: "三维点云",
    twinModePanorama: "360° 全景穹顶",
    twinFrustumsLabel: "SLAM 相机视锥",
    twinMeasureLabel: "激光测距",
    twinDownloadPly: "下载 .PLY",
    twinDownloadSplat: "下载 .SPLAT",
    twinDownloadNerf: "下载 NeRF 网格",
    twinStep4Label: "4. 3DGS、NeRF 与 360° 空间孪生合成",
  },
  es: {
    openingBadge: "1er Lugar IA de Inteligencia Espacial",
    openingTitle: "GeminiSpace Studio",
    openingSubtitle:
      "Sube 8 fotos de tu habitación tomadas con el móvil para crear al instante un espacio 3D interactivo, plano 2D y rutas para robots.",
    openingInstantHint: "Gratis sin registro · Empieza con la sala de muestra o tus propias fotos",
    openingPreviewCaption:
      "Al pulsar Probar se abrirá directamente el plano 2D, visor 3D y chat IA del vestíbulo de muestra.",
    openingCta: "Probar Estudio 3D Gratis Ahora",
    openingUploadCta: "Subir 8 Fotos de Sala Directamente",
    openingAccountGuide: "Acceso Google y Guía Rápida",
    stageOpening: "1. Inicio",
    stageAuth: "2. Acceso",
    stageIntro: "3. Guía",
    stageMain: "4. Estudio",
    authStepBadge: "PASO 1 / 2 · CUENTA",
    authTitle: "Comenzar con Google",
    authSubtitle:
      "Inicia sesión con tu cuenta de Google para guardar automáticamente tus planos y espacios en Google Cloud DB.",
    authContinueAccount: "Continuar con esta cuenta",
    authGoogleSignIn: "Iniciar sesión con Google",
    authSigningIn: "Conectando con Google OAuth...",
    authContinueFreeGuest: "Continuar en Modo Gratis sin iniciar sesión",
    authFooterNote: "Los usuarios individuales comienzan en Modo Gratis por defecto",
    introStepBadge: "PASO 2 / 2 · GUÍA RÁPIDA",
    introTitle: "Inteligencia Espacial en 3 Simples Pasos",
    introSubtitle: "Diseñado de forma intuitiva y sin menús complicados.",
    introStep1Title: "1. Explora el espacio de muestra o sube 8 fotos",
    introStep1Desc:
      "Revisa el plano del vestíbulo preinstalado o sube 8 fotos tomadas en sentido horario (N → NO) desde el centro.",
    introStep2Title: "2. Cambia entre Plano 2D · Gemelo 3D · Grafo SLAM",
    introStep2Desc:
      "Alterna al instante entre el plano ortográfico 2D, el gemelo de vóxeles 3D y el grafo relacional.",
    introStep3Title: "3. Chat Espacial IA y Exportación CAD / ROS2",
    introStep3Desc:
      "Haz preguntas sobre el espacio y descarga planos AutoCAD (.DXF), .SVG y coordenadas ROS2.",
    introEnterMain: "Entrar al Estudio Principal",
    introShowcaseLink: "Ver Demostración Interactiva (/scholar)",
    headerFreeMode: "Modo Gratis",
    headerGoogleLogin: "Acceso Google",
    headerLogoutTitle: "Cerrar sesión de Google",
    mainTabViewport: "Plano 2D y 3D",
    mainTabScan: "Escanear Sala (8 Fotos)",
    mainTabChat: "Chat IA y Ruta",
    view2DMap: "Plano 2D",
    view3DTwin: "Gemelo 3D",
    viewGraph: "Grafo SLAM",
    viewFleet: "Multisala",
    viewBenchmark: "Benchmark",
    scanTitle: "Subir 8 Fotos Panorámicas (360°)",
    scanSubtitle:
      "Selecciona 8 fotos capturadas en sentido horario (N → NO) desde el centro de la sala para generar el plano 2D y el gemelo 3D.",
    currentPlanLabel: "Plan actual:",
    communityFreePlanName: "100% Gratis · Apoyado por la comunidad",
    downloadLabel: "Descargar",
    manageBillingBtn: "Invítame un café",
    supportButtonLabel: "Invítame un café",
    footerTagline: "SPATIAL_OS Studio · CAD 2D y Gemelo Digital 3D",
    twinModeHybrid: "Gemelo Híbrido",
    twinModeSplats: "3DGS Splats",
    twinModeNerf: "Volumen NeRF",
    twinModePointCloud: "Nube de Puntos",
    twinModePanorama: "Domo 360°",
    twinFrustumsLabel: "Frustums SLAM",
    twinMeasureLabel: "Medición Láser",
    twinDownloadPly: "Descargar .PLY",
    twinDownloadSplat: "Descargar .SPLAT",
    twinDownloadNerf: "Descargar Malla NeRF",
    twinStep4Label: "4. Síntesis 3DGS, NeRF y Gemelo 360°",
  },
};

export interface CoffeeTreatCopy {
  cups: string;
  title: string;
  desc: string;
  badge: string;
}

export interface SupportModalStrings {
  badge: string;
  title: string;
  subtitle: string;
  closeAriaLabel: string;
  treats: CoffeeTreatCopy[];
  treatCta: string;
  primaryCta: string;
  trustVoluntary: string;
  trustServers: string;
  b2bHeading: string;
  b2bOrgPlaceholder: string;
  b2bEmailPlaceholder: string;
  b2bNotePlaceholder: string;
  b2bSubmitBtn: string;
  b2bValidationError: string;
  b2bGenericError: string;
  b2bDefaultMessagePrefix: string;
  b2bMailtoFallbackPrefix: string;
  rosHeading: string;
  rosSaveBtn: string;
}

export const SUPPORT_MODAL_COPY: Record<Locale, SupportModalStrings> = {
  en: {
    badge: "100% Free · Community Supported",
    title: "Buy GeminiSpace Studio a Coffee!",
    subtitle:
      "No subscriptions or paywalls — every 2D CAD blueprint, 3DGS/NeRF digital twin & ROS2 planner is free for builders worldwide.",
    closeAriaLabel: "Close support modal",
    treats: [
      {
        cups: "1 Cup · $5",
        title: "Spatial Lab Iced Americano",
        desc: "Helps cover live Gemini VLA & 2D floor-plan synthesis for global builders.",
        badge: "POPULAR",
      },
      {
        cups: "3 Cups · $15",
        title: "3DGS & NeRF Compute Boost",
        desc: "Supports dense Point Cloud, 3D Gaussian Splatting & volumetric NeRF shader upgrades.",
        badge: "SUPPORTER",
      },
      {
        cups: "5 Cups · $25",
        title: "Sponsor Open Robotics & Labs",
        desc: "Keeps GeminiSpace 100% free and ad-free for students, researchers & robotics engineers.",
        badge: "HERO",
      },
    ],
    treatCta: "Treat via Buy Me a Coffee",
    primaryCta: "Support on Buy Me a Coffee",
    trustVoluntary: "100% voluntary & one-time",
    trustServers: "Funds live Gemini VLA & 3D reconstruction servers",
    b2bHeading: "Robotics Lab or Enterprise? Request Custom CAD / ROS2 Integration",
    b2bOrgPlaceholder: "Lab, university, or company name",
    b2bEmailPlaceholder: "Email address",
    b2bNotePlaceholder:
      "Optional note (e.g. multi-room AMR deployment, custom OpenUSD/DXF pipeline)",
    b2bSubmitBtn: "Contact",
    b2bValidationError: "Please enter your organization name and a valid email address.",
    b2bGenericError: "Could not send inquiry.",
    b2bDefaultMessagePrefix: "Custom Spatial AI / ROS2 deployment inquiry from",
    b2bMailtoFallbackPrefix: "1-Click Email to",
    rosHeading: "ROS2 Nav2 FollowWaypoints Bridge & cURL API",
    rosSaveBtn: "Save ROS2 URL",
  },
  ko: {
    badge: "100% 무료 · 커뮤니티 후원 운영",
    title: "GeminiSpace 스튜디오에 커피 한 잔 선물하기",
    subtitle:
      "정기 구독이나 유료 결제 없이 2D CAD 도면, 3DGS·NeRF 디지털 트윈, ROS2 경로 계획까지 누구나 무료로 이용할 수 있습니다.",
    closeAriaLabel: "후원 창 닫기",
    treats: [
      {
        cups: "커피 1잔 · $5",
        title: "공간 연구실 아이스 아메리카노",
        desc: "실시간 Gemini VLA 분석과 2D 평면도 생성 서버 운영에 큰 힘이 됩니다.",
        badge: "인기",
      },
      {
        cups: "커피 3잔 · $15",
        title: "3DGS · NeRF 연산 부스트",
        desc: "고밀도 포인트 클라우드, 3D 가우시안 스플래팅, NeRF 볼륨 셰이더 고도화를 지원합니다.",
        badge: "서포터",
      },
      {
        cups: "커피 5잔 · $25",
        title: "오픈 로보틱스 & 연구실 후원",
        desc: "학생·연구자·로봇 개발자 모두가 광고 없이 100% 무료로 사용할 수 있도록 지켜줍니다.",
        badge: "히어로",
      },
    ],
    treatCta: "Buy Me a Coffee로 후원하기",
    primaryCta: "커피 한 잔 후원하기 (Buy Me a Coffee)",
    trustVoluntary: "100% 자발적 · 1회성 후원 (정기 결제 없음)",
    trustServers: "실시간 Gemini VLA 및 3D 복원 서버 운영에 사용됩니다",
    b2bHeading: "로보틱스 연구실·기업이신가요? 맞춤형 CAD / ROS2 연동 문의",
    b2bOrgPlaceholder: "연구실, 대학 또는 회사명",
    b2bEmailPlaceholder: "회신받을 이메일 주소",
    b2bNotePlaceholder:
      "선택 메모 (예: 다중 룸 AMR 자율주행 연동, OpenUSD/DXF 파이프라인 구축)",
    b2bSubmitBtn: "문의 보내기",
    b2bValidationError: "기관/회사명과 올바른 이메일 주소를 입력해 주세요.",
    b2bGenericError: "문의를 전송하지 못했습니다. 잠시 후 다시 시도해 주세요.",
    b2bDefaultMessagePrefix: "맞춤형 공간 AI / ROS2 도입 문의:",
    b2bMailtoFallbackPrefix: "이메일로 바로 보내기:",
    rosHeading: "ROS2 Nav2 FollowWaypoints 브리지 & cURL API 설정",
    rosSaveBtn: "ROS2 URL 저장",
  },
  ja: {
    badge: "100%無料・コミュニティ支援",
    title: "GeminiSpace Studio にコーヒーを1杯贈る",
    subtitle:
      "サブスクリプションや課金壁なし。2D CAD図面・3DGS/NeRFデジタルツイン・ROS2経路計画を世界中の誰もが無料で使えます。",
    closeAriaLabel: "サポートモーダルを閉じる",
    treats: [
      {
        cups: "1杯 · $5",
        title: "空間ラボ アイスアメリカーノ",
        desc: "リアルタイム Gemini VLA 推論と2D平面図生成サーバーの維持に役立ちます。",
        badge: "人気",
      },
      {
        cups: "3杯 · $15",
        title: "3DGS・NeRF 演算ブースト",
        desc: "高密度点群、3D Gaussian Splatting、NeRFボリュームシェーダーの進化を支援します。",
        badge: "サポーター",
      },
      {
        cups: "5杯 · $25",
        title: "オープンロボティクス＆研究室支援",
        desc: "学生・研究者・ロボット開発者が広告なしで100%無料で使い続けられる環境を守ります。",
        badge: "ヒーロー",
      },
    ],
    treatCta: "Buy Me a Coffee で贈る",
    primaryCta: "Buy Me a Coffee で応援する",
    trustVoluntary: "100%任意・1回限りの応援（定期課金なし）",
    trustServers: "Gemini VLA・3D再構成サーバーの運用費に充てられます",
    b2bHeading: "研究室・企業向け カスタム CAD / ROS2 連携のお問い合わせ",
    b2bOrgPlaceholder: "研究室・大学・企業名",
    b2bEmailPlaceholder: "メールアドレス",
    b2bNotePlaceholder:
      "任意メモ（例：マルチルームAMR導入、OpenUSD/DXFパイプライン連携）",
    b2bSubmitBtn: "送信",
    b2bValidationError: "組織名と有効なメールアドレスを入力してください。",
    b2bGenericError: "お問い合わせを送信できませんでした。",
    b2bDefaultMessagePrefix: "カスタム空間AI / ROS2導入のお問い合わせ:",
    b2bMailtoFallbackPrefix: "メールで直接送信:",
    rosHeading: "ROS2 Nav2 FollowWaypoints ブリッジ & cURL API 設定",
    rosSaveBtn: "ROS2 URLを保存",
  },
  zh: {
    badge: "100% 免费 · 社区赞助支持",
    title: "请 GeminiSpace 工作室喝杯咖啡！",
    subtitle:
      "无订阅制、无付费墙——所有 2D CAD 平面图、3DGS/NeRF 数字孪生与 ROS2 路径规划均向全球创作者免费开放。",
    closeAriaLabel: "关闭赞助窗口",
    treats: [
      {
        cups: "1 杯 · $5",
        title: "空间实验室冰美式",
        desc: "帮助支付实时 Gemini VLA 与 2D 平面图合成服务器费用。",
        badge: "热门",
      },
      {
        cups: "3 杯 · $15",
        title: "3DGS 与 NeRF 算力加速",
        desc: "支持高密度点云、3D 高斯泼溅及 NeRF 体积渲染着色器持续升级。",
        badge: "支持者",
      },
      {
        cups: "5 杯 · $25",
        title: "赞助开源机器人与实验室",
        desc: "让全球学生、研究者与机器人工程师继续享受 100% 免费、无广告的体验。",
        badge: "守护者",
      },
    ],
    treatCta: "通过 Buy Me a Coffee 赞助",
    primaryCta: "前往 Buy Me a Coffee 支持",
    trustVoluntary: "100% 自愿 · 单次赞助（无自动续费）",
    trustServers: "用于维持实时 Gemini VLA 与 3D 重建服务器运行",
    b2bHeading: "机器人实验室或企业？咨询定制 CAD / ROS2 集成方案",
    b2bOrgPlaceholder: "实验室、高校或公司名称",
    b2bEmailPlaceholder: "电子邮箱地址",
    b2bNotePlaceholder:
      "可选备注（如：多房间 AMR 部署、定制 OpenUSD/DXF 流水线）",
    b2bSubmitBtn: "提交咨询",
    b2bValidationError: "请填写机构名称和有效的电子邮箱地址。",
    b2bGenericError: "发送咨询失败，请稍后重试。",
    b2bDefaultMessagePrefix: "定制空间 AI / ROS2 部署咨询：",
    b2bMailtoFallbackPrefix: "一键发送邮件至",
    rosHeading: "ROS2 Nav2 FollowWaypoints 桥接与 cURL API 配置",
    rosSaveBtn: "保存 ROS2 URL",
  },
  es: {
    badge: "100% Gratis · Apoyado por la comunidad",
    title: "¡Invita un café a GeminiSpace Studio!",
    subtitle:
      "Sin suscripciones ni muros de pago: cada plano CAD 2D, gemelo digital 3DGS/NeRF y planificador ROS2 es gratis para todo el mundo.",
    closeAriaLabel: "Cerrar ventana de apoyo",
    treats: [
      {
        cups: "1 Taza · $5",
        title: "Americano Helado de Laboratorio",
        desc: "Ayuda a cubrir los servidores Gemini VLA y la generación de planos 2D.",
        badge: "POPULAR",
      },
      {
        cups: "3 Tazas · $15",
        title: "Impulso de Cómputo 3DGS y NeRF",
        desc: "Apoya mejoras en Nube de Puntos densa, 3D Gaussian Splatting y shaders NeRF.",
        badge: "MECENAS",
      },
      {
        cups: "5 Tazas · $25",
        title: "Patrocina Robótica Abierta y Labs",
        desc: "Mantiene GeminiSpace 100% gratis y sin anuncios para estudiantes e investigadores.",
        badge: "HÉROE",
      },
    ],
    treatCta: "Invitar en Buy Me a Coffee",
    primaryCta: "Apoyar en Buy Me a Coffee",
    trustVoluntary: "100% voluntario y pago único (sin suscripción)",
    trustServers: "Financia servidores activos de Gemini VLA y reconstrucción 3D",
    b2bHeading: "¿Laboratorio de Robótica o Empresa? Solicita integración CAD / ROS2",
    b2bOrgPlaceholder: "Laboratorio, universidad o empresa",
    b2bEmailPlaceholder: "Correo electrónico",
    b2bNotePlaceholder:
      "Nota opcional (ej. despliegue AMR multisala, pipeline OpenUSD/DXF)",
    b2bSubmitBtn: "Contactar",
    b2bValidationError: "Introduce el nombre de tu organización y un correo válido.",
    b2bGenericError: "No se pudo enviar la consulta.",
    b2bDefaultMessagePrefix: "Consulta de despliegue Spatial AI / ROS2 de",
    b2bMailtoFallbackPrefix: "Enviar correo en 1 clic a",
    rosHeading: "Puente ROS2 Nav2 FollowWaypoints y API cURL",
    rosSaveBtn: "Guardar URL ROS2",
  },
};
