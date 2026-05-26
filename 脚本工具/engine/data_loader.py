"""数据加载+指标计算。加载parquet日线，批量计算MA/ATR/HV/量比等指标。"""
import os
import math
import pandas as pd
import numpy as np


class DataLoader:
    """加载A股日线数据并批量计算技术指标。

    为满足回测铁律#1(不得使用未来数据)，所有指标仅基于<=当前日期的数据计算。
    """

    def __init__(self, db_root="D:/PromiseDB", min_history=60):
        self.db_root = db_root
        self.daily_dir = os.path.join(db_root, "tushare/daily")
        self.min_history = min_history
        self._cache = {}  # year -> DataFrame

    def load_year(self, year):
        if year in self._cache:
            return self._cache[year]
        f = os.path.join(self.daily_dir, f"daily_{year}.parquet")
        if not os.path.exists(f):
            return None
        df = pd.read_parquet(f)
        df['trade_date'] = pd.to_numeric(df['trade_date'], errors='coerce')
        df = df.sort_values(['ts_code', 'trade_date']).reset_index(drop=True)
        self._cache[year] = df
        return df

    def load_window(self, target_date, lookback_days=90):
        """加载包含target_date及之前至少lookback_days个自然日的数据窗口。

        跨年处理：自动加载target_date年份+前一年。
        """
        year = int(str(target_date)[:4])
        dfs = []
        prev = self.load_year(year - 1)
        if prev is not None:
            dfs.append(prev)
        curr = self.load_year(year)
        if curr is not None:
            dfs.append(curr)
        if not dfs:
            raise FileNotFoundError(f"无{year}或{year-1}年数据")

        df = pd.concat(dfs, ignore_index=True)
        df = df.sort_values(['ts_code', 'trade_date']).reset_index(drop=True)

        # 仅保留<=target_date的数据
        df = df[df['trade_date'] <= target_date].copy()
        return df

    def compute_indicators(self, df):
        """批量计算所有股票的技术指标。

        参数:
            df: DataFrame with columns [ts_code, trade_date, open, high, low, close,
                pre_close, change, pct_chg, vol, amount, turnover_rate, circ_mv]

        返回:
            DataFrame with added columns: ma20, ma60, hv20, atr14, vol_ratio,
            high_20, low_20, range_pos, drop_3d, drop_5d, turn_calc
            仅保留每个ts_code的最新交易日行(即target_date)。
        """
        result_cols = ['ma20', 'ma60', 'hv20', 'atr14', 'vol_ratio',
                       'high_20', 'low_20', 'range_pos', 'drop_3d', 'drop_5d',
                       'turn_calc', 'ok']
        for col in result_cols:
            df[col] = np.nan

        df['ok'] = True
        # 预筛：成交额<5000万元直接标记
        df.loc[df['amount'] < 50000, 'ok'] = False

        for code, grp in df.groupby('ts_code'):
            if len(grp) < self.min_history:
                df.loc[grp.index, 'ok'] = False
                continue
            idx = grp.index
            c = grp['close'].values.astype(float)
            h = grp['high'].values.astype(float)
            l = grp['low'].values.astype(float)
            v = grp['vol'].values.astype(float)
            o = grp['open'].values.astype(float)

            n = len(c)

            # MA20, MA60
            ma20 = pd.Series(c).rolling(20).mean().values
            ma60 = pd.Series(c).rolling(60).mean().values
            df.loc[idx, 'ma20'] = ma20
            df.loc[idx, 'ma60'] = ma60

            # HV20 (年化波动率)
            rets = pd.Series(c).pct_change()
            hv20 = rets.rolling(20).std() * math.sqrt(252)
            df.loc[idx, 'hv20'] = hv20.values

            # ATR14
            tr = np.maximum.reduce([
                h - l,
                np.abs(h - np.roll(c, 1)),
                np.abs(l - np.roll(c, 1))
            ])
            tr[0] = h[0] - l[0]
            atr14 = pd.Series(tr).rolling(14).mean().values
            df.loc[idx, 'atr14'] = atr14

            # 量比 (5日均量/20日均量)
            v5 = pd.Series(v).rolling(5).mean()
            v20 = pd.Series(v).rolling(20).mean()
            df.loc[idx, 'vol_ratio'] = (v5 / v20.replace(0, np.nan)).values

            # 20日高低区间
            high20 = pd.Series(h).rolling(20).max().values
            low20 = pd.Series(l).rolling(20).min().values
            df.loc[idx, 'high_20'] = high20
            df.loc[idx, 'low_20'] = low20
            df.loc[idx, 'range_pos'] = np.where(
                (high20 - low20) > 0,
                (c - low20) / (high20 - low20),
                0.5
            )

            # N日跌幅
            df.loc[idx, 'drop_3d'] = (c / pd.Series(c).shift(3).values - 1)
            df.loc[idx, 'drop_5d'] = (c / pd.Series(c).shift(5).values - 1)

            # 换手率(从vol和circ_mv计算，补充NaN)
            cmv = grp['circ_mv'].values.astype(float)
            df.loc[idx, 'turn_calc'] = np.where(
                cmv > 0, (v * c / cmv), np.nan
            )

        # 仅返回target_date当天的行(即每组最后一行)
        result = df.groupby('ts_code').tail(1).copy()
        return result

    def get_today_data(self, target_date):
        """主入口：加载target_date的所有股票+指标。

        返回: DataFrame, 每个ts_code一行, 含所有OHLCV+指标列。
        """
        df_full = self.load_window(target_date)
        today_data = self.compute_indicators(df_full)
        return today_data
