"""Command-line interface for running the autonomous_rc_car pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from autonomous_rc_car.car_bridge.actuator import RCCarActuator
from autonomous_rc_car.car_bridge.camera import CarCameraSource, check_car_connection
from autonomous_rc_car.car_bridge.manual import run_terminal_manual
from autonomous_rc_car.car_bridge.rtsp import describe_streams
from autonomous_rc_car.core_pipeline.config import ConfigError, load_config
from autonomous_rc_car.core_pipeline.contracts import CommandSink, FrameSource, NullCommandSink
from autonomous_rc_car.core_pipeline.pipeline import Pipeline
from autonomous_rc_car.core_pipeline.recorder import RunRecorder, make_unique_run_dir
from autonomous_rc_car.core_pipeline.sources import VideoFileSource
from autonomous_rc_car.driving_controller import DrivingController, vehicle_for
from autonomous_rc_car.fpv_simulator import FpvSimulator, RealTrackSimulator, make_simulator
from autonomous_rc_car.lane_perception import detector_for
from autonomous_rc_car.lane_perception.overlay import LaneOverlayRenderer
from autonomous_rc_car.web_app.server import run_web_server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="autonomous_rc_car",
        description="Run the autonomous RC-car driving pipeline on a video source.",
    )
    parser.add_argument("--config", type=str, default=None, help="Optional YAML override file")
    parser.add_argument(
        "--source",
        type=str,
        default=None,
        choices=["video", "sim", "car"],
        help="Override run.source (video, sim, or car)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="For --source car: enforce UDP radio silence (0 packets) while running vision/recording",
    )
    parser.add_argument(
        "--manual",
        action="store_true",
        help="Launch interactive Mac terminal manual driving mode (defaults source to car)",
    )
    parser.add_argument(
        "--no-camera",
        action="store_true",
        help="For --manual: skip opening RTSP camera stream for control-only bench testing",
    )
    parser.add_argument(
        "--stream-url",
        type=str,
        default=None,
        help="Override car.stream_url (e.g., rtsp://172.16.11.1/live/ch00_1 or local video path)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check direct container TCP 554 and RTSP DESCRIBE connectivity to the RC car",
    )
    parser.add_argument(
        "--check-streams",
        action="store_true",
        help="Measure the picture size and rate of every video stream the RC car offers",
    )
    parser.add_argument("--video", type=str, default=None, help="Override run.video_path")
    parser.add_argument(
        "--track",
        type=str,
        default=None,
        help="Override sim.track (real_mat, real_mat_reverse, real_mat_half, real_mat_half_reverse, teacher, teacher_reverse, oval, s_curve, hairpin, tight_circuit, or all)",
    )
    parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="Skip interactive track/algorithm prompts in simulator mode",
    )
    parser.add_argument(
        "--sim-style",
        type=str,
        default=None,
        choices=["dark_on_light", "light_on_dark"],
        help="Override sim.style",
    )
    parser.add_argument("--seed", type=int, default=None, help="Override sim.seed")
    parser.add_argument(
        "--no-realism",
        action="store_true",
        help="Disable simulated camera realism perturbations",
    )
    parser.add_argument(
        "--max-duration",
        type=float,
        default=None,
        help="Maximum source-time duration in seconds (> 0)",
    )
    parser.add_argument(
        "--realtime",
        action="store_true",
        default=None,
        help="Pace playback to native source FPS",
    )
    parser.add_argument(
        "--no-record",
        action="store_true",
        help="Disable saving run artifacts",
    )
    parser.add_argument(
        "--runs-dir",
        type=str,
        default=None,
        help="Override base runs output directory",
    )
    parser.add_argument(
        "--debug-overlay",
        action="store_true",
        help="Render diagnostic lane boundaries, ROI, and confidence HUD",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Launch smartphone and desktop control web application",
    )
    parser.add_argument(
        "--host",
        type=str,
        default="0.0.0.0",
        help="Bind host for --web server (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Bind port for --web server (default: 8000)",
    )
    return parser


_ALL_SIM_TRACKS = ("oval", "s_curve", "hairpin", "tight_circuit")


def _prompt_sim_tracks() -> list[str]:
    print("\nChoose which track(s) to simulate:")
    print("  [1] oval")
    print("  [2] s_curve")
    print("  [3] hairpin")
    print("  [4] tight_circuit (90+ deg technical corners)")
    print("  [5] All generated tracks (1-4)")
    print("  [6] real_mat: your real mat, room, camera and car (Recommended)")
    print("  [7] real_mat_reverse: the same, driving the other way round")
    print("  [8] real_mat_half: only the half of the mat that lay on the floor")
    print("  [9] real_mat_half_reverse: that half, driving the other way round")
    print("  [10] teacher: the teacher's track, driving the way the video does")
    print("  [11] teacher_reverse: the teacher's track, driving the other way round")
    while True:
        choice = input("Select track [1-11, default 6]: ").strip() or "6"
        if choice == "1":
            return ["oval"]
        if choice == "2":
            return ["s_curve"]
        if choice == "3":
            return ["hairpin"]
        if choice == "4":
            return ["tight_circuit"]
        if choice == "5":
            return list(_ALL_SIM_TRACKS)
        if choice == "6":
            return ["real_mat"]
        if choice == "7":
            return ["real_mat_reverse"]
        if choice == "8":
            return ["real_mat_half"]
        if choice == "9":
            return ["real_mat_half_reverse"]
        if choice == "10":
            return ["teacher"]
        if choice == "11":
            return ["teacher_reverse"]
        print("  Please enter a number from 1 to 11.")


def _prompt_sim_algorithm(train_dir: Path = Path("runs/training")) -> str | None:
    options: list[tuple[str, str | None]] = [("Default (config/default.yaml)", None)]
    orig = train_dir / "original_config.yaml"
    best = train_dir / "best_config.yaml"
    if orig.is_file():
        options.append((f"Original baseline ({orig})", str(orig)))
    if best.is_file():
        options.append((f"Best trained ({best})", str(best)))
    gen_dir = train_dir / "generations"
    if gen_dir.is_dir():
        for p in sorted(gen_dir.glob("gen_*_best.yaml")):
            options.append((f"Generation {p.stem} ({p})", str(p)))

    if len(options) == 1:
        return None

    default_idx = 3 if (orig.is_file() and best.is_file()) else (2 if best.is_file() else 1)
    print("\nChoose which algorithm to simulate:")
    for idx, (label, _) in enumerate(options, start=1):
        rec = " (Recommended)" if idx == default_idx else ""
        print(f"  [{idx}] {label}{rec}")
    while True:
        raw = input(f"Select algorithm [1-{len(options)}, default {default_idx}]: ").strip()
        if not raw:
            return options[default_idx - 1][1]
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][1]
        print(f"  Please enter a number between 1 and {len(options)}.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.web:
        return run_web_server(host=args.host, port=args.port)

    cli_overrides: dict[str, object] = {}
    if args.source is not None:
        if args.manual and args.source != "car":
            print("Error: --manual requires --source car (or omit --source)", file=sys.stderr)
            return 1
        cli_overrides["source"] = args.source
    elif args.manual:
        cli_overrides["source"] = "car"
    if args.video is not None:
        cli_overrides["video_path"] = args.video
    if args.max_duration is not None:
        cli_overrides["max_duration_s"] = args.max_duration
    if args.realtime is True:
        cli_overrides["realtime"] = True
    if args.no_record:
        cli_overrides["record"] = False
    if args.runs_dir is not None:
        cli_overrides["runs_dir"] = args.runs_dir

    perception_overrides: dict[str, object] = {}
    if args.debug_overlay:
        perception_overrides["debug_overlay"] = True

    sim_overrides: dict[str, object] = {}
    if args.track is not None:
        sim_overrides["track"] = args.track
    if args.sim_style is not None:
        sim_overrides["style"] = args.sim_style
    if args.seed is not None:
        sim_overrides["seed"] = args.seed
    if args.no_realism:
        sim_overrides["realism"] = False

    car_overrides: dict[str, object] = {}
    if args.stream_url is not None:
        car_overrides["stream_url"] = args.stream_url

    interactive = (not args.no_prompt) and sys.stdin.isatty()
    selected_config = args.config
    tracks_to_run: list[str | None] = [args.track]

    if cli_overrides.get("source") == "sim":
        if args.track == "all":
            tracks_to_run = list(_ALL_SIM_TRACKS)
        elif args.track is None and interactive:
            tracks_to_run = _prompt_sim_tracks()
        if selected_config is None and interactive:
            selected_config = _prompt_sim_algorithm()

    for track_choice in tracks_to_run:
        run_sim_overrides = dict(sim_overrides)
        if track_choice is not None:
            run_sim_overrides["track"] = track_choice

        sim_instance: FpvSimulator | RealTrackSimulator | None = None
        try:
            cfg = load_config(
                override_path=selected_config,
                cli_overrides=cli_overrides,
                perception_overrides=perception_overrides,
                sim_overrides=run_sim_overrides,
                car_overrides=car_overrides,
            )
            if args.check:
                ok, msg = check_car_connection(cfg.car)
                print(msg, file=sys.stdout if ok else sys.stderr)
                return 0 if ok else 1
            if args.check_streams:
                print("Measuring the car's video streams, about 5 seconds each...")
                print("\n".join(describe_streams(cfg.car.stream_url)))
                return 0
            if args.manual:
                return run_terminal_manual(
                    cfg,
                    dry_run=args.dry_run,
                    no_camera=args.no_camera,
                    max_duration_s=cfg.run.max_duration_s,
                )
            source: FrameSource
            sink: CommandSink
            if cfg.run.source == "sim":
                sim_instance = make_simulator(cfg.sim, cfg.car)
                source = sim_instance
                sink = sim_instance
                effective_max_dur = (
                    cfg.run.max_duration_s
                    if cfg.run.max_duration_s is not None
                    else cfg.sim.max_duration_s
                )
            elif cfg.run.source == "car":
                source = CarCameraSource(cfg.car, default_fps=cfg.run.default_fps)
                sink = RCCarActuator(cfg.car, dry_run=args.dry_run)
                effective_max_dur = cfg.run.max_duration_s
            else:
                source = VideoFileSource(
                    path=cfg.run.video_path,
                    realtime=cfg.run.realtime,
                    default_fps=cfg.run.default_fps,
                )
                sink = NullCommandSink()
                effective_max_dur = cfg.run.max_duration_s
        except (ConfigError, FileNotFoundError, RuntimeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        recorder: RunRecorder | None = None
        try:
            if cfg.run.record:
                label_parts = [source.name]
                if sim_instance is not None:
                    label_parts.append(cfg.sim.track)
                if selected_config:
                    label_parts.append(Path(selected_config).stem)
                run_dir = make_unique_run_dir(
                    cfg.run.runs_dir, "_".join(label_parts), include_timestamp=False
                )
                extra_provider = (
                    (lambda: {"race_telemetry": sim_instance.telemetry().to_dict()})
                    if sim_instance is not None
                    else None
                )
                recorder = RunRecorder(
                    run_dir=run_dir,
                    fps=source.fps,
                    size=source.size,
                    config_snapshot=cfg.to_dict(),
                    extra_meta_provider=extra_provider,
                    topdown_provider=(
                        sim_instance.render_topdown if sim_instance is not None else None
                    ),
                )
            # a copy of a real track is seen and driven like the real car
            world = getattr(sim_instance, "detector_source", cfg.run.source)
            pipeline = Pipeline(
                source=source,
                sink=sink,
                perception=detector_for(world, cfg.perception, cfg.sim),
                control=DrivingController(cfg.control, vehicle_for(world, cfg)),
                overlay=LaneOverlayRenderer(debug_overlay=cfg.perception.debug_overlay),
                recorder=recorder,
                max_duration_s=effective_max_dur,
                default_fps=cfg.run.default_fps,
            )
            summary = pipeline.run()
        except KeyboardInterrupt:
            return 0
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        finally:
            try:
                sink.close()
            finally:
                source.close()

        print(
            f"Completed run: source={summary.source} frames={summary.frames} "
            f"duration={summary.duration_s:.2f}s mean_fps={summary.mean_fps:.1f} "
            f"stopped={summary.stopped_reason} run_dir={summary.run_dir}"
        )
        if sim_instance is not None:
            tel = sim_instance.telemetry()
            print(
                f"race_telemetry: track={tel.track} laps={tel.laps_completed} "
                f"lap_times={[round(t, 2) for t in tel.lap_times_s]} "
                f"exits={tel.lane_exits} mean_off={tel.mean_abs_offset_m:.3f}m "
                f"passed={tel.passed_min_goal}"
            )
    return 0
