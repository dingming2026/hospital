"""
就诊体验优化建议引擎
基于模型预测 + 规则引擎，为患者提供最佳就诊时间建议
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

from config import DEPARTMENTS, HOSPITAL_LEVELS, TIME_SLOTS

logger = logging.getLogger(__name__)


class VisitOptimizer:
    """就诊体验优化器"""

    # 时段便利性评分（适合患者的程度）
    TIME_SLOT_CONVENIENCE = {
        '上午': 0.7,   # 上午通常需要更早起
        '下午': 0.9,   # 下午最方便
        '晚间': 0.5,   # 晚间可能影响休息
    }

    # 星期描述
    WEEKDAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

    # 各科室的常规建议
    DEPARTMENT_TIPS = {
        '心内科': '心血管疾病患者建议避开清晨低温时段，上午9点后就诊为宜',
        '神经内科': '如有头晕头痛症状，建议避开嘈杂的高峰时段',
        '消化内科': '如需空腹检查，建议选择上午时段并注意禁食要求',
        '呼吸内科': '呼吸道疾病患者建议上午就诊，此时医生精力最充沛',
        '内分泌科': '糖尿病患者如测空腹血糖，建议上午就诊',
        '骨科': '如有影像检查需求，建议预留额外等候时间',
        '皮肤科': '皮肤科候诊时间相对较短，可灵活安排',
        '眼科': '视力检查可能需要散瞳，建议有人陪同',
        '耳鼻喉科': '常规检查较快，候诊时间通常较短',
        '口腔科': '牙科治疗时间较长，建议预留充足时间',
        '妇产科': '建议避开周一上午人流高峰',
        '儿科': '儿童就诊建议选择上午，避免孩子空腹等待过久',
        '泌尿外科': '如需尿检，建议上午就诊以便及时送检',
        '普外科': '术后复查建议提前预约，减少等候时间',
        '急诊科': '急诊按病情紧急程度分诊，危重患者优先',
    }

    def __init__(self, predictor=None, db_manager=None):
        """
        初始化优化器

        Args:
            predictor: WaitTimePredictor 实例
            db_manager: DatabaseManager 实例
        """
        self.predictor = predictor
        self.db = db_manager

    def optimize(self, department: str, date: str,
                 hospital_level: str = '三甲') -> dict:
        """
        为指定科室和日期生成最优就诊方案

        Args:
            department: 目标科室
            date: 就诊日期
            hospital_level: 首选医院等级

        Returns:
            优化建议字典
        """
        suggestions = []
        all_predictions = []

        # 1. 预测各时段候诊时间
        if self.predictor and self.predictor.model_loaded:
            for slot in TIME_SLOTS:
                pred = self.predictor.predict_single(
                    department, date, slot, hospital_level
                )
                if pred.get('predicted_wait') is not None:
                    pred['time_slot'] = slot
                    all_predictions.append(pred)

            # 预测社区医院作为替代方案
            community_preds = []
            for slot in TIME_SLOTS:
                pred = self.predictor.predict_single(
                    department, date, slot, '社区'
                )
                if pred.get('predicted_wait') is not None:
                    pred['time_slot'] = slot
                    community_preds.append(pred)
        else:
            # 无模型时使用规则估算
            all_predictions = self._rule_based_estimate(department, date, hospital_level)
            community_preds = self._rule_based_estimate(department, date, '社区')

        # 2. 排序推荐
        all_predictions.sort(key=lambda x: x['predicted_wait'] or 999)
        top_3 = all_predictions[:3]

        # 3. 综合评分 = 候诊时间×0.6 + 便利性×0.2 + 匹配度×0.2
        max_wait = max((p['predicted_wait'] for p in all_predictions), default=60)

        for pred in all_predictions:
            wait_score = 1.0 - (pred['predicted_wait'] / max_wait) if max_wait > 0 else 0.5
            convenience = self.TIME_SLOT_CONVENIENCE.get(pred.get('time_slot', '上午'), 0.7)
            match_score = 1.0 if hospital_level == '三甲' else 0.7

            pred['composite_score'] = round(
                wait_score * 0.6 + convenience * 0.2 + match_score * 0.2, 3
            )

        all_predictions.sort(key=lambda x: x.get('composite_score', 0), reverse=True)

        # 4. 生成文字建议
        weekday = self._get_weekday(date)
        tips = self._generate_tips(department, date, weekday, hospital_level, all_predictions)

        # 构建社区医院替代建议
        community_best = None
        if community_preds:
            community_preds.sort(key=lambda x: x['predicted_wait'] or 999)
            community_best = community_preds[0]

        return {
            'department': department,
            'date': date,
            'weekday': self.WEEKDAY_NAMES[weekday],
            'hospital_level': hospital_level,
            'top_recommendations': [
                {
                    'rank': i + 1,
                    'time_slot': p.get('time_slot'),
                    'predicted_wait': p['predicted_wait'],
                    'composite_score': p.get('composite_score'),
                    'wait_level': p.get('wait_level', ''),
                }
                for i, p in enumerate(all_predictions[:3])
            ],
            'all_slot_predictions': all_predictions,
            'community_alternative': {
                'time_slot': community_best.get('time_slot') if community_best else None,
                'predicted_wait': community_best['predicted_wait'] if community_best else None,
                'saving_minutes': round(
                    all_predictions[0]['predicted_wait'] - (community_best['predicted_wait'] or 0), 1
                ) if community_best and all_predictions else 0,
            },
            'tips': tips,
        }

    def _get_weekday(self, date_str: str) -> int:
        """获取日期对应的星期几"""
        try:
            return datetime.strptime(date_str, '%Y-%m-%d').weekday()
        except (ValueError, TypeError):
            return 0

    def _generate_tips(self, department: str, date: str, weekday: int,
                       hospital_level: str, predictions: list) -> list:
        """生成综合建议"""
        tips = []

        # 科室专项建议
        dept_tip = self.DEPARTMENT_TIPS.get(department, '')
        if dept_tip:
            tips.append({'type': '科室建议', 'content': dept_tip})

        # 时段建议
        if predictions:
            best = predictions[0]
            tips.append({
                'type': '最佳时段',
                'content': f'推荐选择【{best.get("time_slot")}】就诊，'
                           f'预计候诊约 {best["predicted_wait"]} 分钟，综合评分最高',
            })

            worst = predictions[-1]
            if worst.get('time_slot') != best.get('time_slot'):
                tips.append({
                    'type': '避峰建议',
                    'content': f'建议避开【{worst.get("time_slot")}】时段，'
                               f'该时段预计候诊约 {worst["predicted_wait"]} 分钟',
                })

        # 星期建议
        if weekday == 0:
            tips.append({
                'type': '日期提醒',
                'content': '周一为就诊高峰日，如非急需建议调整到周三或周四',
            })
        elif weekday == 5:
            tips.append({
                'type': '日期提醒',
                'content': '周六上午半天门诊，部分检查项目可能无法完成，请提前确认',
            })
        elif weekday == 6:
            tips.append({
                'type': '日期提醒',
                'content': '周日大部分医院仅有急诊开放，建议改日就诊',
            })

        # 提前预约建议
        tips.append({
            'type': '预约建议',
            'content': '建议提前1-3天在线预约挂号，可有效减少现场排队等候时间',
        })

        # 医院等级建议
        if hospital_level == '三甲':
            tips.append({
                'type': '替代方案',
                'content': '如非复杂疾病，可考虑社区医院或二级医院就诊，候诊时间更短、费用更低',
            })

        # 一般性建议
        tips.append({
            'type': '就诊准备',
            'content': '请携带身份证、医保卡及既往病历资料，建议提前15分钟到达医院',
        })

        return tips

    def _rule_based_estimate(self, department: str, date: str,
                             hospital_level: str) -> list:
        """
        基于规则的经验估算（模型不可用时的回退方案）

        Args:
            department: 科室
            date: 日期
            hospital_level: 医院等级

        Returns:
            估算的各时段候诊预测
        """
        weekday = self._get_weekday(date)

        # 科室基准候诊时间
        base_wait = 25
        for dept in DEPARTMENTS:
            if dept['name'] == department:
                base_wait = dept['base_wait']
                break

        # 等级因子
        level_factors = {'三甲': 1.5, '二甲': 1.0, '社区': 0.6}
        level_factor = level_factors.get(hospital_level, 1.0)

        # 时段因子
        slot_factors = {'上午': 1.4, '下午': 1.0, '晚间': 0.7}

        # 星期因子
        weekday_factors = {0: 1.0, 1: 0.95, 2: 0.9, 3: 0.85, 4: 0.9, 5: 0.65, 6: 0.55}
        day_factor = weekday_factors.get(weekday, 0.9)

        results = []
        for slot in TIME_SLOTS:
            wait = int(base_wait * slot_factors[slot] * level_factor * day_factor)
            wait = max(1, wait + int((hash(f'{department}{date}{slot}') % 10) - 5))

            results.append({
                'time_slot': slot,
                'predicted_wait': wait,
                'confidence_interval': [max(1, wait - 5), wait + 5],
                'wait_level': '较短' if wait <= 10 else ('中等' if wait <= 25 else '较长'),
            })

        return results

    def get_department_recommendations(self, department: str) -> dict:
        """
        获取科室的综合就诊建议

        Args:
            department: 科室名称

        Returns:
            科室建议字典
        """
        dept_info = None
        for d in DEPARTMENTS:
            if d['name'] == department:
                dept_info = d
                break

        if dept_info is None:
            dept_info = {'name': department, 'base_wait': 25, 'level': '普通'}

        return {
            'department': department,
            'base_wait': dept_info['base_wait'],
            'department_level': dept_info['level'],
            'tip': self.DEPARTMENT_TIPS.get(department, '请根据自身情况合理安排就诊时间'),
        }
