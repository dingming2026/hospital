"""
全局配置模块
"""

import os

# 项目根目录
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 数据目录
DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)

# 数据库配置
DATABASE_URL = f'sqlite:///{os.path.join(DATA_DIR, "hospital_data.db")}'
# 如需切换 MySQL: DATABASE_URL = 'mysql+pymysql://user:pass@localhost:3306/hospital_db'

# 模型配置
MODEL_PATH = os.path.join(DATA_DIR, 'model.pkl')
ENCODER_PATH = os.path.join(DATA_DIR, 'label_encoders.pkl')
SCALER_PATH = os.path.join(DATA_DIR, 'scaler.pkl')

# 随机森林超参搜索空间
RF_PARAM_GRID = {
    'n_estimators': [100, 200, 300],
    'max_depth': [10, 20, 30, None],
    'min_samples_split': [2, 5, 10],
    'min_samples_leaf': [1, 2, 4],
}

# 交叉验证折数
CV_FOLDS = 5

# 测试集比例
TEST_SIZE = 0.2

# 随机种子
RANDOM_STATE = 42

# 爬虫配置
CRAWLER_DELAY = 2  # 请求间隔（秒）
CRAWLER_TIMEOUT = 15  # 请求超时（秒）
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0',
]

# 模拟数据配置
MOCK_DATA_SIZE = 20000

# 科室配置
DEPARTMENTS = [
    {'name': '心内科', 'base_wait': 35, 'level': '重点'},
    {'name': '神经内科', 'base_wait': 32, 'level': '重点'},
    {'name': '消化内科', 'base_wait': 25, 'level': '普通'},
    {'name': '呼吸内科', 'base_wait': 22, 'level': '普通'},
    {'name': '内分泌科', 'base_wait': 28, 'level': '普通'},
    {'name': '骨科', 'base_wait': 30, 'level': '重点'},
    {'name': '皮肤科', 'base_wait': 20, 'level': '普通'},
    {'name': '眼科', 'base_wait': 24, 'level': '普通'},
    {'name': '耳鼻喉科', 'base_wait': 18, 'level': '普通'},
    {'name': '口腔科', 'base_wait': 22, 'level': '普通'},
    {'name': '妇产科', 'base_wait': 30, 'level': '重点'},
    {'name': '儿科', 'base_wait': 28, 'level': '重点'},
    {'name': '泌尿外科', 'base_wait': 26, 'level': '普通'},
    {'name': '普外科', 'base_wait': 25, 'level': '普通'},
    {'name': '急诊科', 'base_wait': 5, 'level': '重点'},
]

# 医院等级配置
HOSPITAL_LEVELS = ['三甲', '二甲', '社区']

# 时段配置
TIME_SLOTS = ['上午', '下午', '晚间']

# Flask 配置
FLASK_HOST = '0.0.0.0'
FLASK_PORT = 5000
FLASK_DEBUG = False
