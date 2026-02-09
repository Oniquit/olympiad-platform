from flask import Flask, render_template, request, jsonify, session, send_from_directory, send_file
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
import bcrypt
import json
import random
from datetime import datetime, timedelta
import eventlet
import os
import csv
import io
from sqlalchemy import func, text

eventlet.monkey_patch()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CLIENT_DIR = os.path.join(BASE_DIR, '../client')

app = Flask(__name__,
            static_folder=CLIENT_DIR,
            template_folder=CLIENT_DIR)
app.config['SECRET_KEY'] = 'olympiad-platform-secret-key-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///olympiad.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_SECURE'] = False
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

CORS(app)
db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet', ping_timeout=60, ping_interval=25)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    rating = db.Column(db.Integer, default=1000)
    role = db.Column(db.String(20), default='user')
    experience = db.Column(db.Integer, default=0)
    level = db.Column(db.Integer, default=1)
    last_active = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_blocked = db.Column(db.Boolean, default=False)

    achievements = db.relationship('Achievement', backref='user', lazy=True)
    solutions = db.relationship('Solution', backref='user', lazy=True)

class Problem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    subject = db.Column(db.String(50), nullable=False)
    topic = db.Column(db.String(100))
    difficulty = db.Column(db.Integer, nullable=False)
    answer = db.Column(db.String(500), nullable=False)
    solution = db.Column(db.Text)
    olympiad = db.Column(db.String(50))
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    solutions = db.relationship('Solution', backref='problem', lazy=True)

class Solution(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    problem_id = db.Column(db.Integer, db.ForeignKey('problem.id'), nullable=False)
    answer = db.Column(db.String(500))
    is_correct = db.Column(db.Boolean)
    time_spent = db.Column(db.Integer)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)

class Match(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    player1_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    player2_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    problem_id = db.Column(db.Integer, db.ForeignKey('problem.id'), nullable=False)
    player1_answer = db.Column(db.String(500))
    player2_answer = db.Column(db.String(500))
    player1_correct = db.Column(db.Boolean)
    player2_correct = db.Column(db.Boolean)
    player1_rating_change = db.Column(db.Integer, default=0)
    player2_rating_change = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='pending')
    winner_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    started_at = db.Column(db.DateTime)
    finished_at = db.Column(db.DateTime)

class Achievement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    achieved_at = db.Column(db.DateTime, default=datetime.utcnow)

class SystemLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    level = db.Column(db.String(20), nullable=False)
    message = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(100))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/<path:filename>')
def serve_static(filename):
    return send_from_directory(CLIENT_DIR, filename)

@app.route('/api/register', methods=['POST'])
def register():
    try:
        data = request.json
        if User.query.filter_by(username=data['username']).first():
            return jsonify({'error': 'Имя пользователя уже занято'}), 400
        if User.query.filter_by(email=data['email']).first():
            return jsonify({'error': 'Email уже зарегистрирован'}), 400

        hashed_password = bcrypt.hashpw(data['password'].encode('utf-8'), bcrypt.gensalt())
        user = User(
            username=data['username'],
            email=data['email'],
            password=hashed_password.decode('utf-8'),
            rating=1000,
            level=1,
            experience=0,
            last_active=datetime.utcnow()
        )
        db.session.add(user)
        db.session.commit()

        log_system('info', f'Новый пользователь зарегистрирован: {user.username}')
        return jsonify({'message': 'Регистрация успешна', 'user_id': user.id})
    except Exception as e:
        log_system('error', f'Ошибка регистрации: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/login', methods=['POST'])
def login():
    try:
        data = request.json
        user = User.query.filter_by(username=data['username']).first()

        if not user or not bcrypt.checkpw(data['password'].encode('utf-8'), user.password.encode('utf-8')):
            return jsonify({'error': 'Неверное имя пользователя или пароль'}), 401

        if user.is_blocked:
            return jsonify({'error': 'Аккаунт заблокирован'}), 403

        user.last_active = datetime.utcnow()
        db.session.commit()

        session['user_id'] = user.id
        log_system('info', f'Пользователь вошел в систему: {user.username}')

        return jsonify({
            'message': 'Вход выполнен',
            'user': {
                'id': user.id,
                'username': user.username,
                'rating': user.rating,
                'role': user.role,
                'level': user.level,
                'experience': user.experience
            }
        })
    except Exception as e:
        log_system('error', f'Ошибка входа: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/logout', methods=['POST'])
def logout():
    session.pop('user_id', None)
    return jsonify({'message': 'Выход выполнен'})

@app.route('/api/problems')
def get_problems():
    try:
        subject = request.args.get('subject')
        difficulty = request.args.get('difficulty')
        olympiad = request.args.get('olympiad')
        topic = request.args.get('topic')

        query = Problem.query

        if subject and subject != 'all':
            query = query.filter_by(subject=subject)
        if difficulty:
            query = query.filter_by(difficulty=int(difficulty))
        if olympiad and olympiad != 'all':
            query = query.filter_by(olympiad=olympiad)
        if topic:
            query = query.filter(Problem.topic.like(f'%{topic}%'))

        problems = query.order_by(Problem.difficulty).all()

        result = []
        for problem in problems:
            solutions = Solution.query.filter_by(problem_id=problem.id).all()
            correct = sum(1 for s in solutions if s.is_correct)
            total = len(solutions)

            result.append({
                'id': problem.id,
                'title': problem.title,
                'description': problem.description,
                'subject': problem.subject,
                'topic': problem.topic,
                'difficulty': problem.difficulty,
                'olympiad': problem.olympiad,
                'solved': total,
                'accuracy': round((correct / total * 100) if total > 0 else 0, 1)
            })

        return jsonify(result)
    except Exception as e:
        log_system('error', f'Ошибка получения задач: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/problem/<int:problem_id>')
def get_problem(problem_id):
    try:
        problem = Problem.query.get(problem_id)
        if not problem:
            return jsonify({'error': 'Задача не найдена'}), 404

        solutions = Solution.query.filter_by(problem_id=problem_id).all()
        correct = sum(1 for s in solutions if s.is_correct)
        total = len(solutions)

        return jsonify({
            'id': problem.id,
            'title': problem.title,
            'description': problem.description,
            'subject': problem.subject,
            'topic': problem.topic,
            'difficulty': problem.difficulty,
            'olympiad': problem.olympiad,
            'solved': total,
            'accuracy': round((correct / total * 100) if total > 0 else 0, 1),
            'created_at': problem.created_at.isoformat()
        })
    except Exception as e:
        log_system('error', f'Ошибка получения задачи: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/solve', methods=['POST'])
def solve_problem():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        data = request.json
        user_id = session['user_id']
        problem = Problem.query.get(data['problem_id'])

        if not problem:
            return jsonify({'error': 'Задача не найдена'}), 404

        is_correct = str(data['answer']).strip().lower() == str(problem.answer).strip().lower()

        solution = Solution(
            user_id=user_id,
            problem_id=problem.id,
            answer=data['answer'],
            is_correct=is_correct,
            time_spent=data.get('time_spent', 0)
        )
        db.session.add(solution)

        user = User.query.get(user_id)
        user.last_active = datetime.utcnow()

        if is_correct:
            user.experience += 10 * problem.difficulty
            if user.experience >= user.level * 100:
                user.level += 1
                achievement = Achievement(
                    user_id=user_id,
                    name=f'Достигнут уровень {user.level}',
                    description='Поздравляем с повышением уровня!'
                )
                db.session.add(achievement)

        db.session.commit()

        log_system('info', f'Пользователь {user.username} решил задачу {problem.id} ({is_correct})')

        return jsonify({
            'correct': is_correct,
            'correct_answer': problem.answer if not is_correct else None,
            'solution': problem.solution,
            'points': 10 * problem.difficulty if is_correct else 0,
            'experience': user.experience,
            'level': user.level
        })
    except Exception as e:
        log_system('error', f'Ошибка решения задачи: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/stats/<int:user_id>')
def get_stats(user_id):
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'Пользователь не найден'}), 404

        solutions = Solution.query.filter_by(user_id=user_id).all()

        problems = Problem.query.all()

        if not solutions:
            return jsonify({
                'total_solved': 0,
                'correct_answers': 0,
                'accuracy': 0,
                'by_subject': {},
                'by_difficulty': {},
                'by_topic': {},
                'progress_over_time': []
            })

        total = len(solutions)
        correct = sum(1 for s in solutions if s.is_correct)
        accuracy = round((correct / total * 100) if total > 0 else 0, 1)

        # Инициализируем структуры для хранения статистики
        by_subject = {}
        by_difficulty = {}
        by_topic = {}
        solved_problem_ids = set()

        for solution in solutions:
            problem = next((p for p in problems if p.id == solution.problem_id), None)
            if not problem:
                continue

            if problem.subject not in by_subject:
                by_subject[problem.subject] = {'total': 0, 'correct': 0}
            by_subject[problem.subject]['total'] += 1
            if solution.is_correct:
                by_subject[problem.subject]['correct'] += 1
                solved_problem_ids.add(problem.id)

            # Статистика по сложности
            diff = problem.difficulty
            if diff not in by_difficulty:
                by_difficulty[diff] = {'total': 0, 'correct': 0}
            by_difficulty[diff]['total'] += 1
            if solution.is_correct:
                by_difficulty[diff]['correct'] += 1

            # Статистика по темам
            if problem.topic:
                if problem.topic not in by_topic:
                    by_topic[problem.topic] = {'total': 0, 'correct': 0}
                by_topic[problem.topic]['total'] += 1
                if solution.is_correct:
                    by_topic[problem.topic]['correct'] += 1

        # Генерируем данные о прогрессе за последние 30 дней
        progress_over_time = []
        today = datetime.utcnow().date()
        
        # Получаем все матчи пользователя для отслеживания рейтинга
        user_matches = Match.query.filter(
            (Match.player1_id == user_id) | (Match.player2_id == user_id),
            Match.status == 'finished'
        ).order_by(Match.finished_at).all()
        
        # Создаем словарь для хранения рейтинга по дням
        rating_by_day = {}
        
        # Инициализируем рейтинг на начало периода
        start_date = today - timedelta(days=30)
        for i in range(31):
            date = start_date + timedelta(days=i)
            rating_by_day[date] = 1000  # Начальный рейтинг
        
        # Обновляем рейтинг по дням на основе матчей
        for match in user_matches:
            match_date = match.finished_at.date()
            if match_date in rating_by_day:
                # Находим изменение рейтинга для этого пользователя
                if match.player1_id == user_id:
                    rating_change = match.player1_rating_change
                else:
                    rating_change = match.player2_rating_change
                
                # Обновляем рейтинг на этот день и все последующие дни
                for date, rating in rating_by_day.items():
                    if date >= match_date:
                        rating_by_day[date] += rating_change

        # Собираем статистику по решениям по дням
        solutions_by_day = {}
        for solution in solutions:
            solution_date = solution.submitted_at.date()
            if solution_date not in solutions_by_day:
                solutions_by_day[solution_date] = {'total': 0, 'correct': 0}
            solutions_by_day[solution_date]['total'] += 1
            if solution.is_correct:
                solutions_by_day[solution_date]['correct'] += 1

        # Формируем данные для графика прогресса
        cumulative_solved = 0
        for i in range(31):
            date = start_date + timedelta(days=i)
            if date <= today:
                day_stats = solutions_by_day.get(date, {'total': 0, 'correct': 0})
                
                progress_over_time.append({
                    'date': date.isoformat(),
                    'solved': day_stats['total'],
                    'solved_cumulative': cumulative_solved + day_stats['total'],
                    'correct': day_stats['correct'],
                    'rating': rating_by_day[date]
                })
                cumulative_solved += day_stats['total']
            else:
                break

        return jsonify({
            'total_solved': total,
            'correct_answers': correct,
            'accuracy': accuracy,
            'by_subject': by_subject,
            'by_difficulty': by_difficulty,
            'by_topic': by_topic,
            'progress_over_time': progress_over_time,
            'level': user.level,
            'experience': user.experience,
            'next_level_exp': user.level * 100,
            'rating': user.rating
        })
        
    except Exception as e:
        log_system('error', f'Ошибка получения статистики: {str(e)}')
        print(f"Error details: {str(e)}")  # Для отладки
        return jsonify({'error': 'Внутренняя ошибка сервера при получении статистики'}), 500

@app.route('/api/recommendations/<int:user_id>')
def get_recommendations(user_id):
    try:
        solutions = Solution.query.filter_by(user_id=user_id).all()
        problems = Problem.query.all()

        if not solutions:
            return jsonify([{
                'type': 'welcome',
                'title': 'Добро пожаловать!',
                'description': 'Начните с решения простых задач по любому предмету',
                'button_text': 'К тренировке',
                'action': "showSection('training')"
            }])

        by_topic = {}
        for solution in solutions:
            problem = next((p for p in problems if p.id == solution.problem_id), None)
            if problem and problem.topic:
                if problem.topic not in by_topic:
                    by_topic[problem.topic] = {'total': 0, 'correct': 0}
                by_topic[problem.topic]['total'] += 1
                if solution.is_correct:
                    by_topic[problem.topic]['correct'] += 1

        recommendations = []

        for topic, stats in by_topic.items():
            accuracy = stats['correct'] / stats['total'] * 100 if stats['total'] > 0 else 0
            if accuracy < 50 and stats['total'] >= 3:
                recommendations.append({
                    'type': 'weak_topic',
                    'title': f'Слабая тема: {topic}',
                    'description': f'Точность по теме "{topic}" всего {accuracy:.1f}%',
                    'button_text': 'Тренировать',
                    'action': f"filterByTopic('{topic}')"
                })

        user = User.query.get(user_id)
        if user.level < 5:
            recommendations.append({
                'type': 'next_level',
                'title': 'Повышение уровня',
                'description': f'До следующего уровня осталось {user.level * 100 - user.experience} опыта',
                'button_text': 'Решать задачи',
                'action': "showSection('training')"
            })

        if not recommendations:
            recommendations.append({
                'type': 'general',
                'title': 'Попробуйте соревновательный режим',
                'description': 'Сразитесь с другими участниками в PvP режиме',
                'button_text': 'К соревнованиям',
                'action': "showSection('pvp')"
            })

        return jsonify(recommendations[:3])
    except Exception as e:
        log_system('error', f'Ошибка получения рекомендаций: {str(e)}')
        return jsonify([])

@app.route('/api/matches/recent/<int:user_id>')
def get_recent_matches(user_id):
    try:
        matches = Match.query.filter(
            (Match.player1_id == user_id) | (Match.player2_id == user_id),
            Match.status == 'finished'
        ).order_by(Match.finished_at.desc()).limit(10).all()

        result = []
        for match in matches:
            opponent = User.query.get(match.player2_id if match.player1_id == user_id else match.player1_id)
            result.append({
                'id': match.id,
                'opponent': opponent.username,
                'result': 'win' if match.winner_id == user_id else 'loss' if match.winner_id else 'draw',
                'rating_change': match.player1_rating_change if match.player1_id == user_id else match.player2_rating_change,
                'date': match.finished_at.isoformat()
            })

        return jsonify(result)
    except Exception as e:
        log_system('error', f'Ошибка получения матчей: {str(e)}')
        return jsonify([])

@app.route('/api/user/rank/<int:user_id>')
def get_user_rank(user_id):
    try:
        user_count = User.query.filter(User.rating > 1000).count()
        user_rating = User.query.get(user_id).rating
        higher_rated = User.query.filter(User.rating > user_rating).count()

        return jsonify({
            'rank': higher_rated + 1,
            'total': user_count,
            'percentile': round((higher_rated / user_count * 100) if user_count > 0 else 0, 1)
        })
    except Exception as e:
        log_system('error', f'Ошибка получения ранга: {str(e)}')
        return jsonify({'rank': '-', 'total': 0, 'percentile': 0})

@app.route('/api/admin/dashboard')
def admin_dashboard():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role != 'admin':
            return jsonify({'error': 'Доступ запрещен'}), 403

        total_users = User.query.count()
        active_today = User.query.filter(
            User.last_active >= datetime.utcnow() - timedelta(days=1)
        ).count()
        total_problems = Problem.query.count()
        total_matches = Match.query.filter_by(status='finished').count()

        activity_data = []
        activity_labels = []
        for i in range(7, -1, -1):
            date = datetime.utcnow() - timedelta(days=i)
            day_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
            day_end = date.replace(hour=23, minute=59, second=59, microsecond=999999)

            active = User.query.filter(
                User.last_active.between(day_start, day_end)
            ).count()

            activity_data.append(active)
            activity_labels.append(date.strftime('%d.%m'))

        return jsonify({
            'total_users': total_users,
            'active_today': active_today,
            'total_problems': total_problems,
            'total_matches': total_matches,
            'activity_data': activity_data,
            'activity_labels': activity_labels
        })
    except Exception as e:
        log_system('error', f'Ошибка дашборда: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/problems', methods=['GET', 'POST', 'PUT', 'DELETE'])
def admin_problems():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role not in ['admin', 'moderator']:
            return jsonify({'error': 'Доступ запрещен'}), 403

        if request.method == 'GET':
            problems = Problem.query.all()
            result = []
            for problem in problems:
                solved = Solution.query.filter_by(problem_id=problem.id).count()
                result.append({
                    'id': problem.id,
                    'title': problem.title,
                    'subject': problem.subject,
                    'topic': problem.topic,
                    'olympiad': problem.olympiad,
                    'difficulty': problem.difficulty,
                    'solved_count': solved,
                    'created_at': problem.created_at.isoformat()
                })
            return jsonify(result)

        elif request.method == 'POST':
            data = request.json
            problem = Problem(
                title=data['title'],
                description=data['description'],
                subject=data['subject'],
                topic=data.get('topic', ''),
                olympiad=data.get('olympiad', ''),
                difficulty=data['difficulty'],
                answer=data['answer'],
                solution=data.get('solution', ''),
                created_by=user.id
            )
            db.session.add(problem)
            db.session.commit()

            log_system('info', f'Добавлена новая задача: {problem.title} (ID: {problem.id})')
            return jsonify({'message': 'Задача добавлена', 'id': problem.id})

        elif request.method == 'PUT':
            data = request.json
            problem = Problem.query.get(data['id'])
            if problem:
                problem.title = data['title']
                problem.description = data['description']
                problem.subject = data['subject']
                problem.topic = data.get('topic', '')
                problem.olympiad = data.get('olympiad', '')
                problem.difficulty = data['difficulty']
                problem.answer = data['answer']
                problem.solution = data.get('solution', '')
                db.session.commit()

                log_system('info', f'Обновлена задача: {problem.title} (ID: {problem.id})')
                return jsonify({'message': 'Задача обновлена'})
            return jsonify({'error': 'Задача не найдена'}), 404

        elif request.method == 'DELETE':
            problem_id = request.args.get('id')
            problem = Problem.query.get(problem_id)
            if problem:
                db.session.delete(problem)
                db.session.commit()

                log_system('info', f'Удалена задача: {problem.title} (ID: {problem.id})')
                return jsonify({'message': 'Задача удалена'})
            return jsonify({'error': 'Задача не найдена'}), 404

    except Exception as e:
        log_system('error', f'Ошибка управления задачами: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/users', methods=['GET', 'POST'])
def admin_users():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role != 'admin':
            return jsonify({'error': 'Доступ запрещен'}), 403

        if request.method == 'GET':
            users = User.query.order_by(User.created_at.desc()).all()
            result = []
            for u in users:
                last_active = u.last_active or u.created_at
                result.append({
                    'id': u.id,
                    'username': u.username,
                    'email': u.email,
                    'rating': u.rating,
                    'role': u.role,
                    'level': u.level,
                    'last_active': last_active.isoformat(),
                    'created_at': u.created_at.isoformat()
                })
            return jsonify(result)

    except Exception as e:
        log_system('error', f'Ошибка управления пользователями: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/matches')
def admin_matches():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role != 'admin':
            return jsonify({'error': 'Доступ запрещен'}), 403

        matches = Match.query.filter_by(status='finished').order_by(Match.finished_at.desc()).limit(100).all()
        result = []
        for match in matches:
            player1 = User.query.get(match.player1_id)
            player2 = User.query.get(match.player2_id)
            problem = Problem.query.get(match.problem_id)

            result.append({
                'id': match.id,
                'player1': player1.username,
                'player1_id': player1.id,
                'player1_rating': player1.rating,
                'player2': player2.username,
                'player2_id': player2.id,
                'player2_rating': player2.rating,
                'problem_title': problem.title,
                'problem_id': problem.id,
                'winner_id': match.winner_id,
                'finished_at': match.finished_at.isoformat()
            })

        return jsonify(result)
    except Exception as e:
        log_system('error', f'Ошибка получения матчей: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/import', methods=['POST'])
def import_problems():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role not in ['admin', 'moderator']:
            return jsonify({'error': 'Доступ запрещен'}), 403

        if 'file' not in request.files:
            return jsonify({'error': 'Файл не найден'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'Файл не выбран'}), 400

        if file.filename.endswith('.csv'):
            stream = io.StringIO(file.stream.read().decode("UTF8"), newline=None)
            csv_reader = csv.DictReader(stream)

            added = 0
            for row in csv_reader:
                problem = Problem(
                    title=row.get('title', ''),
                    description=row.get('description', ''),
                    subject=row.get('subject', 'Физика'),
                    topic=row.get('topic', ''),
                    olympiad=row.get('olympiad', ''),
                    difficulty=int(row.get('difficulty', 5)),
                    answer=row.get('answer', ''),
                    solution=row.get('solution', ''),
                    created_by=user.id
                )
                db.session.add(problem)
                added += 1

            db.session.commit()
            log_system('info', f'Импортировано {added} задач из CSV')
            return jsonify({'message': 'Импорт завершен', 'added': added})
        else:
            return jsonify({'error': 'Неподдерживаемый формат файла'}), 400

    except Exception as e:
        log_system('error', f'Ошибка импорта: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/export/problems')
def export_problems():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role not in ['admin', 'moderator']:
            return jsonify({'error': 'Доступ запрещен'}), 403

        problems = Problem.query.all()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['id', 'title', 'description', 'subject', 'topic', 'olympiad', 'difficulty', 'answer', 'solution'])

        for problem in problems:
            writer.writerow([
                problem.id,
                problem.title,
                problem.description,
                problem.subject,
                problem.topic or '',
                problem.olympiad or '',
                problem.difficulty,
                problem.answer,
                problem.solution or ''
            ])

        output.seek(0)

        log_system('info', f'Экспортированы задачи ({len(problems)} шт.)')
        return send_file(
            io.BytesIO(output.getvalue().encode()),
            mimetype='text/csv',
            as_attachment=True,
            download_name=f'problems_export_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.csv'
        )
    except Exception as e:
        log_system('error', f'Ошибка экспорта: {str(e)}')
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

@app.route('/api/admin/system/logs')
def get_system_logs():
    try:
        if 'user_id' not in session:
            return jsonify({'error': 'Необходима авторизация'}), 401

        user = User.query.get(session['user_id'])
        if user.role != 'admin':
            return jsonify({'error': 'Доступ запрещен'}), 403

        logs = SystemLog.query.order_by(SystemLog.timestamp.desc()).limit(100).all()
        result = []
        for log in logs:
            result.append({
                'id': log.id,
                'level': log.level,
                'message': log.message,
                'source': log.source,
                'timestamp': log.timestamp.isoformat()
            })

        return jsonify(result)
    except Exception as e:
        return jsonify({'error': 'Внутренняя ошибка сервера'}), 500

def log_system(level, message, source='api'):
    log = SystemLog(
        level=level,
        message=message,
        source=source,
        timestamp=datetime.utcnow()
    )
    db.session.add(log)
    db.session.commit()

active_matches = {}
match_queue = []
K_FACTOR = 32
PROBLEMS_PER_MATCH = 3

@socketio.on('connect')
def handle_connect():
    print(f'Клиент подключился: {request.sid}')

@socketio.on('disconnect')
def handle_disconnect():
    print(f'Клиент отключился: {request.sid}')
    for player in match_queue:
        if player['sid'] == request.sid:
            match_queue.remove(player)
            break
    for match_id in list(active_matches.keys()):
        match = active_matches[match_id]
        if match['player1']['sid'] == request.sid or match['player2']['sid'] == request.sid:
            del active_matches[match_id]

@socketio.on('join_queue')
def handle_join_queue(data):
    user_id = data['user_id']
    username = data['username']
    rating = data['rating']

    for player in match_queue:
        if player['user_id'] == user_id:
            emit('queue_status', {'message': 'Вы уже в очереди'}, room=request.sid)
            return

    player = {
        'sid': request.sid,
        'user_id': user_id,
        'username': username,
        'rating': rating
    }

    match_queue.append(player)
    print(f'Игрок {username} добавлен в очередь. Очередь: {len(match_queue)}')

    emit('queue_status', {'message': 'В очереди', 'position': len(match_queue)}, room=request.sid)

    if len(match_queue) >= 2:
        match_queue.sort(key=lambda x: abs(x['rating'] - rating))

        player1 = match_queue.pop(0)
        player2 = match_queue.pop(0)

        avg_rating = (player1['rating'] + player2['rating']) / 2
        difficulty = min(10, max(1, int(avg_rating / 100)))

        problems = Problem.query.filter(
            Problem.difficulty.between(difficulty - 1, difficulty + 1)
        ).order_by(func.random()).limit(PROBLEMS_PER_MATCH).all()

        if len(problems) < PROBLEMS_PER_MATCH:
            additional = Problem.query.order_by(func.random()).limit(PROBLEMS_PER_MATCH - len(problems)).all()
            problems.extend(additional)

        match_data = {
            'player1': player1,
            'player2': player2,
            'problems': [
                {
                    'id': p.id,
                    'title': p.title,
                    'description': p.description,
                    'subject': p.subject,
                    'difficulty': p.difficulty,
                    'answer': p.answer
                } for p in problems
            ],
            'player1_answers': [None] * PROBLEMS_PER_MATCH,
            'player2_answers': [None] * PROBLEMS_PER_MATCH,
            'player1_correct': [None] * PROBLEMS_PER_MATCH,
            'player2_correct': [None] * PROBLEMS_PER_MATCH,
            'player1_submitted': False,
            'player2_submitted': False,
            'start_time': datetime.utcnow().isoformat()
        }

        match_id = f'match_{player1["user_id"]}_{player2["user_id"]}_{int(datetime.utcnow().timestamp())}'
        active_matches[match_id] = match_data

        emit('match_found', {
            'match_id': match_id,
            'opponent': {
                'username': player2['username'],
                'rating': player2['rating']
            },
            'problems': match_data['problems'],
            'problems_count': PROBLEMS_PER_MATCH
        }, room=player1['sid'])

        emit('match_found', {
            'match_id': match_id,
            'opponent': {
                'username': player1['username'],
                'rating': player1['rating']
            },
            'problems': match_data['problems'],
            'problems_count': PROBLEMS_PER_MATCH
        }, room=player2['sid'])

        print(f'Матч создан: {match_id} с {PROBLEMS_PER_MATCH} задачами')

@socketio.on('leave_queue')
def handle_leave_queue(data):
    user_id = data['user_id']
    match_queue[:] = [p for p in match_queue if p['user_id'] != user_id]
    emit('queue_status', {'message': 'Вы покинули очередь'}, room=request.sid)

@socketio.on('submit_answers')
def handle_submit_answers(data):
    match_id = data['match_id']
    user_id = data['user_id']
    answers = data['answers']

    if match_id not in active_matches:
        emit('error', {'message': 'Матч не найден'}, room=request.sid)
        return

    match = active_matches[match_id]

    if match['player1']['user_id'] == user_id:
        player_key = 'player1'
        opponent_key = 'player2'
    elif match['player2']['user_id'] == user_id:
        player_key = 'player2'
        opponent_key = 'player1'
    else:
        emit('error', {'message': 'Вы не участник этого матча'}, room=request.sid)
        return

    # Сохраняем ответы и проверяем правильность
    for i, answer in enumerate(answers):
        if i < len(match['problems']):
            match[f'{player_key}_answers'][i] = answer
            problem = match['problems'][i]
            is_correct = str(answer).strip().lower() == str(problem['answer']).strip().lower()
            match[f'{player_key}_correct'][i] = is_correct

    # Отмечаем, что игрок отправил ответы
    match[f'{player_key}_submitted'] = True

    emit('answers_received', {
        'message': 'Ответы приняты',
        'problems_count': len(match['problems'])
    }, room=match[player_key]['sid'])

    emit('opponent_answered', {
        'message': 'Соперник отправил ответы'
    }, room=match[opponent_key]['sid'])

    # Проверяем, оба ли игрока отправили ответы
    if match['player1_submitted'] and match['player2_submitted']:
        # Подсчитываем результаты
        p1_correct_count = sum(1 for correct in match['player1_correct'] if correct)
        p2_correct_count = sum(1 for correct in match['player2_correct'] if correct)

        # Определяем победителя
        if p1_correct_count > p2_correct_count:
            winner_id = match['player1']['user_id']
            result = 'player1_win'
        elif p2_correct_count > p1_correct_count:
            winner_id = match['player2']['user_id']
            result = 'player2_win'
        else:
            winner_id = None
            result = 'draw'

        # Получаем текущие рейтинги из базы данных
        player1_db = User.query.get(match['player1']['user_id'])
        player2_db = User.query.get(match['player2']['user_id'])
        
        p1_rating = player1_db.rating
        p2_rating = player2_db.rating
        
        print(f"Текущие рейтинги из БД: игрок1={p1_rating}, игрок2={p2_rating}")
        
        # Рассчитываем изменение рейтинга
        rating_changes = calculate_rating_changes(p1_rating, p2_rating, result)
        
        print(f"Изменения рейтинга: игрок1={rating_changes[0]}, игрок2={rating_changes[1]}")

        # Обновляем рейтинги пользователей В БАЗЕ ДАННЫХ
        player1_db.rating += rating_changes[0]
        player2_db.rating += rating_changes[1]
        
        # Гарантируем минимальный рейтинг 100
        player1_db.rating = max(100, player1_db.rating)
        player2_db.rating = max(100, player2_db.rating)

        # Сохраняем результаты матча в базу (для каждой задачи отдельно)
        for i, problem in enumerate(match['problems']):
            match_record = Match(
                player1_id=match['player1']['user_id'],
                player2_id=match['player2']['user_id'],
                problem_id=problem['id'],
                player1_answer=match['player1_answers'][i],
                player2_answer=match['player2_answers'][i],
                player1_correct=match['player1_correct'][i],
                player2_correct=match['player2_correct'][i],
                player1_rating_change=rating_changes[0],
                player2_rating_change=rating_changes[1],
                status='finished',
                winner_id=winner_id if i == 0 else None,
                started_at=datetime.fromisoformat(match['start_time']),
                finished_at=datetime.utcnow()
            )
            db.session.add(match_record)

        # Сохраняем все изменения в базе данных
        db.session.commit()
        
        # Обновляем объекты из базы, чтобы получить актуальные значения
        db.session.refresh(player1_db)
        db.session.refresh(player2_db)
        
        print(f"Новые рейтинги после сохранения: игрок1={player1_db.rating}, игрок2={player2_db.rating}")

        # Формируем детальные результаты
        problem_results = []
        for i, problem in enumerate(match['problems']):
            problem_results.append({
                'problem_id': problem['id'],
                'title': problem['title'],
                'player1_answer': match['player1_answers'][i],
                'player2_answer': match['player2_answers'][i],
                'player1_correct': match['player1_correct'][i],
                'player2_correct': match['player2_correct'][i],
                'correct_answer': problem['answer']
            })

        results = {
            'player1': {
                'user_id': match['player1']['user_id'],
                'username': match['player1']['username'],
                'correct_count': p1_correct_count,
                'total_count': len(match['problems']),
                'rating_change': rating_changes[0],
                'new_rating': player1_db.rating
            },
            'player2': {
                'user_id': match['player2']['user_id'],
                'username': match['player2']['username'],
                'correct_count': p2_correct_count,
                'total_count': len(match['problems']),
                'rating_change': rating_changes[1],
                'new_rating': player2_db.rating
            },
            'winner': winner_id,
            'result': result,
            'problem_results': problem_results
        }

        print(f"Отправка результатов матча {match_id}:")
        print(f"Игрок 1: {results['player1']['username']}, изменение: {results['player1']['rating_change']}, новый рейтинг: {results['player1']['new_rating']}")
        print(f"Игрок 2: {results['player2']['username']}, изменение: {results['player2']['rating_change']}, новый рейтинг: {results['player2']['new_rating']}")

        emit('match_results', results, room=match['player1']['sid'])
        emit('match_results', results, room=match['player2']['sid'])

        del active_matches[match_id]

def calculate_rating_changes(rating1, rating2, result):
    expected1 = 1 / (1 + 10 ** ((rating2 - rating1) / 400))
    expected2 = 1 - expected1

    if result == 'player1_win':
        actual1 = 1
        actual2 = 0
    elif result == 'player2_win':
        actual1 = 0
        actual2 = 1
    else:
        actual1 = 0.5
        actual2 = 0.5

    change1 = K_FACTOR * (actual1 - expected1)
    change2 = K_FACTOR * (actual2 - expected2)

    return [round(change1), round(change2)]

def init_database():
    with app.app_context():
        db.create_all()

        if not User.query.filter_by(username='admin').first():
            admin_password = bcrypt.hashpw('admin123'.encode('utf-8'), bcrypt.gensalt())
            admin = User(
                username='admin',
                email='admin@olympiad.ru',
                password=admin_password.decode('utf-8'),
                role='admin',
                rating=1000,
                level=10
            )
            db.session.add(admin)
            db.session.commit()
            print('Создан администратор: admin / admin123')

        if Problem.query.count() == 0:
            olympiad_problems = [
                {
                    'title': 'ВсОШ по физике. Квантовая физика',
                    'description': '''Частица массы m движется в одномерном потенциале V(x) = ∞ при x < 0 и V(x) = (1/2)kx² при x ≥ 0. 
                    Найдите энергию основного состояния. Постоянная Планка ħ, коэффициент жёсткости пружины k.''',
                    'subject': 'Физика',
                    'topic': 'Квантовая механика',
                    'difficulty': 10,
                    'answer': '(3/4)ħ√(k/m)',
                    'solution': '''В области x ≥ 0 уравнение Шрёдингера соответствует гармоническому осциллятору,
                    но с граничным условием ψ(0) = 0. Волновые функции гармонического осциллятора чётные или нечётные.
                    Нечётные функции обращаются в нуль при x=0, поэтому основное состояние - первое возбуждённое состояние
                    обычного осциллятора с энергией E = (3/2)ħω = (3/2)ħ√(k/m) * 1/2 = (3/4)ħ√(k/m).''',
                    'olympiad': 'vosh'
                },
                {
                    'title': 'ОММО. Теория чисел',
                    'description': '''Найдите все пары простых чисел (p, q) такие, что p³ - q⁵ = (p + q)².''',
                    'subject': 'Математика',
                    'topic': 'Теория чисел',
                    'difficulty': 9,
                    'answer': '(3, 2)',
                    'solution': '''Рассмотрим по модулю 3. Если p ≠ 3, то p³ ≡ p (mod 3). 
                    Если q ≠ 3, то q⁵ ≡ q (mod 3). Уравнение: p - q ≡ (p + q)² (mod 3).
                    (p + q)² ≡ 0 или 1 (mod 3). Перебор случаев приводит к решению p=3, q=2.''',
                    'olympiad': 'ommo'
                },
                {
                    'title': 'Физтех. Термодинамика сложных систем',
                    'description': '''Цикл Карно проводится с идеальным газом между температурами T₁ = 400K и T₂ = 300K. 
                    В изотермическом процессе при T₁ газ получает тепло Q₁ = 2000 Дж. 
                    Найдите работу за цикл и изменение энтропии источника при T₂.''',
                    'subject': 'Физика',
                    'topic': 'Термодинамика',
                    'difficulty': 8,
                    'answer': '500',
                    'solution': '''КПД цикла Карно η = 1 - T₂/T₁ = 1 - 300/400 = 0.25.
                    Работа A = ηQ₁ = 0.25 * 2000 = 500 Дж.
                    Тепло, отданное холодильнику: Q₂ = Q₁ - A = 1500 Дж.
                    Изменение энтропии источника при T₂: ΔS = Q₂/T₂ = 1500/300 = 5 Дж/К.''',
                    'olympiad': 'phystech'
                },
                {
                    'title': 'Ломоносов. Комбинаторная геометрия',
                    'description': '''В пространстве даны 12 точек, никакие четыре из которых не лежат в одной плоскости.
                    Через каждые три точки проводится плоскость. Сколько всего различных плоскостей получено?''',
                    'subject': 'Математика',
                    'topic': 'Комбинаторика',
                    'difficulty': 9,
                    'answer': '220',
                    'solution': '''Каждая тройка точек определяет единственную плоскость. 
                    Так как никакие четыре точки не компланарны, разные тройки дают разные плоскости.
                    Число плоскостей равно C(12,3) = 220.''',
                    'olympiad': 'lomonosov'
                },
                {
                    'title': 'ВсОШ по информатике. Оптимизация алгоритмов',
                    'description': '''Дан массив из n целых чисел. Необходимо найти максимальную сумму подмассива, 
                    но с ограничением: длина подмассива должна быть не менее L и не более R.
                    Предложите алгоритм сложности O(n log n).''',
                    'subject': 'Информатика',
                    'topic': 'Алгоритмы',
                    'difficulty': 10,
                    'answer': 'O(n log n)',
                    'solution': '''Используем метод "разделяй и властвуй" с деревом отрезков для хранения префиксных сумм.
                    Для каждой позиции i ищем оптимальную начальную позицию j в диапазоне [i-R, i-L].
                    Поддерживаем структуру данных для быстрого нахождения минимума префиксных сумм на отрезке.''',
                    'olympiad': 'vosh'
                },
                {
                    'title': 'ОММО. Алгебраические уравнения',
                    'description': '''Решите в натуральных числах уравнение: 1/a + 1/b + 1/c = 1, где a ≤ b ≤ c.''',
                    'subject': 'Математика',
                    'topic': 'Алгебра',
                    'difficulty': 8,
                    'answer': '(2, 3, 6); (2, 4, 4); (3, 3, 3)',
                    'solution': '''Без ограничения общности a ≤ b ≤ c. Тогда 1/a ≥ 1/b ≥ 1/c.
                    Из уравнения следует 3/a ≥ 1, поэтому a ≤ 3.
                    Разбор случаев a=2 и a=3 даёт указанные тройки.''',
                    'olympiad': 'ommo'
                },
                {
                    'title': 'Физтех. Электродинамика',
                    'description': '''Два длинных параллельных проводника с токами I₁ = 10A и I₂ = 20A расположены на расстоянии d = 10 см.
                    Между ними в той же плоскости находится квадратная рамка со стороной a = 5 см. 
                    Токи в проводниках направлены в одну сторону. Найдите магнитный поток через рамку.''',
                    'subject': 'Физика',
                    'topic': 'Электродинамика',
                    'difficulty': 9,
                    'answer': '2.77e-7',
                    'solution': '''Магнитное поле каждого проводника B = μ₀I/(2πr). 
                    Поток через рамку вычисляется интегрированием.
                    Ф = (μ₀a/2π)[I₁·ln((d+a)/d) + I₂·ln(d/(d-a))]. Подстановка даёт результат.''',
                    'olympiad': 'phystech'
                },
                {
                    'title': 'Ломоносов. Оптика сложных систем',
                    'description': '''Собирающая линза с фокусным расстоянием F = 20 см и рассеивающая линза с F = -30 см 
                    расположены на расстоянии L = 50 см друг от друга. Предмет высотой h = 2 см помещён перед собирающей 
                    линзой на расстояния d = 30 см. Найдите положение и размер изображения.''',
                    'subject': 'Физика',
                    'topic': 'Оптика',
                    'difficulty': 9,
                    'answer': '15',
                    'solution': '''Для первой линзы: 1/f₁ = 1/d + 1/d₁' ⇒ d₁' = 60 см.
                    Изображение от первой линзы является мнимым предметом для второй на расстоянии 10 см.
                    Для второй линзы: 1/f₂ = 1/d₂ + 1/d₂' ⇒ d₂' = -15 см (мнимое изображение).
                    Увеличение: Γ = (60/30)*(-15/10) = -3. Размер: H = 2*3 = 6 см.''',
                    'olympiad': 'lomonosov'
                },
                {
                    'title': 'ВсОШ по математике. Геометрия',
                    'description': '''В треугольнике ABC проведены высоты AA₁, BB₁, CC₁. 
                    Докажите, что треугольник A₁B₁C₁ подобен треугольнику ABC, и найдите коэффициент подобия.''',
                    'subject': 'Математика',
                    'topic': 'Геометрия',
                    'difficulty': 9,
                    'answer': 'cosA·cosB·cosC',
                    'solution': '''Точки A₁, B₁, C₁ лежат на окружности с диаметром CH (ортоцентрическая окружность).
                    Углы между сторонами треугольников связаны с углами исходного треугольника.
                    Коэффициент подобия равен |cosA·cosB·cosC|.''',
                    'olympiad': 'vosh'
                },
                {
                    'title': 'ОММО. Комбинаторный анализ',
                    'description': '''Сколько существует способов раскрасить грани куба в 4 цвета так, 
                    чтобы любые две смежные грани были разного цвета? Вращения куба считаются одинаковыми раскрасками.''',
                    'subject': 'Математика',
                    'topic': 'Комбинаторика',
                    'difficulty': 10,
                    'answer': '240',
                    'solution': '''Используем лемму Бернсайда. Группа вращений куба имеет 24 элемента.
                    Для каждого типа вращений считаем число инвариантных раскрасок.
                    Суммирование и деление на 24 даёт 240.''',
                    'olympiad': 'ommo'
                },
                {
                    'title': 'Физтех. Квантовая механика',
                    'description': '''Частица в основном состоянии бесконечно глубокой потенциальной ямы шириной a 
                    испытывает мгновенное возмущение: потенциал становится V(x) = 0 при 0 < x < a/2 и V(x) = V₀ при a/2 < x < a.
                    Найдите вероятность обнаружить частицу в первом возбуждённом состоянии после возмущения.''',
                    'subject': 'Физика',
                    'topic': 'Квантовая механика',
                    'difficulty': 10,
                    'answer': '(32/9π²)sin²(π/4)',
                    'solution': '''Волновая функция основного состояния: ψ₁ = √(2/a)sin(πx/a).
                    Волновая функция первого возбуждённого состояния: ψ₂ = √(2/a)sin(2πx/a).
                    Вероятность перехода: P = |∫ψ₁ψ₂dx|². Интеграл вычисляется аналитически.''',
                    'olympiad': 'phystech'
                },
                {
                    'title': 'Ломоносов. Теория вероятностей',
                    'description': '''Из колоды в 36 карт вынимают 6 карт. Какова вероятность, 
                    что среди них окажется хотя бы один туз, хотя бы один король и хотя бы одна дама?''',
                    'subject': 'Математика',
                    'topic': 'Теория вероятностей',
                    'difficulty': 8,
                    'answer': '0.342',
                    'solution': '''Используем формулу включений-исключений.
                    P = 1 - P(нет тузов) - P(нет королей) - P(нет дам) + 
                    P(нет тузов и королей) + P(нет тузов и дам) + P(нет королей и дам) - 
                    P(нет тузов, королей и дам). Вычисляем сочетаниями.''',
                    'olympiad': 'lomonosov'
                }
            ]

            for prob_data in olympiad_problems:
                problem = Problem(**prob_data)
                db.session.add(problem)

            db.session.commit()
            print(f'Добавлено {len(olympiad_problems)} реальных олимпиадных задач высокой сложности')

if __name__ == '__main__':
    init_database()
    print("=" * 50)
    print("Платформа для подготовки к олимпиадам")
    print("Сервер запущен на http://localhost:5000")
    print("Администратор: admin / admin123")
    print(f"Количество задач в PvP матче: {PROBLEMS_PER_MATCH}")
    print("=" * 50)
    socketio.run(app, debug=True, port=5000, host='0.0.0.0')