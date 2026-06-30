"""
性能基准测试套件
实验十六 基础部分(3) — 处理时间、吞吐量、资源利用率
"""

import sys, os, time, json, psutil, threading, warnings
from datetime import datetime
from collections import defaultdict

warnings.filterwarnings('ignore')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), 'benchmark_results')
os.makedirs(OUTPUT_DIR, exist_ok=True)


class PerformanceBenchmark:
    """性能基准测试"""

    def __init__(self):
        self.results = {}
        self.cpu_samples = []
        self.mem_samples = []
        self._monitoring = False

    def _monitor_resources(self):
        """后台资源监控线程"""
        while self._monitoring:
            self.cpu_samples.append(psutil.cpu_percent(interval=0.1))
            self.mem_samples.append(psutil.virtual_memory().percent)
            time.sleep(0.2)

    def start_monitoring(self):
        self._monitoring = True
        self._monitor_thread = threading.Thread(target=self._monitor_resources, daemon=True)
        self._monitor_thread.start()

    def stop_monitoring(self):
        self._monitoring = False
        return {
            'cpu_avg': round(sum(self.cpu_samples) / len(self.cpu_samples), 1) if self.cpu_samples else 0,
            'cpu_max': round(max(self.cpu_samples), 1) if self.cpu_samples else 0,
            'mem_avg': round(sum(self.mem_samples) / len(self.mem_samples), 1) if self.mem_samples else 0,
            'mem_max': round(max(self.mem_samples), 1) if self.mem_samples else 0,
        }

    # ---------- Test 1: Prediction Throughput ----------
    def test_prediction_throughput(self):
        from model.predict import WaitTimePredictor

        print('\n[Benchmark 1] Prediction Throughput')
        predictor = WaitTimePredictor()
        predictor.initialize()

        test_dept = '心内科'
        today = datetime.now().strftime('%Y-%m-%d')

        # Warm up
        for _ in range(10):
            predictor.predict_single(test_dept, today, '上午', '三甲')

        results = {}
        for batch_size in [1, 10, 50, 100, 200]:
            self.start_monitoring()
            times = []
            t0 = time.time()
            for _ in range(batch_size):
                predictor.predict_single(test_dept, today, '上午', '三甲')
            elapsed = time.time() - t0
            resource = self.stop_monitoring()

            throughput = batch_size / elapsed
            avg_latency = elapsed / batch_size * 1000

            results[f'batch_{batch_size}'] = {
                'batch_size': batch_size,
                'total_time_s': round(elapsed, 3),
                'throughput_qps': round(throughput, 1),
                'avg_latency_ms': round(avg_latency, 2),
                'cpu_avg_pct': resource['cpu_avg'],
                'mem_avg_pct': resource['mem_avg'],
            }
            print(f'  batch={batch_size:3d}: {elapsed:.3f}s, {throughput:.1f} qps, '
                  f'{avg_latency:.2f}ms/pred, CPU {resource["cpu_avg"]}%')

        self.results['prediction_throughput'] = results
        return results

    # ---------- Test 2: Database Query Performance ----------
    def test_db_query_performance(self):
        from database.db_manager import DatabaseManager

        print('\n[Benchmark 2] Database Query Performance')
        db = DatabaseManager()

        tests = {
            'simple_count': lambda: db.get_record_count(),
            'full_query': lambda: len(db.query_all()),
            'filtered_query': lambda: len(db.query_by_filters(department='心内科', time_slot='上午')),
            'aggregate_stats': lambda: db.get_stats(),
        }

        results = {}
        for name, func in tests.items():
            self.start_monitoring()
            t0 = time.time()
            result = func()
            elapsed = time.time() - t0
            resource = self.stop_monitoring()
            results[name] = {'elapsed_ms': round(elapsed * 1000, 2), 'cpu_pct': resource['cpu_avg']}
            print(f'  {name:20s}: {elapsed*1000:.2f}ms, CPU {resource["cpu_avg"]}%')

        self.results['db_queries'] = results
        return results

    # ---------- Test 3: API Response Time ----------
    def test_api_response_times(self):
        from web.app import app, init_system
        init_system()

        print('\n[Benchmark 3] API Response Times')
        results = {}

        with app.test_client() as client:
            endpoints = [
                ('GET', '/api/stats'),
                ('GET', '/api/departments'),
                ('GET', '/api/model_info'),
                ('GET', '/api/chart_data'),
            ]

            for method, path in endpoints:
                times = []
                for _ in range(20):
                    t0 = time.time()
                    r = client.get(path)
                    times.append((time.time() - t0) * 1000)
                avg = sum(times) / len(times)
                results[path] = {
                    'avg_ms': round(avg, 2),
                    'min_ms': round(min(times), 2),
                    'max_ms': round(max(times), 2),
                    'p95_ms': round(sorted(times)[int(len(times) * 0.95)], 2),
                }
                print(f'  {method} {path:20s}: avg={avg:.2f}ms, p95={results[path]["p95_ms"]:.2f}ms')

            # POST endpoints
            for path, body in [
                ('/api/predict', {'department': '心内科', 'date': '2026-07-01',
                                  'time_slot': '上午', 'hospital_level': '三甲'}),
                ('/api/optimize', {'department': '心内科', 'date': '2026-07-01',
                                   'hospital_level': '三甲'}),
            ]:
                times = []
                for _ in range(20):
                    t0 = time.time()
                    r = client.post(path, json=body)
                    times.append((time.time() - t0) * 1000)
                avg = sum(times) / len(times)
                results[path] = {
                    'avg_ms': round(avg, 2),
                    'min_ms': round(min(times), 2),
                    'max_ms': round(max(times), 2),
                    'p95_ms': round(sorted(times)[int(len(times) * 0.95)], 2),
                }
                print(f'  POST {path:19s}: avg={avg:.2f}ms, p95={results[path]["p95_ms"]:.2f}ms')

        self.results['api_response'] = results
        return results

    # ---------- Test 4: Data Processing Throughput ----------
    def test_data_throughput(self):
        from database.db_manager import DatabaseManager
        import pandas as pd

        print('\n[Benchmark 4] Data Processing Throughput')
        db = DatabaseManager()
        df = db.query_all()

        sizes = [1000, 5000, 10000, len(df)]
        results = {}

        for size in sizes:
            subset = df.head(size)
            self.start_monitoring()
            t0 = time.time()

            # Simulate a data pipeline: filter -> aggregate -> sort
            result = (subset
                      .groupby('department')
                      .agg({'wait_minutes': ['mean', 'std', 'count'], 'booked_patients': 'mean'})
                      .sort_values(('wait_minutes', 'mean'), ascending=False))

            elapsed = time.time() - t0
            resource = self.stop_monitoring()
            throughput = size / elapsed
            results[f'n={size}'] = {
                'records': size,
                'time_s': round(elapsed, 3),
                'throughput_rec_s': round(throughput, 1),
                'cpu_pct': resource['cpu_avg'],
            }
            print(f'  n={size:5d}: {elapsed:.3f}s, {throughput:.0f} rec/s, CPU {resource["cpu_avg"]}%')

        self.results['data_throughput'] = results
        return results

    # ---------- Test 5: Model Training Benchmark ----------
    def test_training_benchmark(self):
        from database.db_manager import DatabaseManager
        from model.train import ModelTrainer

        print('\n[Benchmark 5] Model Training Performance')
        db = DatabaseManager()
        df = db.query_all()

        sizes = [2000, 5000, 10000, len(df)]
        results = {}

        for size in sizes:
            subset = df.head(size)
            trainer = ModelTrainer()

            self.start_monitoring()
            t0 = time.time()
            X, y = trainer._feature_engineering(subset)

            from sklearn.model_selection import train_test_split, cross_val_score
            from sklearn.ensemble import RandomForestRegressor

            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42)

            rf = RandomForestRegressor(n_estimators=100, max_depth=20, random_state=42, n_jobs=-1)
            rf.fit(X_train, y_train)

            train_time = time.time() - t0
            resource = self.stop_monitoring()

            from sklearn.metrics import r2_score
            r2 = r2_score(y_test, rf.predict(X_test))

            results[f'n={size}'] = {
                'records': size,
                'train_time_s': round(train_time, 2),
                'r2': round(r2, 4),
                'cpu_pct': resource['cpu_avg'],
            }
            print(f'  n={size:5d}: {train_time:.2f}s, R2={r2:.4f}, CPU {resource["cpu_avg"]}%')

        self.results['training_benchmark'] = results
        return results

    # ---------- Save ----------
    def save(self):
        path = os.path.join(OUTPUT_DIR, f'benchmark_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, ensure_ascii=False, indent=2)
        print(f'\nBenchmark results saved: {path}')
        return path

    def run_all(self):
        print('=' * 60)
        print('  Performance Benchmark Suite')
        print('=' * 60)
        self.test_prediction_throughput()
        self.test_db_query_performance()
        self.test_api_response_times()
        self.test_data_throughput()
        self.test_training_benchmark()
        return self.save()


if __name__ == '__main__':
    bm = PerformanceBenchmark()
    bm.run_all()
