# Quickstart: `006-web-app`

Run from the repository root.

## 1. Tests (no car needed)

```bash
docker compose up -d
docker compose exec app pytest tests/unit/test_web_app.py tests/integration/test_web_api.py
```

## 2. Start the app

```bash
./drive.sh --web
```

Laptop: `http://localhost:8000`. Phone on the same Wi-Fi: `http://<your-mac-ip>:8000`.

## 3. Walk through

1. **Autonomous**: keep the simulator, pick a track, tap **Start Autonomous**. Check the banner, camera view, map and numbers. Other sources: a recording (nothing is steered) or the real car (**Check Car**, **Dry-Run**).
2. **E-STOP**: tap it (or press `Space`) during the run.
3. **Manual**: **Enter Manual Mode**, hold `W`/`A`/`S`/`D` or the pads; adjust trim and speed cap; **Save to Config** to keep them.
4. **Tuning**: change Max Speed, **Apply (Session)**, **Save to Config** or **Reset**.
5. **Runs**: **Refresh Runs**, download `overlay.mp4`, `raw.mp4`, `topdown.mp4`, `log.csv`, `meta.json`.
