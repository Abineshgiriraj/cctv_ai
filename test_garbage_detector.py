import logging
from config import Config
from analytics_store import TrafficStore
from advanced_detection import AdvancedDetector
import os

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("test")

try:
    store = TrafficStore(Config.ANALYTICS_DB)
    detector = AdvancedDetector(Config, store, "test_session", log)
    print("Readiness:")
    status = detector.runtime_readiness()
    print(status)
except Exception as e:
    print(f"Error: {e}")
