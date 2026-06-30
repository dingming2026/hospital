"""
一键启动脚本
自动完成：数据生成 → 数据库存储 → 模型训练 → Web 服务启动

用法：
    python run.py              # 完整流程（生成数据 + 训练 + 启动）
    python run.py --skip-train # 跳过训练（使用已有模型）
    python run.py --serve-only # 仅启动服务（跳过数据采集和训练）
    python run.py --mock-only  # 仅生成模拟数据
    python run.py --train-only # 仅训练模型
"""

import sys
import os
import argparse
import logging

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    datefmt='%H:%M:%S',
)
logger = logging.getLogger('run')


def generate_data():
    """生成模拟数据并存入数据库"""
    from crawler.mock_generator import MockDataGenerator
    from crawler.crawler import HospitalCrawler
    from database.db_manager import DatabaseManager

    logger.info('=' * 50)
    logger.info('  第1步: 数据采集')
    logger.info('=' * 50)

    # 尝试真实爬取（可能失败），然后使用模拟数据
    crawler = HospitalCrawler()
    df = crawler.collect_data(use_mock_fallback=True)

    logger.info(f'共采集 {len(df)} 条数据')

    # 显示数据概况
    summary = MockDataGenerator.get_data_summary(df)
    logger.info(f'数据概况:')
    logger.info(f'  - 总记录数: {summary["total_records"]}')
    logger.info(f'  - 科室数: {summary["departments"]}')
    logger.info(f'  - 日期范围: {summary["date_range"]}')
    logger.info(f'  - 平均候诊: {summary["avg_wait"]} 分钟')
    logger.info(f'  - 最长/最短: {summary["max_wait"]}/{summary["min_wait"]} 分钟')

    # 存入数据库
    db = DatabaseManager()
    db.init_db()
    db.drop_all()  # 清空旧数据
    db.init_db()

    count = db.insert_records(df)
    logger.info(f'已写入数据库 {count} 条记录')
    logger.info(f'数据库路径: data/hospital_data.db')

    return df


def train_model():
    """训练模型"""
    from database.db_manager import DatabaseManager
    from model.train import ModelTrainer

    logger.info('=' * 50)
    logger.info('  第2步: 模型训练')
    logger.info('=' * 50)

    db = DatabaseManager()
    df = db.query_all()

    if len(df) == 0:
        logger.error('数据库为空，请先生成数据！')
        return None

    logger.info(f'加载了 {len(df)} 条数据用于训练')

    trainer = ModelTrainer()
    metrics = trainer.train(df, use_grid_search=True)
    trainer.save_model()

    logger.info('')
    logger.info('模型训练完成！指标汇总:')
    logger.info(f'  MAE (平均绝对误差):     {metrics["mae"]} 分钟')
    logger.info(f'  RMSE (均方根误差):      {metrics["rmse"]} 分钟')
    logger.info(f'  R² (决定系数):          {metrics["r2"]}')
    logger.info(f'  CV MAE (交叉验证):      {metrics["cv_mae"]} ± {metrics["cv_mae_std"]} 分钟')
    logger.info(f'  训练集样本:             {metrics["train_samples"]}')
    logger.info(f'  测试集样本:             {metrics["test_samples"]}')
    logger.info('')
    logger.info('特征重要性排名:')
    for feat, imp in metrics['feature_importance'].items():
        bar = '█' * int(imp * 100)
        logger.info(f'  {feat:25s} {imp:.4f} {bar}')

    return metrics


def start_web():
    """启动 Web 服务"""
    from web.app import start_server

    logger.info('=' * 50)
    logger.info('  第3步: 启动 Web 服务')
    logger.info('=' * 50)
    logger.info('')
    logger.info('  访问地址: http://localhost:5000')
    logger.info('  API 文档: http://localhost:5000/api/stats')
    logger.info('')
    logger.info('  按 Ctrl+C 停止服务')
    logger.info('=' * 50)

    start_server(debug=False)


def main():
    parser = argparse.ArgumentParser(description='医院候诊时间预测与优化系统')
    parser.add_argument('--skip-train', action='store_true', help='跳过模型训练')
    parser.add_argument('--mock-only', action='store_true', help='仅生成模拟数据')
    parser.add_argument('--train-only', action='store_true', help='仅训练模型')
    parser.add_argument('--serve-only', action='store_true', help='仅启动Web服务')
    args = parser.parse_args()

    print('''
    ╔══════════════════════════════════════════════════╗
    ║     医院候诊时间爬取与预测模型                     ║
    ║     Hospital Waiting Time Prediction System       ║
    ╚══════════════════════════════════════════════════╝
    ''')

    # 确保 data 目录存在
    os.makedirs('data', exist_ok=True)

    if args.mock_only:
        generate_data()
        logger.info('模拟数据生成完成！')
        return

    if args.train_only:
        train_model()
        return

    if args.serve_only:
        logger.info('跳过数据采集和训练，直接启动服务...')
        start_web()
        return

    # 完整流程
    # 检查数据库是否已有数据，有则跳过爬取
    from database.db_manager import DatabaseManager
    db_check = DatabaseManager()
    db_check.init_db()
    existing = db_check.get_record_count()
    if existing > 0:
        logger.info(f'数据库已有 {existing} 条记录，跳过数据采集')
    else:
        generate_data()

    if not args.skip_train:
        train_model()
    else:
        logger.info('跳过模型训练（--skip-train）')

    start_web()


if __name__ == '__main__':
    main()
