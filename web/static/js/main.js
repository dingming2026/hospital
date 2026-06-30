/**
 * 医院候诊时间预测系统 - 前端交互逻辑
 */

// ==================== 全局状态 ====================
let deptChart = null;
let slotChart = null;
let departments = [];

// ==================== 初始化 ====================
document.addEventListener('DOMContentLoaded', () => {
    initDatePickers();
    loadDepartments();
    loadStats();
    loadModelInfo();
    loadChartData();
    bindEvents();

    // 安全超时：5秒后强制隐藏加载遮罩
    setTimeout(() => {
        _loadingCount = 0;
        const overlay = document.getElementById('loadingOverlay');
        if (overlay) overlay.style.display = 'none';
    }, 5000);

    // 定时刷新统计数据（每30秒）
    setInterval(loadStats, 30000);
});

// ==================== 日期选择器 ====================
function initDatePickers() {
    const today = new Date().toISOString().split('T')[0];
    const maxDate = new Date();
    maxDate.setMonth(maxDate.getMonth() + 3);
    const maxDateStr = maxDate.toISOString().split('T')[0];

    const predDate = document.getElementById('predDate');
    const optDate = document.getElementById('optDate');
    if (predDate) {
        predDate.value = today;
        predDate.min = today;
        predDate.max = maxDateStr;
    }
    if (optDate) {
        optDate.value = today;
        optDate.min = today;
        optDate.max = maxDateStr;
    }
}

// ==================== 事件绑定 ====================
function bindEvents() {
    document.getElementById('predictForm').addEventListener('submit', handlePredict);
    document.getElementById('optimizeBtn').addEventListener('click', handleOptimize);

    const bookedSlider = document.getElementById('predBooked');
    if (bookedSlider) {
        bookedSlider.addEventListener('input', function() {
            document.getElementById('bookedVal').textContent = this.value + '人';
        });
    }
}

// ==================== API 调用 ====================
async function apiCall(url, options = {}) {
    showLoading(true);
    try {
        const fetchOptions = { ...options };
        // Only set Content-Type for POST/PUT requests
        if (!fetchOptions.headers) {
            fetchOptions.headers = {};
        }
        if (fetchOptions.method === 'POST' || fetchOptions.method === 'PUT') {
            fetchOptions.headers['Content-Type'] = 'application/json';
        }
        const response = await fetch(url, fetchOptions);
        const data = await response.json();
        if (!data.success) {
            showToast(data.error || '请求失败', 'danger');
        }
        return data;
    } catch (error) {
        showToast('网络请求失败: ' + error.message, 'danger');
        return { success: false, error: error.message };
    } finally {
        showLoading(false);
    }
}

// ==================== 加载基础数据 ====================
async function loadDepartments() {
    const data = await apiCall('/api/departments');
    if (data.success && data.departments) {
        departments = data.departments;
        populateDeptSelects(data.departments);
    }
}

function populateDeptSelects(depts) {
    const predSelect = document.getElementById('predDept');
    const optSelect = document.getElementById('optDept');

    [predSelect, optSelect].forEach(select => {
        if (!select) return;
        // 保留第一个 option
        select.innerHTML = '<option value="">请选择科室...</option>';
        depts.forEach(d => {
            const option = document.createElement('option');
            option.value = d.name;
            option.textContent = `${d.name} (基准${d.base_wait}分钟)`;
            select.appendChild(option);
        });
    });

    // 默认选择心内科
    if (predSelect && predSelect.options.length > 1) predSelect.selectedIndex = 1;
    if (optSelect && optSelect.options.length > 1) optSelect.selectedIndex = 1;
}

// ==================== 加载统计 ====================
async function loadStats() {
    const data = await apiCall('/api/stats');
    if (data.success && data.data) {
        const stats = data.data;
        document.getElementById('totalRecords').textContent = stats.total_records.toLocaleString();
        document.getElementById('avgWait').innerHTML = `${stats.avg_wait} <small>分钟</small>`;

        // 找最忙科室
        if (stats.department_stats && stats.department_stats.length > 0) {
            const busiest = stats.department_stats.reduce((a, b) =>
                a.avg_wait > b.avg_wait ? a : b
            );
            document.getElementById('busiestDept').textContent = busiest.department;
        }
    }
}

// ==================== 加载模型信息 ====================
async function loadModelInfo() {
    const data = await apiCall('/api/model_info');
    const badge = document.getElementById('modelStatus');
    if (data.success) {
        if (data.model_loaded) {
            badge.textContent = '✅ 模型就绪';
            badge.className = 'badge bg-success';
            document.getElementById('modelR2').textContent = data.metrics.r2
                ? (data.metrics.r2 * 100).toFixed(1) + '%'
                : '--';
        } else {
            badge.textContent = '⚠️ 模型未训练';
            badge.className = 'badge bg-warning text-dark';
            document.getElementById('modelR2').textContent = '--';
        }
    }
}

// ==================== 加载图表数据 ====================
async function loadChartData() {
    const data = await apiCall('/api/chart_data');
    if (data.success) {
        renderDeptChart(data.department_chart);
        renderSlotChart(data.time_slot_chart);
    }
}

function renderDeptChart(chartData) {
    const ctx = document.getElementById('deptChart').getContext('2d');
    if (deptChart) deptChart.destroy();

    const colors = chartData.avg_wait.map((v, i) => {
        const opacity = 0.5 + (i / chartData.labels.length) * 0.5;
        return `rgba(67, 97, 238, ${opacity})`;
    });

    deptChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: chartData.labels,
            datasets: [{
                label: '平均候诊时间 (分钟)',
                data: chartData.avg_wait,
                backgroundColor: colors,
                borderColor: 'rgba(67, 97, 238, 1)',
                borderWidth: 1,
                borderRadius: 6,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            indexAxis: 'y',
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: ctx => `${ctx.raw} 分钟`,
                    },
                },
            },
            scales: {
                x: {
                    title: { display: true, text: '候诊时间 (分钟)' },
                    grid: { display: true, color: 'rgba(0,0,0,0.05)' },
                },
                y: {
                    title: { display: true, text: '科室' },
                },
            },
        },
    });
}

function renderSlotChart(chartData) {
    const ctx = document.getElementById('slotChart').getContext('2d');
    if (slotChart) slotChart.destroy();

    slotChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: chartData.labels,
            datasets: [{
                label: '平均候诊时间 (分钟)',
                data: chartData.avg_wait,
                backgroundColor: ['#ef476f', '#ff9f1c', '#06d6a0'],
                borderRadius: 8,
                borderWidth: 0,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
            },
            scales: {
                y: {
                    beginAtZero: true,
                    title: { display: true, text: '候诊时间 (分钟)' },
                    grid: { display: true, color: 'rgba(0,0,0,0.05)' },
                },
            },
        },
    });
}

// ==================== 预测功能 ====================
async function handlePredict(e) {
    e.preventDefault();

    const department = document.getElementById('predDept').value;
    const date = document.getElementById('predDate').value;
    const timeSlot = document.getElementById('predSlot').value;
    const hospitalLevel = document.getElementById('predLevel').value;
    const bookedPatients = parseInt(document.getElementById('predBooked').value);

    if (!department) {
        showToast('请选择就诊科室', 'warning');
        return;
    }

    document.getElementById('predictBtn').disabled = true;
    document.getElementById('predictBtn').innerHTML = '<span class="spinner-border spinner-border-sm"></span> 预测中...';

    const data = await apiCall('/api/predict', {
        method: 'POST',
        body: JSON.stringify({
            department, date, time_slot: timeSlot,
            hospital_level: hospitalLevel, booked_patients: bookedPatients,
        }),
    });

    document.getElementById('predictBtn').disabled = false;
    document.getElementById('predictBtn').innerHTML = '<i class="bi bi-search"></i> 开始预测';

    if (data.success && data.data) {
        renderPredictResult(data.data);
    }
}

function renderPredictResult(result) {
    const container = document.getElementById('predictResult');
    const content = document.getElementById('predictContent');

    const waitColor = {
        'success': '#06d6a0',
        'warning': '#ff9f1c',
        'orange': '#f77f00',
        'danger': '#ef476f',
    }[result.wait_color] || '#4361ee';

    const waitLevelBg = {
        'success': '#d1fae5',
        'warning': '#fff3cd',
        'orange': '#ffedd5',
        'danger': '#fce4ec',
    }[result.wait_color] || '#e8eaf6';

    const waitLevelColor = {
        'success': '#065f46',
        'warning': '#92400e',
        'orange': '#9a3412',
        'danger': '#991b1b',
    }[result.wait_color] || '#3730a3';

    let html = `
        <div class="prediction-circle" style="background: ${waitColor};">
            <span class="wait-time">${result.predicted_wait}</span>
            <span class="wait-unit">分钟</span>
        </div>
        <div class="mt-2">
            <span class="wait-level-badge" style="background:${waitLevelBg};color:${waitLevelColor};">
                ${result.wait_level}
            </span>
        </div>
    `;

    if (result.confidence_interval) {
        html += `
            <div class="mt-2 text-muted small">
                <i class="bi bi-info-circle"></i>
                95% 置信区间: ${result.confidence_interval[0]} ~ ${result.confidence_interval[1]} 分钟
                ${result.std_dev ? ' (±' + result.std_dev + ')' : ''}
            </div>
        `;
    }

    if (result.model_available !== undefined && !result.model_available) {
        html += `
            <div class="mt-2">
                <span class="badge bg-warning text-dark">规则估算模式</span>
                <small class="text-muted ms-1">（模型未训练，使用经验估算）</small>
            </div>
        `;
    }

    content.innerHTML = html;
    container.classList.remove('d-none');

    // 动画效果
    container.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

// ==================== 优化建议 ====================
async function handleOptimize() {
    const department = document.getElementById('optDept').value;
    const date = document.getElementById('optDate').value;
    const hospitalLevel = document.getElementById('optLevel').value;

    if (!department) {
        showToast('请选择目标科室', 'warning');
        return;
    }

    const btn = document.getElementById('optimizeBtn');
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> 分析中...';

    const data = await apiCall('/api/optimize', {
        method: 'POST',
        body: JSON.stringify({ department, date, hospital_level: hospitalLevel }),
    });

    btn.disabled = false;
    btn.innerHTML = '<i class="bi bi-stars"></i> 获取优化建议';

    if (data.success && data.data) {
        renderOptimizeResult(data.data);
    }
}

function renderOptimizeResult(result) {
    const container = document.getElementById('optimizeResult');
    const content = document.getElementById('optimizeContent');

    let html = '';

    // 摘要信息
    html += `
        <div class="alert alert-info border-0 rounded-3">
            <h6 class="alert-heading">
                <i class="bi bi-calendar3"></i>
                ${result.department} · ${result.date} · ${result.weekday}
                <span class="badge bg-secondary ms-2">${result.hospital_level}</span>
            </h6>
        </div>
    `;

    // 推荐排序
    if (result.top_recommendations && result.top_recommendations.length > 0) {
        html += '<h6 class="mb-2"><i class="bi bi-trophy text-warning"></i> 最佳就诊时段推荐</h6>';

        const rankColors = ['#ffd700', '#c0c0c0', '#cd7f32'];

        result.top_recommendations.forEach((rec, i) => {
            const isBest = i === 0;
            const cardClass = isBest ? 'recommendation-card best' : 'recommendation-card';

            html += `
                <div class="${cardClass} d-flex align-items-center">
                    <span class="rank-badge me-3" style="background:${rankColors[i] || '#4361ee'};">
                        ${rec.rank}
                    </span>
                    <div class="flex-grow-1">
                        <strong>${rec.time_slot}</strong>
                        <span class="text-muted ms-2">${rec.predicted_wait} 分钟</span>
                    </div>
                    <div class="text-end">
                        <span class="badge bg-primary rounded-pill">
                            综合评分 ${(rec.composite_score * 100).toFixed(0)}%
                        </span>
                    </div>
                </div>
            `;
        });
    }

    // 社区医院替代方案
    if (result.community_alternative && result.community_alternative.predicted_wait) {
        const ca = result.community_alternative;
        html += `
            <div class="mt-3 p-3 rounded-3" style="background: #f0fdf4; border: 1px solid #bbf7d0;">
                <strong><i class="bi bi-hospital text-success"></i> 社区医院替代方案</strong>
                <p class="mb-0 mt-1">
                    选择<strong>社区医院</strong>在<strong>${ca.time_slot}</strong>时段就诊，
                    预计仅需 <strong>${ca.predicted_wait} 分钟</strong>
                    <span class="text-success">（节省约 ${ca.saving_minutes} 分钟）</span>
                </p>
            </div>
        `;
    }

    // 文字建议
    if (result.tips && result.tips.length > 0) {
        html += '<h6 class="mt-3 mb-2"><i class="bi bi-chat-left-text text-primary"></i> 综合建议</h6>';
        result.tips.forEach(tip => {
            html += `
                <div class="tip-item">
                    <span class="tip-type">${tip.type}</span>
                    <p class="mb-0 mt-1">${tip.content}</p>
                </div>
            `;
        });
    }

    content.innerHTML = html;
    container.classList.remove('d-none');

    // 滚动到结果区域
    container.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

// ==================== UI 工具 ====================
let _loadingCount = 0;

function showToast(msg, type = 'info') {
    const toastEl = document.getElementById('toast');
    const toastMsg = document.getElementById('toastMsg');

    if (!toastEl || !toastMsg) return;

    const colors = {
        'success': '#06d6a0',
        'danger': '#ef476f',
        'warning': '#ff9f1c',
        'info': '#4cc9f0',
    };
    toastEl.style.backgroundColor = colors[type] || colors.info;
    toastMsg.textContent = msg;

    const toast = new bootstrap.Toast(toastEl, { delay: 3000 });
    toast.show();
}

function showLoading(show) {
    const overlay = document.getElementById('loadingOverlay');
    if (!overlay) return;

    if (show) {
        _loadingCount++;
        if (_loadingCount === 1) {
            overlay.style.display = 'flex';
        }
    } else {
        _loadingCount = Math.max(0, _loadingCount - 1);
        if (_loadingCount === 0) {
            overlay.style.display = 'none';
        }
    }
}
