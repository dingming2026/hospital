"""
Flask Web 应用
提供 REST API 和前端页面
"""

import logging
import sys
import os

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, render_template, request, jsonify, send_file
from datetime import datetime, timedelta

from config import FLASK_HOST, FLASK_PORT, FLASK_DEBUG, DEPARTMENTS, HOSPITAL_LEVELS, DATA_DIR
from database.db_manager import DatabaseManager
from model.predict import WaitTimePredictor
from optimizer.optimizer import VisitOptimizer

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False

# 全局实例（延迟初始化）
db = DatabaseManager()
predictor = WaitTimePredictor()
optimizer = VisitOptimizer(predictor=predictor, db_manager=db)


def init_system():
    """系统初始化：检查数据库和模型"""
    db.init_db()
    count = db.get_record_count()

    if count == 0:
        logger.warning('数据库为空，请先运行 run.py 生成数据并训练模型')

    if not predictor.model_loaded:
        predictor.initialize()


@app.route('/')
def index():
    """首页"""
    return render_template('index.html')


@app.route('/dashboard')
def dashboard():
    """实时监控仪表板"""
    return render_template('dashboard.html')


# ==================== API 路由 ====================

@app.route('/api/stats')
def api_stats():
    """获取数据统计"""
    try:
        stats = db.get_stats()
        return jsonify({'success': True, 'data': stats})
    except Exception as e:
        logger.error(f'获取统计失败: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/departments')
def api_departments():
    """获取科室列表"""
    return jsonify({
        'success': True,
        'departments': [{'name': d['name'], 'level': d['level'], 'base_wait': d['base_wait']}
                        for d in DEPARTMENTS],
        'hospital_levels': HOSPITAL_LEVELS,
        'time_slots': ['上午', '下午', '晚间'],
    })


@app.route('/api/predict', methods=['POST'])
def api_predict():
    """候诊时间预测"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': '请提供请求参数'}), 400

        department = data.get('department', '心内科')
        date = data.get('date', datetime.now().strftime('%Y-%m-%d'))
        time_slot = data.get('time_slot', '上午')
        hospital_level = data.get('hospital_level', '三甲')
        booked_patients = data.get('booked_patients', 30)

        if not predictor.model_loaded:
            # 模型未加载时使用规则估算
            result = {
                'predicted_wait': _rule_predict(department, date, time_slot, hospital_level),
                'confidence_interval': [5, 40],
                'std_dev': 5.0,
                'wait_level': '中等',
                'wait_color': 'warning',
                'input': {
                    'department': department,
                    'date': date,
                    'time_slot': time_slot,
                    'hospital_level': hospital_level,
                    'booked_patients': booked_patients,
                },
                'model_available': False,
            }
        else:
            result = predictor.predict_single(
                department, date, time_slot, hospital_level, booked_patients
            )
            result['model_available'] = True

        return jsonify({'success': True, 'data': result})
    except Exception as e:
        logger.error(f'预测失败: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/optimize', methods=['POST'])
def api_optimize():
    """就诊优化建议"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': '请提供请求参数'}), 400

        department = data.get('department', '心内科')
        date = data.get('date', datetime.now().strftime('%Y-%m-%d'))
        hospital_level = data.get('hospital_level', '三甲')

        result = optimizer.optimize(department, date, hospital_level)
        return jsonify({'success': True, 'data': result})
    except Exception as e:
        logger.error(f'优化建议失败: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/dept_tip')
def api_dept_tip():
    """获取科室就诊建议"""
    department = request.args.get('department', '心内科')
    result = optimizer.get_department_recommendations(department)
    return jsonify({'success': True, 'data': result})


@app.route('/api/model_info')
def api_model_info():
    """获取模型信息"""
    if predictor.model_loaded:
        metrics = predictor.trainer.training_metrics or {}
        return jsonify({
            'success': True,
            'model_loaded': True,
            'metrics': {
                'mae': metrics.get('mae', '--'),
                'rmse': metrics.get('rmse', '--'),
                'r2': metrics.get('r2', '--'),
                'cv_mae': metrics.get('cv_mae', '--'),
                'train_samples': metrics.get('train_samples', '--'),
                'test_samples': metrics.get('test_samples', '--'),
                'feature_importance': metrics.get('feature_importance', {}),
            },
        })
    else:
        return jsonify({
            'success': True,
            'model_loaded': False,
            'message': '模型尚未训练，请运行 python run.py --train-only',
        })


@app.route('/api/chart_data')
def api_chart_data():
    """获取图表数据"""
    try:
        stats = db.get_stats()

        # 科室候诊对比数据
        dept_data = sorted(stats.get('department_stats', []),
                           key=lambda x: x['avg_wait'], reverse=True)

        # 时段趋势数据
        slot_data = stats.get('time_slot_stats', [])

        return jsonify({
            'success': True,
            'department_chart': {
                'labels': [d['department'] for d in dept_data],
                'avg_wait': [d['avg_wait'] for d in dept_data],
                'count': [d['count'] for d in dept_data],
            },
            'time_slot_chart': {
                'labels': [s['time_slot'] for s in slot_data],
                'avg_wait': [s['avg_wait'] for s in slot_data],
            },
        })
    except Exception as e:
        logger.error(f'获取图表数据失败: {e}')
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/data/feature_importance.png')
def serve_feature_importance():
    """提供特征重要性图片"""
    path = os.path.join(DATA_DIR, 'feature_importance.png')
    if os.path.exists(path):
        return send_file(path, mimetype='image/png')
    return jsonify({'error': '图片不存在'}), 404


@app.route('/data/predictions_vs_actual.png')
def serve_predictions():
    """提供预测对比图片"""
    path = os.path.join(DATA_DIR, 'predictions_vs_actual.png')
    if os.path.exists(path):
        return send_file(path, mimetype='image/png')
    return jsonify({'error': '图片不存在'}), 404


def _rule_predict(department: str, date: str, time_slot: str, hospital_level: str) -> int:
    """经验规则预测（模型不可用时的回退）"""
    base_wait = 25
    for d in DEPARTMENTS:
        if d['name'] == department:
            base_wait = d['base_wait']
            break

    slot_factor = {'上午': 1.4, '下午': 1.0, '晚间': 0.7}.get(time_slot, 1.0)
    level_factor = {'三甲': 1.5, '二甲': 1.0, '社区': 0.6}.get(hospital_level, 1.0)

    return max(1, int(base_wait * slot_factor * level_factor))


# ==================== 错误处理 ====================

@app.errorhandler(404)
def not_found(e):
    return jsonify({'success': False, 'error': '接口不存在'}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({'success': False, 'error': '服务器内部错误'}), 500


# ==================== 启动入口 ====================

def start_server(host: str = FLASK_HOST, port: int = FLASK_PORT, debug: bool = FLASK_DEBUG):
    """启动 Flask 服务器"""
    init_system()
    logger.info(f'医院候诊时间预测系统启动: http://{host}:{port}')
    app.run(host=host, port=port, debug=debug)


if __name__ == '__main__':
    start_server()
