# 🏥 医院候诊时间的爬取与预测模型

期末大作业 — 分布式系统实验课程项目

## 项目简介

本系统实现了一个完整的医院候诊时间爬取、存储、预测与优化平台。通过爬虫采集（或模拟生成）线上挂号平台的候诊数据，使用**随机森林回归模型**对不同时段、科室、医院等级的候诊时间进行预测，并基于模型输出为患者提供**就诊时间优化建议**。

## 功能特性

| 模块 | 功能 |
|------|------|
| **数据采集** | 支持好大夫在线、微医平台爬虫 + Faker 模拟数据生成（5000+ 条） |
| **数据存储** | SQLAlchemy ORM + SQLite，支持 MySQL 切换 |
| **机器学习** | 随机森林回归 + GridSearchCV 超参调优 + 5折交叉验证 |
| **预测服务** | 单条/批量预测 + 置信区间 + 不确定性评估 |
| **优化建议** | 多时段排序推荐 + 社区医院替代方案 + 个性化就诊提示 |
| **Web 可视化** | Bootstrap 5 + Chart.js + Flask REST API |

## 项目结构

```
hospital-waiting-prediction/
├── run.py                       # 一键启动入口
├── config.py                    # 全局配置
├── requirements.txt             # 依赖清单
├── crawler/
│   ├── mock_generator.py        # Faker 模拟数据生成器
│   └── crawler.py               # 真实平台爬虫
├── database/
│   └── db_manager.py            # 数据库 CRUD 操作层
├── model/
│   ├── train.py                 # 随机森林训练 + 超参调优
│   └── predict.py               # 预测服务 + 模型持久化
├── optimizer/
│   └── optimizer.py             # 就诊时间优化建议引擎
├── web/
│   ├── app.py                   # Flask 后端 API
│   ├── templates/
│   │   ├── base.html            # 基础模板
│   │   └── index.html           # 主页面
│   └── static/
│       ├── css/style.css        # 自定义样式
│       └── js/main.js           # 前端交互逻辑
└── data/                        # 运行时数据（自动生成）
    ├── hospital_data.db         # SQLite 数据库
    ├── model.pkl                # 训练好的模型
    └── *.png                    # 评估图表
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 一键启动

```bash
# 完整流程：生成数据 → 训练模型 → 启动服务
python run.py

# 跳过训练（使用已有模型）
python run.py --skip-train

# 仅生成数据
python run.py --mock-only

# 仅训练模型
python run.py --train-only
```

### 3. 访问系统

浏览器打开: **http://localhost:5000**

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 主页面 |
| GET | `/api/stats` | 数据统计 |
| GET | `/api/departments` | 科室列表 |
| POST | `/api/predict` | 候诊时间预测 |
| POST | `/api/optimize` | 就诊优化建议 |
| GET | `/api/model_info` | 模型信息 |
| GET | `/api/chart_data` | 图表数据 |

### 预测请求示例

```json
POST /api/predict
{
    "department": "心内科",
    "date": "2026-07-01",
    "time_slot": "上午",
    "hospital_level": "三甲",
    "booked_patients": 30
}
```

### 优化建议请求示例

```json
POST /api/optimize
{
    "department": "心内科",
    "date": "2026-07-01",
    "hospital_level": "三甲"
}
```

## 数据字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| department | string | 科室名称（15个科室） |
| doctor_name | string | 医生姓名 |
| date | string | 就诊日期 (YYYY-MM-DD) |
| time_slot | string | 时段：上午/下午/晚间 |
| hospital_level | string | 医院等级：三甲/二甲/社区 |
| booked_patients | int | 预约人数 |
| wait_minutes | float | 实际候诊分钟数 |
| data_source | string | 数据来源标记 |

## 模型评估

- **算法**: RandomForestRegressor
- **超参调优**: GridSearchCV (n_estimators, max_depth, min_samples_split, min_samples_leaf)
- **交叉验证**: 5-Fold Cross Validation
- **评估指标**: MAE, MSE, RMSE, R²
- **特征**: 科室编码、时段编码、医院等级编码、预约人数、星期、月份、日期、是否周末

## 技术栈

- **Python 3** + **Flask** (Web 框架)
- **scikit-learn** (Random Forest + GridSearchCV)
- **pandas / numpy** (数据处理)
- **SQLAlchemy** (ORM)
- **Faker** (模拟数据生成)
- **requests + BeautifulSoup4** (网页爬虫)
- **Bootstrap 5 + Chart.js** (前端)
- **matplotlib + seaborn** (可视化)
