"""BugSentinel AI — Core Anomaly Detection Engine."""

from bugsentinel.api import BugSentinelEngine
from bugsentinel.config import BugSentinelConfig, load_config
from bugsentinel.detection_engine import (
    BaseAnomalyDetector,
    DetectionEngine,
    IsolationForestDetector,
    LocalOutlierFactorDetector,
    SupervisedBaselineDetector,
)
from bugsentinel.feature_engineering import LogFeatureExtractor
from bugsentinel.log_parser import LogParser

__version__ = "0.2.0"

__all__ = [
    "__version__",
    "BugSentinelConfig",
    "BugSentinelEngine",
    "load_config",
    "LogParser",
    "LogFeatureExtractor",
    "BaseAnomalyDetector",
    "IsolationForestDetector",
    "LocalOutlierFactorDetector",
    "SupervisedBaselineDetector",
    "DetectionEngine",
]
