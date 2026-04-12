"""
Polymarket2Market: Analyze lead-lag relationships between Polymarket prediction
markets and traditional financial markets (US stocks & crypto).
"""

__version__ = "0.2.0"

from .discovery import MarketDiscovery, MarketPair
from .signals import SignalDetector, Signal
from .scheduler import Scheduler
from .store import Store
