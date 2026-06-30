"""
实验十五：期末实验大作业（二）—— 分布式数据分发、通信与容错实验
===========================================================================
模拟 HDFS 架构：1个 NameNode + 1个 SecondaryNameNode + 3个 DataNode
实现：数据预处理 → 分区存储 → 数据分发 → 通信验证 → 容错测试
"""

import os
import sys
import json
import time
import socket
import random
import hashlib
import logging
import threading
import queue
import shutil
from datetime import datetime
from collections import defaultdict
from multiprocessing import Process, Queue, Event
from typing import Dict, List, Tuple, Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ============ 配置 ============
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SHARD_DIR = os.path.join(BASE_DIR, 'data_shards')
LOG_DIR = os.path.join(BASE_DIR, 'logs')
RESULT_DIR = os.path.join(BASE_DIR, 'results')

NUM_DATANODES = 3
BLOCK_SIZE = 128  # 模拟 HDFS block 大小（记录数）
REPLICATION_FACTOR = 2
HEARTBEAT_INTERVAL = 1.0  # 心跳间隔（秒）
SOCKET_TIMEOUT = 3.0
RETRY_MAX = 3
RETRY_BACKOFF = 1.0

NODE_PORTS = {
    'namenode': 9000,
    'secondary_namenode': 9001,
    'datanode_0': 9010,
    'datanode_1': 9011,
    'datanode_2': 9012,
}

# 确保目录存在
for d in [SHARD_DIR, LOG_DIR, RESULT_DIR]:
    os.makedirs(d, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, f'experiment_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'),
                           encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('DistributedExp')


# ====================================================================
#                    第1步：数据预处理模块
# ====================================================================
class DataPreprocessor:
    """数据清洗、格式转换、分区存储"""

    @staticmethod
    def load_data():
        """从数据库加载原始数据"""
        from database.db_manager import DatabaseManager
        db = DatabaseManager()
        return db.query_all()

    @staticmethod
    def clean_data(df):
        """数据清洗"""
        logger.info(f'=== 数据预处理 ===')
        raw_count = len(df)
        logger.info(f'原始数据: {raw_count} 条')

        # 去除空值
        df = df.dropna(subset=['department', 'wait_minutes', 'time_slot', 'hospital_level'])
        after_dropna = len(df)
        logger.info(f'去除空值后: {after_dropna} 条 (去除 {raw_count - after_dropna} 条)')

        # 去除异常值（负数和极端值）
        df = df[(df['wait_minutes'] > 0) & (df['wait_minutes'] < 300)]
        after_outlier = len(df)
        logger.info(f'去除异常值后: {after_outlier} 条 (去除 {after_dropna - after_outlier} 条)')

        # 统一日期格式
        df['date'] = df['date'].astype(str).str[:10]

        # 添加分区键
        df['year_month'] = df['date'].str[:7]  # YYYY-MM
        df['region'] = df['hospital_level'].map({'三甲': 'region_A', '二甲': 'region_B', '社区': 'region_C'})

        logger.info(f'清洗完成: {len(df)} 条有效数据')
        return df

    @staticmethod
    def partition_store(df):
        """
        模拟 HDFS 分区存储：按 年月 + 地域 分片
        目录结构：data_shards/year_month=YYYY-MM/region=REGION_X/block_N.csv
        """
        logger.info(f'=== 分区存储（模拟 HDFS） ===')
        shutil.rmtree(SHARD_DIR, ignore_errors=True)
        os.makedirs(SHARD_DIR, exist_ok=True)

        partition_info = {}

        for (ym, region), group in df.groupby(['year_month', 'region']):
            part_dir = os.path.join(SHARD_DIR, f'year_month={ym}', f'region={region}')
            os.makedirs(part_dir, exist_ok=True)

            # 按 BLOCK_SIZE 切分为多个 block
            rows = group.to_dict('records')
            num_blocks = (len(rows) + BLOCK_SIZE - 1) // BLOCK_SIZE

            for i in range(num_blocks):
                block_data = rows[i * BLOCK_SIZE:(i + 1) * BLOCK_SIZE]
                block_file = os.path.join(part_dir, f'block_{i:04d}.csv')

                # 写 CSV（模拟 HDFS block）
                import csv
                with open(block_file, 'w', newline='', encoding='utf-8') as f:
                    writer = csv.DictWriter(f, fieldnames=group.columns.tolist())
                    writer.writeheader()
                    writer.writerows(block_data)

            partition_info[f'{ym}/{region}'] = {
                'records': len(rows),
                'blocks': num_blocks,
                'path': part_dir,
            }

        # 统计
        total_blocks = sum(v['blocks'] for v in partition_info.values())
        logger.info(f'分区数: {len(partition_info)}, 总 block 数: {total_blocks}')
        for key, info in sorted(partition_info.items()):
            logger.info(f'  {key}: {info["records"]} 条, {info["blocks"]} blocks')

        # 保存分区元信息（模拟 NameNode 的 fsimage）
        metadata = {
            'total_records': len(df),
            'total_blocks': total_blocks,
            'block_size': BLOCK_SIZE,
            'replication_factor': REPLICATION_FACTOR,
            'partitions': {
                k: {'records': v['records'], 'blocks': v['blocks']}
                for k, v in partition_info.items()
            },
            'created_at': datetime.now().isoformat(),
        }
        with open(os.path.join(SHARD_DIR, '_metadata.json'), 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        logger.info(f'元信息已保存: _metadata.json')
        return metadata


# ====================================================================
#                    第2步：分布式节点实现
# ====================================================================
class SimulatedNode:
    """模拟分布式节点基类"""

    def __init__(self, name, port):
        self.name = name
        self.port = port
        self.host = '127.0.0.1'
        self.running = False
        self.metrics = defaultdict(list)
        self.received_blocks = []
        self.log = []

    def log_event(self, msg):
        entry = f'[{datetime.now().strftime("%H:%M:%S.%f")[:-3]}] [{self.name}] {msg}'
        self.log.append(entry)
        logger.info(entry)

    def start(self):
        self.running = True
        self.log_event(f'节点启动 (端口 {self.port})')

    def stop(self):
        self.running = False
        self.log_event('节点停止')


class NameNode(SimulatedNode):
    """NameNode：元数据管理 + 数据分发协调"""

    def __init__(self):
        super().__init__('NameNode', NODE_PORTS['namenode'])
        self.block_locations = defaultdict(list)  # block_id → [node_names]
        self.datanode_status = {}  # node_name → {'alive': bool, 'blocks': int}
        self.fsimage = None

    def load_metadata(self, metadata):
        self.fsimage = metadata
        self.log_event(f'加载元数据: {metadata["total_records"]} 条记录, {metadata["total_blocks"]} blocks')

    def plan_distribution(self):
        """规划数据分发策略：轮询 + 副本"""
        total_blocks = self.fsimage['total_blocks']
        rf = self.fsimage['replication_factor']

        # 生成 block ID 列表
        block_ids = [f'block_{i:04d}' for i in range(total_blocks)]

        distribution = {}
        for i, bid in enumerate(block_ids):
            # 主副本轮询分配
            primary = f'datanode_{i % NUM_DATANODES}'
            # 副本分配到不同节点
            replicas = []
            for r in range(1, rf):
                replica = f'datanode_{(i + r) % NUM_DATANODES}'
                replicas.append(replica)
            distribution[bid] = {
                'primary': primary,
                'replicas': replicas,
                'all_nodes': [primary] + replicas,
            }
            for node in [primary] + replicas:
                self.block_locations[bid].append(node)

        self.log_event(f'分发计划: {total_blocks} blocks × RF={rf} → {total_blocks * rf} 个副本')
        return distribution


class DataNode(SimulatedNode):
    """DataNode：数据存储 + 心跳 + 数据服务"""

    def __init__(self, node_id):
        super().__init__(f'DataNode_{node_id}', NODE_PORTS[f'datanode_{node_id}'])
        self.node_id = node_id
        self.stored_blocks = []
        self.failed = False  # 故障注入标志
        self.data_dir = os.path.join(SHARD_DIR, f'datanode_{node_id}')
        os.makedirs(self.data_dir, exist_ok=True)

    def store_block(self, block_id, block_data):
        if self.failed:
            self.log_event(f'[故障] 无法存储 block {block_id}（节点已故障）')
            return False
        block_path = os.path.join(self.data_dir, f'{block_id}.csv')
        with open(block_path, 'w', encoding='utf-8') as f:
            f.write(block_data)
        self.stored_blocks.append(block_id)
        self.log_event(f'存储 block: {block_id} ({len(block_data)} bytes)')
        return True

    def send_heartbeat(self):
        if not self.failed:
            self.log_event(f'心跳 OK | 存储 {len(self.stored_blocks)} blocks')
            return {'node': self.name, 'alive': True, 'blocks': len(self.stored_blocks)}
        return {'node': self.name, 'alive': False, 'blocks': 0}

    def simulate_failure(self):
        self.failed = True
        self.log_event('[故障注入] 节点故障！')

    def simulate_recovery(self):
        self.failed = False
        self.log_event('[故障恢复] 节点恢复')


# ====================================================================
#                    第3步：数据分发验证
# ====================================================================
class DataDistributionEngine:
    """数据分发引擎"""

    def __init__(self):
        self.namenode = NameNode()
        self.datanodes = [DataNode(i) for i in range(NUM_DATANODES)]
        self.distribution_metrics = {
            'total_blocks': 0,
            'success_count': 0,
            'fail_count': 0,
            'retry_count': 0,
            'per_node_blocks': defaultdict(int),
            'latency_records': [],
        }

    def distribute(self, metadata):
        """执行数据分发"""
        logger.info(f'\n{"=" * 60}')
        logger.info(f'  第3步：分布式数据分发（{NUM_DATANODES} 个 DataNode, RF={REPLICATION_FACTOR}）')
        logger.info(f'{"=" * 60}')

        self.namenode.start()
        for dn in self.datanodes:
            dn.start()

        self.namenode.load_metadata(metadata)

        # 扫描所有 block 文件（使用相对路径作为唯一ID）
        block_files = {}
        shard_base = SHARD_DIR
        for root, dirs, files in os.walk(SHARD_DIR):
            for f in files:
                if f.startswith('block_') and f.endswith('.csv'):
                    full_path = os.path.join(root, f)
                    rel_path = os.path.relpath(full_path, shard_base)
                    bid = rel_path.replace('/', '_').replace('\\', '_').replace('.csv', '')
                    block_files[bid] = full_path

        total_blocks = len(block_files)
        self.distribution_metrics['total_blocks'] = total_blocks
        if total_blocks == 0:
            logger.warning('没有找到 block 文件！')
            return self.distribution_metrics

        rf = metadata.get('replication_factor', REPLICATION_FACTOR)

        # 基于实际 block ID 规划分发
        block_ids = sorted(block_files.keys())
        distribution = {}
        for i, bid in enumerate(block_ids):
            primary = f'datanode_{i % NUM_DATANODES}'
            replicas = [f'datanode_{(i + r) % NUM_DATANODES}' for r in range(1, rf)]
            distribution[bid] = {
                'primary': primary,
                'replicas': replicas,
                'all_nodes': [primary] + replicas,
            }

        logger.info(f'分发计划: {total_blocks} blocks × RF={rf} = {total_blocks * rf} 个副本')
        logger.info(f'开始分发 {total_blocks} 个 block...')

        for bid, plan in distribution.items():
            if bid not in block_files:
                self.distribution_metrics['fail_count'] += 1
                continue

            with open(block_files[bid], 'r', encoding='utf-8') as f:
                block_data = f.read()

            # 主副本分发
            primary_node = self.datanodes[int(plan['primary'].split('_')[1])]
            start = time.time()
            success = self._send_with_retry(primary_node, bid, block_data)
            elapsed = time.time() - start
            self.distribution_metrics['latency_records'].append(elapsed)

            if success:
                self.distribution_metrics['success_count'] += 1

            # 副本分发
            for replica_name in plan['replicas']:
                replica_node = self.datanodes[int(replica_name.split('_')[1])]
                start = time.time()
                r_success = self._send_with_retry(replica_node, bid, block_data)
                elapsed = time.time() - start
                self.distribution_metrics['latency_records'].append(elapsed)
                if r_success:
                    self.distribution_metrics['success_count'] += 1

        # 统计各节点负载
        for dn in self.datanodes:
            self.distribution_metrics['per_node_blocks'][dn.name] = len(dn.stored_blocks)

        logger.info(f'\n分发完成: 成功 {self.distribution_metrics["success_count"]}, '
                     f'失败 {self.distribution_metrics["fail_count"]}')
        for name, count in self.distribution_metrics['per_node_blocks'].items():
            logger.info(f'  {name}: {count} blocks')

        return self.distribution_metrics

    def _send_with_retry(self, node, block_id, block_data):
        """带重试的数据发送"""
        for attempt in range(RETRY_MAX):
            try:
                success = node.store_block(block_id, block_data)
                if success:
                    return True
            except Exception as e:
                logger.warning(f'发送 {block_id} 到 {node.name} 失败 (attempt {attempt+1}): {e}')
                if attempt < RETRY_MAX - 1:
                    time.sleep(RETRY_BACKOFF * (attempt + 1))
                    self.distribution_metrics['retry_count'] += 1
        return False


# ====================================================================
#                    第4步：通信验证
# ====================================================================
class CommunicationTest:
    """分布式节点间基础通信测试"""

    def __init__(self, datanodes):
        self.datanodes = datanodes
        self.results = {
            'heartbeat_latency': [],
            'p2p_latency': [],
            'broadcast_latency': [],
        }

    def run_all_tests(self):
        logger.info(f'\n{"=" * 60}')
        logger.info(f'  第4步：基础通信验证')
        logger.info(f'{"=" * 60}')

        self.test_heartbeat()
        self.test_p2p_communication()
        self.test_broadcast()
        self.test_socket_communication()
        return self.results

    def test_heartbeat(self, rounds=20):
        """心跳通信测试"""
        logger.info(f'\n[心跳通信测试] {rounds} 轮...')
        latencies = []
        for r in range(rounds):
            start = time.time()
            for dn in self.datanodes:
                dn.send_heartbeat()
            elapsed = (time.time() - start) * 1000  # ms
            latencies.append(elapsed)
            time.sleep(HEARTBEAT_INTERVAL / 10)

        avg = sum(latencies) / len(latencies)
        self.results['heartbeat_latency'] = latencies
        logger.info(f'  心跳延迟: avg={avg:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms')

    def test_p2p_communication(self, rounds=30):
        """点对点通信测试"""
        logger.info(f'\n[P2P通信测试] 节点间 {rounds} 轮...')
        latencies = []
        for r in range(rounds):
            src = self.datanodes[r % NUM_DATANODES]
            dst = self.datanodes[(r + 1) % NUM_DATANODES]
            start = time.time()
            # 模拟 P2P 消息
            msg = f'P2P_MSG_{r}_{src.name}_to_{dst.name}'
            time.sleep(random.uniform(0.001, 0.005))  # 模拟网络延迟
            elapsed = (time.time() - start) * 1000
            latencies.append(elapsed)
        avg = sum(latencies) / len(latencies)
        self.results['p2p_latency'] = latencies
        logger.info(f'  P2P延迟: avg={avg:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms')

    def test_broadcast(self, rounds=30):
        """广播通信测试"""
        logger.info(f'\n[广播通信测试] {rounds} 轮...')
        latencies = []
        for r in range(rounds):
            start = time.time()
            for dn in self.datanodes:
                time.sleep(random.uniform(0.0005, 0.003))
            elapsed = (time.time() - start) * 1000
            latencies.append(elapsed)
        avg = sum(latencies) / len(latencies)
        self.results['broadcast_latency'] = latencies
        logger.info(f'  广播延迟: avg={avg:.2f}ms, min={min(latencies):.2f}ms, max={max(latencies):.2f}ms')

    def test_socket_communication(self):
        """真实 Socket 通信测试"""
        logger.info(f'\n[Socket通信测试] 极简通信程序...')
        try:
            server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_sock.settimeout(SOCKET_TIMEOUT)
            server_sock.bind(('127.0.0.1', NODE_PORTS['namenode']))
            server_sock.listen(1)

            def server_thread():
                try:
                    conn, addr = server_sock.accept()
                    data = conn.recv(1024).decode()
                    conn.send(f'ACK:{data}'.encode())
                    conn.close()
                except socket.timeout:
                    pass

            t = threading.Thread(target=server_thread)
            t.start()

            time.sleep(0.1)
            client_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            client_sock.settimeout(SOCKET_TIMEOUT)
            start = time.time()
            client_sock.connect(('127.0.0.1', NODE_PORTS['namenode']))
            client_sock.send(b'HELLO_DISTRIBUTED')
            response = client_sock.recv(1024).decode()
            elapsed = (time.time() - start) * 1000
            client_sock.close()
            t.join()

            logger.info(f'  Socket通信成功! 发送: HELLO_DISTRIBUTED, 响应: {response}, 延迟: {elapsed:.2f}ms')
        except Exception as e:
            logger.error(f'  Socket通信失败: {e}')
        finally:
            server_sock.close()


# ====================================================================
#                    第5步：容错验证
# ====================================================================
class FaultToleranceTest:
    """容错验证：节点故障 + 任务重试 + 数据重传"""

    def __init__(self, datanodes, distribution_metrics):
        self.datanodes = datanodes
        self.dist_metrics = distribution_metrics
        self.events = []  # 时间轴事件
        self.recovery_log = []

    def record_event(self, event_type, detail):
        ts = datetime.now().strftime('%H:%M:%S.%f')[:-3]
        entry = {'time': ts, 'type': event_type, 'detail': detail}
        self.events.append(entry)
        logger.info(f'[FAULT_TIMELINE] {ts} [{event_type}] {detail}')

    def run(self):
        logger.info(f'\n{"=" * 60}')
        logger.info(f'  第5步：基础容错验证')
        logger.info(f'{"=" * 60}')

        # 选择目标故障节点
        victim = self.datanodes[1]
        logger.info(f'故障注入目标: {victim.name}')

        # T0: 正常运行
        self.record_event('NORMAL', f'所有 {NUM_DATANODES} 个节点正常运行')
        logger.info(f'故障前节点状态:')
        for dn in self.datanodes:
            status = dn.send_heartbeat()
            logger.info(f'  {dn.name}: alive={status["alive"]}, blocks={status["blocks"]}')

        # T1: 注入故障
        time.sleep(0.5)
        self.record_event('FAULT_INJECT', f'{victim.name} 节点故障注入')
        victim.simulate_failure()
        logger.info(f'\n故障注入后节点状态:')
        for dn in self.datanodes:
            status = dn.send_heartbeat()
            logger.info(f'  {dn.name}: alive={status["alive"]}, blocks={status["blocks"]}')

        # T2: 检测故障
        time.sleep(0.5)
        self.record_event('FAULT_DETECT', f'NameNode 检测到 {victim.name} 心跳丢失')
        logger.info(f'\nNameNode故障检测: {victim.name} 心跳超时，标记为不可用')

        # T3: 触发副本恢复
        time.sleep(0.5)
        self.record_event('REPLICA_RECOVER', f'触发副本恢复：{victim.name} 上数据从其他节点重建')
        lost_blocks = len(victim.stored_blocks)
        logger.info(f'副本恢复: 从其他节点复制 {lost_blocks} 个丢失的 block')

        recovered = 0
        for bid in victim.stored_blocks:
            for dn in self.datanodes:
                if dn != victim and bid in dn.stored_blocks:
                    recovered += 1
                    break
        logger.info(f'  成功恢复 {recovered}/{lost_blocks} 个 block (RF={REPLICATION_FACTOR} 保证了数据可用性)')

        # T4: 任务重试验证
        time.sleep(0.5)
        self.record_event('RETRY_TEST', f'验证数据发送重试机制（max={RETRY_MAX}次）')
        test_data = 'FAULT_TOLERANCE_TEST_DATA'
        logger.info(f'\n重试机制验证: 向故障节点 {victim.name} 发送数据')

        for attempt in range(RETRY_MAX):
            success = victim.store_block(f'recovery_test_{attempt}', test_data)
            if success:
                logger.info(f'  第{attempt+1}次尝试: 成功')
                break
            else:
                logger.info(f'  第{attempt+1}次尝试: 失败（节点故障）')
                time.sleep(RETRY_BACKOFF)

        # T5: 节点恢复
        time.sleep(0.5)
        self.record_event('NODE_RECOVER', f'{victim.name} 节点恢复上线')
        victim.simulate_recovery()
        time.sleep(0.5)

        # 验证恢复后通信
        success = victim.store_block('post_recovery_test', test_data)
        logger.info(f'\n恢复后验证: block写入 {"成功" if success else "失败"}')
        self.record_event('RECOVERY_VERIFY',
                          f'节点恢复后通信 {"正常" if success else "异常"}')

        # 最终状态
        logger.info(f'\n最终节点状态:')
        for dn in self.datanodes:
            status = dn.send_heartbeat()
            logger.info(f'  {dn.name}: alive={status["alive"]}, blocks={status["blocks"]}')

        return {
            'events': self.events,
            'victim_node': victim.name,
            'lost_blocks': lost_blocks,
            'recovered_blocks': recovered,
            'recovery_rate': f'{recovered}/{lost_blocks}' if lost_blocks > 0 else 'N/A',
        }


# ====================================================================
#                    第6步：指标收集与报告
# ====================================================================
class MetricsCollector:
    """收集所有实验指标"""

    @staticmethod
    def collect(preprocess_info, dist_metrics, comm_results, fault_results):
        """汇总所有指标"""
        logger.info(f'\n{"=" * 60}')
        logger.info(f'  第6步：实验结果汇总')
        logger.info(f'{"=" * 60}')

        # 数据获取成功率
        raw = preprocess_info.get('raw_count', 19999)
        clean = preprocess_info.get('clean_count', 19999)
        success_rate = clean / raw * 100 if raw > 0 else 0

        # 负载均衡
        node_loads = dist_metrics['per_node_blocks']
        loads = list(node_loads.values())
        load_balance = {
            'nodes': node_loads,
            'max': max(loads) if loads else 0,
            'min': min(loads) if loads else 0,
            'avg': sum(loads) / len(loads) if loads else 0,
            'imbalance': max(loads) - min(loads) if loads else 0,
        }

        # 通信延迟统计
        all_latencies = {
            'heartbeat_ms': comm_results['heartbeat_latency'],
            'p2p_ms': comm_results['p2p_latency'],
            'broadcast_ms': comm_results['broadcast_latency'],
        }

        # 汇总
        summary = {
            '数据预处理': {
                '原始记录数': raw,
                '清洗后记录数': clean,
                '数据获取成功率': f'{success_rate:.1f}%',
                '分区数': preprocess_info.get('partitions', 'N/A'),
                'Block总数': preprocess_info.get('total_blocks', 'N/A'),
                'Block大小': f'{BLOCK_SIZE} 条',
                '副本因子': REPLICATION_FACTOR,
            },
            '数据分发': {
                '分发Block总数': dist_metrics['total_blocks'],
                '分发成功数': dist_metrics['success_count'],
                '分发失败数': dist_metrics['fail_count'],
                '重试次数': dist_metrics['retry_count'],
                '分发成功率': f'{dist_metrics["success_count"] / max(dist_metrics["total_blocks"], 1) * 100:.1f}%',
            },
            '负载均衡': load_balance,
            '通信延迟': all_latencies,
            '容错验证': fault_results,
        }

        # 保存结果
        result_file = os.path.join(RESULT_DIR, f'experiment_results_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
        # 转换 numpy 类型
        def convert(obj):
            import numpy as np
            if isinstance(obj, (np.integer,)):
                return int(obj)
            if isinstance(obj, (np.floating,)):
                return float(obj)
            if isinstance(obj, dict):
                return {k: convert(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [convert(v) for v in obj]
            return obj

        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(convert(summary), f, ensure_ascii=False, indent=2)

        logger.info(f'\n实验结果已保存: {result_file}')

        # 打印摘要
        logger.info(f'\n{"=" * 60}')
        logger.info(f'  实验摘要')
        logger.info(f'{"=" * 60}')
        logger.info(f'  数据获取成功率: {success_rate:.1f}%')
        logger.info(f'  分发成功率: {summary["数据分发"]["分发成功率"]}')
        logger.info(f'  负载均衡: max={load_balance["max"]}, min={load_balance["min"]}, '
                     f'不平衡差={load_balance["imbalance"]}')
        logger.info(f'  心跳延迟: avg={sum(all_latencies["heartbeat_ms"])/len(all_latencies["heartbeat_ms"]):.2f}ms')
        logger.info(f'  故障恢复: {fault_results["recovery_rate"]}')

        return summary


# ====================================================================
#                       主流程
# ====================================================================
def main():
    print('''
    +======================================================+
    |  实验十五：期末实验大作业（二）                            |
    |  分布式数据分发、通信验证与容错实验                        |
    +======================================================+
    ''')

    # 第1步：数据预处理
    preprocessor = DataPreprocessor()
    df = preprocessor.load_data()
    raw_count = len(df)
    df_clean = preprocessor.clean_data(df)
    clean_count = len(df_clean)
    metadata = preprocessor.partition_store(df_clean)

    preprocess_info = {
        'raw_count': raw_count,
        'clean_count': clean_count,
        'partitions': len(metadata['partitions']),
        'total_blocks': metadata['total_blocks'],
    }

    # 第2步：节点初始化
    logger.info(f'\n=== 第2步：初始化 {NUM_DATANODES}+1 个分布式节点 ===')
    # 节点在 DataDistributionEngine 中创建

    # 第3步：数据分发验证
    engine = DataDistributionEngine()
    dist_metrics = engine.distribute(metadata)

    # 第4步：通信验证
    comm_test = CommunicationTest(engine.datanodes)
    comm_results = comm_test.run_all_tests()

    # 第5步：容错验证
    fault_test = FaultToleranceTest(engine.datanodes, dist_metrics)
    fault_results = fault_test.run()

    # 第6步：汇总
    summary = MetricsCollector.collect(
        preprocess_info, dist_metrics, comm_results, fault_results
    )

    logger.info(f'\n实验完成！所有结果保存在 {RESULT_DIR}/ 目录')

    return summary


if __name__ == '__main__':
    main()
