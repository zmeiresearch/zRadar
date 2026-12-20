"""FMCW digital-beamforming radar simulator (Python golden reference).

Stages, one module each: scene -> beat -> frontend -> adc -> decimate -> range_fft -> clutter -> doppler ->
cfar -> angle, tied together by ``simulate_frame`` and ``process_frame``. See ``sim/README.md``.
"""
from .config import ConfigError, RadarConfig
from .pipeline import Detection, FrameProducts, detections_to_array, process_frame
from .scene import Leakage, Scene, ScenarioError, Target, wall_clutter
from .simulate import SimFrame, simulate_frame

__all__ = ["ConfigError", "Detection", "FrameProducts", "Leakage", "RadarConfig", "Scene", "ScenarioError",
           "SimFrame", "Target", "detections_to_array", "process_frame", "simulate_frame", "wall_clutter"]
