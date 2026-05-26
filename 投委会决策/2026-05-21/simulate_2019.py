#!/usr/bin/env python3
"""Promise v3.2 2019 Weekly Simulation - uses real weekly K-line data"""
import json, math

# ========== REAL WEEKLY DATA (qfq) ==========
cyb_data = [
["2019-01-04",1.195,1.152,1.199,24626123],["2019-01-11",1.209,1.193,1.232,30418244],
["2019-01-18",1.216,1.189,1.224,29166641],["2019-01-25",1.214,1.194,1.231,28687377],
["2019-02-01",1.221,1.172,1.227,35530728],["2019-02-15",1.302,1.223,1.314,42706868],
["2019-02-22",1.406,1.308,1.406,49106207],["2019-03-01",1.500,1.416,1.519,55388554],
["2019-03-08",1.584,1.525,1.648,72282468],["2019-03-15",1.589,1.556,1.715,93105498],
["2019-03-22",1.621,1.581,1.655,56958514],["2019-03-29",1.624,1.546,1.627,43169613],
["2019-04-04",1.701,1.635,1.710,32890868],["2019-04-12",1.624,1.611,1.716,34319056],
["2019-04-19",1.645,1.568,1.655,32924617],["2019-04-26",1.589,1.584,1.649,32437062],
["2019-04-30",1.553,1.540,1.594,14374687],["2019-05-10",1.465,1.402,1.497,56651486],
["2019-05-17",1.416,1.411,1.472,32062246],["2019-05-24",1.384,1.377,1.441,32375498],
["2019-05-31",1.425,1.383,1.445,31632933],["2019-06-06",1.363,1.355,1.438,23335756],
["2019-06-14",1.397,1.356,1.432,33540697],["2019-06-21",1.473,1.383,1.494,46047842],
["2019-06-28",1.457,1.426,1.473,31533232],["2019-07-05",1.492,1.469,1.518,27956761],
["2019-07-12",1.465,1.439,1.488,19039205],["2019-07-19",1.486,1.441,1.505,28467619],
["2019-07-26",1.506,1.453,1.511,20834360],["2019-08-02",1.501,1.481,1.536,21008008],
["2019-08-09",1.450,1.423,1.509,21602172],["2019-08-16",1.512,1.451,1.527,21355291],
["2019-08-23",1.555,1.524,1.573,25637982],["2019-08-30",1.549,1.529,1.586,24182994],
["2019-09-06",1.631,1.550,1.647,21559685],["2019-09-12",1.646,1.628,1.672,17387813],
["2019-09-20",1.638,1.607,1.658,20472810],["2019-09-27",1.587,1.560,1.642,20978438],
["2019-09-30",1.570,1.565,1.590,2764847],["2019-10-11",1.606,1.543,1.615,16949829],
["2019-10-18",1.589,1.582,1.630,16540704],["2019-10-25",1.616,1.570,1.616,16995866],
["2019-11-01",1.625,1.602,1.646,16253836],["2019-11-08",1.645,1.624,1.666,16193548],
["2019-11-15",1.614,1.593,1.641,12099415],["2019-11-22",1.614,1.603,1.679,18049044],
["2019-11-29",1.600,1.585,1.622,13497402],["2019-12-06",1.662,1.586,1.662,13781715],
["2019-12-13",1.693,1.645,1.695,14049728],["2019-12-20",1.708,1.686,1.741,16167899],
["2019-12-27",1.698,1.667,1.737,14770584]]

jj_data = [
["2019-01-04",0.646,0.611,0.647,2257388],["2019-01-11",0.665,0.649,0.673,5104731],
["2019-01-18",0.656,0.649,0.666,2498726],["2019-01-25",0.655,0.645,0.663,1989963],
["2019-02-01",0.650,0.632,0.662,2149616],["2019-02-15",0.678,0.651,0.688,3022621],
["2019-02-22",0.719,0.682,0.725,4870425],["2019-03-01",0.763,0.726,0.782,10863621],
["2019-03-08",0.767,0.762,0.801,8709681],["2019-03-15",0.782,0.770,0.842,9937287],
["2019-03-22",0.805,0.776,0.813,6093085],["2019-03-29",0.819,0.779,0.862,15795842],
["2019-04-04",0.869,0.823,0.884,11592234],["2019-04-12",0.826,0.817,0.888,7599241],
["2019-04-19",0.842,0.807,0.852,6328241],["2019-04-26",0.775,0.773,0.848,5866823],
["2019-04-30",0.759,0.751,0.780,1479538],["2019-05-10",0.747,0.691,0.747,8001730],
["2019-05-17",0.728,0.724,0.756,5506099],["2019-05-24",0.719,0.717,0.755,4186347],
["2019-05-31",0.739,0.717,0.751,4380790],["2019-06-06",0.698,0.696,0.751,4087000],
["2019-06-14",0.713,0.698,0.736,4777851],["2019-06-21",0.740,0.698,0.743,6919110],
["2019-06-28",0.738,0.725,0.756,5025980],["2019-07-05",0.778,0.748,0.799,8847321],
["2019-07-12",0.747,0.741,0.776,5270591],["2019-07-19",0.758,0.744,0.774,4999886],
["2019-07-26",0.778,0.735,0.779,7505020],["2019-08-02",0.757,0.752,0.786,6369096],
["2019-08-09",0.727,0.721,0.770,7522302],["2019-08-16",0.745,0.723,0.751,5985161],
["2019-08-23",0.775,0.747,0.783,7713249],["2019-08-30",0.809,0.758,0.814,12266003],
["2019-09-06",0.855,0.816,0.858,18427396],["2019-09-12",0.846,0.838,0.876,9339811],
["2019-09-20",0.814,0.809,0.851,8307091],["2019-09-27",0.773,0.765,0.819,8170993],
["2019-09-30",0.766,0.765,0.779,1136282],["2019-10-11",0.767,0.750,0.772,4191888],
["2019-10-18",0.740,0.740,0.778,5115402],["2019-10-25",0.745,0.729,0.749,3987555],
["2019-11-01",0.743,0.735,0.759,3962201],["2019-11-08",0.742,0.735,0.765,6090724],
["2019-11-15",0.716,0.713,0.744,3513930],["2019-11-22",0.726,0.712,0.735,4285439],
["2019-11-29",0.725,0.717,0.727,3086666],["2019-12-06",0.745,0.720,0.746,4810930],
["2019-12-13",0.745,0.736,0.747,4673586],["2019-12-20",0.754,0.742,0.775,8216270],
["2019-12-27",0.752,0.737,0.762,6359401]]

gold_data = [
["2019-01-04",2.853,2.821,2.883,8091010],["2019-01-11",2.805,2.800,2.843,18700180],
["2019-01-18",2.811,2.795,2.813,18086031],["2019-01-25",2.797,2.791,2.810,9975398],
["2019-02-01",2.852,2.819,2.854,10475899],["2019-02-15",2.861,2.839,2.861,16921893],
["2019-02-22",2.860,2.859,2.909,16916650],["2019-03-01",2.826,2.821,2.867,18391519],
["2019-03-08",2.799,2.767,2.800,32685336],["2019-03-15",2.811,2.798,2.826,30924600],
["2019-03-22",2.833,2.803,2.840,31194676],["2019-03-29",2.788,2.786,2.858,31015661],
["2019-04-04",2.798,2.787,2.808,25146680],["2019-04-12",2.800,2.799,2.832,31103512],
["2019-04-19",2.762,2.749,2.791,36198543],["2019-04-26",2.773,2.750,2.777,37330038],
["2019-04-30",2.777,2.768,2.785,10479888],["2019-05-10",2.808,2.786,2.820,20861980],
["2019-05-17",2.854,2.821,2.865,15241103],["2019-05-24",2.856,2.828,2.858,12177286],
["2019-05-31",2.878,2.841,2.879,13078604],["2019-06-06",2.962,2.906,2.966,12140591],
["2019-06-14",3.022,2.937,3.024,19328092],["2019-06-21",3.079,2.978,3.107,21168792],
["2019-06-28",3.109,3.071,3.185,19830333],["2019-07-05",3.125,3.029,3.177,17447172],
["2019-07-12",3.111,3.075,3.148,10897579],["2019-07-19",3.177,3.099,3.190,9537197],
["2019-07-26",3.134,3.123,3.159,9081252],["2019-08-02",3.184,3.110,3.190,11625047],
["2019-08-09",3.403,3.238,3.420,18204152],["2019-08-16",3.419,3.366,3.469,18382372],
["2019-08-23",3.398,3.382,3.419,14829206],["2019-08-30",3.508,3.495,3.566,14397895],
["2019-09-06",3.429,3.424,3.560,14026622],["2019-09-12",3.404,3.371,3.448,11510024],
["2019-09-20",3.412,3.385,3.416,12204389],["2019-09-27",3.404,3.400,3.482,14006478],
["2019-09-30",3.396,3.386,3.403,1436800],["2019-10-11",3.405,3.385,3.445,7643885],
["2019-10-18",3.371,3.345,3.377,14325802],["2019-10-25",3.398,3.349,3.400,16010625],
["2019-11-01",3.387,3.300,3.398,11106682],["2019-11-08",3.269,3.250,3.392,13467726],
["2019-11-15",3.268,3.228,3.277,13090632],["2019-11-22",3.287,3.268,3.310,16661539],
["2019-11-29",3.265,3.247,3.278,13362754],["2019-12-06",3.297,3.268,3.338,13315087],
["2019-12-13",3.261,3.259,3.313,14090151],["2019-12-20",3.302,3.281,3.303,16882385],
["2019-12-27",3.363,3.300,3.382,18069877]]

# 2018 data for 52-week calculations (needed for early 2019)
cyb_2018 = [["2018-01-05",1.696],["2018-01-12",1.685],["2018-01-19",1.630],["2018-01-26",1.720],
["2018-02-02",1.607],["2018-02-09",1.502],["2018-02-14",1.549],["2018-02-23",1.572],
["2018-03-02",1.669],["2018-03-09",1.755],["2018-03-16",1.716],["2018-03-23",1.622],
["2018-03-30",1.791],["2018-04-04",1.732],["2018-04-13",1.721],["2018-04-20",1.684],
["2018-04-27",1.707],["2018-05-04",1.712],["2018-05-11",1.734],["2018-05-18",1.731],
["2018-05-25",1.705],["2018-06-01",1.620],["2018-06-08",1.620],["2018-06-15",1.554],
["2018-06-22",1.466],["2018-06-29",1.524],["2018-07-06",1.464],["2018-07-13",1.542],
["2018-07-20",1.535],["2018-07-27",1.518],["2018-08-03",1.414],["2018-08-10",1.437],
["2018-08-17",1.369],["2018-08-24",1.382],["2018-08-31",1.369],["2018-09-07",1.360],
["2018-09-14",1.304],["2018-09-21",1.343],["2018-09-28",1.346],["2018-10-12",1.206],
["2018-10-19",1.189],["2018-10-26",1.203],["2018-11-02",1.291],["2018-11-09",1.260],
["2018-11-16",1.332],["2018-11-23",1.248],["2018-11-30",1.264],["2018-12-07",1.275],
["2018-12-14",1.248],["2018-12-21",1.213],["2018-12-28",1.194]]

jj_2018 = [["2018-01-05",0.851],["2018-01-12",0.836],["2018-01-19",0.812],["2018-01-26",0.830],
["2018-02-02",0.769],["2018-02-09",0.705],["2018-02-14",0.724],["2018-02-23",0.740],
["2018-03-02",0.788],["2018-03-09",0.814],["2018-03-16",0.796],["2018-03-23",0.772],
["2018-03-30",0.851],["2018-04-04",0.856],["2018-04-13",0.855],["2018-04-20",0.885],
["2018-04-27",0.843],["2018-05-04",0.837],["2018-05-11",0.828],["2018-05-18",0.817],
["2018-05-25",0.810],["2018-06-01",0.751],["2018-06-08",0.740],["2018-06-15",0.693],
["2018-06-22",0.664],["2018-06-29",0.695],["2018-07-06",0.699],["2018-07-13",0.712],
["2018-07-20",0.712],["2018-07-27",0.732],["2018-08-03",0.665],["2018-08-10",0.682],
["2018-08-17",0.661],["2018-08-24",0.672],["2018-08-31",0.685],["2018-09-07",0.717],
["2018-09-14",0.712],["2018-09-21",0.721],["2018-09-28",0.714],["2018-10-12",0.636],
["2018-10-19",0.619],["2018-10-26",0.631],["2018-11-02",0.660],["2018-11-09",0.646],
["2018-11-16",0.676],["2018-11-23",0.646],["2018-11-30",0.653],["2018-12-07",0.656],
["2018-12-14",0.646],["2018-12-21",0.620],["2018-12-28",0.616]]

gold_2018 = [["2018-01-05",2.728],["2018-01-12",2.774],["2018-01-19",2.751],["2018-01-26",2.767],
["2018-02-02",2.731],["2018-02-09",2.692],["2018-02-14",2.730],["2018-02-23",2.712],
["2018-03-02",2.700],["2018-03-09",2.700],["2018-03-16",2.688],["2018-03-23",2.741],
["2018-03-30",2.692],["2018-04-04",2.712],["2018-04-13",2.714],["2018-04-20",2.722],
["2018-04-27",2.692],["2018-05-04",2.687],["2018-05-11",2.693],["2018-05-18",2.644],
["2018-05-25",2.678],["2018-06-01",2.680],["2018-06-08",2.664],["2018-06-15",2.682],
["2018-06-22",2.653],["2018-06-29",2.661],["2018-07-06",2.680],["2018-07-13",2.665],
["2018-07-20",2.655],["2018-07-27",2.669],["2018-08-03",2.663],["2018-08-10",2.656],
["2018-08-17",2.598],["2018-08-24",2.628],["2018-08-31",2.646],["2018-09-07",2.642],
["2018-09-14",2.656],["2018-09-21",2.657],["2018-09-28",2.623],["2018-10-12",2.702],
["2018-10-19",2.734],["2018-10-26",2.757],["2018-11-02",2.731],["2018-11-09",2.718],
["2018-11-16",2.707],["2018-11-23",2.731],["2018-11-30",2.732],["2018-12-07",2.738],
["2018-12-14",2.745],["2018-12-21",2.788],["2018-12-28",2.826]]

def ma(data, idx, n):
    """MA of close prices, idx is index in 2019 data, look back n weeks"""
    if idx + 1 < n:
        return None
    vals = [data[i][1] for i in range(idx - n + 1, idx + 1)]
    return sum(vals) / n

def pos52(data_2019, data_2018, idx):
    """52-week position: (close - 52w_low) / (52w_high - 52w_low)"""
    # Collect past ~52 weeks of data
    all_closes = []
    # Add 2018 data
    for d in data_2018:
        all_closes.append(d[1])
    # Add 2019 data up to idx
    for i in range(idx + 1):
        all_closes.append(data_2019[i][1])
    # Take last 52 (or fewer if not enough)
    window = all_closes[-52:] if len(all_closes) >= 52 else all_closes
    h52 = max(window)
    l52 = min(window)
    close = data_2019[idx][1]
    if h52 == l52:
        return 50.0
    return (close - l52) / (h52 - l52) * 100

def momentum(data_2019, idx, n=4):
    """n-week momentum %"""
    if idx < n:
        # Use earliest available
        prev_close = data_2019[0][1]
    else:
        prev_close = data_2019[idx - n][1]
    close = data_2019[idx][1]
    return (close - prev_close) / prev_close * 100

def vol_ratio(data_2019, idx, short_n=4, long_n=12):
    """Volume ratio: short-term avg / long-term avg"""
    if idx < long_n:
        return 1.0
    short_vols = [data_2019[i][4] for i in range(max(0, idx - short_n + 1), idx + 1)]
    long_vols = [data_2019[i][4] for i in range(max(0, idx - long_n + 1), idx + 1)]
    s_avg = sum(short_vols) / len(short_vols)
    l_avg = sum(long_vols) / len(long_vols)
    if l_avg == 0:
        return 1.0
    return s_avg / l_avg

def score_a_share(data_2019, data_2018, idx, name, other_scores):
    """Seven-dimension scoring for A-share ETFs"""
    close = data_2019[idx][1]
    p52 = pos52(data_2019, data_2018, idx)
    mom = momentum(data_2019, idx, 4)
    vr = vol_ratio(data_2019, idx)

    # 1. Trend (25)
    ma5 = ma(data_2019, idx, 5) or close
    ma20 = ma(data_2019, idx, 20) or close
    ma60 = ma(data_2019, idx, 40) or close  # approximate with 40 if <60 available
    if ma5 > ma20 > ma60:
        trend_ma = 10
    elif ma5 > ma20:
        trend_ma = 6
    elif ma5 < ma20 < ma60:
        trend_ma = 0
    else:
        trend_ma = 3
    trend_price = 5 if close > ma20 else (3 if close > ma20 * 0.97 else 0)
    trend_mom = 10 if mom > 5 else (6 if mom > 0 else (3 if mom > -5 else 0))
    trend = trend_ma + trend_price + trend_mom

    # 2. Capital flow (25)
    cap_vol = 10 if vr > 1.3 else (7 if vr > 1.0 else (4 if vr > 0.7 else 0))
    # Price-volume: check if price up + volume up
    if idx >= 1:
        prev_close = data_2019[idx-1][1]
        prev_vol = data_2019[idx-1][4]
        cur_vol = data_2019[idx][4]
        price_up = close > prev_close
        vol_up = cur_vol > prev_vol
        if price_up and vol_up:
            cap_pv = 8
        elif price_up and not vol_up:
            cap_pv = 5
        elif not price_up and not vol_up:
            cap_pv = 5
        else:
            cap_pv = 0
    else:
        cap_pv = 5
    cap_turn = 7 if vr > 1.5 else (4 if vr > 0.8 else 2)
    capital = cap_vol + cap_pv + cap_turn

    # 3. Valuation (15)
    if p52 < 20:
        val = 15
    elif p52 < 40:
        val = 10
    elif p52 < 60:
        val = 6
    elif p52 < 80:
        val = 3
    else:
        val = 0

    # 4. Policy (15) — baseline + macro adjustments
    policy = 8  # baseline
    # Add known 2019 policies based on dates
    date = data_2019[idx][0]
    if "2019-01" <= date <= "2019-04":
        policy += 2  # trade talk optimism + 科创板 + 降准
    if "2019-08" <= date <= "2019-09" and name == "军工":
        policy += 5  # 70周年阅兵
    if "2019-11" <= date:
        policy += 2  # Phase 1 deal expectation
    if "2019-05" <= date <= "2019-06":
        policy -= 3  # trade war re-escalation
    policy = max(0, min(15, policy))

    # 5. Rotation (10) — relative momentum rank
    # other_scores is list of (name, momentum) for peers
    if other_scores:
        peers_mom = [s[1] for s in other_scores]
        all_mom = [mom] + peers_mom
        sorted_mom = sorted(all_mom, reverse=True)
        rank = sorted_mom.index(mom)
        rotation = 10 if rank == 0 else (6 if rank == 1 else 3)
    else:
        rotation = 6

    # 6. Sentiment (5) — based on weekly volatility
    if idx >= 4:
        recent_volatility = sum(abs(data_2019[i][1] - data_2019[i-1][1]) / data_2019[i-1][1]
                              for i in range(max(1, idx-4), idx+1)) / min(5, idx+1)
        if recent_volatility < 0.02:
            sentiment = 3
        elif recent_volatility < 0.05:
            sentiment = 3
        elif recent_volatility < 0.08:
            sentiment = 2
        else:
            sentiment = 1
    else:
        sentiment = 3

    # 7. External risk (5)
    ext_risk = 4  # baseline
    if "2019-05" <= date <= "2019-06":
        ext_risk = 2  # trade war tweet
    if "2019-08-01" <= date <= "2019-09-01":
        ext_risk = 2  # 3000亿 tariff threat + FX manipulator
    if "2019-12" <= date:
        ext_risk = 4  # Phase 1 deal

    total = trend + capital + val + policy + rotation + sentiment + ext_risk
    return {"total": total, "trend": trend, "capital": capital, "val": val,
            "policy": policy, "rotation": rotation, "sentiment": sentiment,
            "ext_risk": ext_risk, "p52": p52, "mom": mom, "ma5": ma5, "ma20": ma20}

def score_gold(data_2019, data_2018, idx):
    """Five-dimension modified card for gold ETF (max 75, convert to 100)"""
    close = data_2019[idx][1]
    p52 = pos52(data_2019, data_2018, idx)
    mom = momentum(data_2019, idx, 4)
    vr = vol_ratio(data_2019, idx)

    # 1. Trend (30)
    ma5 = ma(data_2019, idx, 5) or close
    ma20 = ma(data_2019, idx, 20) or close
    trend_ma = 12 if ma5 > ma20 else (8 if ma5 > ma20 * 0.98 else (4 if ma5 < ma20 else 2))
    trend_mom = 18 if mom > 3 else (12 if mom > 0 else (6 if mom > -3 else 0))
    trend = trend_ma + trend_mom

    # 2. Capital (25)
    cap_vol = 12 if vr > 1.3 else (8 if vr > 1.0 else (5 if vr > 0.7 else 2))
    cap_pv = 8 if close > ma20 else (5 if close > ma20 * 0.97 else 3)
    if idx >= 1:
        cap_flow = 5 if data_2019[idx][4] > data_2019[idx-1][4] else 3
    else:
        cap_flow = 3
    capital = cap_vol + cap_pv + cap_flow

    # 3. Valuation (25)
    if p52 < 25:
        val = 25
    elif p52 < 50:
        val = 18
    elif p52 < 70:
        val = 10
    elif p52 < 85:
        val = 4
    else:
        val = 0

    # 4. Sentiment (10)
    if idx >= 4:
        recent_vol = sum(abs(data_2019[i][1] - data_2019[i-1][1]) / data_2019[i-1][1]
                        for i in range(max(1, idx-4), idx+1)) / min(5, idx+1)
        sentiment = 6 if recent_vol < 0.02 else (4 if recent_vol < 0.04 else 2)
    else:
        sentiment = 4

    # 5. External risk (10)
    date = data_2019[idx][0]
    ext_risk = 7  # baseline
    if "2019-05" <= date <= "2019-06":
        ext_risk = 9  # gold benefits from risk-off
    if "2019-08" <= date <= "2019-09":
        ext_risk = 10  # trade war + FX risk = gold bull
    if "2019-12" <= date:
        ext_risk = 6  # Phase 1 deal reduces gold appeal

    total75 = trend + capital + val + sentiment + ext_risk
    total100 = round(total75 / 75 * 100)
    return {"total": total100, "trend": trend, "capital": capital, "val": val,
            "sentiment": sentiment, "ext_risk": ext_risk, "p52": p52, "mom": mom,
            "ma5": ma5, "ma20": ma20}

def check_gates(scores, is_gold=False):
    """Check gate triggers"""
    gates = []
    p52 = scores["p52"]
    if p52 < 10:
        gates.append("B(min30%)")
    if p52 > 85:
        gates.append("E(max40%)")
    if not is_gold and scores["total"] >= 70:
        pass  # no special gate
    return gates

def is_monthly_rebalance_week(dates, idx):
    """Check if this is the first Friday of the month"""
    date = dates[idx][0]
    month = int(date[5:7])
    if idx == 0:
        return True
    prev_date = dates[idx-1][0]
    prev_month = int(prev_date[5:7])
    return month != prev_month

# ========== SIMULATION ==========
initial_capital = 20000
cash = initial_capital
holdings = {}  # {code: {"shares": int, "avg_cost": float}}
trades = []
max_drawdown_val = initial_capital
peak_val = initial_capital
portfolio_history = []

n_weeks = len(cyb_data)
last_monthly_idx = -1  # track last monthly rebalance

for idx in range(n_weeks):
    date = cyb_data[idx][0]

    # Score all ETFs
    # For rotation scoring, we need peer momentum
    cyb_mom = momentum(cyb_data, idx, 4)
    jj_mom = momentum(jj_data, idx, 4)

    s_cyb = score_a_share(cyb_data, cyb_2018, idx, "创业板",
                          [("军工", jj_mom), ("黄金", momentum(gold_data, idx, 4))])
    s_jj = score_a_share(jj_data, jj_2018, idx, "军工",
                         [("创业板", cyb_mom), ("黄金", momentum(gold_data, idx, 4))])
    s_gold = score_gold(gold_data, gold_2018, idx)

    g_cyb = check_gates(s_cyb)
    g_jj = check_gates(s_jj)
    g_gold = check_gates(s_gold, is_gold=True)

    # Current portfolio value
    port_val = cash
    for code, h in holdings.items():
        if code == "159915":
            px = cyb_data[idx][1]
        elif code == "512660":
            px = jj_data[idx][1]
        elif code == "518880":
            px = gold_data[idx][1]
        port_val += h["shares"] * px

    if port_val > peak_val:
        peak_val = port_val
    drawdown = (peak_val - port_val) / peak_val if peak_val > 0 else 0
    if drawdown > 0:
        max_drawdown_val = min(max_drawdown_val, port_val)
    # Actually track max drawdown
    if idx == 0:
        max_dd = 0
        prev_peak = port_val
        max_dd_pct = 0
    if port_val > prev_peak:
        prev_peak = port_val
    dd_pct = (prev_peak - port_val) / prev_peak * 100 if prev_peak > 0 else 0
    max_dd_pct = max(max_dd_pct, dd_pct)

    # Monthly rebalance check
    is_monthly = is_monthly_rebalance_week(cyb_data, idx)

    if is_monthly and idx > last_monthly_idx:
        last_monthly_idx = idx
        # Decision logic based on scores

        # Determine target allocation
        # Position center: 50%, adjust based on scores
        target_weights = {}

        # Simple allocation rule:
        # Score >= 65: target 30% (max per ETF)
        # Score >= 55: target 20%
        # Score >= 40: target 10%
        # Score < 40: target 0%

        # But respect gates:
        # B gate: min 30%
        # E gate: max 40%

        # Gate B overrides
        if "B(min30%)" in g_cyb:
            target_weights["159915"] = min(30, 30)  # target 30% but cap at 30%
        elif s_cyb["total"] >= 65:
            target_weights["159915"] = 30
        elif s_cyb["total"] >= 55:
            target_weights["159915"] = 20
        elif s_cyb["total"] >= 40:
            target_weights["159915"] = 10
        else:
            target_weights["159915"] = 0

        if "B(min30%)" in g_jj:
            target_weights["512660"] = 30
        elif s_jj["total"] >= 65:
            target_weights["512660"] = 30
        elif s_jj["total"] >= 55:
            target_weights["512660"] = 20
        elif s_jj["total"] >= 40:
            target_weights["512660"] = 10
        else:
            target_weights["512660"] = 0

        # Gold uses different thresholds (lower because five-dim card)
        if s_gold["total"] >= 55:
            target_weights["518880"] = min(25, 30)  # cap at 25% (non-A-share)
        elif s_gold["total"] >= 45:
            target_weights["518880"] = 15
        elif s_gold["total"] >= 35:
            target_weights["518880"] = 10
        else:
            target_weights["518880"] = 0

        # E gate caps
        if "E(max40%)" in g_cyb:
            target_weights["159915"] = min(target_weights["159915"], 40)
        if "E(max40%)" in g_jj:
            target_weights["512660"] = min(target_weights["512660"], 40)
        if "E(max40%)" in g_gold:
            target_weights["518880"] = min(target_weights["518880"], 40)

        # Cap total position at 90%
        total_target = sum(target_weights.values())
        if total_target > 90:
            scale = 90 / total_target
            for k in target_weights:
                target_weights[k] = int(target_weights[k] * scale)

        # Execute trades to reach targets
        # Note: simplified batch approach - execute all in one step for simulation
        # In reality would be 3 batches with 5-day intervals

        for code, target_w in target_weights.items():
            if code == "159915":
                px = cyb_data[idx][1]
            elif code == "512660":
                px = jj_data[idx][1]
            elif code == "518880":
                px = gold_data[idx][1]
            else:
                continue

            target_val = port_val * target_w / 100
            current_shares = holdings.get(code, {}).get("shares", 0)
            current_val = current_shares * px

            diff_val = target_val - current_val

            if abs(diff_val) > px * 1.5:  # only trade if more than ~1 share
                shares_to_trade = int(abs(diff_val) / px)
                if code == "518880":
                    shares_to_trade = int(shares_to_trade / 100) * 100  # gold ETF 100 shares = 1 lot
                else:
                    shares_to_trade = int(shares_to_trade / 100) * 100

                if shares_to_trade >= 100 and diff_val > 0:  # buy
                    cost = shares_to_trade * px
                    if cost <= cash:
                        cash -= cost
                        if code not in holdings:
                            holdings[code] = {"shares": shares_to_trade, "avg_cost": px}
                        else:
                            h = holdings[code]
                            total_cost = h["shares"] * h["avg_cost"] + cost
                            h["shares"] += shares_to_trade
                            h["avg_cost"] = total_cost / h["shares"]
                        trades.append({"date": date, "code": code, "action": "BUY",
                                      "shares": shares_to_trade, "price": px, "amount": cost})

                elif shares_to_trade >= 100 and diff_val < 0:  # sell
                    if code in holdings and holdings[code]["shares"] >= shares_to_trade:
                        proceeds = shares_to_trade * px
                        cash += proceeds
                        holdings[code]["shares"] -= shares_to_trade
                        if holdings[code]["shares"] == 0:
                            del holdings[code]
                        trades.append({"date": date, "code": code, "action": "SELL",
                                      "shares": shares_to_trade, "price": px, "amount": proceeds})

    # Record portfolio snapshot
    portfolio_history.append({"date": date, "value": port_val, "cash": cash})

# ========== FINAL RESULTS ==========
final_date = cyb_data[-1][0]
final_val = port_val
total_return = (final_val - initial_capital) / initial_capital * 100

# Count trades
buy_trades = [t for t in trades if t["action"] == "BUY"]
sell_trades = [t for t in trades if t["action"] == "SELL"]

# Benchmark: equal-weight buy-and-hold
cyb_return = (cyb_data[-1][1] - cyb_data[0][1]) / cyb_data[0][1] * 100
jj_return = (jj_data[-1][1] - jj_data[0][1]) / jj_data[0][1] * 100
gold_return = (gold_data[-1][1] - gold_data[0][1]) / gold_data[0][1] * 100
bench_return = (cyb_return + jj_return + gold_return) / 3

print("="*60)
print(f"Promise v3.2 2019 Weekly Simulation (Real K-line Data)")
print("="*60)
print(f"Start: 2019-01-04 | End: {final_date}")
print(f"Initial: ¥{initial_capital:,.0f} | Final: ¥{final_val:,.0f}")
print(f"Return: {total_return:+.1f}% | Benchmark(equal): {bench_return:+.1f}%")
print(f"Max Drawdown: {max_dd_pct:.1f}%")
print(f"Total Trades: {len(trades)} (buy: {len(buy_trades)}, sell: {len(sell_trades)})")
print(f"Cash remaining: ¥{cash:,.0f}")
print()
print("Holdings at year end:")
for code, h in holdings.items():
    if code == "159915":
        px = cyb_data[-1][1]
        name = "创业板"
    elif code == "512660":
        px = jj_data[-1][1]
        name = "军工"
    elif code == "518880":
        px = gold_data[-1][1]
        name = "黄金"
    val = h["shares"] * px
    pnl = (px - h["avg_cost"]) * h["shares"]
    print(f"  {name}({code}): {h['shares']}shares, cost=¥{h['avg_cost']:.3f}, px=¥{px:.3f}, val=¥{val:,.0f}, pnl=¥{pnl:+,.0f}")

print()
print("Trades:")
for t in trades:
    print(f"  {t['date']} {t['action']:4s} {t['code']} x{t['shares']} @{t['price']:.3f} = ¥{t['amount']:,.0f}")

# Output key stats
print()
print("KEY STATS:")
print(f"  year_end_nav: {final_val:.0f}")
print(f"  return_pct: {total_return:.1f}")
print(f"  max_drawdown_pct: {max_dd_pct:.1f}")
print(f"  total_trades: {len(trades)}")
print(f"  benchmark_return: {bench_return:.1f}")
