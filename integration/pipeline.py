"""
全流程集成管道：数据获取 → 预处理 → 分布式计算 → 模型预测 → 优化建议 → 可视化
=============================================================================
实验十六 基础部分(1)(2) — 完整业务逻辑实现 + 全流程集成测试
"""

import sys, os, time, json, logging, threading
from datetime import datetime
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import DATA_DIR, MODEL_PATH, DEPARTMENTS, HOSPITAL_LEVELS, TIME_SLOTS

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger('Pipeline')

# ============ Pipeline Metrics ============
pipeline_metrics = {
    'stages': {},
    'total_duration': 0,
    'records_processed': 0,
    'errors': [],
    'start_time': None,
    'end_time': None,
}


def stage(name):
    """装饰器：记录每个阶段的耗时"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            start = time.time()
            logger.info(f'\n{"="*50}\n  Stage: {name}\n{"="*50}')
            try:
                result = func(*args, **kwargs)
                elapsed = time.time() - start
                pipeline_metrics['stages'][name] = {'duration': round(elapsed, 3), 'status': 'OK'}
                logger.info(f'[OK] {name} completed in {elapsed:.2f}s')
                return result
            except Exception as e:
                elapsed = time.time() - start
                pipeline_metrics['stages'][name] = {'duration': round(elapsed, 3), 'status': 'FAILED'}
                pipeline_metrics['errors'].append({'stage': name, 'error': str(e)})
                logger.error(f'[FAIL] {name}: {e}')
                raise
        return wrapper
    return decorator


# ====================================================================
# Stage 1: Data Acquisition
# ====================================================================
@stage('1-DataAcquisition')
def stage_data_acquisition():
    """从数据库直接读取数据"""
    from database.db_manager import DatabaseManager

    db = DatabaseManager()
    db.init_db()
    df = db.query_all()

    pipeline_metrics['records_processed'] = len(df)
    logger.info(f'  Records: {len(df)}, Depts: {df["department"].nunique()}, '
                f'Range: {df["date"].min()} ~ {df["date"].max()}')
    logger.info(f'  Avg wait: {df["wait_minutes"].mean():.1f} min')

    return df


# ====================================================================
# Stage 2: Data Storage
# ====================================================================
@stage('2-DataStorage')
def stage_data_storage(df):
    """数据存储到 SQLite"""
    from database.db_manager import DatabaseManager

    db = DatabaseManager()
    db.init_db()
    db.drop_all()
    db.init_db()
    count = db.insert_records(df)

    stats = db.get_stats()
    logger.info(f'  Stored: {count} records')
    logger.info(f'  DB avg wait: {stats["avg_wait"]}min')
    logger.info(f'  Depts: {len(stats["department_stats"])}')

    return db


# ====================================================================
# Stage 3: Distributed Preprocessing
# ====================================================================
@stage('3-DistributedPreprocessing')
def stage_distributed_preprocessing(db):
    """分布式预处理：模拟 MapReduce 聚合"""
    import numpy as np

    df = db.query_all()
    logger.info(f'  Input: {len(df)} records')

    # Map 阶段：模拟分布式聚合（按科室分组统计）
    dept_list = list(df['department'].unique())
    logger.info(f'  Departments to process: {len(dept_list)}')

    t0 = time.time()
    map_results = []
    for dept in dept_list:
        group = df[df['department'] == dept]
        map_results.append({
            'department': dept,
            'count': len(group),
            'avg_wait': float(group['wait_minutes'].mean()),
            'max_wait': float(group['wait_minutes'].max()),
            'min_wait': float(group['wait_minutes'].min()),
            'std_wait': float(group['wait_minutes'].std()),
        })
    map_time = time.time() - t0
    logger.info(f'  Map phase: {map_time:.2f}s (processed {len(dept_list)} departments)')

    # Reduce 阶段
    t0 = time.time()
    reduce_result = {
        'total_departments': len(map_results),
        'total_records': sum(r['count'] for r in map_results),
        'overall_avg_wait': np.mean([r['avg_wait'] for r in map_results]),
        'busiest_dept': max(map_results, key=lambda r: r['avg_wait']),
        'quietest_dept': min(map_results, key=lambda r: r['avg_wait']),
        'per_dept': sorted(map_results, key=lambda r: r['avg_wait'], reverse=True),
    }
    reduce_time = time.time() - t0

    logger.info(f'  Map phase: {map_time:.2f}s, Reduce phase: {reduce_time:.2f}s')
    logger.info(f'  Busiest: {reduce_result["busiest_dept"]["department"]} '
                f'({reduce_result["busiest_dept"]["avg_wait"]:.1f}min)')
    logger.info(f'  Quietest: {reduce_result["quietest_dept"]["department"]} '
                f'({reduce_result["quietest_dept"]["avg_wait"]:.1f}min)')

    return reduce_result


# ====================================================================
# Stage 4: Model Training
# ====================================================================
@stage('4-ModelTraining')
def stage_model_training():
    """随机森林模型训练"""
    from database.db_manager import DatabaseManager
    from model.train import ModelTrainer

    db = DatabaseManager()
    df = db.query_all()

    trainer = ModelTrainer()
    metrics = trainer.train(df, use_grid_search=True)
    trainer.save_model()

    logger.info(f'  MAE: {metrics["mae"]}min, R2: {metrics["r2"]}, CV MAE: {metrics["cv_mae"]}min')
    logger.info(f'  Top feature: {list(metrics["feature_importance"].keys())[0]} '
                f'({list(metrics["feature_importance"].values())[0]:.4f})')

    return metrics


# ====================================================================
# Stage 5: Prediction Service
# ====================================================================
@stage('5-PredictionService')
def stage_prediction_service():
    """预测服务验证"""
    from model.predict import WaitTimePredictor

    predictor = WaitTimePredictor()
    predictor.initialize()

    # 批量测试15个科室 × 3个时段
    test_cases = []
    today = datetime.now().strftime('%Y-%m-%d')
    for dept in ['心内科', '皮肤科', '急诊科', '儿科', '骨科']:
        for slot in TIME_SLOTS:
            test_cases.append({
                'department': dept,
                'date': today,
                'time_slot': slot,
                'hospital_level': '三甲',
            })

    results = []
    t0 = time.time()
    for tc in test_cases:
        r = predictor.predict_single(**tc)
        results.append(r)
    total_time = time.time() - t0
    avg_time = total_time / len(test_cases) * 1000

    logger.info(f'  Test cases: {len(test_cases)}, Total time: {total_time:.3f}s')
    logger.info(f'  Avg per prediction: {avg_time:.1f}ms')
    logger.info(f'  Sample: 心内科/上午→{results[0]["predicted_wait"]}min, '
                f'急诊科/晚间→{results[14]["predicted_wait"]}min')

    return {'count': len(test_cases), 'total_time': total_time, 'avg_ms': avg_time, 'results': results}


# ====================================================================
# Stage 6: Optimization Engine
# ====================================================================
@stage('6-OptimizationEngine')
def stage_optimization_engine():
    """优化建议引擎验证"""
    from optimizer.optimizer import VisitOptimizer
    from model.predict import WaitTimePredictor

    predictor = WaitTimePredictor()
    predictor.initialize()
    optimizer = VisitOptimizer(predictor=predictor)

    today = datetime.now().strftime('%Y-%m-%d')
    result = optimizer.optimize('心内科', today, '三甲')

    logger.info(f'  Dept: {result["department"]}, Date: {result["date"]} ({result["weekday"]})')
    for rec in result['top_recommendations']:
        logger.info(f'  #{rec["rank"]} {rec["time_slot"]}: {rec["predicted_wait"]}min '
                    f'(score: {rec["composite_score"]:.2f})')
    logger.info(f'  Tips: {len(result["tips"])} generated')

    return result


# ====================================================================
# Stage 7: Integration Verification
# ====================================================================
@stage('7-IntegrationVerification')
def stage_integration_verify():
    """端到端验证"""
    from web.app import app, init_system
    init_system()

    checks = []

    with app.test_client() as client:
        # 1. Homepage
        r = client.get('/')
        checks.append(('GET /', r.status_code == 200))

        # 2. Stats API
        r = client.get('/api/stats')
        checks.append(('GET /api/stats', r.get_json()['success']))

        # 3. Predict API
        r = client.post('/api/predict', json={
            'department': '皮肤科', 'date': '2026-07-03',
            'time_slot': '下午', 'hospital_level': '社区',
        })
        pred = r.get_json()
        checks.append(('POST /api/predict', pred['success'] and pred['data']['predicted_wait'] > 0))

        # 4. Optimize API
        r = client.post('/api/optimize', json={
            'department': '皮肤科', 'date': '2026-07-03', 'hospital_level': '二甲',
        })
        opt = r.get_json()
        checks.append(('POST /api/optimize', opt['success'] and len(opt['data']['top_recommendations']) > 0))

        # 5. Model Info
        r = client.get('/api/model_info')
        info = r.get_json()
        checks.append(('GET /api/model_info', info['model_loaded']))

        # 6. Chart Data
        r = client.get('/api/chart_data')
        chart = r.get_json()
        checks.append(('GET /api/chart_data', chart['success']))

    for name, passed in checks:
        status = 'PASS' if passed else 'FAIL'
        logger.info(f'  [{status}] {name}')

    all_pass = all(p for _, p in checks)
    logger.info(f'\n  Integration Test: {"ALL PASSED" if all_pass else "SOME FAILED"} '
                f'({sum(1 for _,p in checks if p)}/{len(checks)})')

    return {'checks': checks, 'all_pass': all_pass}


# ====================================================================
# Main Pipeline
# ====================================================================
def run_full_pipeline():
    """运行全流程集成管道"""
    print('''
    +===========================================================+
    |  实验十六：全流程集成管道                                       |
    |  Data -> Store -> Distributed -> Model -> Predict -> Verify    |
    +===========================================================+
    ''')
    pipeline_metrics['start_time'] = datetime.now().isoformat()

    try:
        df = stage_data_acquisition()
        db = stage_data_storage(df)
        map_result = stage_distributed_preprocessing(db)
        model_metrics = stage_model_training()
        pred_result = stage_prediction_service()
        opt_result = stage_optimization_engine()
        verify_result = stage_integration_verify()

        pipeline_metrics['end_time'] = datetime.now().isoformat()
        pipeline_metrics['total_duration'] = sum(
            s['duration'] for s in pipeline_metrics['stages'].values()
        )

    except Exception as e:
        logger.error(f'Pipeline failed: {e}')
        pipeline_metrics['end_time'] = datetime.now().isoformat()

    # Save results
    result_path = os.path.join(os.path.dirname(__file__), 'benchmark_results', 'pipeline_result.json')
    with open(result_path, 'w', encoding='utf-8') as f:
        json.dump(pipeline_metrics, f, ensure_ascii=False, indent=2, default=str)

    # Print summary
    logger.info(f'\n{"="*60}')
    logger.info(f'  Pipeline Summary')
    logger.info(f'{"="*60}')
    total = pipeline_metrics['total_duration']
    for name, info in pipeline_metrics['stages'].items():
        pct = info['duration'] / total * 100 if total > 0 else 0
        bar = '#' * int(pct / 2)
        logger.info(f'  {name:30s} {info["duration"]:7.2f}s ({pct:5.1f}%) {bar} {info["status"]}')
    logger.info(f'  {"TOTAL":30s} {total:7.2f}s')
    logger.info(f'  Errors: {len(pipeline_metrics["errors"])}')
    logger.info(f'  Result: {result_path}')

    return pipeline_metrics


if __name__ == '__main__':
    run_full_pipeline()
