import sqlite3
import datetime
import math
import os
import telebot
from telebot import types
from flask import Flask
import threading

# =================================================================
# НАСТРОЙКИ
# =================================================================
TOKEN = os.environ.get('BOT_TOKEN')
ADMIN_ID = int(os.environ.get('ADMIN_ID', 0))
PAGE_SIZE = 4
# =================================================================

bot = telebot.TeleBot(TOKEN)
conn = sqlite3.connect('user_data.db', check_same_thread=False)
cursor = conn.cursor()

cursor.execute('CREATE TABLE IF NOT EXISTS questions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT)')
cursor.execute('''CREATE TABLE IF NOT EXISTS answers (
    user_id INTEGER, 
    date TEXT, 
    question_id INTEGER, 
    answer TEXT,
    UNIQUE(user_id, date, question_id)
)''')
conn.commit()

user_states = {}

def check_user_questions(user_id):
    cursor.execute('SELECT COUNT(*) FROM questions WHERE user_id = ?', (user_id,))
    if cursor.fetchone()[0] == 0:
        cursor.execute("INSERT INTO questions (user_id, text) VALUES (?, 'Ты выполнил сегодня то, что планировал?')", (user_id,))
        cursor.execute("INSERT INTO questions (user_id, text) VALUES (?, 'Ты сегодня снимал?')", (user_id,))
        conn.commit()

# =================================================================
# КЛАВИАТУРЫ
# =================================================================
def kb_main():
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton('▶️ Начать отметку', callback_data='start_survey'))
    m.add(types.InlineKeyboardButton('📊 Смотреть таблицу', callback_data='view_table_0'))
    m.add(types.InlineKeyboardButton('✏️ Изменить ответы', callback_data='edit_data'))
    m.add(types.InlineKeyboardButton('🗑 Удалить данные', callback_data='delete_data'))
    m.add(types.InlineKeyboardButton('⚙️ Мои вопросы', callback_data='my_questions'))
    return m

def kb_yes_no(q_id):
    m = types.InlineKeyboardMarkup(row_width=2)
    m.add(types.InlineKeyboardButton('✅ Да', callback_data=f'ans_{q_id}_yes'),
          types.InlineKeyboardButton('❌ Нет', callback_data=f'ans_{q_id}_no'))
    return m

def kb_back():
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='back_to_main'))
    return m

def kb_settings():
    m = types.InlineKeyboardMarkup()
    m.add(types.InlineKeyboardButton('➕ Добавить вопрос', callback_data='admin_add'))
    m.add(types.InlineKeyboardButton('✏️ Переименовать', callback_data='admin_rename'))
    m.add(types.InlineKeyboardButton('🗑 Удалить вопрос', callback_data='admin_delete'))
    m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='back_to_main'))
    return m

def kb_table_pagination(page, max_page):
    m = types.InlineKeyboardMarkup()
    row = []
    if page > 0:
        row.append(types.InlineKeyboardButton('⬅️ Стр. назад', callback_data=f'view_table_{page-1}'))
    if page < max_page - 1:
        row.append(types.InlineKeyboardButton('Стр. вперед ➡️', callback_data=f'view_table_{page+1}'))
    if row:
        m.row(*row)
    m.add(types.InlineKeyboardButton('⬅️ В главное меню', callback_data='back_to_main'))
    return m

# =================================================================
# ОБРАБОТКА ТЕКСТА (ДОБАВЛЕНИЕ/ПЕРЕИМЕНОВАНИЕ)
# =================================================================
@bot.message_handler(func=lambda message: user_states.get(message.from_user.id, {}).get('action') in ['add_q', 'rename_q'])
def handle_admin_text(message):
    user_id = message.from_user.id
    state = user_states[user_id]
    
    if state['action'] == 'add_q':
        cursor.execute('INSERT INTO questions (user_id, text) VALUES (?, ?)', (user_id, message.text))
        conn.commit()
        bot.send_message(message.chat.id, f'✅ Вопрос добавлен:\n{message.text}', reply_markup=kb_settings())
        del user_states[user_id]
        
    elif state['action'] == 'rename_q':
        q_id = state['q_id']
        cursor.execute('UPDATE questions SET text = ? WHERE id = ? AND user_id = ?', (message.text, q_id, user_id))
        conn.commit()
        bot.send_message(message.chat.id, f'✅ Вопрос изменен на:\n{message.text}', reply_markup=kb_settings())
        del user_states[user_id]

# =================================================================
# КОМАНДЫ (СТАРТ И БЭКАП)
# =================================================================
@bot.message_handler(commands=['start'])
def cmd_start(message):
    user_id = message.from_user.id
    user_states.pop(user_id, None)
    check_user_questions(user_id)
    bot.send_message(user_id, '👋 Привет! Главное меню:', reply_markup=kb_main())

@bot.message_handler(commands=['backup'])
def cmd_backup(message):
    if message.from_user.id == ADMIN_ID:
        with open('user_data.db', 'rb') as f:
            bot.send_document(message.chat.id, f, caption="📦 Резервная копия. Сохрани её. Если база удалится, отправь мне этот файл обратно.")
    else:
        bot.send_message(message.chat.id, "У вас нет прав.")

@bot.message_handler(content_types=['document'], func=lambda message: message.from_user.id == ADMIN_ID)
def cmd_restore(message):
    try:
        file_info = bot.get_file(message.document.file_id)
        downloaded_file = bot.download_file(file_info.file_path)
        with open('user_data.db', 'wb') as new_file:
            new_file.write(downloaded_file)
        bot.reply_to(message, "✅ База данных восстановлена!")
    except Exception as e:
        bot.reply_to(message, f"Ошибка: {e}")

# =================================================================
# ОБРАБОТКА КНОПОК
# =================================================================
@bot.callback_query_handler(func=lambda call: True)
def on_callback(call):
    user_id = call.from_user.id
    today = datetime.date.today().isoformat()
    state = user_states.setdefault(user_id, {})
    
    if call.data == 'back_to_main':
        state.clear()
        bot.edit_message_text('Главное меню:', call.message.chat.id, call.message.message_id, reply_markup=kb_main())
        bot.answer_callback_query(call.id)

    elif call.data == 'my_questions':
        state.clear()
        bot.edit_message_text('⚙️ Управление моими вопросами:', call.message.chat.id, call.message.message_id, reply_markup=kb_settings())
        bot.answer_callback_query(call.id)
        
    elif call.data == 'admin_add':
        state['action'] = 'add_q'
        bot.edit_message_text('Напишите текст нового вопроса:', call.message.chat.id, call.message.message_id)
        bot.answer_callback_query(call.id)
        
    elif call.data == 'admin_rename':
        cursor.execute('SELECT id, text FROM questions WHERE user_id = ?', (user_id,))
        questions = cursor.fetchall()
        m = types.InlineKeyboardMarkup()
        for q_id, q_text in questions:
            m.add(types.InlineKeyboardButton(f'✏️ {q_text[:30]}...', callback_data=f'ren_{q_id}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='my_questions'))
        bot.edit_message_text('Какой вопрос переименовать?', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)
        
    elif call.data.startswith('ren_'):
        q_id = int(call.data.split('_')[1])
        state['action'] = 'rename_q'
        state['q_id'] = q_id
        bot.edit_message_text('Введите новый текст:', call.message.chat.id, call.message.message_id)
        bot.answer_callback_query(call.id)

    elif call.data == 'admin_delete':
        cursor.execute('SELECT id, text FROM questions WHERE user_id = ?', (user_id,))
        questions = cursor.fetchall()
        if not questions:
            bot.answer_callback_query(call.id, 'У вас нет вопросов.', show_alert=True)
            return
        m = types.InlineKeyboardMarkup()
        for q_id, q_text in questions:
            m.add(types.InlineKeyboardButton(f'🗑 {q_text[:30]}...', callback_data=f'del_q_{q_id}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='my_questions'))
        bot.edit_message_text('Какой вопрос удалить?', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('del_q_'):
        q_id = int(call.data.replace('del_q_', ''))
        cursor.execute('DELETE FROM questions WHERE id = ? AND user_id = ?', (q_id, user_id))
        cursor.execute('DELETE FROM answers WHERE question_id = ? AND user_id = ?', (q_id, user_id))
        conn.commit()
        bot.answer_callback_query(call.id, 'Вопрос удален!')
        bot.edit_message_text('✅ Вопрос удален.', call.message.chat.id, call.message.message_id, reply_markup=kb_settings())

    elif call.data == 'delete_data':
        state.clear()
        cursor.execute('SELECT DISTINCT date FROM answers WHERE user_id = ? ORDER BY date DESC', (user_id,))
        dates = cursor.fetchall()
        if not dates:
            bot.answer_callback_query(call.id, 'Нет записей.', show_alert=True)
            return
        m = types.InlineKeyboardMarkup()
        for (d,) in dates:
            m.add(types.InlineKeyboardButton(f'📅 {d}', callback_data=f'del_date_{d}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='back_to_main'))
        bot.edit_message_text('Выберите день для удаления:', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('del_date_'):
        del_date = call.data.replace('del_date_', '')
        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton('🔥 Удалить ВЕСЬ день', callback_data=f'del_allday_{del_date}'))
        cursor.execute('SELECT q.id, q.text, a.answer FROM questions q JOIN answers a ON q.id = a.question_id WHERE a.user_id = ? AND a.date = ?', (user_id, del_date))
        qa_list = cursor.fetchall()
        for q_id, q_text, ans in qa_list:
            icon = '✅' if ans == 'yes' else '❌'
            m.add(types.InlineKeyboardButton(f'Удалить: {icon} {q_text[:20]}...', callback_data=f'del_ans_{del_date}_{q_id}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='delete_data'))
        bot.edit_message_text(f'Что удалить за {del_date}?', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('del_allday_'):
        del_date = call.data.replace('del_allday_', '')
        cursor.execute('DELETE FROM answers WHERE user_id = ? AND date = ?', (user_id, del_date))
        conn.commit()
        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton('📊 Смотреть таблицу', callback_data='view_table_0'))
        m.add(types.InlineKeyboardButton('⬅️ В меню', callback_data='back_to_main'))
        bot.edit_message_text(f'🔥 Данные за {del_date} удалены.', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id, 'Удалено!')

    elif call.data.startswith('del_ans_'):
        parts = call.data.split('_')
        del_date = parts[2]
        q_id = parts[3]
        cursor.execute('DELETE FROM answers WHERE user_id = ? AND date = ? AND question_id = ?', (user_id, del_date, q_id))
        conn.commit()
        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data=f'del_date_{del_date}'))
        bot.edit_message_text('✅ Ответ удален.', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id, 'Удалено!')

    elif call.data == 'edit_data':
        state.clear()
        cursor.execute('SELECT DISTINCT date FROM answers WHERE user_id = ? ORDER BY date DESC', (user_id,))
        dates = cursor.fetchall()
        if not dates:
            bot.answer_callback_query(call.id, 'Нет записей.', show_alert=True)
            return
        m = types.InlineKeyboardMarkup()
        for (d,) in dates:
            m.add(types.InlineKeyboardButton(f'📅 {d}', callback_data=f'ed_date_{d}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='back_to_main'))
        bot.edit_message_text('Выберите день для изменения:', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('ed_date_'):
        edit_date = call.data.replace('ed_date_', '')
        cursor.execute('SELECT q.id, q.text, a.answer FROM questions q JOIN answers a ON q.id = a.question_id WHERE a.user_id = ? AND a.date = ?', (user_id, edit_date))
        qa_list = cursor.fetchall()
        m = types.InlineKeyboardMarkup()
        for q_id, q_text, ans in qa_list:
            icon = '✅' if ans == 'yes' else '❌'
            m.add(types.InlineKeyboardButton(f'{icon} {q_text[:25]}...', callback_data=f'ed_ans_{edit_date}_{q_id}'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data='edit_data'))
        bot.edit_message_text(f'Данные за {edit_date}. Что изменить?', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('ed_ans_'):
        parts = call.data.split('_')
        edit_date = parts[2]
        q_id = parts[3]
        m = types.InlineKeyboardMarkup(row_width=2)
        m.add(types.InlineKeyboardButton('✅ Да', callback_data=f'set_ans_{edit_date}_{q_id}_yes'), types.InlineKeyboardButton('❌ Нет', callback_data=f'set_ans_{edit_date}_{q_id}_no'))
        m.add(types.InlineKeyboardButton('⬅️ Назад', callback_data=f'ed_date_{edit_date}'))
        bot.edit_message_text('Новый ответ:', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id)

    elif call.data.startswith('set_ans_'):
        parts = call.data.split('_')
        edit_date = parts[2]
        q_id = parts[3]
        new_ans = parts[4]
        cursor.execute('INSERT OR REPLACE INTO answers (user_id, date, question_id, answer) VALUES (?, ?, ?, ?)', (user_id, edit_date, q_id, new_ans))
        conn.commit()
        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton('📊 Смотреть таблицу', callback_data='view_table_0'))
        m.add(types.InlineKeyboardButton('⬅️ В меню', callback_data='back_to_main'))
        bot.edit_message_text('✅ Данные обновлены!', call.message.chat.id, call.message.message_id, reply_markup=m)
        bot.answer_callback_query(call.id, 'Сохранено!')

    elif call.data == 'start_survey':
        state.clear()
        cursor.execute('SELECT id, text FROM questions WHERE user_id = ? ORDER BY id', (user_id,))
        questions = cursor.fetchall()
        if not questions:
            bot.answer_callback_query(call.id, 'У вас нет вопросов!', show_alert=True)
            return
        state['action'] = 'survey'
        state['questions'] = questions
        state['current_idx'] = 0
        q_id, q_text = questions[0]
        bot.edit_message_text(f'1️⃣ {q_text}', call.message.chat.id, call.message.message_id, reply_markup=kb_yes_no(q_id))
        bot.answer_callback_query(call.id)

    elif call.data.startswith('ans_'):
        if state.get('action') != 'survey':
            bot.answer_callback_query(call.id, 'Ошибка. Начните заново.', show_alert=True)
            return
        _, q_id, answer = call.data.split('_')
        cursor.execute('INSERT OR REPLACE INTO answers (user_id, date, question_id, answer) VALUES (?, ?, ?, ?)', (user_id, today, q_id, answer))
        conn.commit()
        state['current_idx'] += 1
        idx = state['current_idx']
        if idx < len(state['questions']):
            next_q_id, next_q_text = state['questions'][idx]
            bot.edit_message_text(f'{idx + 1}️⃣ {next_q_text}', call.message.chat.id, call.message.message_id, reply_markup=kb_yes_no(next_q_id))
        else:
            state.clear()
            bot.edit_message_text('✅ Спасибо! Все ответы сохранены.', call.message.chat.id, call.message.message_id, reply_markup=kb_main())
        bot.answer_callback_query(call.id, 'Записано!')

    elif call.data.startswith('view_table_'):
        page = int(call.data.split('_')[2])
        cursor.execute('SELECT DISTINCT date FROM answers WHERE user_id = ? ORDER BY date DESC', (user_id,))
        all_dates = [row[0] for row in cursor.fetchall()]
        if not all_dates:
            bot.edit_message_text('📭 Пока нет записей.', call.message.chat.id, call.message.message_id, reply_markup=kb_back())
            bot.answer_callback_query(call.id)
            return
        total_pages = math.ceil(len(all_dates) / PAGE_SIZE)
        if page < 0: page = 0
        if page >= total_pages: page = total_pages - 1
        start_idx = page * PAGE_SIZE
        end_idx = start_idx + PAGE_SIZE
        page_dates = all_dates[start_idx:end_idx]
        placeholders = ','.join('?' * len(page_dates))
        query = f'SELECT date, question_id, answer FROM answers WHERE user_id = ? AND date IN ({placeholders}) ORDER BY date DESC, question_id ASC'
        cursor.execute(query, [user_id] + page_dates)
        rows = cursor.fetchall()
        text = f'📅 Твоя история (Стр. {page + 1} из {total_pages}):\n\n'
        current_date = None
        for date_str, q_id, ans in rows:
            if date_str != current_date:
                if current_date is not None:
                    text += '\n' 
                text += f'🗓 {date_str}:\n'
                current_date = date_str
            cursor.execute('SELECT text FROM questions WHERE id = ?', (q_id,))
            q_row = cursor.fetchone()
            q_text = q_row[0] if q_row else 'Вопрос удален'
            icon = '✅' if ans == 'yes' else '❌'
            text += f'  {icon} {q_text}\n'
        bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb_table_pagination(page, total_pages))
        bot.answer_callback_query(call.id)

# =================================================================
# ВЕБ-СЕРВЕР ДЛЯ KOYEB (ЧТОБЫ ОН НЕ ВЫКЛЮЧАЛ БОТА)
# =================================================================
app = Flask(__name__)

@app.route('/')
def health_check():
    return "Bot is running", 200

def run_bot():
    bot.remove_webhook()
    bot.infinity_polling()

if __name__ == '__main__':
    t = threading.Thread(target=run_bot)
    t.start()
    port = int(os.environ.get('PORT', 8080))
    app.run(host='0.0.0.0', port=port)