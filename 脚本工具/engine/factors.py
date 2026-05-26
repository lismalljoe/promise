"""因子评分系统 v2.0 — gtja191 Top 5 替换自创因子

基于 vibe-trading Alpha Zoo bench 结果 (CSI300 2024-2025, IC/IR排序):
  1. gtja191_184 — 反转 (IC=0.043, IR=0.292) — 最高IR
  2. gtja191_120 — VWAP偏离比 (IC=0.050, IR=0.268) — 最高IC
  3. gtja191_114 — 量+波动 (IC=0.047, IR=0.221)
  4. gtja191_163 — 量×VWAP (IC=0.040, IR=0.208)
  5. gtja191_054 — 波动+微观结构 (IC=0.036, IR=0.194)

全部纯OHLCV+numpy，零额外数据依赖。VWAP用(H+L+C)/3近似。
权重可配置于config.json。
"""

import numpy as np
import pandas as pd


def _rank(s):
    """gtja191 rank: 升序排名归一化到[-1,1]"""
    r = s.rank(pct=True)
    return r * 2 - 1


class FactorScorer:
    """因子评分引擎 v2.0 — gtja191 Top 5"""

    def __init__(self, config):
        self.weights = config['factors']['weights']
        self.top_n = config['factors'].get('top_n', 5)

    def _safe_zscore(self, series):
        s = series.astype(float)
        mu = s.mean()
        sigma = s.std()
        if pd.isna(sigma) or sigma == 0:
            return pd.Series(0.0, index=s.index)
        return (s - mu) / sigma

    # ================================================================
    # gtja191 Top 5 因子计算
    # ================================================================

    def _alpha184(self, df):
        """gtja191_184 — 反转因子 (IC=0.043, IR=0.292, Alive)

        Formula: rank(close - VWAP) * rank(volume / mean(volume, 5))
        逻辑: VWAP下方+缩量 = 潜在反转买点。尾盘摸彩语境下找当日被低估的票。
        """
        vwap = (df['high'] + df['low'] + df['close']) / 3
        a = _rank(df['close'] - vwap)
        vol_ma5 = df['vol'].rolling(5).mean()
        b = _rank(df['vol'] / vol_ma5.replace(0, np.nan))
        return (a * b).fillna(0)

    def _alpha120(self, df):
        """gtja191_120 — VWAP偏离比 (IC=0.050, IR=0.268, Alive)

        Formula: rank(VWAP - close) / rank(VWAP + close)
        锦言R3标注的"尾盘摸彩最强信号"Alpha7的同类因子。
        """
        vwap = (df['high'] + df['low'] + df['close']) / 3
        num = _rank(vwap - df['close'])
        den = _rank(vwap + df['close']).replace(0, np.nan)
        return (num / den).fillna(0)

    def _alpha114(self, df):
        """gtja191_114 — 量价波动 (IC=0.047, IR=0.221, Alive)

        Formula: rank(volume) * rank(std(close, 5)) * rank(corr(close, volume, 5))
        放量+高波动+量价正相关 = 活跃强势股。
        """
        a = _rank(df['vol'])
        b = _rank(df['close'].rolling(5).std())
        c = _rank(df['close'].rolling(5).corr(df['vol']))
        return (a * b * c).fillna(0)

    def _alpha163(self, df):
        """gtja191_163 — 量能×VWAP高位 (IC=0.040, IR=0.208, Alive)

        Formula: rank(((-1*ret)*mean(volume,20))*VWAP*(high-close))
        尾盘高位回调+放量 = 短线获利了结信号。
        """
        ret = df['close'].pct_change()
        vol_ma20 = df['vol'].rolling(20).mean()
        vwap = (df['high'] + df['low'] + df['close']) / 3
        raw = (-1 * ret) * vol_ma20 * vwap * (df['high'] - df['close'])
        return _rank(raw).fillna(0)

    def _alpha054(self, df):
        """gtja191_054 — 日内波动+量价相关性 (IC=0.036, IR=0.194, Alive)

        Formula: -rank(std(abs(open-close),10) + (close-open) + corr(close,open,10))
        高日内波动+低开高走+量价背离 = 反转信号。
        """
        intra_range = (df['close'] - df['open']).abs()
        a = intra_range.rolling(10).std()
        b = df['close'] - df['open']
        c = df['close'].rolling(10).corr(df['open'])
        return (-1 * _rank(a + b + c)).fillna(0)

    # ================================================================
    # 评分主流程
    # ================================================================

    def score(self, candidates):
        """对候选股票打分。

        参数:
          candidates: DataFrame, 含 open/high/low/close/vol 列

        返回:
          DataFrame, 含总评分, 取top_n
        """
        if candidates.empty:
            return candidates

        df = candidates.copy()

        # 计算5个gtja191因子
        df['f_184'] = self._safe_zscore(self._alpha184(df))
        df['f_120'] = self._safe_zscore(self._alpha120(df))
        df['f_114'] = self._safe_zscore(self._alpha114(df))
        df['f_163'] = self._safe_zscore(self._alpha163(df))
        df['f_054'] = self._safe_zscore(self._alpha054(df))

        # PA加分 (K线形态，仅辅助 #29)
        if 'pa_bonus' in df.columns:
            df['score_pa'] = df['pa_bonus'].fillna(0.0)
        else:
            df['score_pa'] = 0.0

        # 加权总分
        w = self.weights
        df['total_score'] = (
            w['alpha184_reversal'] * df['f_184'] +
            w['alpha120_vwap'] * df['f_120'] +
            w['alpha114_vol_vol'] * df['f_114'] +
            w['alpha163_vol_vwap'] * df['f_163'] +
            w['alpha054_micro'] * df['f_054'] +
            w['pa_bonus'] * df['score_pa']
        )

        df = df.sort_values('total_score', ascending=False)
        result = df.head(self.top_n).copy()
        result['rank'] = range(1, len(result) + 1)
        return result

    def get_factor_breakdown(self, row):
        return {
            'alpha184_reversal': round(row.get('f_184', 0), 3),
            'alpha120_vwap': round(row.get('f_120', 0), 3),
            'alpha114_vol_vol': round(row.get('f_114', 0), 3),
            'alpha163_vol_vwap': round(row.get('f_163', 0), 3),
            'alpha054_micro': round(row.get('f_054', 0), 3),
            'pa_bonus': round(row.get('score_pa', 0), 3),
            'total': round(row.get('total_score', 0), 3),
        }
