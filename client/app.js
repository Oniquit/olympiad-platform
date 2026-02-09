let currentUser = null;
let socket = null;
let currentProblem = null;
let currentMatchId = null;
let matchTimer = null;
let timeLeft = 900; // 15 минут на матч
let matchAnswers = [];

document.addEventListener('DOMContentLoaded', function() {
    const savedUser = localStorage.getItem('currentUser');
    if (savedUser) {
        currentUser = JSON.parse(savedUser);
        updateUIForLoggedInUser();
    }
    showSection('home');
    initCharts();
});

function showSection(sectionId) {
    document.querySelectorAll('.section').forEach(section => {
        section.classList.remove('active');
    });
    const section = document.getElementById(sectionId);
    if (section) {
        section.classList.add('active');
    }
    if (sectionId === 'training') {
        loadProblems();
    } else if (sectionId === 'stats' && currentUser) {
        loadStats();
        loadRecommendations();
    } else if (sectionId === 'admin' && currentUser && currentUser.role === 'admin') {
        loadAdminDashboard();
    } else if (sectionId === 'pvp' && currentUser) {
        loadRecentMatches();
        updateUserRank();
    }
}

function initCharts() {
    Chart.defaults.font.family = "'Segoe UI', Tahoma, Geneva, Verdana, sans-serif";
    Chart.defaults.color = '#666';
}

async function register() {
    const username = document.getElementById('regUsername').value;
    const email = document.getElementById('regEmail').value;
    const password = document.getElementById('regPassword').value;

    if (!username || !email || !password) {
        alert('Заполните все поля');
        return;
    }

    try {
        const response = await fetch('/api/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, email, password })
        });

        const data = await response.json();

        if (response.ok) {
            alert('Регистрация успешна! Теперь войдите в систему.');
            showSection('login');
        } else {
            alert(data.error);
        }
    } catch (error) {
        alert('Ошибка соединения с сервером');
    }
}

async function login() {
    const username = document.getElementById('loginUsername').value;
    const password = document.getElementById('loginPassword').value;

    if (!username || !password) {
        alert('Введите имя пользователя и пароль');
        return;
    }

    try {
        const response = await fetch('/api/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const data = await response.json();

        if (response.ok) {
            currentUser = data.user;
            localStorage.setItem('currentUser', JSON.stringify(currentUser));
            updateUIForLoggedInUser();
            connectWebSocket();
            alert('Вход выполнен успешно!');
            showSection('home');
        } else {
            alert(data.error);
        }
    } catch (error) {
        alert('Ошибка соединения с сервером');
    }
}

function logout() {
    currentUser = null;
    localStorage.removeItem('currentUser');
    if (socket) {
        socket.disconnect();
        socket = null;
    }
    updateUIForLoggedOutUser();
    showSection('home');
}

function updateUIForLoggedInUser() {
    const userPanel = document.getElementById('userPanel');
    userPanel.innerHTML = `
        <div class="user-info">
            <span>${currentUser.username}</span>
            <span class="user-rating">${currentUser.rating}</span>
        </div>
        <button onclick="showSection('stats')"><i class="fas fa-chart-line"></i></button>
        <button onclick="logout()">Выйти</button>
    `;

    document.getElementById('userRating').textContent = currentUser.rating;
    document.getElementById('currentRating').textContent = currentUser.rating;

    if (currentUser.role === 'admin') {
        document.getElementById('adminLink').style.display = 'block';
    }
}

function updateUIForLoggedOutUser() {
    const userPanel = document.getElementById('userPanel');
    userPanel.innerHTML = `
        <button onclick="showSection('login')">Войти</button>
        <button onclick="showSection('register')">Регистрация</button>
    `;
    document.getElementById('adminLink').style.display = 'none';
}

function connectWebSocket() {
    socket = io();

    socket.on('connect', () => {
        console.log('WebSocket подключен');
    });

    socket.on('match_found', (data) => {
        document.getElementById('queueStatus').innerHTML = `
            <p><i class="fas fa-check-circle"></i> Соперник найден!</p>
            <p>Начинаем матч через 3 секунды...</p>
        `;

        setTimeout(() => {
            document.getElementById('matchArea').style.display = 'block';
            document.getElementById('opponentName').textContent = data.opponent.username;
            document.getElementById('opponentRating').textContent = data.opponent.rating;
            
            // Отображаем несколько задач
            const matchProblemsDiv = document.getElementById('matchProblems');
            matchProblemsDiv.innerHTML = '';
            
            data.problems.forEach((problem, index) => {
                const problemDiv = document.createElement('div');
                problemDiv.className = 'match-problem';
                problemDiv.innerHTML = `
                    <div class="problem-header">
                        <h5>Задача ${index + 1}: ${problem.title}</h5>
                        <div class="problem-meta">${problem.subject} • Сложность: ${problem.difficulty}/10</div>
                    </div>
                    <div class="problem-description">${problem.description}</div>
                    <div class="answer-input">
                        <label for="answer${index}">Ваш ответ:</label>
                        <input type="text" id="answer${index}" placeholder="Введите ответ..." data-index="${index}">
                    </div>
                `;
                matchProblemsDiv.appendChild(problemDiv);
            });

            // Инициализируем массив для ответов
            matchAnswers = new Array(data.problems.length).fill('');
            
            currentMatchId = data.match_id;
            startMatchTimer();
        }, 3000);
    });

    socket.on('opponent_answered', (data) => {
        document.getElementById('matchStatus').innerHTML = `
            <p class="status-info"><i class="fas fa-exclamation-circle"></i> Соперник отправил ответы</p>
        `;
    });

    socket.on('answers_received', (data) => {
        document.getElementById('matchStatus').innerHTML = `
            <p class="status-success"><i class="fas fa-check-circle"></i> Ваши ответы приняты! Ожидаем соперника...</p>
        `;
    });

    socket.on('match_results', (data) => {
        clearInterval(matchTimer);
        console.log('Получены результаты матча:', data);

        const resultsDiv = document.getElementById('matchResults');
        let resultsHTML = '<div class="results-header"><h4><i class="fas fa-trophy"></i> Результаты матча</h4></div>';

        resultsHTML += '<div class="players-results">';
        
        // Результаты игрока 1
        resultsHTML += `
            <div class="player-result ${data.player1.user_id === currentUser.id ? 'current-player' : ''}">
                <div class="player-name">${data.player1.username}</div>
                <div class="player-score">${data.player1.correct_count}/${data.player1.total_count}</div>
                <div class="player-rating-change ${data.player1.rating_change > 0 ? 'positive' : data.player1.rating_change < 0 ? 'negative' : ''}">
                    ${data.player1.rating_change > 0 ? '+' : ''}${data.player1.rating_change}
                    <span class="new-rating">(${data.player1.new_rating})</span>
                </div>
            </div>
        `;

        // Результаты игрока 2
        resultsHTML += `
            <div class="player-result ${data.player2.user_id === currentUser.id ? 'current-player' : ''}">
                <div class="player-name">${data.player2.username}</div>
                <div class="player-score">${data.player2.correct_count}/${data.player2.total_count}</div>
                <div class="player-rating-change ${data.player2.rating_change > 0 ? 'positive' : data.player2.rating_change < 0 ? 'negative' : ''}">
                    ${data.player2.rating_change > 0 ? '+' : ''}${data.player2.rating_change}
                    <span class="new-rating">(${data.player2.new_rating})</span>
                </div>
            </div>
        `;
        resultsHTML += '</div>';

        if (data.winner) {
            const winnerName = data.winner === currentUser.id ? 'Вы' :
                            (data.winner === data.player1.user_id ? data.player1.username : data.player2.username);
            resultsHTML += `
                <div class="winner-announcement">
                    <i class="fas fa-crown"></i> Победитель: ${winnerName}
                </div>
            `;
        } else {
            resultsHTML += '<div class="draw-announcement"><i class="fas fa-handshake"></i> Ничья!</div>';
        }

        // Детализация по задачам
        resultsHTML += '<div class="problem-details">';
        resultsHTML += '<h5>Детализация по задачам:</h5>';
        
        data.problem_results.forEach((problemResult, index) => {
            const isPlayer1 = data.player1.user_id === currentUser.id;
            const userAnswer = isPlayer1 ? problemResult.player1_answer : problemResult.player2_answer;
            const userCorrect = isPlayer1 ? problemResult.player1_correct : problemResult.player2_correct;
            const opponentAnswer = isPlayer1 ? problemResult.player2_answer : problemResult.player1_answer;
            const opponentCorrect = isPlayer1 ? problemResult.player2_correct : problemResult.player1_correct;
            
            resultsHTML += `
                <div class="problem-result">
                    <div class="problem-title">Задача ${index + 1}: ${problemResult.title}</div>
                    <div class="problem-answers">
                        <div class="answer-row">
                            <span class="answer-label">Ваш ответ:</span>
                            <span class="answer-value ${userCorrect ? 'correct' : 'incorrect'}">
                                ${userAnswer || 'Нет ответа'}
                                ${userCorrect ? ' ✓' : ' ✗'}
                            </span>
                        </div>
                        <div class="answer-row">
                            <span class="answer-label">Ответ соперника:</span>
                            <span class="answer-value ${opponentCorrect ? 'correct' : 'incorrect'}">
                                ${opponentAnswer || 'Нет ответа'}
                                ${opponentCorrect ? ' ✓' : ' ✗'}
                            </span>
                        </div>
                        ${!userCorrect ? `
                        <div class="answer-row">
                            <span class="answer-label">Правильный ответ:</span>
                            <span class="answer-value correct">${problemResult.correct_answer}</span>
                        </div>
                        ` : ''}
                    </div>
                </div>
            `;
        });
        
        resultsHTML += '</div>';

        resultsDiv.innerHTML = resultsHTML;

        // Обновляем рейтинг пользователя ТОЛЬКО ЕСЛИ ЭТО НАШ ПОЛЬЗОВАТЕЛЬ
        if (data.player1.user_id === currentUser.id) {
            currentUser.rating = data.player1.new_rating;
            console.log('Обновлен рейтинг игрока 1:', data.player1.new_rating);
        } else if (data.player2.user_id === currentUser.id) {
            currentUser.rating = data.player2.new_rating;
            console.log('Обновлен рейтинг игрока 2:', data.player2.new_rating);
        }
        
        localStorage.setItem('currentUser', JSON.stringify(currentUser));
        
        // Обновляем рейтинг во всех местах интерфейса
        document.getElementById('userRating').textContent = currentUser.rating;
        document.getElementById('currentRating').textContent = currentUser.rating;
        
        // Обновляем рейтинг в навигационной панели
        const userRatingElement = document.querySelector('.user-rating');
        if (userRatingElement) {
            userRatingElement.textContent = currentUser.rating;
        }
        
        // Также обновляем в других элементах, где может быть рейтинг
        document.querySelectorAll('.user-rating').forEach(el => {
            el.textContent = currentUser.rating;
        });

        setTimeout(() => {
            document.getElementById('matchArea').style.display = 'none';
            document.getElementById('matchResults').innerHTML = '';
            document.getElementById('queueStatus').innerHTML = '';
            document.getElementById('joinQueueBtn').style.display = 'inline-block';
            document.getElementById('leaveQueueBtn').style.display = 'none';
            
            // Обновляем кнопку отправки
            const submitBtn = document.querySelector('#matchArea button[onclick="submitMatchAnswers()"]');
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.innerHTML = 'Отправить все ответы';
            }
            
            // Разблокируем поля ввода
            document.querySelectorAll('.match-problem input[type="text"]').forEach(input => {
                input.disabled = false;
            });
            
            loadRecentMatches();
            updateUserRank();
        }, 15000);
    });

    socket.on('match_timeout', () => {
        clearInterval(matchTimer);
        alert('Время матча истекло!');
        document.getElementById('matchArea').style.display = 'none';
        document.getElementById('joinQueueBtn').style.display = 'inline-block';
        document.getElementById('leaveQueueBtn').style.display = 'none';
    });

    socket.on('error', (data) => {
        alert(data.message);
    });
}

function startMatchTimer() {
    timeLeft = 900; // 15 минут
    updateMatchTimer();
    matchTimer = setInterval(() => {
        timeLeft--;
        updateMatchTimer();
        if (timeLeft <= 0) {
            clearInterval(matchTimer);
            if (socket && currentMatchId) {
                socket.emit('match_timeout', { match_id: currentMatchId });
            }
        }
    }, 1000);
}

function updateMatchTimer() {
    const minutes = Math.floor(timeLeft / 60);
    const seconds = timeLeft % 60;
    document.getElementById('matchTimer').textContent =
        `${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
}

async function loadProblems() {
    const subject = document.getElementById('subjectFilter').value;
    const difficulty = document.getElementById('difficultyFilter').value;
    const olympiad = document.getElementById('olympiadFilter').value;

    let url = '/api/problems?';
    if (subject) url += `subject=${subject}&`;
    if (difficulty) url += `difficulty=${difficulty}&`;
    if (olympiad) url += `olympiad=${olympiad}`;

    try {
        const response = await fetch(url);
        const problems = await response.json();

        const problemsList = document.getElementById('problemsList');
        problemsList.innerHTML = '';

        problems.forEach(problem => {
            const problemCard = document.createElement('div');
            problemCard.className = 'problem-card';
            problemCard.onclick = () => showProblem(problem.id);

            const olympiadNames = {
                'vosh': 'ВсОШ',
                'ommo': 'ОММО',
                'lomonosov': 'Ломоносов',
                'phystech': 'Физтех',
                'other': 'Другая'
            };

            problemCard.innerHTML = `
                ${problem.olympiad ? `<div class="problem-olympiad">${olympiadNames[problem.olympiad] || problem.olympiad}</div>` : ''}
                <div class="problem-difficulty difficulty-${Math.floor(problem.difficulty)}">
                    Сложность: ${problem.difficulty}/10
                </div>
                <h4>${problem.title}</h4>
                <div class="problem-meta">
                    ${problem.subject} • ${problem.topic || 'Без темы'}
                </div>
                <p class="problem-preview">
                    ${problem.description.substring(0, 150)}...
                </p>
                <div class="problem-stats">
                    <span><i class="fas fa-user"></i> ${problem.solved || 0} решили</span>
                    <span><i class="fas fa-percentage"></i> ${problem.accuracy || 0}% точность</span>
                </div>
            `;

            problemsList.appendChild(problemCard);
        });
    } catch (error) {
        console.error('Ошибка загрузки задач:', error);
    }
}

async function showProblem(problemId) {
    try {
        const response = await fetch(`/api/problem/${problemId}`);
        const problem = await response.json();

        currentProblem = problem;

        document.getElementById('problemsList').style.display = 'none';
        document.getElementById('problemView').style.display = 'block';

        const olympiadNames = {
            'vosh': 'Всероссийская олимпиада школьников',
            'ommo': 'ОММО',
            'lomonosov': 'Ломоносов',
            'phystech': 'Физтех',
            'other': 'Другая олимпиада'
        };

        document.getElementById('problemTitle').textContent = problem.title;
        document.getElementById('problemMeta').innerHTML = `
            <span><i class="fas fa-book"></i> ${problem.subject}</span>
            <span><i class="fas fa-tag"></i> ${problem.topic || 'Без темы'}</span>
            <span><i class="fas fa-signal"></i> Сложность: ${problem.difficulty}/10</span>
            ${problem.olympiad ? `<span><i class="fas fa-trophy"></i> ${olympiadNames[problem.olympiad] || problem.olympiad}</span>` : ''}
        `;
        document.getElementById('problemDescription').textContent = problem.description;
        document.getElementById('answerInput').value = '';
        document.getElementById('result').innerHTML = '';
    } catch (error) {
        console.error('Ошибка загрузки задачи:', error);
    }
}

function backToProblems() {
    document.getElementById('problemsList').style.display = 'grid';
    document.getElementById('problemView').style.display = 'none';
    currentProblem = null;
}

async function submitSolution() {
    if (!currentUser) {
        alert('Необходимо войти в систему');
        showSection('login');
        return;
    }

    const answer = document.getElementById('answerInput').value;
    if (!answer) {
        alert('Введите ответ');
        return;
    }

    try {
        const response = await fetch('/api/solve', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                problem_id: currentProblem.id,
                answer: answer,
                time_spent: Math.floor(Math.random() * 300) + 60
            })
        });

        const result = await response.json();

        const resultDiv = document.getElementById('result');
        resultDiv.className = result.correct ? 'result correct' : 'result incorrect';

        if (result.correct) {
            resultDiv.innerHTML = `
                <h4><i class="fas fa-check-circle"></i> Правильно!</h4>
                <p>Ваш ответ: ${answer}</p>
                ${result.solution ? `<div class="solution-explanation"><strong>Решение:</strong><br>${result.solution}</div>` : ''}
                <p class="result-message">Вы заработали ${result.points || 10} очков опыта!</p>
            `;
        } else {
            resultDiv.innerHTML = `
                <h4><i class="fas fa-times-circle"></i> Неправильно</h4>
                <p>Ваш ответ: ${answer}</p>
                <p>Правильный ответ: ${result.correct_answer}</p>
                ${result.solution ? `<div class="solution-explanation"><strong>Решение:</strong><br>${result.solution}</div>` : ''}
                <p class="result-message">Попробуйте еще раз!</p>
            `;
        }

        setTimeout(() => {
            loadStats();
        }, 1000);
    } catch (error) {
        alert('Ошибка отправки решения');
    }
}

function joinQueue() {
    if (!currentUser) {
        alert('Необходимо войти в систему');
        showSection('login');
        return;
    }

    if (!socket) {
        alert('Ошибка подключения к серверу');
        return;
    }

    socket.emit('join_queue', {
        user_id: currentUser.id,
        username: currentUser.username,
        rating: currentUser.rating
    });

    document.getElementById('joinQueueBtn').style.display = 'none';
    document.getElementById('leaveQueueBtn').style.display = 'inline-block';

    document.getElementById('queueStatus').innerHTML = `
        <p><i class="fas fa-search"></i> Поиск соперника...</p>
        <p>Ваш рейтинг: ${currentUser.rating}</p>
        <div class="queue-animation">
            <div class="dot"></div>
            <div class="dot"></div>
            <div class="dot"></div>
        </div>
    `;
}

function leaveQueue() {
    if (socket && currentUser) {
        socket.emit('leave_queue', { user_id: currentUser.id });
    }

    document.getElementById('joinQueueBtn').style.display = 'inline-block';
    document.getElementById('leaveQueueBtn').style.display = 'none';
    document.getElementById('queueStatus').innerHTML = '';
}

function submitMatchAnswers() {
    if (!currentMatchId || !currentUser || !socket) {
        return;
    }

    // Собираем все ответы
    const answers = [];
    const answerInputs = document.querySelectorAll('.match-problem input[type="text"]');
    
    answerInputs.forEach(input => {
        answers.push(input.value.trim());
    });

    // Проверяем, что все ответы заполнены
    if (answers.some(answer => answer === '')) {
        if (!confirm('Некоторые задачи не заполнены. Отправить ответы в таком виде?')) {
            return;
        }
    }

    socket.emit('submit_answers', {
        match_id: currentMatchId,
        user_id: currentUser.id,
        answers: answers
    });

    // Блокируем кнопку отправки
    const submitBtn = document.querySelector('#matchArea button[onclick="submitMatchAnswers()"]');
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Ответы отправлены';
    }
    
    // Блокируем поля ввода
    answerInputs.forEach(input => {
        input.disabled = true;
    });
}

async function loadStats() {
    if (!currentUser) return;

    try {
        const response = await fetch(`/api/stats/${currentUser.id}`);
        const stats = await response.json();

        document.getElementById('totalSolved').textContent = stats.total_solved;
        document.getElementById('correctAnswers').textContent = stats.correct_answers;
        document.getElementById('accuracy').textContent = stats.accuracy + '%';
        document.getElementById('currentRating').textContent = currentUser.rating;

        const subjectCtx = document.getElementById('subjectChart').getContext('2d');
        if (window.subjectChart) window.subjectChart.destroy();

        const subjects = Object.keys(stats.by_subject);
        const subjectData = subjects.map(sub => ({
            subject: sub,
            correct: stats.by_subject[sub].correct,
            total: stats.by_subject[sub].total
        }));

        window.subjectChart = new Chart(subjectCtx, {
            type: 'bar',
            data: {
                labels: subjectData.map(s => s.subject),
                datasets: [{
                    label: 'Правильно',
                    data: subjectData.map(s => s.correct),
                    backgroundColor: '#667eea',
                    borderColor: '#667eea',
                    borderWidth: 1
                }, {
                    label: 'Всего',
                    data: subjectData.map(s => s.total),
                    backgroundColor: '#e6f7ff',
                    borderColor: '#e6f7ff',
                    borderWidth: 1
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: { position: 'top' },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                const label = context.dataset.label || '';
                                const value = context.raw;
                                const total = context.datasetIndex === 0 ?
                                    subjectData[context.dataIndex].total :
                                    subjectData[context.dataIndex].correct;
                                const percentage = context.datasetIndex === 0 ?
                                    ((value / total) * 100).toFixed(1) + '%' : '';
                                return `${label}: ${value} ${percentage}`;
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        title: {
                            display: true,
                            text: 'Количество задач'
                        }
                    }
                }
            }
        });

        const difficultyCtx = document.getElementById('difficultyChart').getContext('2d');
        if (window.difficultyChart) window.difficultyChart.destroy();

        const difficulties = Object.keys(stats.by_difficulty).sort((a, b) => a - b);
        const difficultyData = difficulties.map(diff => ({
            difficulty: diff,
            correct: stats.by_difficulty[diff].correct,
            total: stats.by_difficulty[diff].total,
            accuracy: stats.by_difficulty[diff].total > 0 ?
                (stats.by_difficulty[diff].correct / stats.by_difficulty[diff].total * 100) : 0
        }));

        window.difficultyChart = new Chart(difficultyCtx, {
            type: 'line',
            data: {
                labels: difficulties,
                datasets: [{
                    label: 'Точность (%)',
                    data: difficultyData.map(d => d.accuracy),
                    borderColor: '#26d0ce',
                    backgroundColor: 'rgba(38, 208, 206, 0.1)',
                    fill: true,
                    yAxisID: 'y'
                }, {
                    label: 'Решено задач',
                    data: difficultyData.map(d => d.total),
                    borderColor: '#764ba2',
                    backgroundColor: 'rgba(118, 75, 162, 0.1)',
                    fill: true,
                    yAxisID: 'y1'
                }]
            },
            options: {
                responsive: true,
                interaction: {
                    mode: 'index',
                    intersect: false
                },
                plugins: {
                    legend: { position: 'top' }
                },
                scales: {
                    y: {
                        type: 'linear',
                        display: true,
                        position: 'left',
                        title: {
                            display: true,
                            text: 'Точность (%)'
                        },
                        min: 0,
                        max: 100
                    },
                    y1: {
                        type: 'linear',
                        display: true,
                        position: 'right',
                        title: {
                            display: true,
                            text: 'Количество задач'
                        },
                        grid: {
                            drawOnChartArea: false
                        }
                    }
                }
            }
        });

        const topicCtx = document.getElementById('topicChart').getContext('2d');
        if (window.topicChart) window.topicChart.destroy();

        if (stats.by_topic && Object.keys(stats.by_topic).length > 0) {
            const topics = Object.keys(stats.by_topic).slice(0, 10);
            const topicData = topics.map(topic => stats.by_topic[topic].correct);

            window.topicChart = new Chart(topicCtx, {
                type: 'doughnut',
                data: {
                    labels: topics,
                    datasets: [{
                        data: topicData,
                        backgroundColor: [
                            '#667eea', '#764ba2', '#f093fb', '#f5576c',
                            '#4facfe', '#00f2fe', '#43e97b', '#38f9d7',
                            '#fa709a', '#fee140'
                        ]
                    }]
                },
                options: {
                    responsive: true,
                    plugins: {
                        legend: {
                            position: 'right',
                            labels: {
                                padding: 20
                            }
                        }
                    }
                }
            });
        }

        const progressCtx = document.getElementById('progressChart').getContext('2d');
        if (window.progressChart) window.progressChart.destroy();

        if (stats.progress_over_time && stats.progress_over_time.length > 0) {
            const dates = stats.progress_over_time.map(p => new Date(p.date).toLocaleDateString());
            const ratings = stats.progress_over_time.map(p => p.rating);
            const solved = stats.progress_over_time.map(p => p.solved_cumulative);

            window.progressChart = new Chart(progressCtx, {
                type: 'line',
                data: {
                    labels: dates,
                    datasets: [{
                        label: 'Рейтинг',
                        data: ratings,
                        borderColor: '#1a2980',
                        backgroundColor: 'rgba(26, 41, 128, 0.1)',
                        fill: true,
                        yAxisID: 'y'
                    }, {
                        label: 'Решено задач',
                        data: solved,
                        borderColor: '#26d0ce',
                        backgroundColor: 'rgba(38, 208, 206, 0.1)',
                        fill: true,
                        yAxisID: 'y1'
                    }]
                },
                options: {
                    responsive: true,
                    plugins: {
                        legend: { position: 'top' }
                    },
                    scales: {
                        y: {
                            type: 'linear',
                            display: true,
                            position: 'left',
                            title: {
                                display: true,
                                text: 'Рейтинг'
                            }
                        },
                        y1: {
                            type: 'linear',
                            display: true,
                            position: 'right',
                            title: {
                                display: true,
                                text: 'Решено задач'
                            },
                            grid: {
                                drawOnChartArea: false
                            }
                        }
                    }
                }
            });
        }
    } catch (error) {
        console.error('Ошибка загрузки статистики:', error);
    }
}

async function loadRecommendations() {
    if (!currentUser) return;

    try {
        const response = await fetch(`/api/recommendations/${currentUser.id}`);
        const recommendations = await response.json();

        const container = document.getElementById('recommendationsList');
        container.innerHTML = '';

        recommendations.forEach(rec => {
            const recElement = document.createElement('div');
            recElement.className = 'recommendation-item';

            let icon = 'fas fa-lightbulb';
            let color = '#667eea';

            if (rec.type === 'weak_topic') {
                icon = 'fas fa-exclamation-triangle';
                color = '#f5576c';
            } else if (rec.type === 'next_level') {
                icon = 'fas fa-arrow-up';
                color = '#43e97b';
            }

            recElement.innerHTML = `
                <div class="rec-icon" style="background: ${color}20; color: ${color};">
                    <i class="${icon}"></i>
                </div>
                <div class="rec-content">
                    <h5>${rec.title}</h5>
                    <p>${rec.description}</p>
                    ${rec.action ? `<button onclick="${rec.action}">${rec.button_text || 'Перейти'}</button>` : ''}
                </div>
            `;

            container.appendChild(recElement);
        });
    } catch (error) {
        console.error('Ошибка загрузки рекомендаций:', error);
    }
}

async function loadRecentMatches() {
    if (!currentUser) return;

    try {
        const response = await fetch(`/api/matches/recent/${currentUser.id}`);
        const matches = await response.json();

        const container = document.getElementById('recentMatches');
        container.innerHTML = '';

        matches.slice(0, 5).forEach(match => {
            const matchElement = document.createElement('div');
            matchElement.className = 'recent-match';

            const resultClass = match.result === 'win' ? 'win' :
                               match.result === 'loss' ? 'loss' : 'draw';
            const resultIcon = match.result === 'win' ? 'fa-trophy' :
                              match.result === 'loss' ? 'fa-times' : 'fa-handshake';

            matchElement.innerHTML = `
                <div class="match-result ${resultClass}">
                    <i class="fas ${resultIcon}"></i>
                </div>
                <div class="match-details">
                    <div class="match-opponent">${match.opponent}</div>
                    <div class="match-info">
                        <span>${match.rating_change > 0 ? '+' : ''}${match.rating_change}</span>
                        <span>${new Date(match.date).toLocaleDateString()}</span>
                    </div>
                </div>
            `;

            container.appendChild(matchElement);
        });
    } catch (error) {
        console.error('Ошибка загрузки матчей:', error);
    }
}

async function updateUserRank() {
    if (!currentUser) return;

    try {
        const response = await fetch(`/api/user/rank/${currentUser.id}`);
        const data = await response.json();

        document.getElementById('userRank').textContent = data.rank || '-';
    } catch (error) {
        console.error('Ошибка загрузки ранга:', error);
    }
}

function showAdminTab(tabName) {
    document.querySelectorAll('.admin-tab').forEach(tab => {
        tab.style.display = 'none';
    });

    const tabId = 'admin' + tabName.charAt(0).toUpperCase() + tabName.slice(1);
    document.getElementById(tabId).style.display = 'block';

    if (tabName === 'problems') {
        loadAdminProblems();
    } else if (tabName === 'users') {
        loadAdminUsers();
    } else if (tabName === 'matches') {
        loadAdminMatches();
    } else if (tabName === 'system') {
        loadSystemLogs();
    }
}

async function loadAdminDashboard() {
    if (!currentUser || currentUser.role !== 'admin') return;

    try {
        const response = await fetch('/api/admin/dashboard');
        const data = await response.json();

        document.getElementById('totalUsers').textContent = data.total_users;
        document.getElementById('activeToday').textContent = data.active_today;
        document.getElementById('totalProblems').textContent = data.total_problems;
        document.getElementById('totalMatches').textContent = data.total_matches;

        const activityCtx = document.getElementById('adminActivityChart').getContext('2d');

        new Chart(activityCtx, {
            type: 'line',
            data: {
                labels: data.activity_labels,
                datasets: [{
                    label: 'Активность пользователей',
                    data: data.activity_data,
                    borderColor: '#1a2980',
                    backgroundColor: 'rgba(26, 41, 128, 0.1)',
                    fill: true
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: { display: false }
                },
                scales: {
                    y: { beginAtZero: true }
                }
            }
        });
    } catch (error) {
        console.error('Ошибка загрузки дашборда:', error);
    }
}

async function loadAdminProblems() {
    try {
        const response = await fetch('/api/admin/problems');
        const problems = await response.json();

        const table = document.getElementById('problemsTable');
        let html = `
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Название</th>
                        <th>Предмет</th>
                        <th>Олимпиада</th>
                        <th>Сложность</th>
                        <th>Решено</th>
                        <th>Действия</th>
                    </tr>
                </thead>
                <tbody>
        `;

        problems.forEach(problem => {
            html += `
                <tr>
                    <td>${problem.id}</td>
                    <td>${problem.title}</td>
                    <td>${problem.subject}</td>
                    <td>${problem.olympiad || '-'}</td>
                    <td>${problem.difficulty}</td>
                    <td>${problem.solved_count || 0}</td>
                    <td>
                        <button onclick="editProblem(${problem.id})" class="btn-edit">
                            <i class="fas fa-edit"></i>
                        </button>
                        <button onclick="deleteProblem(${problem.id})" class="btn-delete">
                            <i class="fas fa-trash"></i>
                        </button>
                    </td>
                </tr>
            `;
        });

        html += '</tbody></table>';
        table.innerHTML = html;
    } catch (error) {
        console.error('Ошибка загрузки задач:', error);
    }
}

function showAddProblemForm() {
    document.getElementById('addProblemForm').style.display = 'block';
    document.getElementById('importForm').style.display = 'none';
}

function hideAddProblemForm() {
    document.getElementById('addProblemForm').style.display = 'none';
}

function showImportForm() {
    document.getElementById('importForm').style.display = 'block';
    document.getElementById('addProblemForm').style.display = 'none';
}

async function addProblem() {
    const problem = {
        title: document.getElementById('newTitle').value,
        description: document.getElementById('newDescription').value,
        subject: document.getElementById('newSubject').value,
        topic: document.getElementById('newTopic').value,
        olympiad: document.getElementById('newOlympiad').value,
        difficulty: parseInt(document.getElementById('newDifficulty').value),
        answer: document.getElementById('newAnswer').value,
        solution: document.getElementById('newSolution').value
    };

    try {
        const response = await fetch('/api/admin/problems', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(problem)
        });

        const result = await response.json();

        if (response.ok) {
            alert('Задача добавлена');
            loadAdminProblems();
            hideAddProblemForm();
        } else {
            alert(result.error);
        }
    } catch (error) {
        alert('Ошибка добавления задачи');
    }
}

async function editProblem(problemId) {
    try {
        const response = await fetch(`/api/problem/${problemId}`);
        const problem = await response.json();

        document.getElementById('newTitle').value = problem.title;
        document.getElementById('newDescription').value = problem.description;
        document.getElementById('newSubject').value = problem.subject;
        document.getElementById('newTopic').value = problem.topic || '';
        document.getElementById('newOlympiad').value = problem.olympiad || '';
        document.getElementById('newDifficulty').value = problem.difficulty;
        document.getElementById('newAnswer').value = problem.answer;
        document.getElementById('newSolution').value = problem.solution || '';

        showAddProblemForm();

        const form = document.getElementById('addProblemForm');
        const submitBtn = form.querySelector('button[onclick="addProblem()"]');
        submitBtn.setAttribute('onclick', `updateProblem(${problemId})`);
        submitBtn.textContent = 'Обновить';
    } catch (error) {
        alert('Ошибка загрузки задачи');
    }
}

async function updateProblem(problemId) {
    const problem = {
        id: problemId,
        title: document.getElementById('newTitle').value,
        description: document.getElementById('newDescription').value,
        subject: document.getElementById('newSubject').value,
        topic: document.getElementById('newTopic').value,
        olympiad: document.getElementById('newOlympiad').value,
        difficulty: parseInt(document.getElementById('newDifficulty').value),
        answer: document.getElementById('newAnswer').value,
        solution: document.getElementById('newSolution').value
    };

    try {
        const response = await fetch('/api/admin/problems', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(problem)
        });

        if (response.ok) {
            alert('Задача обновлена');
            loadAdminProblems();
            hideAddProblemForm();
        }
    } catch (error) {
        alert('Ошибка обновления задачи');
    }
}

async function deleteProblem(problemId) {
    if (!confirm('Удалить задачу?')) return;

    try {
        const response = await fetch(`/api/admin/problems?id=${problemId}`, {
            method: 'DELETE'
        });

        if (response.ok) {
            alert('Задача удалена');
            loadAdminProblems();
        }
    } catch (error) {
        alert('Ошибка удаления задачи');
    }
}

async function importProblems() {
    const fileInput = document.getElementById('csvFile');
    if (!fileInput.files[0]) {
        alert('Выберите файл');
        return;
    }

    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    try {
        const response = await fetch('/api/admin/import', {
            method: 'POST',
            body: formData
        });

        const result = await response.json();

        if (response.ok) {
            document.getElementById('importStatus').innerHTML = `
                <p class="success">Импорт успешен! Добавлено ${result.added} задач</p>
            `;
            setTimeout(() => {
                loadAdminProblems();
            }, 2000);
        } else {
            document.getElementById('importStatus').innerHTML = `
                <p class="error">Ошибка: ${result.error}</p>
            `;
        }
    } catch (error) {
        alert('Ошибка импорта');
    }
}

async function loadAdminUsers() {
    try {
        const response = await fetch('/api/admin/users');
        const users = await response.json();

        const table = document.getElementById('usersTable');
        let html = `
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Имя</th>
                        <th>Email</th>
                        <th>Рейтинг</th>
                        <th>Роль</th>
                        <th>Активность</th>
                    </tr>
                </thead>
                <tbody>
        `;

        users.forEach(user => {
            html += `
                <tr>
                    <td>${user.id}</td>
                    <td>${user.username}</td>
                    <td>${user.email}</td>
                    <td>${user.rating}</td>
                    <td>${user.role}</td>
                    <td>${new Date(user.last_active).toLocaleDateString()}</td>
                </tr>
            `;
        });

        html += '</tbody></table>';
        table.innerHTML = html;
    } catch (error) {
        console.error('Ошибка загрузки пользователей:', error);
    }
}

async function loadAdminMatches() {
    try {
        const response = await fetch('/api/admin/matches');
        const matches = await response.json();

        const table = document.getElementById('matchesTable');
        let html = `
            <table>
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Игрок 1</th>
                        <th>Игрок 2</th>
                        <th>Задача</th>
                        <th>Результат</th>
                        <th>Дата</th>
                    </tr>
                </thead>
                <tbody>
        `;

        matches.forEach(match => {
            html += `
                <tr>
                    <td>${match.id}</td>
                    <td>${match.player1} (${match.player1_rating})</td>
                    <td>${match.player2} (${match.player2_rating})</td>
                    <td>${match.problem_title}</td>
                    <td>
                        ${match.winner === match.player1_id ? 'П1' :
                          match.winner === match.player2_id ? 'П2' : 'Ничья'}
                    </td>
                    <td>${new Date(match.finished_at).toLocaleString()}</td>
                </tr>
            `;
        });

        html += '</tbody></table>';
        table.innerHTML = html;
    } catch (error) {
        console.error('Ошибка загрузки матчей:', error);
    }
}

async function loadSystemLogs() {
    try {
        const response = await fetch('/api/admin/system/logs');
        const logs = await response.json();

        const container = document.getElementById('systemLogs');
        let html = '<div class="logs-container">';

        logs.forEach(log => {
            html += `
                <div class="log-entry log-${log.level}">
                    <div class="log-time">${new Date(log.timestamp).toLocaleString()}</div>
                    <div class="log-message">${log.message}</div>
                    <div class="log-source">${log.source}</div>
                </div>
            `;
        });

        html += '</div>';
        container.innerHTML = html;
    } catch (error) {
        console.error('Ошибка загрузки логов:', error);
    }
}