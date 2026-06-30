"""
数据库管理模块
提供候诊数据的 CRUD 操作，支持 SQLite 和 MySQL
"""

import logging
import pandas as pd
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, Date, Text, func
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.exc import SQLAlchemyError

from config import DATABASE_URL

logger = logging.getLogger(__name__)

Base = declarative_base()


class HospitalWaiting(Base):
    """候诊数据表"""
    __tablename__ = 'hospital_waiting'

    id = Column(Integer, primary_key=True, autoincrement=True)
    department = Column(String(50), nullable=False, index=True, comment='科室名称')
    department_level = Column(String(10), comment='科室等级')
    doctor_name = Column(String(50), comment='医生姓名')
    date = Column(String(20), nullable=False, index=True, comment='就诊日期')
    weekday = Column(Integer, comment='星期几(0=周一)')
    time_slot = Column(String(10), nullable=False, index=True, comment='时段: 上午/下午/晚间')
    hospital_level = Column(String(10), nullable=False, index=True, comment='医院等级')
    booked_patients = Column(Integer, default=0, comment='预约人数')
    room_number = Column(String(20), comment='诊室号')
    wait_minutes = Column(Float, nullable=False, comment='候诊分钟数')
    data_source = Column(String(30), default='mock', comment='数据来源')
    created_at = Column(String(30), default=datetime.now().isoformat(), comment='入库时间')

    def to_dict(self):
        return {
            'id': self.id,
            'department': self.department,
            'department_level': self.department_level,
            'doctor_name': self.doctor_name,
            'date': self.date,
            'weekday': self.weekday,
            'time_slot': self.time_slot,
            'hospital_level': self.hospital_level,
            'booked_patients': self.booked_patients,
            'room_number': self.room_number,
            'wait_minutes': self.wait_minutes,
            'data_source': self.data_source,
        }


class DatabaseManager:
    """数据库管理器"""

    def __init__(self, db_url: str = DATABASE_URL):
        self.engine = create_engine(db_url, echo=False, pool_pre_ping=True)
        self.Session = sessionmaker(bind=self.engine)

    def init_db(self):
        """初始化数据库表"""
        Base.metadata.create_all(self.engine)
        logger.info('数据库表初始化完成')

    def drop_all(self):
        """删除所有表（慎用）"""
        Base.metadata.drop_all(self.engine)

    def insert_records(self, df: pd.DataFrame) -> int:
        """
        批量插入候诊记录

        Args:
            df: 包含候诊数据的 DataFrame

        Returns:
            插入的记录数
        """
        session = self.Session()
        count = 0
        try:
            records = []
            for _, row in df.iterrows():
                record = HospitalWaiting(
                    department=row.get('department', ''),
                    department_level=row.get('department_level', '普通'),
                    doctor_name=row.get('doctor_name', '未知'),
                    date=str(row.get('date', '')),
                    weekday=row.get('weekday'),
                    time_slot=row.get('time_slot', '上午'),
                    hospital_level=row.get('hospital_level', '二甲'),
                    booked_patients=int(row.get('booked_patients', 0)),
                    room_number=row.get('room_number', ''),
                    wait_minutes=float(row.get('wait_minutes', 0)),
                    data_source=row.get('data_source', 'unknown'),
                )
                records.append(record)

            # 分批插入，提高效率
            batch_size = 500
            for i in range(0, len(records), batch_size):
                batch = records[i:i + batch_size]
                session.add_all(batch)
                session.commit()
                count += len(batch)
                logger.info(f'已插入 {count}/{len(records)} 条记录')

        except SQLAlchemyError as e:
            session.rollback()
            logger.error(f'批量插入失败: {e}')
            raise
        finally:
            session.close()

        return count

    def query_all(self) -> pd.DataFrame:
        """查询所有候诊记录"""
        session = self.Session()
        try:
            result = session.query(HospitalWaiting).all()
            return pd.DataFrame([r.to_dict() for r in result])
        finally:
            session.close()

    def query_by_department(self, department: str) -> pd.DataFrame:
        """按科室查询"""
        session = self.Session()
        try:
            result = session.query(HospitalWaiting).filter(
                HospitalWaiting.department == department
            ).all()
            return pd.DataFrame([r.to_dict() for r in result])
        finally:
            session.close()

    def query_by_filters(self, department: str = None, date: str = None,
                         time_slot: str = None, hospital_level: str = None) -> pd.DataFrame:
        """多条件查询"""
        session = self.Session()
        try:
            q = session.query(HospitalWaiting)
            if department:
                q = q.filter(HospitalWaiting.department == department)
            if date:
                q = q.filter(HospitalWaiting.date == date)
            if time_slot:
                q = q.filter(HospitalWaiting.time_slot == time_slot)
            if hospital_level:
                q = q.filter(HospitalWaiting.hospital_level == hospital_level)
            result = q.all()
            return pd.DataFrame([r.to_dict() for r in result])
        finally:
            session.close()

    def get_stats(self) -> dict:
        """获取数据统计信息"""
        session = self.Session()
        try:
            total = session.query(func.count(HospitalWaiting.id)).scalar()
            avg_wait = session.query(func.avg(HospitalWaiting.wait_minutes)).scalar()
            max_wait = session.query(func.max(HospitalWaiting.wait_minutes)).scalar()
            min_wait = session.query(func.min(HospitalWaiting.wait_minutes)).scalar()

            # 按科室统计
            dept_stats = session.query(
                HospitalWaiting.department,
                func.count(HospitalWaiting.id).label('count'),
                func.avg(HospitalWaiting.wait_minutes).label('avg_wait'),
            ).group_by(HospitalWaiting.department).all()

            # 按时段统计
            slot_stats = session.query(
                HospitalWaiting.time_slot,
                func.avg(HospitalWaiting.wait_minutes).label('avg_wait'),
                func.count(HospitalWaiting.id).label('count'),
            ).group_by(HospitalWaiting.time_slot).all()

            # 按医院等级统计
            level_stats = session.query(
                HospitalWaiting.hospital_level,
                func.avg(HospitalWaiting.wait_minutes).label('avg_wait'),
            ).group_by(HospitalWaiting.hospital_level).all()

            return {
                'total_records': total or 0,
                'avg_wait': round(avg_wait or 0, 1),
                'max_wait': max_wait or 0,
                'min_wait': min_wait or 0,
                'department_stats': [
                    {'department': d, 'count': c, 'avg_wait': round(a, 1)}
                    for d, c, a in dept_stats
                ],
                'time_slot_stats': [
                    {'time_slot': s, 'avg_wait': round(a, 1), 'count': c}
                    for s, a, c in slot_stats
                ],
                'level_stats': [
                    {'level': l, 'avg_wait': round(a, 1)}
                    for l, a in level_stats
                ],
            }
        finally:
            session.close()

    def get_record_count(self) -> int:
        """获取总记录数"""
        session = self.Session()
        try:
            return session.query(func.count(HospitalWaiting.id)).scalar() or 0
        finally:
            session.close()
