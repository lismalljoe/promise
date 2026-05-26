"""Promise v5.0 尾盘摸彩引擎 — 全A级数据，零D级依赖"""
from .data_loader import DataLoader
from .gates import GateChecker
from .factors import FactorScorer
from .signal_generator import SignalGenerator
from .position_sizer import PositionSizer, SlotChecker
