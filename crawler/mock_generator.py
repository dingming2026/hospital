"""
模拟数据生成器
使用 Faker 生成合理的医院候诊时间数据
"""

import random
import numpy as np
from datetime import datetime, timedelta
from faker import Faker
import pandas as pd

from config import DEPARTMENTS, HOSPITAL_LEVELS, TIME_SLOTS, MOCK_DATA_SIZE, RANDOM_STATE

random.seed(RANDOM_STATE)
np.random.seed(RANDOM_STATE)
fake = Faker('zh_CN')
Faker.seed(RANDOM_STATE)


class MockDataGenerator:
    """模拟候诊数据生成器"""

    # 时段系数：上午人多，下午适中，晚间少
    TIME_SLOT_FACTORS = {
        '上午': 1.4,
        '下午': 1.0,
        '晚间': 0.7,
    }

    # 医院等级系数：三甲最长，二甲次之，社区最短
    HOSPITAL_LEVEL_FACTORS = {
        '三甲': 1.5,
        '二甲': 1.0,
        '社区': 0.6,
    }

    # 星期系数：周一最高，周末较低
    WEEKDAY_FACTORS = {
        0: 1.0,   # 周一
        1: 0.95,  # 周二
        2: 0.9,   # 周三
        3: 0.85,  # 周四
        4: 0.9,   # 周五
        5: 0.65,  # 周六
        6: 0.55,  # 周日
    }

    @classmethod
    def generate(cls, num_records: int = MOCK_DATA_SIZE) -> pd.DataFrame:
        """
        生成模拟候诊数据

        Args:
            num_records: 生成记录数

        Returns:
            pandas DataFrame
        """
        records = []
        start_date = datetime(2024, 1, 1)

        for _ in range(num_records):
            dept = random.choice(DEPARTMENTS)
            hospital_level = random.choice(HOSPITAL_LEVELS)
            time_slot = random.choice(TIME_SLOTS)
            rand_date = start_date + timedelta(days=random.randint(0, 540))
            weekday = rand_date.weekday()

            # 预约人数
            if hospital_level == '三甲':
                booked_patients = random.randint(20, 80)
            elif hospital_level == '二甲':
                booked_patients = random.randint(10, 50)
            else:
                booked_patients = random.randint(5, 30)

            # 计算候诊时间
            base_wait = dept['base_wait']
            time_factor = cls.TIME_SLOT_FACTORS[time_slot]
            level_factor = cls.HOSPITAL_LEVEL_FACTORS[hospital_level]
            weekday_factor = cls.WEEKDAY_FACTORS[weekday]

            # 预约人数影响：每多1人增加约0.3分钟
            patient_factor = 1.0 + (booked_patients / 50) * 0.6

            # 基础候诊时间 + 随机噪声
            expected_wait = base_wait * time_factor * level_factor * weekday_factor * patient_factor
            actual_wait = max(1, int(expected_wait + np.random.normal(0, expected_wait * 0.2)))

            # 诊室号
            room_number = f"{random.randint(1, 6)}诊室"

            records.append({
                'department': dept['name'],
                'department_level': dept['level'],
                'doctor_name': fake.name(),
                'date': rand_date.strftime('%Y-%m-%d'),
                'weekday': weekday,
                'time_slot': time_slot,
                'hospital_level': hospital_level,
                'booked_patients': booked_patients,
                'room_number': room_number,
                'wait_minutes': actual_wait,
                'data_source': 'mock',
            })

        df = pd.DataFrame(records)

        # 数据校验与去重
        df = df.drop_duplicates(subset=['department', 'doctor_name', 'date', 'time_slot', 'hospital_level'])
        df = df[df['wait_minutes'] > 0]
        df = df[df['booked_patients'] > 0]

        return df

    @classmethod
    def get_data_summary(cls, df: pd.DataFrame) -> dict:
        """生成数据概况统计"""
        return {
            'total_records': len(df),
            'departments': df['department'].nunique(),
            'date_range': f"{df['date'].min()} ~ {df['date'].max()}",
            'avg_wait': round(df['wait_minutes'].mean(), 1),
            'max_wait': int(df['wait_minutes'].max()),
            'min_wait': int(df['wait_minutes'].min()),
            'time_slots': df['time_slot'].value_counts().to_dict(),
            'hospital_levels': df['hospital_level'].value_counts().to_dict(),
            'top_busy_dept': df.groupby('department')['wait_minutes'].mean().nlargest(3).to_dict(),
        }
