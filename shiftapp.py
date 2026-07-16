from flask import Flask, request, redirect, url_for, session
from werkzeug.security import generate_password_hash, check_password_hash
import random
from datetime import datetime
import calendar
import json
import sqlite3
import html # ★XSS（悪意のある入力）を防ぐための機能

# カレンダーの週の始まりを日曜日（SUNDAY）に設定
calendar.setfirstweekday(calendar.SUNDAY)

app = Flask(__name__)
# セッションの暗号化キー（※本来は推測できない長い文字列にします）
app.secret_key = 'shift_app_secret_key_v2_secure'

# ==========================================
# 🛠️ データベース（SQLite）の設定と連携関数
# ==========================================
DB_FILE = 'shift_app.db'

def get_db_connection():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    conn.execute('CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, data TEXT)')
    conn.commit()
    conn.close()

def load_all_rooms():
    conn = get_db_connection()
    rows = conn.execute('SELECT id, data FROM rooms').fetchall()
    conn.close()
    db = {}
    for row in rows:
        db[row['id']] = json.loads(row['data'])
    return db

def save_room(room_id, room_data):
    conn = get_db_connection()
    conn.execute('INSERT OR REPLACE INTO rooms (id, data) VALUES (?, ?)',
                (room_id, json.dumps(room_data)))
    conn.commit()
    conn.close()

# ★ここから下を新しく追加
def delete_room_from_db(room_id):
    # データベースから指定したルームのデータを完全に削除する
    conn = get_db_connection()
    conn.execute('DELETE FROM rooms WHERE id = ?', (room_id,))
    conn.commit()
    conn.close()
# ★ここまで

# 古い平文パスワードと新しい暗号化パスワードの両方に対応するための確認関数
def verify_password(stored_password, provided_password):
    if not stored_password: return False
    
    # ★修正：pbkdf2形式に加えて、最新の scrypt 形式の暗号化にも対応させる
    if stored_password.startswith('pbkdf2:') or stored_password.startswith('scrypt:'):
        return check_password_hash(stored_password, provided_password)
        
    return stored_password == provided_password

init_db()
rooms_db = load_all_rooms() 


# ==========================================
# 共通で使う便利関数（カレンダー・時間）
# ==========================================
def get_nav_months(year, month):
    prev_month = month - 1 if month > 1 else 12
    prev_year = year if month > 1 else year - 1
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1
    return (prev_year, prev_month), (next_year, next_month)

def generate_full_time_options(selected_time=""):
    options = '<option value="">--:-- (休/取消)</option>'
    for h in range(25):
        for m in ['00', '30']:
            if h == 24 and m == '30': continue
            t_str = f"{h:02d}:{m}"
            selected = "selected" if t_str == selected_time else ""
            options += f'<option value="{t_str}" {selected}>{t_str}</option>'
    return options


# ==========================================
# ① スタート画面とルーム入室機能
# ==========================================
@app.route('/')
def index():
    history_ids = session.get('history', [])
    history_rooms = []
    for rid in history_ids:
        if rid in rooms_db:
            history_rooms.append({'id': rid, 'name': rooms_db[rid]['name']})
    
    history_html = ""
    if history_rooms:
        for r in history_rooms:
            history_html += f'''
            <li style="margin-bottom: 10px;">
                <strong>{r["name"]}</strong> (ルーム番号: {r["id"]}) 
                <a href="/enter_history/{r["id"]}"><button style="padding: 5px 10px; cursor: pointer;">パスワードを入力して入室</button></a>
            </li>
            '''
    else:
        history_html = "<p style='color: #666;'>最近入室したルームの履歴はありません。</p>"

    return f'''
    <h1>🚪 シフト管理アプリへようこそ</h1>
    <p>お店やチームごとの「ルーム」を作成・入室してシフトを管理します。</p>
    <hr>
    <h3>■ 初めての方・新しくルームを作る方</h3>
    <a href="/create_room"><button style="padding: 10px 20px; font-size: 16px; cursor: pointer; background-color: #007bff; color: white; border: none; border-radius: 5px;">ルームを新規作成する</button></a>
    <br><br>
    <h3>■ すでにルームがある方</h3>
    <a href="/enter_room"><button style="padding: 10px 20px; font-size: 16px; cursor: pointer;">ルーム番号を入力して入室する</button></a>
    <br><br>
    <h3>📋 最近入室したルーム</h3>
    <ul style="list-style-type: none; padding-left: 0;">{history_html}</ul>
    '''

@app.route('/create_room', methods=['GET', 'POST'])
def create_room():
    if request.method == 'POST':
        # ★無害化処理（html.escape）と パスワードの暗号化（generate_password_hash）
        room_name = html.escape(request.form.get('room_name'))
        password = request.form.get('password')
        room_id = str(random.randint(1000, 9999))
        
        rooms_db[room_id] = {
            'name': room_name, 
            'password': generate_password_hash(password), 
            'employees': {}, 
            'emp_passwords': {}, # ★追加：従業員の暗号化パスワード保存場所
            'shifts': {},
            'schedules': {},
            'positions': ['未定', 'キッチン', 'ベーカリー', 'フロア']
        }
        
        save_room(room_id, rooms_db[room_id])
        
        return f'''
        <h1>🎉 ルームの作成が完了しました！</h1>
        <div style="background-color: #e6f4ff; padding: 20px; border-radius: 8px; border: 1px solid #1890ff; max-width: 400px;">
            <p>ルーム名: <strong>{room_name}</strong></p>
            <p style="font-size: 18px;">あなたのルーム番号: <strong style="color: red; font-size: 24px;">{room_id}</strong></p>
            <p>※従業員の方には、この「ルーム番号」と「パスワード」を教えてあげてください。</p>
        </div>
        <br><a href="/"><button style="padding: 10px 20px; cursor: pointer;">トップ画面へ戻る</button></a>
        '''
    
    return '''
    <h1>🛠️ ルームを新規作成する</h1>
    <form method="post" style="border: 1px solid #ccc; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f9f9f9;">
        <p><label><strong>ルーム名:</strong></label><br>
        <input type="text" name="room_name" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>パスワード:</strong></label><br>
        <input type="password" name="password" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #28a745; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">作成する</button>
    </form>
    <br><a href="/">戻る</a>
    '''

@app.route('/enter_room', methods=['GET', 'POST'])
def enter_room():
    if request.method == 'POST':
        room_id = request.form.get('room_id')
        password = request.form.get('password')
        
        # ★暗号化されたパスワードと照合
        if room_id in rooms_db and verify_password(rooms_db[room_id]['password'], password):
            history = session.get('history', [])
            if room_id in history: history.remove(room_id)
            history.insert(0, room_id)
            session['history'] = history
            return redirect(url_for('login_employee', room_id=room_id))
        else:
            return '<h2>⚠️ 認証失敗</h2><p>番号かパスワードが違います。</p><a href="/enter_room">戻る</a>'

    return '''
    <h1>🔑 ルームに入室</h1>
    <form method="post" style="border: 1px solid #ccc; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f9f9f9;">
        <p><label><strong>ルーム番号:</strong></label><br>
        <input type="text" name="room_id" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>パスワード:</strong></label><br>
        <input type="password" name="password" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">入室</button>
    </form>
    <br><a href="/">戻る</a>
    '''

@app.route('/enter_history/<room_id>', methods=['GET', 'POST'])
def enter_history(room_id):
    room_info = rooms_db.get(room_id)
    if not room_info: return 'このルームは存在しません。<a href="/">戻る</a>'

    if request.method == 'POST':
        if verify_password(room_info['password'], request.form.get('password')):
            return redirect(url_for('login_employee', room_id=room_id))
        else:
            return 'パスワードが違います。<a href="/">戻る</a>'

    return f'''
    <h1>🔑 パスワード確認</h1>
    <p><strong>{room_info['name']}</strong> に入室します。</p>
    <form method="post" style="border: 1px solid #ccc; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f9f9f9;">
        <input type="password" name="password" required style="width: 100%; padding: 8px; margin-bottom: 15px;">
        <button type="submit" style="padding: 10px 20px; background-color: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">入室</button>
    </form>
    <br><a href="/">戻る</a>
    '''


# ==========================================
# ② 従業員のログインとホーム画面
# ==========================================
@app.route('/login_employee/<room_id>', methods=['GET', 'POST'])
def login_employee(room_id):
    room = rooms_db.get(room_id)
    if not room: return redirect('/')
    
    if 'emp_passwords' not in room: room['emp_passwords'] = {}

    if request.method == 'POST':
        action = request.form.get('action', 'verify')
        emp_id = request.form.get('emp_id')
        name = request.form.get('name')
        
        # 1. コードと名前が一致するか確認
        registered_employees = room.get('employees', {})
        if emp_id not in registered_employees or registered_employees[emp_id] != name:
            return f'''<script>alert("「従業員コード」か「お名前」が一致しません。"); history.back();</script>'''
        
        # 2. アクションごとの処理
        if action == 'verify':
            if emp_id in room['emp_passwords']:
                # すでにパスワードが設定されている場合は、パスワード入力画面を表示
                return f'''
                <h1>👤 パスワード入力</h1>
                <p><strong>{name}</strong> さん、個人のパスワードを入力してください。</p>
                <form method="post" style="border: 2px solid #007bff; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f0f8ff;">
                    <input type="hidden" name="action" value="login">
                    <input type="hidden" name="emp_id" value="{emp_id}">
                    <input type="hidden" name="name" value="{name}">
                    <p><label><strong>パスワード:</strong></label><br>
                    <input type="password" name="password" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
                    <button type="submit" style="padding: 10px 20px; background-color: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">ログイン</button>
                </form>
                <br><a href="/login_employee/{room_id}">◀ 戻る</a>
                '''
            else:
                # パスワードが未設定の場合は、新規登録画面を表示
                return f'''
                <h1>🔐 パスワードの新規登録</h1>
                <p><strong>{name}</strong> さんは初めてのログインです。<br>あなた個人のログインパスワードを設定してください。</p>
                <form method="post" style="border: 2px solid #28a745; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f4fff4;">
                    <input type="hidden" name="action" value="create_pass">
                    <input type="hidden" name="emp_id" value="{emp_id}">
                    <input type="hidden" name="name" value="{name}">
                    <p><label><strong>新しいパスワード:</strong></label><br>
                    <input type="password" name="new_pass" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
                    <button type="submit" style="padding: 10px 20px; background-color: #28a745; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">設定してログイン</button>
                </form>
                <br><a href="/login_employee/{room_id}">◀ 戻る</a>
                '''
                
        elif action == 'create_pass':
            new_pass = request.form.get('new_pass')
            room['emp_passwords'][emp_id] = generate_password_hash(new_pass)
            save_room(room_id, room)
            
            user_info = session.get('user_info', {})
            user_info[room_id] = {'name': name, 'emp_id': emp_id}
            session['user_info'] = user_info
            return redirect(url_for('home', room_id=room_id))
            
        elif action == 'login':
            password = request.form.get('password')
            if verify_password(room['emp_passwords'].get(emp_id), password):
                user_info = session.get('user_info', {})
                user_info[room_id] = {'name': name, 'emp_id': emp_id}
                session['user_info'] = user_info
                return redirect(url_for('home', room_id=room_id))
            else:
                return f'''<script>alert("パスワードが違います。"); history.back();</script>'''

    return f'''
    <h1>👤 従業員ログイン</h1>
    <p>【 {room["name"]} 】に入室しました。従業員コードとお名前を入力してください。</p>
    
    <form method="post" style="border: 2px solid #007bff; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f0f8ff;">
        <input type="hidden" name="action" value="verify">
        <p><label><strong>従業員コード:</strong></label><br>
        <input type="text" name="emp_id" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>お名前:</strong></label><br>
        <input type="text" name="name" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">次へ進む</button>
    </form>
    
    <hr style="max-width: 400px; margin-left: 0; margin-top: 30px;">
    <h3>👑 管理者の方はこちら</h3>
    <a href="/manage/{room_id}"><button style="padding: 10px 20px; background-color: #343a40; color: white; border: none; border-radius: 5px; cursor: pointer;">管理者画面へ進む</button></a>
    <br><br><a href="/">🚪 トップへ戻る</a>
    '''

@app.route('/home/<room_id>')
def home(room_id):
    room_info = rooms_db.get(room_id)
    user_info_all = session.get('user_info', {})
    user_info = user_info_all.get(room_id)
    if not user_info: return redirect(url_for('login_employee', room_id=room_id))
    
    published_count = sum(1 for sched in room_info.get('schedules', {}).values() if sched.get('is_published'))
    seen_count = user_info.get('seen_published_count', 0)
    has_new = published_count > seen_count
    notification_badge = '<span class="new-badge">！ 新着</span>' if has_new else ''

    now = datetime.now()
    is_deadline_day = False
    target_dates = []

    last_day_this_month = calendar.monthrange(now.year, now.month)[1]

    if now.day == 15:
        is_deadline_day = True
        ty, tm = (now.year, now.month + 1) if now.month < 12 else (now.year + 1, 1)
        target_dates = [f"{ty}-{tm:02d}-{d:02d}" for d in range(1, 16)]
        
    elif now.day == last_day_this_month:
        is_deadline_day = True
        ty, tm = (now.year, now.month + 1) if now.month < 12 else (now.year + 1, 1)
        last_day_next = calendar.monthrange(ty, tm)[1]
        target_dates = [f"{ty}-{tm:02d}-{d:02d}" for d in range(16, last_day_next + 1)]

    show_warning = False
    if is_deadline_day:
        emp_id = user_info['emp_id']
        emp_shifts = room_info.get('shifts', {}).get(emp_id, {})
        has_submitted = any(d_str in emp_shifts for d_str in target_dates)
        if not has_submitted:
            show_warning = True

    warning_html = ''
    if show_warning:
        warning_html = '''
        <div style="background-color: #fff3cd; color: #856404; padding: 15px; border-radius: 8px; border-left: 5px solid #ffc107; margin-bottom: 25px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); animation: pulse 2s infinite;">
            <h4 style="margin: 0 0 5px 0;">⚠️ シフトの提出は今日までです！</h4>
            <p style="margin: 0; font-size: 13px;">次回のシフトがまだ提出されていないようです。<br>今日中のご提出をお願いします。</p>
        </div>
        '''

    return f'''
    <style>
        @keyframes pulse {{ 0% {{ transform: scale(1); opacity: 1; }} 50% {{ transform: scale(1.02); opacity: 0.9; }} 100% {{ transform: scale(1); opacity: 1; }} }}
        .new-badge {{ background-color: #dc3545; color: white; border-radius: 20px; padding: 3px 8px; font-size: 12px; font-weight: bold; margin-left: 10px; animation: pulse 1.5s infinite; }}
        .menu-btn {{ padding: 15px; font-size: 16px; width: 320px; text-align: left; cursor: pointer; color: white; border: none; border-radius: 8px; transition: 0.2s; }}
        .menu-btn:hover {{ transform: translateY(-2px); }}
    </style>
    
    <div style="max-width: 400px; margin: 0 auto; font-family: sans-serif; padding: 20px;">
        <h1 style="text-align: center;">🏠 ホーム</h1>
        <div style="background-color: #f8f9fa; padding: 15px; border-radius: 8px; border-left: 5px solid #28a745; margin-bottom: 25px;">
            <p style="margin: 0 0 5px 0; color: #666; font-size: 14px;">店舗名: <strong>{room_info['name']}</strong></p>
            <p style="margin: 0; font-size: 16px;">ログイン中: <strong>{user_info['name']} さん</strong></p>
        </div>
        
        {warning_html}
        
        <h3 style="color: #333; margin-bottom: 15px;">メニュー</h3>
        <ul style="list-style-type: none; padding-left: 0; margin: 0;">
            <li style="margin-bottom: 15px;">
                <a href="/submit/{room_id}" style="text-decoration: none;">
                    <button class="menu-btn" style="background-color: #28a745;">📝 自分の希望シフトを提出する</button>
                </a>
            </li>
            <li style="margin-bottom: 15px;">
                <a href="/view/{room_id}" style="text-decoration: none;">
                    <button class="menu-btn" style="background-color: #17a2b8;">👀 確定したシフトを確認する {notification_badge}</button>
                </a>
            </li>
            <!-- ★追加：パスワード変更ボタン -->
            <li style="margin-bottom: 15px;">
                <a href="/change_password/{room_id}" style="text-decoration: none;">
                    <button class="menu-btn" style="background-color: #6c757d;">🔐 パスワードを変更する</button>
                </a>
            </li>
        </ul>
        <div style="margin-top: 40px; text-align: center;">
            <a href="/logout_user/{room_id}" style="color: #6c757d;">ログアウト</a>
        </div>
    </div>
    '''

@app.route('/logout_user/<room_id>')
def logout_user(room_id):
    user_data = session.get('user_info', {})
    if room_id in user_data: del user_data[room_id]
    session['user_info'] = user_data
    return redirect(url_for('login_employee', room_id=room_id))


# ==========================================
# ③ 従業員の機能（シフト提出・確認）
# ==========================================
@app.route('/submit/<room_id>', methods=['GET', 'POST'])
def submit_shift(room_id):
    user_info = session.get('user_info', {}).get(room_id)
    if not user_info: return redirect(url_for('login_employee', room_id=room_id))
    
    room = rooms_db[room_id]
    emp_id = user_info['emp_id']
    if emp_id not in room['shifts']: room['shifts'][emp_id] = {}

    now = datetime.now()
    year = int(request.args.get('y', now.year))
    month = int(request.args.get('m', now.month))
    
    if request.method == 'POST':
        for key, value in request.form.items():
            if key.startswith('start_'):
                date_str = key.replace('start_', '')
                start_time = value
                end_time = request.form.get(f'end_{date_str}')
                # ★無害化処理（メモ欄）
                memo_text = html.escape(request.form.get(f'memo_{date_str}', ''))
                
                if start_time and end_time:
                    room['shifts'][emp_id][date_str] = {'start': start_time, 'end': end_time, 'memo': memo_text}
                elif date_str in room['shifts'][emp_id]:
                    del room['shifts'][emp_id][date_str]
        
        save_room(room_id, room)
        return f'<script>alert("{month}月分の希望シフトを提出・保存しました！"); location.href="/submit/{room_id}?y={year}&m={month}";</script>'

    (prev_year, prev_month), (next_year, next_month) = get_nav_months(year, month)
    month_calendar = calendar.monthcalendar(year, month)
    
    html_page = f'''
    <style>
        .calendar-table {{ width: 100%; max-width: 500px; border-collapse: separate; border-spacing: 5px; margin: 0 auto; }}
        .calendar-table th {{ background: #f4f6f9; padding: 10px 0; border-radius: 8px; font-weight: bold; }}
        .sunday {{ color: #d9534f; }}
        .saturday {{ color: #0275d8; }}
        .day-cell {{ padding: 15px 0; text-align: center; border-radius: 8px; background-color: #f9f9f9; cursor: pointer; border: 2px solid transparent; font-size: 16px; font-weight: bold; box-shadow: 0 2px 4px rgba(0,0,0,0.05); }}
        .submitted-day {{ background-color: #007bff !important; color: white; }}
        .editing-day {{ border: 2px solid #ffc107 !important; transform: scale(1.05); }}
        
        .time-row {{ display: none; flex-direction: column; background: #fff; padding: 15px; margin-bottom: 10px; border-radius: 8px; border-left: 5px solid #007bff; box-shadow: 0 2px 5px rgba(0,0,0,0.1); }}
        .time-controls {{ display: flex; justify-content: space-between; align-items: center; width: 100%; }}
        .time-controls select {{ padding: 8px; font-size: 16px; border-radius: 5px; border: 1px solid #ccc; }}
        .memo-btn {{ margin-left: 10px; padding: 6px 12px; font-size: 12px; font-weight: bold; border-radius: 4px; border: 1px solid #17a2b8; background: #fff; color: #17a2b8; cursor: pointer; }}
        .memo-container {{ margin-top: 10px; }}
        .memo-container input {{ width: 100%; padding: 8px; border: 1px solid #ccc; border-radius: 4px; box-sizing: border-box; }}
    </style>
    
    <div style="max-width: 500px; margin: 0 auto; font-family: sans-serif;">
        <h2 style="text-align: center;">📝 希望シフト提出</h2>
        <p style="text-align: center; font-size: 14px;">出勤したい日をタップして時間を設定してください。<br>（<span style="color: #007bff; font-weight: bold;">青色</span> は提出済みです）</p>
        
        <div style="display: flex; justify-content: space-between; align-items: center; margin: 20px 0;">
            <a href="?y={prev_year}&m={prev_month}" style="text-decoration: none; padding: 10px; background: #eee; border-radius: 5px; color: #333;">◀ 先月</a>
            <h3 style="margin: 0;">{year}年 {month}月</h3>
            <a href="?y={next_year}&m={next_month}" style="text-decoration: none; padding: 10px; background: #eee; border-radius: 5px; color: #333;">来月 ▶</a>
        </div>

        <table class="calendar-table">
            <tr><th class="sunday">日</th><th>月</th><th>火</th><th>水</th><th>木</th><th>金</th><th class="saturday">土</th></tr>
    '''
    
    forms_html = ""
    for week in month_calendar:
        html_page += '<tr>'
        for i, day in enumerate(week):
            day_class = "sunday" if i == 0 else ("saturday" if i == 6 else "")
            if day == 0:
                html_page += f'<td style="background-color: transparent;"></td>'
            else:
                date_str = f"{year}-{month:02d}-{day:02d}"
                saved_shift = room['shifts'][emp_id].get(date_str, {})
                start_val = saved_shift.get('start', '')
                end_val = saved_shift.get('end', '')
                memo_val = saved_shift.get('memo', '')
                
                submitted_class = "submitted-day" if start_val else ""
                html_page += f'<td id="cell_{date_str}" class="day-cell {day_class} {submitted_class}" onclick="toggleDate(\'{date_str}\')">{day}</td>'
                
                memo_display = "block" if memo_val else "none"
                memo_btn_text = "メモ編集" if memo_val else "メモ ＋"
                
                forms_html += f'''
                <div id="row_{date_str}" class="time-row">
                    <div class="time-controls">
                        <div style="font-weight: bold; font-size: 18px; width: 45px;">{day}日</div>
                        <div style="flex-grow: 1; display: flex; justify-content: space-around; align-items: center;">
                            <select name="start_{date_str}">{generate_full_time_options(start_val)}</select>
                            <span>〜</span>
                            <select name="end_{date_str}">{generate_full_time_options(end_val)}</select>
                        </div>
                        <button type="button" class="memo-btn" onclick="toggleMemo('{date_str}')">{memo_btn_text}</button>
                    </div>
                    <div id="memo_container_{date_str}" class="memo-container" style="display: {memo_display};">
                        <input type="text" name="memo_{date_str}" value="{memo_val}" placeholder="例：授業のため10分ほど遅れます">
                    </div>
                </div>
                '''
        html_page += '</tr>'
    
    html_page += '''
        </table>
        
        <form method="post" style="margin-top: 30px;">
            <div style="background: #f0f4f8; padding: 15px; border-radius: 8px;">
                <h4 style="margin-top: 0; color: #333;">⏱️ 時間の設定</h4>
                <p id="empty-message" style="color: #666; font-size: 14px; text-align: center;">カレンダーの日付をタップしてください</p>
                <div id="selected-dates-container">
    '''
    html_page += forms_html
    html_page += f'''
                </div>
            </div>
            
            <div style="margin-top: 20px; text-align: center;">
                <button type="submit" style="width: 100%; padding: 15px; font-size: 18px; background-color: #28a745; color: white; border: none; border-radius: 8px; cursor: pointer; font-weight: bold;">シフトを提出する</button>
            </div>
        </form>

        <div style="margin-top: 30px; margin-bottom: 50px; text-align: center;">
            <a href="/home/{room_id}" style="display: inline-block; padding: 12px 20px; background-color: #6c757d; color: white; text-decoration: none; border-radius: 8px; font-weight: bold; width: 100%; box-sizing: border-box;">🏠 ホーム画面へ戻る</a>
        </div>
    </div>

    <script>
        function toggleDate(dateStr) {{
            let row = document.getElementById('row_' + dateStr);
            let cell = document.getElementById('cell_' + dateStr);
            let emptyMsg = document.getElementById('empty-message');
            
            if (row.style.display === 'none' || row.style.display === '') {{
                row.style.display = 'flex';
                cell.classList.add('editing-day');
                emptyMsg.style.display = 'none';
            }} else {{
                row.style.display = 'none';
                cell.classList.remove('editing-day');
                let allRows = document.querySelectorAll('.time-row');
                let hasVisible = false;
                allRows.forEach(function(r) {{ if (r.style.display === 'flex') hasVisible = true; }});
                if (!hasVisible) emptyMsg.style.display = 'block';
            }}
        }}

        function toggleMemo(dateStr) {{
            let container = document.getElementById('memo_container_' + dateStr);
            if (container.style.display === 'none' || container.style.display === '') {{
                container.style.display = 'block';
                container.querySelector('input').focus();
            }} else {{
                container.style.display = 'none';
            }}
        }}
    </script>
    '''
    return html_page

@app.route('/view/<room_id>')
def view_shift(room_id):
    user_info_all = session.get('user_info', {})
    user_info = user_info_all.get(room_id)
    if not user_info: return redirect(url_for('login_employee', room_id=room_id))
    
    room = rooms_db[room_id]
    published_count = sum(1 for sched in room.get('schedules', {}).values() if sched.get('is_published'))
    user_info['seen_published_count'] = published_count
    session['user_info'] = user_info_all 
    
    emp_id = user_info['emp_id']
    employees = room.get('employees', {})
    
    now = datetime.now()
    year = int(request.args.get('y', now.year))
    month = int(request.args.get('m', now.month))
    (prev_year, prev_month), (next_year, next_month) = get_nav_months(year, month)
    month_calendar = calendar.monthcalendar(year, month)
    
    published_data = {}
    for d_str, sched in room.get('schedules', {}).items():
        if sched.get('is_published') and d_str.startswith(f"{year}-{month:02d}"):
            daily_data = []
            for e_id, shift in sched.get('data', {}).items():
                if not shift.get('excluded') and shift.get('start'):
                    daily_data.append({
                        'id': e_id,
                        'name': employees.get(e_id, '不明'),
                        'start': shift['start'],
                        'end': shift['end'],
                        'b_start': shift.get('b_start', ''),
                        'b_end': shift.get('b_end', ''),
                        'pos1': shift.get('pos1', '未定'),
                        'pos2': shift.get('pos2', '未定'),
                        'memo': room.get('shifts', {}).get(e_id, {}).get(d_str, {}).get('memo', '')
                    })
            published_data[d_str] = daily_data

    published_json = json.dumps(published_data)

    cal_html = f'''
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
        <a href="?y={prev_year}&m={prev_month}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">◀ 先月</a>
        <h3 style="margin: 0;">{year}年 {month}月</h3>
        <a href="?y={next_year}&m={next_month}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">来月 ▶</a>
    </div>
    <table class="calendar-table">
        <tr><th class="sunday">日</th><th>月</th><th>火</th><th>水</th><th>木</th><th>金</th><th class="saturday">土</th></tr>
    '''
    
    for week in month_calendar:
        cal_html += '<tr>'
        for i, day in enumerate(week):
            if day == 0:
                cal_html += '<td style="background: transparent;"></td>'
            else:
                d_str = f"{year}-{month:02d}-{day:02d}"
                day_class = "sunday" if i == 0 else ("saturday" if i == 6 else "")
                
                if d_str in published_data:
                    is_my_shift = any(shift['id'] == emp_id for shift in published_data[d_str])
                    my_mark = '<div style="font-size: 10px; color: white; background-color: #e83e8c; border-radius: 3px; padding: 1px 4px; display: inline-block; margin-top: 2px;">出勤</div>' if is_my_shift else '<div style="height: 16px; margin-top: 2px;"></div>'
                    
                    cal_html += f'<td id="cell_{d_str}" class="day-cell published-cell {day_class}" onclick="showTimeline(\'{d_str}\', {day})"><div style="font-size: 16px;">{day}</div>{my_mark}</td>'
                else:
                    cal_html += f'<td class="day-cell unpublished-cell {day_class}"><div style="font-size: 16px;">{day}</div><div style="height: 16px; margin-top: 2px;"></div></td>'
        cal_html += '</tr>'
    cal_html += '</table>'

    scale_labels = "".join([f'<span style="position: absolute; left: calc({(h - 9) / 14 * 100}% - 12px);">{h}:00</span>' for h in range(9, 24)])

    html_page = f'''
    <style>
        .container {{ max-width: 900px; margin: 0 auto; font-family: sans-serif; padding: 20px; }}
        .calendar-table {{ width: 100%; max-width: 500px; border-collapse: separate; border-spacing: 5px; margin: 0 auto 30px auto; }}
        .calendar-table th {{ background: #f4f6f9; padding: 10px 0; border-radius: 8px; font-weight: bold; font-size: 14px; }}
        .day-cell {{ padding: 8px 0; text-align: center; border-radius: 8px; font-weight: bold; transition: 0.2s; border: 2px solid transparent; }}
        .published-cell {{ background-color: #e6f4ff; border: 2px solid #bce0fd; cursor: pointer; color: #0056b3; }}
        .published-cell:hover {{ background-color: #d0eaff; transform: scale(1.05); }}
        .unpublished-cell {{ background-color: #f9f9f9; color: #aaa; cursor: default; }}
        .selected-day {{ border: 2px solid #007bff !important; background-color: #cce5ff !important; transform: scale(1.05); }}
        .sunday {{ color: #d9534f; }}
        .saturday {{ color: #0275d8; }}
        
        #shift-visualizer {{ max-width: 800px; margin: 30px auto; padding: 20px; background: #fff; border-radius: 12px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); display: none; }}
        .timeline-header {{ display: flex; align-items: center; margin-bottom: 15px; border-bottom: 2px solid #eee; padding-bottom: 10px; }}
        .chart-row {{ display: flex; align-items: center; margin-bottom: 12px; }}
        .emp-info {{ width: 150px; flex-shrink: 0; padding-right: 10px; }}
        .emp-name-box {{ font-weight: bold; font-size: 16px; color: #333; display: inline-block; }}
        .my-shift {{ color: #e83e8c !important; font-size: 18px; }} 
        .time-text {{ font-size: 11px; color: #555; display: block; font-weight: bold; }}
        .memo-text {{ font-size: 11px; color: #e83e8c; background: #fdf2f8; padding: 2px 4px; border-radius: 4px; display: inline-block; margin-top: 2px; }}
        
        .bar-container {{ flex-grow: 1; height: 30px; background-color: #fafafa; position: relative; border: 1px solid #ccc; background-image: linear-gradient(to right, #ddd 1px, transparent 1px); background-size: calc(100% / 14) 100%; border-radius: 4px; }}
        .shift-bar {{ position: absolute; height: 100%; display: flex; align-items: center; justify-content: center; font-size: 11px; color: white; font-weight: bold; border-left: 1px solid white; border-right: 1px solid white; box-sizing: border-box; overflow: hidden; white-space: nowrap; }}
        .bar-color-1 {{ background-color: #28a745; }}
        .bar-color-2 {{ background-color: #17a2b8; }}
        .time-scale-container {{ margin-left: 150px; position: relative; height: 20px; font-size: 10px; color: #888; margin-bottom: 20px; }}
    </style>

    <div class="container">
        <h2 style="text-align: center;">👀 確定シフト確認</h2>
        <p style="text-align: center; color: #555;">色が着いている日がシフト公開済みです。</p>
        
        {cal_html}

        <div id="shift-visualizer">
            <div class="timeline-header"><h3 id="selected-date-label" style="margin: 0;">日付を選択してください</h3></div>
            <div id="chart-area"></div>
            <div class="time-scale-container">{scale_labels}</div>
        </div>

        <div style="margin-top: 40px; text-align: center; border-top: 1px solid #ccc; padding-top: 20px;">
            <a href="/home/{room_id}" style="text-decoration: none; padding: 12px 20px; background-color: #6c757d; color: white; border-radius: 8px; font-weight: bold; display: inline-block;">🏠 ホーム画面へ戻る</a>
        </div>
    </div>

    <script>
        const publishedData = {published_json};
        const myEmpId = "{emp_id}";

        function timeToPercent(timeStr) {{
            if(!timeStr) return 0;
            const [h, m] = timeStr.split(':').map(Number);
            let mins = h * 60 + m;
            if(mins < 540) mins = 540;   
            if(mins > 1380) mins = 1380; 
            return ((mins - 540) / 840) * 100;
        }}

        function showTimeline(dateStr, dayNum) {{
            document.querySelectorAll('.day-cell').forEach(c => c.classList.remove('selected-day'));
            document.getElementById('cell_' + dateStr).classList.add('selected-day');
            document.getElementById('selected-date-label').innerText = "{month}月" + dayNum + "日のシフト";
            
            const container = document.getElementById('chart-area');
            container.innerHTML = '';
            const dailyShifts = publishedData[dateStr] || [];
            
            if (dailyShifts.length === 0) {{
                container.innerHTML = '<p style="text-align:center; color:#999; padding: 20px;">この日はお休み、または勤務者がいません。</p>';
            }} else {{
                dailyShifts.forEach(shift => {{
                    const isMe = (shift.id === myEmpId);
                    const nameClass = isMe ? "emp-name-box my-shift" : "emp-name-box";
                    const nameText = isMe ? shift.name + " (あなた)" : shift.name;

                    let rowHtml = `<div class="chart-row"><div class="emp-info"><span class="${{nameClass}}">${{nameText}}</span>`;
                    
                    let actText = `${{shift.start}}〜${{shift.end}}`;
                    if(shift.b_start && shift.b_end) actText += ` (休 ${{shift.b_start}}-${{shift.b_end}})`;
                    
                    rowHtml += `<span class="time-text">${{actText}}</span>`;
                    if (shift.memo) rowHtml += `<span class="memo-text">📝 ${{shift.memo}}</span>`;
                    rowHtml += `</div><div class="bar-container">`;

                    let startPct = timeToPercent(shift.start);
                    let endPct = timeToPercent(shift.end);
                    
                    if (shift.b_start && shift.b_end) {{
                        let bStartPct = timeToPercent(shift.b_start);
                        let bEndPct = timeToPercent(shift.b_end);
                        let w1 = bStartPct - startPct;
                        if(w1 > 0) rowHtml += `<div class="shift-bar bar-color-1" style="left: ${{startPct}}%; width: ${{w1}}%;">${{shift.pos1}}</div>`;
                        let w2 = endPct - bEndPct;
                        if(w2 > 0) rowHtml += `<div class="shift-bar bar-color-2" style="left: ${{bEndPct}}%; width: ${{w2}}%;">${{shift.pos2}}</div>`;
                    }} else {{
                        let w = endPct - startPct;
                        if(w > 0) rowHtml += `<div class="shift-bar bar-color-1" style="left: ${{startPct}}%; width: ${{w}}%;">${{shift.pos1}}</div>`;
                    }}
                    rowHtml += `</div></div>`;
                    container.innerHTML += rowHtml;
                }});
            }}
            document.getElementById('shift-visualizer').style.display = 'block';
            document.getElementById('shift-visualizer').scrollIntoView({{ behavior: 'smooth', block: 'nearest' }});
        }}
    </script>
    '''
    return html_page


# ==========================================
# ④ 管理者のログインとダッシュボード
# ==========================================
@app.route('/manage/<room_id>', methods=['GET', 'POST'])
def manage_index(room_id):
    room = rooms_db[room_id]
    
    if session.get('admin_auth', {}).get(room_id):
        return redirect(url_for('manage_dashboard', room_id=room_id))

    if request.method == 'POST':
        input_password = request.form.get('new_admin_pass') or request.form.get('admin_pass')
        
        # ★店長パスワードの暗号化対応
        if 'admin_password' not in room and input_password:
            room['admin_password'] = generate_password_hash(input_password)
            save_room(room_id, room)
            
            auth_data = session.get('admin_auth', {})
            auth_data[room_id] = True
            session['admin_auth'] = auth_data
            return redirect(url_for('manage_dashboard', room_id=room_id))
            
        elif verify_password(room.get('admin_password'), input_password):
            auth_data = session.get('admin_auth', {})
            auth_data[room_id] = True
            session['admin_auth'] = auth_data
            return redirect(url_for('manage_dashboard', room_id=room_id))
        else:
            return '<script>alert("パスワードが間違っています。"); history.back();</script>'

    if 'admin_password' not in room:
        return f'''
        <h1>👑 管理者セットアップ</h1>
        <form method="post" style="border: 2px solid #343a40; padding: 20px; border-radius: 8px; max-width: 400px;">
            <label><strong>新しく設定する店長パスワード:</strong></label><br>
            <input type="password" name="new_admin_pass" required style="width: 100%; padding: 8px; margin-top: 5px; margin-bottom: 15px;">
            <button type="submit" style="padding: 10px 20px; background-color: #343a40; color: white; border: none; border-radius: 5px; width: 100%;">設定して管理画面へ入る</button>
        </form>
        <br><a href="/login_employee/{room_id}">◀ 戻る</a>
        '''
    else:
        return f'''
        <h1>👑 管理者ログイン</h1>
        <form method="post" style="border: 2px solid #343a40; padding: 20px; border-radius: 8px; max-width: 400px;">
            <label><strong>管理者パスワード:</strong></label><br>
            <input type="password" name="admin_pass" required style="width: 100%; padding: 8px; margin-top: 5px; margin-bottom: 15px;">
            <button type="submit" style="padding: 10px 20px; background-color: #343a40; color: white; border: none; border-radius: 5px; width: 100%;">管理画面へ入る</button>
        </form>
        <br><a href="/login_employee/{room_id}">◀ 戻る</a>
        '''

@app.route('/manage/logout/<room_id>')
def manage_logout(room_id):
    auth_data = session.get('admin_auth', {})
    if room_id in auth_data:
        auth_data[room_id] = False
        session['admin_auth'] = auth_data
    return redirect(url_for('login_employee', room_id=room_id))

@app.route('/manage/dashboard/<room_id>')
def manage_dashboard(room_id):
    if not session.get('admin_auth', {}).get(room_id): return redirect(url_for('manage_index', room_id=room_id))
    
    return f'''
    <h1>👑 管理者ダッシュボード</h1>
    <p>店舗名: <strong>{rooms_db[room_id]['name']}</strong></p>
    
    <div style="display: flex; flex-direction: column; gap: 15px; max-width: 400px; margin-top: 20px;">
        <a href="/manage/employees/{room_id}"><button style="width: 100%; padding: 15px; font-size: 16px; background-color: #007bff; color: white; border: none; border-radius: 5px; cursor: pointer; text-align: left;">👥 1. 従業員の名簿登録・削除</button></a>
        <a href="/manage/edit_shift/{room_id}"><button style="width: 100%; padding: 15px; font-size: 16px; background-color: #17a2b8; color: white; border: none; border-radius: 5px; cursor: pointer; text-align: left;">📅 2. シフトの作成</button></a>
        <a href="/manage/send/{room_id}"><button style="width: 100%; padding: 15px; font-size: 16px; background-color: #28a745; color: white; border: none; border-radius: 5px; cursor: pointer; text-align: left;">📩 3. シフトの送信</button></a>
        <!-- ★追加：管理者パスワード変更ボタン -->
        <a href="/manage/change_password/{room_id}"><button style="width: 100%; padding: 15px; font-size: 16px; background-color: #6c757d; color: white; border: none; border-radius: 5px; cursor: pointer; text-align: left;">🔐 4. 管理者パスワードの変更</button></a>
    </div>
    
    <hr style="max-width: 400px; margin-left: 0; margin-top: 30px; margin-bottom: 30px;">
    
    <div style="display: flex; justify-content: space-between; max-width: 400px; align-items: center; flex-wrap: wrap; gap: 10px;">
        <a href="/manage/logout/{room_id}"><button style="padding: 10px 20px; background-color: #6c757d; color: white; border: none; border-radius: 5px; cursor: pointer;">🚪 管理者ログアウト</button></a>
        
        <form method="post" action="/manage/delete_room/{room_id}" onsubmit="return confirm('【⚠️警告】本当にこのルームを削除しますか？\\n\\n登録された従業員データ、過去のシフトなど、すべてのデータが完全に消去され、二度と復元できなくなります。');" style="margin: 0;">
            <button type="submit" style="padding: 10px 20px; background-color: #dc3545; color: white; border: none; border-radius: 5px; cursor: pointer; font-weight: bold;">🗑️ ルームを完全に削除</button>
        </form>
    </div>
    '''

# ★追加：実際にデータをすべて消し去るための処理
@app.route('/manage/delete_room/<room_id>', methods=['POST'])
def delete_room(room_id):
    # 管理者以外が勝手にURLを叩いて消せないようにブロック
    if not session.get('admin_auth', {}).get(room_id): 
        return redirect(url_for('index'))
    
    # 1. プログラムのメモリ上からルームデータを削除
    if room_id in rooms_db:
        del rooms_db[room_id]
    
    # 2. SQLiteデータベース（ファイル）から完全に削除
    delete_room_from_db(room_id)
    
    # 3. ブラウザに記憶されているログイン情報（セッション）のお掃除
    auth_data = session.get('admin_auth', {})
    if room_id in auth_data: del auth_data[room_id]
    session['admin_auth'] = auth_data
    
    user_data = session.get('user_info', {})
    if room_id in user_data: del user_data[room_id]
    session['user_info'] = user_data
    
    history = session.get('history', [])
    if room_id in history: history.remove(room_id)
    session['history'] = history
    
    # 全て完了したらアラートを出して最初のページ（トップ画面）へ飛ばす
    return f'<script>alert("ルームとすべてのデータを完全に削除しました。ご利用ありがとうございました！"); location.href="/";</script>'

# ==========================================
# 🔐 従業員のパスワード変更
# ==========================================
@app.route('/change_password/<room_id>', methods=['GET', 'POST'])
def change_password(room_id):
    user_info = session.get('user_info', {}).get(room_id)
    if not user_info: return redirect(url_for('login_employee', room_id=room_id))
    
    room = rooms_db[room_id]
    emp_id = user_info['emp_id']
    name = user_info['name']

    if request.method == 'POST':
        old_pass = request.form.get('old_pass')
        new_pass = request.form.get('new_pass')
        
        # 現在のパスワードが合っているか確認
        if verify_password(room.get('emp_passwords', {}).get(emp_id), old_pass):
            # 新しいパスワードを暗号化して保存
            room['emp_passwords'][emp_id] = generate_password_hash(new_pass)
            save_room(room_id, room)
            return f'<script>alert("パスワードを新しく変更しました！"); location.href="/home/{room_id}";</script>'
        else:
            return f'<script>alert("現在のパスワードが間違っています。"); history.back();</script>'

    return f'''
    <h1>🔐 パスワードの変更</h1>
    <p><strong>{name}</strong> さんのログインパスワードを変更します。</p>
    <form method="post" style="border: 2px solid #6c757d; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f8f9fa;">
        <p><label><strong>現在のパスワード:</strong></label><br>
        <input type="password" name="old_pass" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>新しいパスワード:</strong></label><br>
        <input type="password" name="new_pass" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #6c757d; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">パスワードを変更する</button>
    </form>
    <br><a href="/home/{room_id}">◀ ホームに戻る</a>
    '''


# ==========================================
# 🔐 管理者（店長）のパスワード変更
# ==========================================
@app.route('/manage/change_password/<room_id>', methods=['GET', 'POST'])
def manage_change_password(room_id):
    if not session.get('admin_auth', {}).get(room_id): return redirect(url_for('manage_index', room_id=room_id))
    room = rooms_db[room_id]

    if request.method == 'POST':
        old_pass = request.form.get('old_pass')
        new_pass = request.form.get('new_pass')
        
        # 現在の管理者パスワードが合っているか確認
        if verify_password(room.get('admin_password'), old_pass):
            room['admin_password'] = generate_password_hash(new_pass)
            save_room(room_id, room)
            return f'<script>alert("管理者パスワードを変更しました！"); location.href="/manage/dashboard/{room_id}";</script>'
        else:
            return f'<script>alert("現在のパスワードが間違っています。"); history.back();</script>'

    return f'''
    <h1>👑 管理者パスワードの変更</h1>
    <p>店舗名: <strong>{room['name']}</strong></p>
    <form method="post" style="border: 2px solid #343a40; padding: 20px; border-radius: 8px; max-width: 400px; background-color: #f8f9fa;">
        <p><label><strong>現在のパスワード:</strong></label><br>
        <input type="password" name="old_pass" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>新しいパスワード:</strong></label><br>
        <input type="password" name="new_pass" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #343a40; color: white; border: none; border-radius: 5px; cursor: pointer; width: 100%;">管理者パスワードを変更する</button>
    </form>
    <br><a href="/manage/dashboard/{room_id}">◀ ダッシュボードに戻る</a>
    '''

# ==========================================
# ⑤ 管理者の各機能（従業員・シフト作成・送信）
# ==========================================
@app.route('/manage/employees/<room_id>', methods=['GET', 'POST'])
def manage_employees(room_id):
    room = rooms_db[room_id]
    if not session.get('admin_auth', {}).get(room_id): return redirect(url_for('manage_index', room_id=room_id))

    if request.method == 'POST':
        action = request.form.get('action')
        emp_id = html.escape(request.form.get('emp_id', ''))
        name = html.escape(request.form.get('name', '')) # ★無害化処理
        
        if action == 'save': 
            room['employees'][emp_id] = name
        elif action == 'delete': 
            room['employees'].pop(emp_id, None)
            # 個人パスワードもリセット
            if 'emp_passwords' in room:
                room['emp_passwords'].pop(emp_id, None)
            
        save_room(room_id, room)
        return redirect(url_for('manage_employees', room_id=room_id))
    
    list_html = ""
    if room['employees']:
        for eid, ename in room['employees'].items():
            list_html += f'''
            <li style="background-color: #fff; padding: 10px; margin-bottom: 8px; border-radius: 4px; border: 1px solid #ccc; display: flex; justify-content: space-between; align-items: center;">
                <span>コード: <strong>{eid}</strong> / 名前: <strong>{ename}</strong></span>
                <form method="post" style="margin: 0;">
                    <input type="hidden" name="action" value="delete">
                    <input type="hidden" name="emp_id" value="{eid}">
                    <button type="submit" style="background-color: #dc3545; color: white; border: none; padding: 5px 10px; border-radius: 4px;">削除</button>
                </form>
            </li>
            '''
    else:
        list_html = "<p style='color: #666;'>※まだ誰も登録されていません。</p>"

    return f'''
    <h1>👥 従業員の名簿登録</h1>
    <form method="post" style="border: 2px solid #007bff; padding: 20px; border-radius: 8px; max-width: 500px; background-color: #f0f8ff; margin-bottom: 30px;">
        <input type="hidden" name="action" value="save">
        <p><label><strong>従業員コード:</strong></label><br>
        <input type="text" name="emp_id" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <p><label><strong>お名前:</strong></label><br>
        <input type="text" name="name" required style="width: 100%; padding: 8px; margin-top: 5px;"></p>
        <button type="submit" style="padding: 10px 20px; background-color: #007bff; color: white; border: none; border-radius: 5px; width: 100%;">登録・更新する</button>
    </form>
    <h3>📋 現在の登録済み一覧</h3>
    <ul style="list-style-type: none; padding-left: 0; max-width: 500px;">{list_html}</ul>
    <br><a href="/manage/dashboard/{room_id}">◀ ダッシュボードに戻る</a>
    '''

@app.route('/manage/edit_shift/<room_id>', methods=['GET', 'POST'])
def edit_shift(room_id):
    if not session.get('admin_auth', {}).get(room_id): return redirect(url_for('manage_index', room_id=room_id))
    room = rooms_db[room_id]
    
    if 'schedules' not in room: room['schedules'] = {}
    if 'positions' not in room: room['positions'] = ['未定', 'キッチン', 'ベーカリー', 'フロア']
    
    target_date = request.args.get('d', datetime.now().strftime('%Y-%m-%d'))
    try:
        t_dt = datetime.strptime(target_date, '%Y-%m-%d')
        year, month = t_dt.year, t_dt.month
    except:
        year, month = datetime.now().year, datetime.now().month
        target_date = datetime.now().strftime('%Y-%m-%d')
    
    if request.method == 'POST':
        action = request.form.get('action', 'save_schedule')
        
        if action == 'save_schedule':
            status = request.form.get('status') 
            schedule_data = json.loads(request.form.get('schedule_data', '{}'))
            room['schedules'][target_date] = {'status': status, 'data': schedule_data}
            save_room(room_id, room)
            return f'<script>alert("保存しました！"); location.href="/manage/edit_shift/{room_id}?d={target_date}";</script>'
            
        elif action == 'add_pos':
            new_pos = html.escape(request.form.get('new_pos', '')) # ★無害化処理
            if new_pos and new_pos not in room['positions']:
                room['positions'].append(new_pos)
            save_room(room_id, room)
            return redirect(url_for('edit_shift', room_id=room_id, d=target_date))
            
        elif action == 'del_pos':
            del_pos = request.form.get('del_pos')
            if del_pos in room['positions'] and len(room['positions']) > 1:
                room['positions'].remove(del_pos)
            save_room(room_id, room)
            return redirect(url_for('edit_shift', room_id=room_id, d=target_date))

    prev_month_date = f"{year if month > 1 else year - 1}-{month - 1 if month > 1 else 12:02d}-01"
    next_month_date = f"{year if month < 12 else year + 1}-{month + 1 if month < 12 else 1:02d}-01"
    
    month_calendar = calendar.monthcalendar(year, month)
    cal_html = f'''
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px;">
        <a href="?d={prev_month_date}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">◀ 先月</a>
        <h3 style="margin: 0;">{year}年 {month}月</h3>
        <a href="?d={next_month_date}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">来月 ▶</a>
    </div>
    <table class="calendar-table">
        <tr><th class="sunday">日</th><th>月</th><th>火</th><th>水</th><th>木</th><th>金</th><th class="saturday">土</th></tr>
    '''
    
    for week in month_calendar:
        cal_html += '<tr>'
        for i, day in enumerate(week):
            if day == 0:
                cal_html += '<td style="background: transparent;"></td>'
            else:
                d_str = f"{year}-{month:02d}-{day:02d}"
                day_class = "sunday" if i == 0 else ("saturday" if i == 6 else "")
                sel_class = "selected-day" if d_str == target_date else ""
                
                sched = room['schedules'].get(d_str, {})
                status = sched.get('status', 'draft')
                mark = '<span class="status-mark" style="color: #28a745;">確</span>' if status == 'confirmed' else '<span class="status-mark" style="color: #dc3545;">未</span>'
                cal_html += f'<td class="day-cell {day_class} {sel_class}" onclick="location.href=\'?d={d_str}\'">{day}<br>{mark}</td>'
        cal_html += '</tr>'
    cal_html += '</table>'

    employees = room.get('employees', {})
    desired = {}
    for eid, shifts in room.get('shifts', {}).items():
        if target_date in shifts:
            desired[eid] = shifts[target_date]
            
    saved_schedule = room['schedules'].get(target_date, {})
    current_status = saved_schedule.get('status', 'draft')
    actual_data = saved_schedule.get('data', {})
    
    if not actual_data:
        for eid, d_info in desired.items():
            actual_data[eid] = {
                'start': d_info['start'], 'end': d_info['end'],
                'b_start': '', 'b_end': '', 'pos1': '未定', 'pos2': '未定', 'excluded': False
            }

    pos_list_html = ""
    for p in room['positions']:
        pos_list_html += f'''
        <li style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; padding: 8px; background: #f8f9fa; border-radius: 4px; border: 1px solid #ddd;">
            <span style="font-weight: bold;">{p}</span>
            <form method="post" style="margin: 0;">
                <input type="hidden" name="action" value="del_pos">
                <input type="hidden" name="del_pos" value="{p}">
                <button type="submit" style="background: #dc3545; color: white; border: none; border-radius: 4px; cursor: pointer; padding: 4px 8px; font-size: 12px;">削除</button>
            </form>
        </li>
        '''

    emp_json = json.dumps(employees)
    desired_json = json.dumps(desired)
    actual_json = json.dumps(actual_data)
    pos_json = json.dumps(room['positions']) 

    scale_labels = "".join([f'<span style="position: absolute; left: calc({(h - 9) / 14 * 100}% - 12px);">{h}:00</span>' for h in range(9, 24)])

    html_page = f'''
    <style>
        .container {{ max-width: 900px; margin: 0 auto; font-family: sans-serif; padding: 20px; }}
        .calendar-table {{ width: 100%; max-width: 500px; border-collapse: separate; border-spacing: 5px; margin: 0 auto 30px auto; }}
        .calendar-table th {{ background: #f4f6f9; padding: 10px 0; border-radius: 8px; font-weight: bold; font-size: 14px; }}
        .day-cell {{ padding: 5px 0; text-align: center; border-radius: 8px; background-color: #f9f9f9; cursor: pointer; border: 2px solid transparent; font-size: 16px; font-weight: bold; box-shadow: 0 2px 4px rgba(0,0,0,0.05); transition: 0.2s; }}
        .day-cell:hover {{ background-color: #e9ecef; }}
        .selected-day {{ border: 2px solid #007bff !important; background-color: #e6f4ff !important; transform: scale(1.05); }}
        .sunday {{ color: #d9534f; }}
        .saturday {{ color: #0275d8; }}
        .status-mark {{ font-size: 12px; border-radius: 3px; font-weight: bold; }}
        
        .editor-header {{ background: #007bff; color: white; padding: 10px 15px; border-radius: 8px 8px 0 0; font-size: 18px; font-weight: bold; margin-bottom: 20px; text-align: center; }}
        .chart-row {{ display: flex; align-items: center; margin-bottom: 12px; transition: 0.3s; }}
        .emp-info {{ width: 180px; flex-shrink: 0; padding-right: 10px; cursor: pointer; }}
        .emp-name-box {{ font-weight: bold; font-size: 16px; color: #007bff; display: inline-block; }}
        .btn-exclude {{ border: none; background: #dc3545; color: white; border-radius: 50%; width: 20px; height: 20px; cursor: pointer; font-weight: bold; line-height: 18px; text-align: center; display: inline-block; margin-left: 5px; }}
        .btn-include {{ border: none; background: #28a745; color: white; border-radius: 50%; width: 20px; height: 20px; cursor: pointer; font-weight: bold; line-height: 18px; text-align: center; display: inline-block; margin-left: 5px; }}
        .time-text {{ font-size: 11px; color: #555; display: block; }}
        .memo-text {{ font-size: 11px; color: #e83e8c; background: #fdf2f8; padding: 2px 4px; border-radius: 4px; display: inline-block; margin-top: 2px; }}
        
        .bar-container {{ flex-grow: 1; height: 30px; background-color: #fafafa; position: relative; border: 1px solid #ccc; background-image: linear-gradient(to right, #ddd 1px, transparent 1px); background-size: calc(100% / 14) 100%; border-radius: 4px; transition: 0.3s; }}
        .shift-bar {{ position: absolute; height: 100%; display: flex; align-items: center; justify-content: center; font-size: 11px; color: white; font-weight: bold; border-left: 1px solid white; border-right: 1px solid white; box-sizing: border-box; overflow: hidden; white-space: nowrap; }}
        .bar-color-1 {{ background-color: #28a745; }}
        .bar-color-2 {{ background-color: #17a2b8; }}
        
        .excluded-row .emp-name-box {{ color: #999; text-decoration: line-through; }}
        .excluded-row .time-text {{ color: #999; }}
        .excluded-row .shift-bar {{ background-color: #ccc; }}
        .excluded-row .bar-container {{ background-color: #f0f0f0; border: 1px dashed #ccc; }}
        .time-scale-container {{ margin-left: 180px; position: relative; height: 20px; font-size: 10px; color: #888; margin-bottom: 20px; }}
        
        .modal {{ display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); z-index: 1000; justify-content: center; align-items: center; }}
        .modal-content {{ background: #fff; padding: 20px; border-radius: 8px; width: 90%; max-width: 400px; }}
        .modal select {{ padding: 8px; width: 100%; margin-bottom: 10px; border-radius: 4px; border: 1px solid #ccc; }}
        .save-area {{ background: #f1f8ff; padding: 15px; border-radius: 8px; margin-top: 30px; display: flex; justify-content: space-between; align-items: center; border: 2px solid #007bff; flex-wrap: wrap; gap: 10px; }}
    </style>

    <div class="container">
        <h2 style="text-align: center;">🛠️ シフト作成・編集</h2>
        {cal_html}
        <div class="editor-header">📅 {target_date} のシフト編集</div>
        <div id="chart-area"></div>
        <div class="time-scale-container">{scale_labels}</div>
        
        <div style="display: flex; gap: 10px; margin-bottom: 20px; flex-wrap: wrap;">
            <button onclick="openAddModal()" style="padding: 10px 20px; background: #6c757d; color: white; border: none; border-radius: 5px; cursor: pointer; font-weight: bold;">＋ シフト未提出者を追加</button>
            <button onclick="document.getElementById('pos-modal').style.display='flex';" style="padding: 10px 20px; background: #17a2b8; color: white; border: none; border-radius: 5px; cursor: pointer; font-weight: bold;">⚙️ ポジションを管理する</button>
        </div>

        <form method="post" id="save-form">
            <input type="hidden" name="action" value="save_schedule">
            <input type="hidden" name="schedule_data" id="schedule_data">
            <div class="save-area">
                <div>
                    <label style="font-weight: bold; cursor: pointer; margin-right: 15px;">
                        <input type="radio" name="status" value="draft" {'checked' if current_status == 'draft' else ''}> 🚧 未完成（一時保存）
                    </label>
                    <label style="font-weight: bold; cursor: pointer; color: #28a745;">
                        <input type="radio" name="status" value="confirmed" {'checked' if current_status == 'confirmed' else ''}> ✅ 確定（送信待ちへ）
                    </label>
                </div>
                <button type="button" onclick="submitForm()" style="padding: 12px 25px; background: #007bff; color: white; border: none; border-radius: 8px; cursor: pointer; font-size: 16px; font-weight: bold;">編集を保存</button>
            </div>
        </form>

        <div style="margin-top: 40px; text-align: center; border-top: 1px solid #ccc; padding-top: 20px;">
            <a href="/manage/dashboard/{room_id}" style="text-decoration: none; color: #343a40; font-weight: bold;">◀ ダッシュボードに戻る</a>
        </div>
    </div>

    <!-- 編集用モーダル -->
    <div id="edit-modal" class="modal">
        <div class="modal-content">
            <h3 id="modal-name">名前</h3>
            <input type="hidden" id="modal-eid">
            <label>勤務時間</label>
            <div style="display: flex; gap: 10px;">
                <select id="modal-start"></select> <span style="line-height: 35px;">〜</span> <select id="modal-end"></select>
            </div>
            <label style="margin-top: 10px; display: block; color: #e83e8c;">休憩時間（なしの場合は空白）</label>
            <div style="display: flex; gap: 10px;">
                <select id="modal-b-start"></select> <span style="line-height: 35px;">〜</span> <select id="modal-b-end"></select>
            </div>
            <hr style="margin: 15px 0;">
            <label>ポジション（休憩前 / 休憩なし）</label>
            <select id="modal-pos1"></select>
            <label id="pos2-label" style="display: none;">ポジション（休憩後）</label>
            <select id="modal-pos2" style="display: none;"></select>
            
            <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px;">
                <button onclick="closeModal('edit-modal')" style="padding: 8px 15px; border: none; border-radius: 4px; cursor: pointer;">キャンセル</button>
                <button onclick="saveModal()" style="padding: 8px 15px; background: #28a745; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold;">決定</button>
            </div>
        </div>
    </div>

    <div id="add-modal" class="modal">
        <div class="modal-content">
            <h3>未提出者の追加</h3>
            <select id="add-emp-select"></select>
            <div style="display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px;">
                <button onclick="closeModal('add-modal')" style="padding: 8px 15px; border: none; border-radius: 4px; cursor: pointer;">キャンセル</button>
                <button onclick="addEmployee()" style="padding: 8px 15px; background: #007bff; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold;">追加</button>
            </div>
        </div>
    </div>

    <!-- ポジション管理モーダル -->
    <div id="pos-modal" class="modal">
        <div class="modal-content">
            <h3>⚙️ ポジションの管理</h3>
            <ul style="list-style: none; padding: 0; max-height: 200px; overflow-y: auto;">
                {pos_list_html}
            </ul>
            <form method="post" style="margin-top: 15px; display: flex; gap: 10px;">
                <input type="hidden" name="action" value="add_pos">
                <input type="text" name="new_pos" required placeholder="新しいポジション" style="flex-grow: 1; padding: 8px; border: 1px solid #ccc; border-radius: 4px;">
                <button type="submit" style="padding: 8px 15px; background: #28a745; color: white; border: none; border-radius: 4px; cursor: pointer; font-weight: bold;">追加</button>
            </form>
            <div style="display: flex; justify-content: flex-end; margin-top: 20px;">
                <button onclick="closeModal('pos-modal')" style="padding: 8px 20px; border: none; border-radius: 4px; cursor: pointer; background: #6c757d; color: white;">閉じる</button>
            </div>
        </div>
    </div>

    <script>
        const employees = {emp_json};
        const desired = {desired_json};
        const positions = {pos_json};
        let actual = {actual_json};

        function timeOptions() {{
            let opts = '<option value="">--:--</option>';
            for(let h=9; h<=23; h++) {{
                for(let m of ['00', '30']) {{
                    if(h==23 && m=='30') continue;
                    opts += `<option value="${{String(h).padStart(2,'0')}}:${{m}}">${{h}}:${{m}}</option>`;
                }}
            }}
            return opts;
        }}

        function timeToPercent(timeStr) {{
            if(!timeStr) return 0;
            const [h, m] = timeStr.split(':').map(Number);
            let mins = h * 60 + m;
            if(mins < 540) mins = 540;   
            if(mins > 1380) mins = 1380; 
            return ((mins - 540) / 840) * 100;
        }}

        function render() {{
            const container = document.getElementById('chart-area');
            container.innerHTML = '';
            
            let active = [], excluded = [];
            for (let eid in actual) {{
                if (actual[eid].excluded) excluded.push(eid);
                else active.push(eid);
            }}
            active.sort(); excluded.sort();
            const displayOrder = active.concat(excluded);

            displayOrder.forEach(eid => {{
                const name = employees[eid];
                const act = actual[eid];
                const des = desired[eid];
                const isEx = act.excluded;

                let buttonHtml = !isEx 
                    ? `<button class="btn-exclude" onclick="excludeEmp('${{eid}}')" title="外す">-</button>`
                    : `<button class="btn-include" onclick="includeEmp('${{eid}}')" title="戻す">+</button>`;

                let rowHtml = `<div class="chart-row ${{isEx ? 'excluded-row' : ''}}">
                    <div class="emp-info">
                        <div><span class="emp-name-box" onclick="openEditModal('${{eid}}')">${{name}}</span>${{buttonHtml}}</div>`;
                
                let desText = des ? `${{des.start}}〜${{des.end}}` : '未提出';
                let actText = `${{act.start}}〜${{act.end}}`;
                if(act.b_start && act.b_end) actText += ` (休 ${{act.b_start}}-${{act.b_end}})`;
                if(!act.start) actText = '設定なし';
                if(isEx) actText = 'シフトカット';
                
                rowHtml += `<span class="time-text">希: ${{desText}}</span>`;
                rowHtml += `<span class="time-text" style="color:${{isEx ? '#999' : '#28a745'}}; font-weight:bold;">確: ${{actText}}</span>`;
                if (des && des.memo) rowHtml += `<span class="memo-text">📝 ${{des.memo}}</span>`;
                rowHtml += `</div><div class="bar-container">`;

                if (act.start && act.end) {{
                    let startPct = timeToPercent(act.start);
                    let endPct = timeToPercent(act.end);
                    if (act.b_start && act.b_end) {{
                        let bStartPct = timeToPercent(act.b_start);
                        let bEndPct = timeToPercent(act.b_end);
                        let w1 = bStartPct - startPct;
                        if(w1 > 0) rowHtml += `<div class="shift-bar bar-color-1" style="left: ${{startPct}}%; width: ${{w1}}%;">${{act.pos1}}</div>`;
                        let w2 = endPct - bEndPct;
                        if(w2 > 0) rowHtml += `<div class="shift-bar bar-color-2" style="left: ${{bEndPct}}%; width: ${{w2}}%;">${{act.pos2}}</div>`;
                    }} else {{
                        let w = endPct - startPct;
                        if(w > 0) rowHtml += `<div class="shift-bar bar-color-1" style="left: ${{startPct}}%; width: ${{w}}%;">${{act.pos1}}</div>`;
                    }}
                }}
                rowHtml += `</div></div>`;
                container.innerHTML += rowHtml;
            }});
        }}

        function excludeEmp(eid) {{ actual[eid].excluded = true; render(); }}
        function includeEmp(eid) {{ actual[eid].excluded = false; render(); }}

        function openEditModal(eid) {{
            document.getElementById('modal-name').innerText = employees[eid] + " の編集";
            document.getElementById('modal-eid').value = eid;
            const act = actual[eid];
            document.getElementById('modal-start').value = act.start;
            document.getElementById('modal-end').value = act.end;
            document.getElementById('modal-b-start').value = act.b_start;
            document.getElementById('modal-b-end').value = act.b_end;
            
            let buildOptions = function(selectedVal) {{
                let opts = ''; let found = false;
                positions.forEach(p => {{ opts += `<option value="${{p}}">${{p}}</option>`; if(p === selectedVal) found = true; }});
                if(selectedVal && !found) opts += `<option value="${{selectedVal}}">${{selectedVal}}</option>`;
                return opts;
            }};
            document.getElementById('modal-pos1').innerHTML = buildOptions(act.pos1);
            document.getElementById('modal-pos1').value = act.pos1;
            document.getElementById('modal-pos2').innerHTML = buildOptions(act.pos2);
            document.getElementById('modal-pos2').value = act.pos2;
            
            checkBreak();
            document.getElementById('edit-modal').style.display = 'flex';
        }}

        function saveModal() {{
            const eid = document.getElementById('modal-eid').value;
            actual[eid].start = document.getElementById('modal-start').value;
            actual[eid].end = document.getElementById('modal-end').value;
            actual[eid].b_start = document.getElementById('modal-b-start').value;
            actual[eid].b_end = document.getElementById('modal-b-end').value;
            actual[eid].pos1 = document.getElementById('modal-pos1').value;
            actual[eid].pos2 = document.getElementById('modal-pos2').value;
            closeModal('edit-modal');
            render();
        }}

        function openAddModal() {{
            const select = document.getElementById('add-emp-select');
            select.innerHTML = '<option value="">-- 名前を選択 --</option>';
            let hasOptions = false;
            for (let eid in employees) {{
                if (!actual[eid]) {{ select.innerHTML += `<option value="${{eid}}">${{employees[eid]}}</option>`; hasOptions = true; }}
            }}
            if(!hasOptions) alert("追加できる未提出者がいません。");
            else document.getElementById('add-modal').style.display = 'flex';
        }}

        function addEmployee() {{
            const eid = document.getElementById('add-emp-select').value;
            if (eid) {{
                actual[eid] = {{ start:'', end:'', b_start:'', b_end:'', pos1:'未定', pos2:'未定', excluded:false }};
                closeModal('add-modal');
                render();
            }}
        }}

        function closeModal(id) {{ document.getElementById(id).style.display = 'none'; }}
        
        function checkBreak() {{
            const bs = document.getElementById('modal-b-start').value;
            const be = document.getElementById('modal-b-end').value;
            const show = (bs && be);
            document.getElementById('pos2-label').style.display = show ? 'block' : 'none';
            document.getElementById('modal-pos2').style.display = show ? 'block' : 'none';
        }}

        document.querySelectorAll('select[id^="modal-start"], select[id^="modal-end"], select[id^="modal-b-"]').forEach(s => {{ s.innerHTML = timeOptions(); }});
        document.getElementById('modal-b-start').addEventListener('change', checkBreak);
        document.getElementById('modal-b-end').addEventListener('change', checkBreak);

        function submitForm() {{
            document.getElementById('schedule_data').value = JSON.stringify(actual);
            document.getElementById('save-form').submit();
        }}
        render();
    </script>
    '''
    return html_page

@app.route('/manage/send/<room_id>', methods=['GET', 'POST'])
def send_shift(room_id):
    if not session.get('admin_auth', {}).get(room_id): return redirect(url_for('manage_index', room_id=room_id))
    room = rooms_db[room_id]
    
    if 'schedules' not in room: room['schedules'] = {}
    
    now = datetime.now()
    year = int(request.args.get('y', now.year))
    month = int(request.args.get('m', now.month))
    
    if request.method == 'POST':
        selected_dates_str = request.form.get('selected_dates', '')
        if selected_dates_str:
            selected_dates = selected_dates_str.split(',')
            for d_str in selected_dates:
                if d_str in room['schedules']:
                    room['schedules'][d_str]['is_published'] = True
            
            save_room(room_id, room)
            return f'<script>alert("{len(selected_dates)}日分のシフトを従業員に送信しました！"); location.href="/manage/send/{room_id}?y={year}&m={month}";</script>'
        else:
            return f'<script>alert("送信する日付が選択されていません。"); history.back();</script>'

    (prev_year, prev_month), (next_year, next_month) = get_nav_months(year, month)
    month_calendar = calendar.monthcalendar(year, month)
    
    cal_html = f'''
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
        <a href="?y={prev_year}&m={prev_month}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">◀ 先月</a>
        <h3 style="margin: 0;">{year}年 {month}月</h3>
        <a href="?y={next_year}&m={next_month}" style="padding: 8px 15px; background: #eee; text-decoration: none; border-radius: 5px; color: #333; font-weight: bold;">来月 ▶</a>
    </div>
    <table class="calendar-table">
        <tr><th class="sunday">日</th><th>月</th><th>火</th><th>水</th><th>木</th><th>金</th><th class="saturday">土</th></tr>
    '''
    
    for week in month_calendar:
        cal_html += '<tr>'
        for i, day in enumerate(week):
            if day == 0:
                cal_html += '<td style="background: transparent;"></td>'
            else:
                d_str = f"{year}-{month:02d}-{day:02d}"
                day_class = "sunday" if i == 0 else ("saturday" if i == 6 else "")
                sched = room['schedules'].get(d_str)
                
                if sched:
                    status = sched.get('status', 'draft')
                    is_pub = sched.get('is_published', False)
                    status_color = "#28a745" if status == "confirmed" else "#dc3545"
                    status_text = "確" if status == "confirmed" else "未"
                    pub_badge = '<div class="pub-badge">送信済</div>' if is_pub else ''
                    
                    cal_html += f'''
                    <td id="cell_{d_str}" class="day-cell selectable-cell {day_class}" onclick="toggleSelect('{d_str}')">
                        <div style="font-size: 18px;">{day}</div>
                        <div style="font-size: 12px; color: {status_color}; font-weight: bold; margin-top: 2px;">{status_text}</div>
                        {pub_badge}
                    </td>
                    '''
                else:
                    cal_html += f'''
                    <td class="day-cell disabled-cell {day_class}">
                        <div style="font-size: 18px;">{day}</div>
                        <div style="font-size: 10px; color: #aaa; margin-top: 2px;">データなし</div>
                    </td>
                    '''
        cal_html += '</tr>'
    cal_html += '</table>'

    html_page = f'''
    <style>
        .container {{ max-width: 800px; margin: 0 auto; font-family: sans-serif; padding: 20px; }}
        .calendar-table {{ width: 100%; border-collapse: separate; border-spacing: 5px; margin: 0 auto 30px auto; }}
        .calendar-table th {{ background: #f4f6f9; padding: 10px 0; border-radius: 8px; font-weight: bold; font-size: 14px; }}
        .day-cell {{ height: 70px; text-align: center; border-radius: 8px; font-weight: bold; position: relative; box-sizing: border-box; transition: 0.2s; }}
        .selectable-cell {{ background-color: #f9f9f9; cursor: pointer; border: 2px solid #ddd; box-shadow: 0 2px 4px rgba(0,0,0,0.05); }}
        .selectable-cell:hover {{ background-color: #e9ecef; border-color: #bbb; }}
        .selected-for-send {{ border: 3px solid #fd7e14 !important; background-color: #fff3cd !important; transform: scale(1.05); }}
        .disabled-cell {{ background-color: #f1f1f1; color: #999; border: 2px dashed #eee; cursor: not-allowed; }}
        .sunday {{ color: #d9534f; }}
        .saturday {{ color: #0275d8; }}
        .pub-badge {{ position: absolute; top: -5px; right: -5px; background: #007bff; color: white; font-size: 10px; padding: 2px 4px; border-radius: 4px; box-shadow: 0 1px 3px rgba(0,0,0,0.2); }}
        .action-area {{ background: #fff8e1; padding: 20px; border-radius: 8px; border: 2px solid #ffc107; text-align: center; margin-top: 20px; }}
    </style>

    <div class="container">
        <h2 style="text-align: center;">📩 シフトの送信（公開）</h2>
        {cal_html}
        <form method="post" id="send-form" class="action-area">
            <h4 style="margin-top: 0;">選択中の日数: <span id="sel-count" style="color: #fd7e14; font-size: 24px;">0</span> 日</h4>
            <input type="hidden" name="selected_dates" id="selected_dates_input">
            <button type="button" onclick="submitSend()" style="padding: 15px 30px; font-size: 18px; background-color: #28a745; color: white; border: none; border-radius: 8px; cursor: pointer; font-weight: bold; box-shadow: 0 4px 6px rgba(0,0,0,0.1); width: 100%; max-width: 400px;">
                従業員にシフトを送信する
            </button>
        </form>
        <div style="margin-top: 40px; text-align: center; border-top: 1px solid #ccc; padding-top: 20px;">
            <a href="/manage/dashboard/{room_id}" style="text-decoration: none; color: #343a40; font-weight: bold;">◀ ダッシュボードに戻る</a>
        </div>
    </div>

    <script>
        let selectedDates = [];
        function toggleSelect(dateStr) {{
            const cell = document.getElementById('cell_' + dateStr);
            const index = selectedDates.indexOf(dateStr);
            if (index === -1) {{
                selectedDates.push(dateStr);
                cell.classList.add('selected-for-send');
            }} else {{
                selectedDates.splice(index, 1);
                cell.classList.remove('selected-for-send');
            }}
            document.getElementById('sel-count').innerText = selectedDates.length;
        }}
        function submitSend() {{
            if (selectedDates.length === 0) {{ alert("送信する日付をカレンダーから選択してください！"); return; }}
            if (confirm(selectedDates.length + "日分のシフトを従業員に公開します。よろしいですか？")) {{
                document.getElementById('selected_dates_input').value = selectedDates.join(',');
                document.getElementById('send-form').submit();
            }}
        }}
    </script>
    '''
    return html_page


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)