"""
候诊时间预测服务
加载训练好的模型，提供单条和批量预测接口
"""

import logging
import numpy as np
import pandas as pd
from datetime import datetime

from model.train import ModelTrainer

logger = logging.getLogger(__name__)


class WaitTimePredictor:
    """候诊时间预测器"""

    def __init__(self):
        self.trainer = ModelTrainer()
        self.model_loaded = False

    def initialize(self) -> bool:
        """初始化：尝试加载已有模型"""
        self.model_loaded = self.trainer.load_model()
        if not self.model_loaded:
            logger.warning('模型未加载，请先训练模型')
        return self.model_loaded

    def train_and_load(self, df: pd.DataFrame) -> dict:
        """训练新模型并加载"""
        metrics = self.trainer.train(df)
        self.trainer.save_model()
        self.model_loaded = True
        return metrics

    def _build_input_features(self, department: str, date: str, time_slot: str,
                              hospital_level: str, booked_patients: int = 30) -> np.ndarray:
        """
        构建单条输入特征向量

        Args:
            department: 科室名称
            date: 就诊日期 (YYYY-MM-DD)
            time_slot: 时段 (上午/下午/晚间)
            hospital_level: 医院等级 (三甲/二甲/社区)
            booked_patients: 预约人数

        Returns:
            特征向量数组
        """
        # 解析日期特征
        try:
            dt = datetime.strptime(date, '%Y-%m-%d')
            weekday = dt.weekday()
            month = dt.month
            day_of_month = dt.day
        except (ValueError, TypeError):
            weekday = 0
            month = 6
            day_of_month = 15

        is_weekend = 1 if weekday >= 5 else 0

        # Label Encoding（使用训练时保存的编码器）
        encoders = self.trainer.label_encoders

        def safe_label_encode(col, val):
            le = encoders.get(col)
            if le is None:
                return 0
            try:
                return le.transform([val])[0]
            except ValueError:
                return 0

        dept_enc = safe_label_encode('department', department)
        slot_enc = safe_label_encode('time_slot', time_slot)
        level_enc = safe_label_encode('hospital_level', hospital_level)

        # 使用 DataFrame 保持特征名称（消除 sklearn 警告）
        feature_names = self.trainer.feature_names or [
            'department_encoded', 'time_slot_encoded', 'hospital_level_encoded',
            'booked_patients', 'weekday', 'month', 'day_of_month', 'is_weekend',
        ]

        raw_features = pd.DataFrame([[
            dept_enc, slot_enc, level_enc, booked_patients,
            weekday, month, day_of_month, is_weekend,
        ]], columns=feature_names)

        # 标准化
        if self.trainer.scaler is not None:
            raw_features = pd.DataFrame(
                self.trainer.scaler.transform(raw_features),
                columns=feature_names,
            )

        return raw_features

    def predict_single(self, department: str, date: str, time_slot: str,
                       hospital_level: str, booked_patients: int = 30) -> dict:
        """
        单条候诊时间预测

        Args:
            department: 科室名称
            date: 就诊日期
            time_slot: 时段
            hospital_level: 医院等级
            booked_patients: 预约人数

        Returns:
            预测结果字典
        """
        if not self.model_loaded:
            return {'error': '模型未加载，请先训练模型', 'predicted_wait': None}

        features = self._build_input_features(
            department, date, time_slot, hospital_level, booked_patients
        )

        predicted_wait = self.trainer.model.predict(features)[0]
        predicted_wait = max(1, round(predicted_wait, 1))

        # 使用森林中所有树的预测标准差作为不确定性度量
        # 单棵决策树不接受 DataFrame，转为 numpy array
        features_np = features.values if hasattr(features, 'values') else features
        tree_preds = np.array([tree.predict(features_np)[0]
                               for tree in self.trainer.model.estimators_])
        std_dev = float(tree_preds.std())
        confidence_lower = max(1, round(predicted_wait - 1.96 * std_dev, 1))
        confidence_upper = max(1, round(predicted_wait + 1.96 * std_dev, 1))

        # 确定候诊等级
        if predicted_wait <= 10:
            level = '较短'
            color = 'success'
        elif predicted_wait <= 25:
            level = '中等'
            color = 'warning'
        elif predicted_wait <= 40:
            level = '较长'
            color = 'orange'
        else:
            level = '很长'
            color = 'danger'

        return {
            'predicted_wait': predicted_wait,
            'confidence_interval': [confidence_lower, confidence_upper],
            'std_dev': round(std_dev, 2),
            'wait_level': level,
            'wait_color': color,
            'input': {
                'department': department,
                'date': date,
                'time_slot': time_slot,
                'hospital_level': hospital_level,
                'booked_patients': booked_patients,
            },
        }

    def predict_batch(self, scenarios: list) -> list:
        """
        批量预测

        Args:
            scenarios: 场景列表，每个场景为 dict

        Returns:
            预测结果列表
        """
        return [self.predict_single(**scenario) for scenario in scenarios]

    def predict_time_slots(self, department: str, date: str, hospital_level: str,
                           booked_patients: int = 30) -> list:
        """
        预测某科室某日各时段的候诊时间

        Args:
            department: 科室名称
            date: 就诊日期
            hospital_level: 医院等级
            booked_patients: 预约人数

        Returns:
            各时段预测结果列表
        """
        time_slots = ['上午', '下午', '晚间']
        results = []
        for slot in time_slots:
            result = self.predict_single(department, date, slot, hospital_level, booked_patients)
            result['time_slot'] = slot
            results.append(result)

        # 按候诊时间排序
        results.sort(key=lambda x: x['predicted_wait'] or 999)

        return results
