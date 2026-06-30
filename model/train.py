"""
随机森林回归模型训练模块
包含特征工程、超参调优、交叉验证、模型评估与持久化
"""

import os
import logging
import joblib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')  # 非交互式后端
import matplotlib.pyplot as plt
import seaborn as sns

from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split, GridSearchCV, cross_val_score
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from config import (
    RF_PARAM_GRID, CV_FOLDS, TEST_SIZE, RANDOM_STATE,
    MODEL_PATH, ENCODER_PATH, SCALER_PATH, DATA_DIR,
    DEPARTMENTS, HOSPITAL_LEVELS, TIME_SLOTS,
)

logger = logging.getLogger(__name__)


class ModelTrainer:
    """随机森林模型训练器"""

    def __init__(self):
        self.model: RandomForestRegressor = None
        self.label_encoders: dict = {}
        self.scaler: StandardScaler = None
        self.feature_names: list = []
        self.training_metrics: dict = {}
        self.feature_importance: dict = {}

    def _feature_engineering(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        特征工程：对原始数据进行编码和特征构建

        Args:
            df: 原始数据

        Returns:
            处理后的特征矩阵和目标值
        """
        df = df.copy()

        # 确保必需字段存在
        required = ['department', 'time_slot', 'hospital_level', 'booked_patients', 'wait_minutes']
        for col in required:
            if col not in df.columns:
                raise ValueError(f'数据缺少必需字段: {col}')

        # 日期特征提取
        if 'date' in df.columns:
            df['date'] = pd.to_datetime(df['date'], errors='coerce')
            df['weekday'] = df['date'].dt.weekday.fillna(0).astype(int)
            df['month'] = df['date'].dt.month.fillna(1).astype(int)
            df['day_of_month'] = df['date'].dt.day.fillna(15).astype(int)

        # 确保有 weekday，如果没有就建一个
        if 'weekday' not in df.columns:
            df['weekday'] = 0
        if 'month' not in df.columns:
            df['month'] = 6
        if 'day_of_month' not in df.columns:
            df['day_of_month'] = 15

        # 是否为周末
        df['is_weekend'] = df['weekday'].apply(lambda x: 1 if x >= 5 else 0)

        # Label Encoding 类别特征
        self.label_encoders = {}

        categorical_cols = ['department', 'time_slot', 'hospital_level']
        for col in categorical_cols:
            le = LabelEncoder()
            df[f'{col}_encoded'] = le.fit_transform(df[col].astype(str))
            self.label_encoders[col] = le

        # 构建特征矩阵
        self.feature_names = [
            'department_encoded',
            'time_slot_encoded',
            'hospital_level_encoded',
            'booked_patients',
            'weekday',
            'month',
            'day_of_month',
            'is_weekend',
        ]

        X = df[self.feature_names].copy()

        # 特征标准化
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)
        X = pd.DataFrame(X_scaled, columns=self.feature_names)

        # 目标值
        y = df['wait_minutes'].values

        return X, y

    def train(self, df: pd.DataFrame, use_grid_search: bool = True) -> dict:
        """
        训练随机森林回归模型

        Args:
            df: 训练数据
            use_grid_search: 是否使用网格搜索调参

        Returns:
            训练指标字典
        """
        logger.info('开始特征工程...')
        X, y = self._feature_engineering(df)

        logger.info(f'特征维度: {X.shape}, 样本数: {len(y)}')

        # 划分训练集和测试集
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=TEST_SIZE, random_state=RANDOM_STATE
        )

        if use_grid_search:
            logger.info('使用 GridSearchCV 进行超参调优...')
            base_rf = RandomForestRegressor(random_state=RANDOM_STATE, n_jobs=-1)

            grid_search = GridSearchCV(
                base_rf,
                RF_PARAM_GRID,
                cv=CV_FOLDS,
                scoring='neg_mean_absolute_error',
                n_jobs=-1,
                verbose=1,
            )
            grid_search.fit(X_train, y_train)

            self.model = grid_search.best_estimator_
            logger.info(f'最佳参数: {grid_search.best_params_}')
            logger.info(f'最佳 CV MAE: {-grid_search.best_score_:.2f}')
        else:
            logger.info('使用默认参数训练...')
            self.model = RandomForestRegressor(
                n_estimators=200,
                max_depth=20,
                min_samples_split=5,
                min_samples_leaf=2,
                random_state=RANDOM_STATE,
                n_jobs=-1,
            )
            self.model.fit(X_train, y_train)

        # 交叉验证评估
        cv_scores = cross_val_score(
            self.model, X_train, y_train,
            cv=CV_FOLDS,
            scoring='neg_mean_absolute_error',
            n_jobs=-1,
        )
        cv_mae = -cv_scores.mean()
        cv_mae_std = cv_scores.std()

        # 测试集评估
        y_pred = self.model.predict(X_test)

        mae = mean_absolute_error(y_test, y_pred)
        mse = mean_squared_error(y_test, y_pred)
        rmse = np.sqrt(mse)
        r2 = r2_score(y_test, y_pred)

        # 特征重要性
        importances = self.model.feature_importances_
        self.feature_importance = dict(
            sorted(zip(self.feature_names, importances), key=lambda x: x[1], reverse=True)
        )

        self.training_metrics = {
            'mae': round(mae, 2),
            'mse': round(mse, 2),
            'rmse': round(rmse, 2),
            'r2': round(r2, 4),
            'cv_mae': round(cv_mae, 2),
            'cv_mae_std': round(cv_mae_std, 2),
            'train_samples': len(X_train),
            'test_samples': len(X_test),
            'feature_importance': self.feature_importance,
        }

        logger.info(f'=== 模型评估结果 ===')
        logger.info(f'MAE: {mae:.2f} 分钟')
        logger.info(f'RMSE: {rmse:.2f} 分钟')
        logger.info(f'R²: {r2:.4f}')
        logger.info(f'CV MAE: {cv_mae:.2f} ± {cv_mae_std:.2f}')
        logger.info(f'特征重要性: {self.feature_importance}')

        # 生成评估图表
        self._plot_feature_importance()
        self._plot_predictions(y_test, y_pred)

        return self.training_metrics

    def _plot_feature_importance(self):
        """绘制特征重要性图"""
        features = list(self.feature_importance.keys())
        importance_vals = list(self.feature_importance.values())

        plt.figure(figsize=(10, 6))
        colors = sns.color_palette('Blues_r', len(features))
        bars = plt.barh(range(len(features)), importance_vals, color=colors)
        plt.yticks(range(len(features)), features)
        plt.xlabel('Importance')
        plt.title('Feature Importance - Random Forest')
        plt.gca().invert_yaxis()

        for bar, val in zip(bars, importance_vals):
            plt.text(bar.get_width() + 0.002, bar.get_y() + bar.get_height() / 2,
                     f'{val:.4f}', va='center', fontsize=9)

        plt.tight_layout()
        path = os.path.join(DATA_DIR, 'feature_importance.png')
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.close()
        logger.info(f'特征重要性图已保存: {path}')

    def _plot_predictions(self, y_true, y_pred):
        """绘制预测值与真实值对比散点图"""
        plt.figure(figsize=(10, 6))

        # 散点图
        plt.subplot(1, 2, 1)
        plt.scatter(y_true, y_pred, alpha=0.4, s=5, c='steelblue')
        max_val = max(y_true.max(), y_pred.max())
        plt.plot([0, max_val], [0, max_val], 'r--', alpha=0.7, label='Perfect Prediction')
        plt.xlabel('Actual Wait Time (min)')
        plt.ylabel('Predicted Wait Time (min)')
        plt.title('Actual vs Predicted')
        plt.legend()

        # 残差分布
        plt.subplot(1, 2, 2)
        residuals = y_true - y_pred
        plt.hist(residuals, bins=50, color='steelblue', edgecolor='white', alpha=0.8)
        plt.axvline(x=0, color='r', linestyle='--', alpha=0.7)
        plt.xlabel('Residual (Actual - Predicted)')
        plt.ylabel('Frequency')
        plt.title(f'Residual Distribution (std={residuals.std():.1f} min)')

        plt.tight_layout()
        path = os.path.join(DATA_DIR, 'predictions_vs_actual.png')
        plt.savefig(path, dpi=150, bbox_inches='tight')
        plt.close()
        logger.info(f'预测对比图已保存: {path}')

    def save_model(self):
        """保存模型和编码器到磁盘"""
        joblib.dump(self.model, MODEL_PATH)
        joblib.dump(self.label_encoders, ENCODER_PATH)
        joblib.dump(self.scaler, SCALER_PATH)
        joblib.dump({
            'metrics': self.training_metrics,
            'feature_names': self.feature_names,
            'feature_importance': self.feature_importance,
        }, os.path.join(os.path.dirname(MODEL_PATH), 'model_meta.pkl'))
        logger.info(f'模型已保存: {MODEL_PATH}')
        logger.info(f'编码器已保存: {ENCODER_PATH}')

    def load_model(self) -> bool:
        """从磁盘加载模型"""
        if os.path.exists(MODEL_PATH) and os.path.exists(ENCODER_PATH):
            self.model = joblib.load(MODEL_PATH)
            self.label_encoders = joblib.load(ENCODER_PATH)
            self.scaler = joblib.load(SCALER_PATH) if os.path.exists(SCALER_PATH) else None
            # 尝试加载元信息
            meta_path = os.path.join(os.path.dirname(MODEL_PATH), 'model_meta.pkl')
            if os.path.exists(meta_path):
                meta = joblib.load(meta_path)
                self.training_metrics = meta.get('metrics', {})
                self.feature_names = meta.get('feature_names', [])
                self.feature_importance = meta.get('feature_importance', {})
            logger.info('模型加载成功')
            return True
        logger.warning('模型文件不存在，需要重新训练')
        return False
