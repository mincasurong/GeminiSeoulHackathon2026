# GeminiSpace (`SPATIAL_OS`) — Global Launch 100+ QA Gauntlet Report

- **Target Service**: `geminispace-app` (Cloud Run `asia-northeast1`)
- **Production URL**: `https://geminispace.mincasurong.com`
- **Verified Cloud Run Revision**: `geminispace-app` latest production revision
- **Total Automated Tests Executed**: **134 / 134 PASSED (100.0%)**
  - **Inner Backend Pytest Gauntlet (`backend/tests/`)**: **98 / 98 PASSED** (`6.15s`, `$0.00` LLM token cost, including two 50-request parallel HTTP concurrency bursts = 100 concurrent requests)
  - **Real Chromium Playwright Browser Gauntlet (`scripts/playwright_global_gauntlet.py`)**: **36 / 36 PASSED** (`0` console errors, `0` uncaught page errors, `0` HTTP `>= 400` network responses)
- **Target Global Markets**:
  1. **SF / USA Big Tech Desktop** (`en-US`, `1440×900`) — `10 / 10 PASS`
  2. **SF / USA Mobile** (`en-US`, `390×844`, iPhone 14 Pro) — `8 / 8 PASS`
  3. **Korea** (`ko-KR`, `360×800`, Galaxy S mobile) — `9 / 9 PASS`
  4. **Japan** (`ja-JP`, `375×812`, Tokyo mobile) — `9 / 9 PASS`

---

## Real Production Bugs Found & Fixed During the Gauntlet

1. **Frontend `TypeError` Crash on Multi-Room Graph After Loading Sample Scenes (`frontend/app/components/GraphVisualizerComponent.tsx` + `backend/sample_scenes.py`)**
   - **Finding**: Loading any of the 3 1-click sample rooms (`robotics-lab`, `smart-apartment`, `warehouse-aisle`) and switching to the `Multi-Room` (`멀티룸`) graph tab threw `TypeError: Cannot read properties of undefined (reading 'replace')` in the browser console because sample `navigable_edges` records lacked canonical `edge_id` / `cardinal_direction` / `description` keys and `GraphVisualizerComponent` invoked `nav.edge_id.replace(...)` without a fallback guard.
   - **Fix**: Added canonical `edge_id`, `cardinal_direction`, and `description` fields across all 3 sample rooms in `backend/sample_scenes.py`, hardened `GraphVisualizerComponent.tsx` with defensive fallback resolution (`edge_id || exit_portal_id || destination_node || exit_<idx>`), and added a pytest regression assertion in `test_sample_scene_load_and_csv_benchmark_export`.
2. **Gemini Trailing-Comma JSON Recovery Silently Returned `{}` (`backend/vla_service.py`)**
   - **Finding**: `_clean_and_parse_json` failed on valid JSON containing trailing commas before `}` or `]` (e.g. `{"node_name": "서울 로보틱스 랩",}`), returning `{}` instead of recovering the parsed object.
   - **Fix**: Added trailing-comma repair (`re.sub(r",\s*([}\]])", r"\1", candidate)`) inside `_clean_and_parse_json` for both direct and regex-extracted JSON payloads.
3. **Missing `404` Node Existence Guard on `GET /api/node/{node_id}/images` (`backend/main.py`)**
   - **Finding**: Fuzzing nonexistent or malicious `node_id` strings (`<script>alert(1)</script>`, `'; DROP TABLE workspaces; --`) against `/api/node/{id}/images` returned `200 OK` and echoed the raw `node_id`.
   - **Fix**: Enforced workspace node existence verification in `get_node_images`, returning `404 Not Found` for unknown or malformed node IDs.
4. **Korean & Japanese Mobile Typography (`frontend/app/globals.css`)**
   - **Finding**: `html, body` lacked explicit `word-break: keep-all; overflow-wrap: break-word;` rules needed to prevent awkward mid-syllable wrapping on `360px` Korean and `375px` Japanese viewports.
   - **Fix**: Added `word-break: keep-all; overflow-wrap: break-word;` globally on `html, body` and verified computed CSS styles in Playwright (`T20`, `T29`).

---

## 1. Inner Backend Pytest Suite (98 / 98 PASS — `$0.00` LLM Cost)

| Test Module | Tests | Coverage Focus | Status |
| :--- | :---: | :--- | :---: |
| `backend/tests/test_global_launch_gauntlet.py` | 53 | Session HMAC tamper rejection, Owner Admin RBAC (`401`/`403`), billing guards (`401`/`402`), Buy Me a Coffee `/api/config` contract, CJK & SQLi/XSS B2B inquiry fuzz, path-traversal node fuzz, all 9 CAD/3D/Benchmark export formats, CJK JSON trailing-comma recovery, degenerate/concave CAD polygons, **2 × 50-req parallel HTTP concurrency bursts** | **53/53 PASS** |
| `backend/tests/test_api.py` | 10 | Health/config, engines, graph, workspace/tier switching, CAD/ROS2 exports, planner, OAuth, upload limits & rate limiting | **10/10 PASS** |
| `backend/tests/test_vla_service.py` | 9 | Dual-engine fallback, exponential backoff on HTTP 429, Vertex AI model/thinking resolution, 1000-scale bbox normalization | **9/9 PASS** |
| `backend/tests/test_admin_mailer.py` | 6 | Mailgun, Resend, SMTP, `< 0.6s` M9G Central Relay (`sent: True`), honest `mailto_fallback`, billing/B2B endpoints | **6/6 PASS** |
| `backend/tests/test_reconstruction.py` | 6 | $2\pi$ bundle adjustment, equirectangular panorama & point cloud, 32-byte `.splat` 3DGS stride, NeRF volume, ASCII-safe Unicode headers | **6/6 PASS** |
| `backend/tests/test_models.py` | 5 | Pydantic v2 SLAM schema serialization, bbox bounds, room geometry coercers | **5/5 PASS** |
| `backend/tests/test_benchmarks.py` | 4 | Paper #5 Wall-Orthogonality, Scene-Graph F1, Nav2 Clearance, CSV/JSON API & export | **4/4 PASS** |
| `backend/tests/test_storage_cache.py` | 3 | `/health` & `/api/health`, 300s Firestore write-through TTL cache, stale fallback on transient error | **3/3 PASS** |
| `backend/tests/test_sample_scenes.py` | 2 | 3 zero-quota sample presets (`robotics-lab`, `smart-apartment`, `warehouse-aisle`) & benchmark validity | **2/2 PASS** |

---

## 2. Real Playwright Browser Gauntlet (36 / 36 PASS — Live Production)

| Market Profile | Viewport | Locale | Tests | Key Verified Assertions | Status |
| :--- | :---: | :---: | :---: | :--- | :---: |
| **SF / USA Big Tech Desktop** | `1440×900` | `en-US` | `T01`–`T10` (10) | Auto-detected `en-US`, SEO canonical/OG/JSON-LD, `"Buy Me a Coffee"` CTA & 4 `rel="noopener noreferrer"` BMAC links, sample scenes, all 5 viewport tabs + Paper #5 Benchmark, Scan & Chat tabs, strictly 5-link portaled `"M9G Apps"` popup + footer, theme toggle, **0 console/page/network errors** | **10/10 PASS** |
| **SF / USA Mobile** | `390×844` | `en-US` | `T11`–`T18` (8) | `scrollWidth=390 <= 390` across Opening, Studio, Benchmark, Scan & Chat; `SupportModal` bounds (`x=10, w=370`); `"M9G Apps"` popup bounds (`x=12..378, bottom=363.5`); `/robots.txt`, `/sitemap.xml`, `/og-image.jpg`, `/scholar` HTTP 200; **0 errors** | **8/8 PASS** |
| **Korea Mobile** | `360×800` | `ko-KR` | `T19`–`T27` (9) | Korean instant paint, computed `word-break: keep-all` & `overflow-wrap: break-word`, localized `"커피 한 잔 후원"` CTA, natural Korean `SupportModal` (`x=10, w=340`), Korean B2B validation, 5-link `"M9G Apps"` popup (`x=12..348`), all 5 Korean viewport tabs `scrollWidth=360 <= 360`, **0 errors** | **9/9 PASS** |
| **Japan Mobile** | `375×812` | `ja-JP` | `T28`–`T36` (9) | Auto-detected `ja-JP` opening & studio, `word-break: keep-all`, localized `"コーヒー1杯で応援"` CTA, natural Japanese `SupportModal` (`x=10, w=355`), Japanese B2B validation, 5-link `"M9G Apps"` popup (`x=12..363`), `Warehouse Aisle` + Japanese Benchmark `scrollWidth=375 <= 375`, **0 errors** | **9/9 PASS** |

---

## 3. Public Navigation Allowlist & Monetization Compliance

- **Strict 5-Link Public Allowlist** (verified in both portaled `"M9G Apps"` popup & `<footer>` across all 4 market contexts):
  1. `https://mincasurong.github.io` (Portfolio)
  2. `https://opic.mincasurong.com` (OPIc)
  3. `https://jplt.mincasurong.com` (JLPT)
  4. `https://sim.mincasurong.com` (Sim)
  5. `https://tamp.mincasurong.com` (TAMP)
- **Monetization**: `GET /api/config` returns `monetizationModel: "buymeacoffee"`, `buyMeACoffeeUrl: "https://buymeacoffee.com/mincasurong"`; all consumer UI uses 100% Free access + localized voluntary Buy Me a Coffee (`EN` / `KO` / `JA` / `ZH` / `ES`) while keeping backend `401`/`402`/`403` security guards intact.
