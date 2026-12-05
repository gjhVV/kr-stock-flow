
def clean_json_values(data):

    # 결측값
    if data is None:
        return None

    if data is pd.NA or data is pd.NaT:
        return None

    # NumPy 배열
    if isinstance(data, np.ndarray):
        return clean_json_values(data.tolist())

    # Pandas Series
    if isinstance(data, pd.Series):
        return clean_json_values(data.tolist())

    # Pandas Timestamp
    if isinstance(data, pd.Timestamp):
        if pd.isna(data):
            return None
        return data.isoformat()

    # 딕셔너리
    if isinstance(data, dict):
        return {
            str(k): clean_json_values(v)
            for k, v in data.items()
        }

    # 리스트 및 튜플
    if isinstance(data, (list, tuple)):
        return [
            clean_json_values(v)
            for v in data
        ]

    # NumPy Boolean
    if isinstance(data, np.bool_):
        return bool(data)

    # NumPy 정수
    if isinstance(data, np.integer):
        return int(data)

    # 정수
    if isinstance(data, int):
        return data

    # 실수 및 NumPy 실수
    if isinstance(data, (float, np.floating)):

        value = float(data)

        if not math.isfinite(value):
            return None

        return value

    return data
