# RoadSense AI v8 | Chennai phone prototype

## Android and iPhone

1. Extract this ZIP on the Windows laptop. Leave the .gz files compressed. Install 64-bit Python 3.12. Close older versions.
2. Install Tailscale from https://tailscale.com/download on the laptop and each phone. Connect them to the same personal Tailscale network. Use your own trusted devices. There is no need for public hosting or router port forwarding.
3. Double-click start_phone.bat on Windows. Allow time for the first Python install. If Serve requests setup, follow the link printed by Tailscale to enable HTTPS for your network. Use Serve, never Funnel. The laptop's Tailscale DNS name may appear in public certificate transparency logs.
4. Wait until Serve is ready on port 8443. Scan the QR image from the Windows photo viewer with the phone camera or use the full private pairing link printed in the terminal. Open in Safari on iPhone or Chrome on Android. Keep this QR and link private. Anyone with access to the Tailscale service and the QR can use this session and see shared places, reports and searches. Both phones can pair in the same session.
5. Choose a destination, then tap Navigate from here. Allow precise location. Keep RoadSense visible and the screen awake. Trip opens route options, Recenter resumes following the phone, and Stop GPS stops location updates. Check the route as a passenger or on foot.
6. Leave the laptop awake, connected to the internet and running the launcher. It can stay at home. The phones need an internet connection and Tailscale active. Use Ctrl+C on the laptop to stop the session. On restart scan the new QR. If the QR appears before HTTPS setup finishes, wait until Serve is ready and scan again.

If connection fails, check that both devices appear connected in Tailscale, that your private network allows access to TCP 8443 and that another Serve session isn't using the same port. Do not ignore certificate errors. If GPS fails, check the browser's site permissions and system location settings. No tracking while locked or in background is promised. GPS is read on the phone. Route requests send coordinates to the laptop. Online search, reverse geocoding and map tiles can disclose search terms or location information to external providers.

## Desktop only

1. Close earlier versions. Extract the whole ZIP to a new writable folder. Keep all four .gz files compressed.
2. Install 64-bit Python 3.12 if needed. Double-click start.bat. The first install needs internet. Keep the terminal open. If the browser does not open, go to http://127.0.0.1:8000.
3. Type SSN and pick SSN College of Engineering. Choose T Nagar. While the local network loads you can search. Once Find routes becomes available, click it.
4. In Demo, press Block road ahead. The route should change without an acceptance click when a detour exists. Reopen demo roads or use Reset to remove simulated incidents. Demo incidents share the routing overlay across tabs. Reset before testing GPS.
5. For real GPS, allow location access, select Use my location, find a nearby destination, then Start GPS navigation. Keep the page in the foreground. Desktop location estimates may be too coarse. Test only as a passenger or on foot.

With start.bat the server listens on this computer only. For Android Chrome testing, use Chrome DevTools USB port forwarding from the computer's port 8000 to the phone's localhost:8000, then open http://localhost:8000 on the phone. Use only trusted devices. A plain LAN HTTP URL cannot provide reliable browser GPS access. No public hosting is required.

## What works locally

The bundled road network covers approximately 12.68–13.135 N, 80.015–80.325 E. The index contains named places, some addresses and street points. Street results are representative points. Select the correct suggestion or right-click the map to choose a precise location. Search online explicitly if the local result is wrong. Online geocoding, background feeds and map imagery need internet. The roads and the local index remain usable without these services. Online lookups send queries or dropped pin coordinates to third parties. The server does not store continuous GPS traces. Selected searches may appear in local history.

After the first launch, the road index still takes time to load into memory on each restart. The UI indicates when it is ready. The database remains in %LOCALAPPDATA%\RoadSenseAI\roadsense.db across restarts and is shared with v5. Back it up with the server stopped before switching versions. Old reports with missing edge IDs are reassigned only near a mapped road and otherwise remain visible without routing effects.

Orange dashed lines show OSM construction geometry from the bundled snapshot or a later successful Overpass refresh. Click for the last map edit and source. Avoid orange construction zones is enabled by default. The router adds a time penalty for roads within about 12 metres of the orange lines. Unverified work zones do not close adjacent roads. Nearby parallel roads and bridges may also be penalised. Toggle the checkbox to compare with the ordinary route, or press Show detour to zoom to the changed section. Use Show coverage to see the geographic bounds. The routing network may have gaps inside them. Google News RSS headlines are matched by road and locality heuristics. Coverage varies and locations can be approximate. The dashboard shows feed errors. There is no guaranteed municipal feed or live traffic coverage.

A community closure automatically incurs a one-hour cost penalty. A possible closure can remain on the route if no reasonable alternative exists. Two additional browser confirmations, or two distinct recent news publishers matching the reported segment within six hours with no dispute, can trigger automatic exclusion. Publisher labels and browser IDs do not prove independence. Two reopening votes resolve a report. Scores are heuristics. Never treat a map result as proof that a road is open. In particular, direction-specific closures, turn restrictions, temporarily restricted access and vehicle-specific legal limits are incomplete. Times use estimated speeds. This project is for demonstrations, not road safety decisions.

## AI and tests

Optional photo scanner: after setup, run enable_ai.bat and restart. First scan downloads the checksum-checked RDD2022 weights from oracl4/RoadDamageDetection. It detects road damage only. Routing uses SciPy shortest paths with changing costs. Closure decisions use rules. No cloud training is needed.

With the server open, run .venv\Scripts\python check_search.py for local timings and any fallback searches. Standalone regression tests use temporary databases. Run .venv\Scripts\python test_chennai_run.py for the real extract and .venv\Scripts\python -m pytest test_app.py test_collect.py for event and persistence tests. Optional e2e.py and gps_test.py need Playwright with Chromium. Set ROADSENSE_COLLECT=0 to disable feed polling before startup.

## Data attribution

© OpenStreetMap contributors. The included databases roads.jsonl.gz, streets.gz, places.gz and works.gz are made available under the Open Database License 1.0 (ODbL). https://www.openstreetmap.org/copyright and https://opendatacommons.org/licenses/odbl/1-0/
Road ways were extracted using Overpass on 27 December 2026. Place and construction features were derived from the Geofabrik Southern Zone extract dated 26 December 2026. https://download.geofabrik.de/asia/india/southern-zone.html
