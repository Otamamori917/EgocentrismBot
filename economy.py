import os
import sqlite3
import time
from typing import Final
import items

DB_FILE: Final[str] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ego.db')
TIMER_WINDOW: Final[int] = 2 * 60 * 60
look_limit_enabled: bool = True
CROWN_EARN: Final[float] = 3.0
CROWN_EARN_STEP: Final[float] = 0.5
CROWN_LOSS: Final[float] = 2.0
CROWN_LOSS_STEP: Final[float] = 0.25

COIN: Final[str] = '<:lunarcoin:1586839602625388757>'
EGO: Final[str] = '<:ego:1586839321476989039>'
LEMURIAN: Final[str] = '<:lemurian:1586853235744837765>'
ELDER_LEMURIAN: Final[str] = '<:elder_lemurian:1586853122331123883>'
BEETLE: Final[str] = '<:beetle:1586852979351355565>'

db = sqlite3.connect(DB_FILE)
with db:
    db.execute('CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, '
               'coins INTEGER NOT NULL DEFAULT 0, equipment TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS items (user_id INTEGER, item TEXT, amount INTEGER NOT NULL, '
               'PRIMARY KEY (user_id, item))')
    db.execute('CREATE TABLE IF NOT EXISTS timers (user_id INTEGER, name TEXT, started REAL NOT NULL, '
               'uses INTEGER NOT NULL, PRIMARY KEY (user_id, name))')


def ensure_user(user_id):
    with db:
        db.execute('INSERT OR IGNORE INTO users (user_id) VALUES (?)', (user_id,))


def get_coins(user_id):
    ensure_user(user_id)
    return db.execute('SELECT coins FROM users WHERE user_id = ?', (user_id,)).fetchone()[0]


def add_coins(user_id, amount):
    ensure_user(user_id)
    with db:
        db.execute('UPDATE users SET coins = coins + ? WHERE user_id = ?', (amount, user_id))


def spend_coins(user_id, amount):
    ensure_user(user_id)
    with db:
        cursor = db.execute('UPDATE users SET coins = coins - ? WHERE user_id = ? AND coins >= ?',
                            (amount, user_id, amount))
    return cursor.rowcount == 1


def crown_multiply(user_id, amount, base, step):
    crowns = get_items(user_id).get('crown', 0)
    return int(amount * (base + step * (crowns - 1)) + 0.5) if crowns else amount


def earnings(user_id, amount):
    return crown_multiply(user_id, amount, CROWN_EARN, CROWN_EARN_STEP)


def earn_coins(user_id, amount):
    total = earnings(user_id, amount)
    add_coins(user_id, total)
    return total


def lose_coins(user_id, amount):
    total = crown_multiply(user_id, amount, CROWN_LOSS, CROWN_LOSS_STEP)
    if total != amount:
        total = min(total, get_coins(user_id))
    return total if spend_coins(user_id, total) else 0


def read_timer(user_id, name, window):
    now = time.time()
    row = db.execute('SELECT started, uses FROM timers WHERE user_id = ? AND name = ?', (user_id, name)).fetchone()
    return row if row and now - row[0] < window else (now, 0)


def use_timer(user_id, name, limit, window=TIMER_WINDOW):
    started, uses = read_timer(user_id, name, window)
    if uses >= limit:
        return False, int(started + window)
    with db:
        db.execute('INSERT OR REPLACE INTO timers VALUES (?, ?, ?, ?)', (user_id, name, started, uses + 1))
    return True, int(started + window)


def timer_status(user_id, name, limit, window=TIMER_WINDOW):
    started, uses = read_timer(user_id, name, window)
    return max(0, limit - uses), int(started + window) if uses else None


def get_equipment(user_id):
    ensure_user(user_id)
    return db.execute('SELECT equipment FROM users WHERE user_id = ?', (user_id,)).fetchone()[0]


def set_equipment(user_id, key):
    ensure_user(user_id)
    with db:
        db.execute('UPDATE users SET equipment = ? WHERE user_id = ?', (key, user_id))


def get_items(user_id):
    return dict(db.execute('SELECT item, amount FROM items WHERE user_id = ? ORDER BY item', (user_id,)).fetchall())


def change_item(user_id, key, amount):
    total = max(0, get_items(user_id).get(key, 0) + amount)
    with db:
        if total:
            db.execute('INSERT OR REPLACE INTO items VALUES (?, ?, ?)', (user_id, key, total))
        else:
            db.execute('DELETE FROM items WHERE user_id = ? AND item = ?', (user_id, key))
    return total


def give_lunar(user_id, key):
    if key in items.EQUIPMENT:
        old = get_equipment(user_id)
        set_equipment(user_id, key)
        return f'You equipped {items.label(key)}' + (f', dropping {items.label(old)}.' if old else '.')
    change_item(user_id, key, 1)
    return f'You got {items.label(key)}.'


def remove_unknown_items():
    with db:
        for (key,) in db.execute('SELECT DISTINCT item FROM items').fetchall():
            if key not in items.ITEMS:
                db.execute('DELETE FROM items WHERE item = ?', (key,))
        for (key,) in db.execute('SELECT DISTINCT equipment FROM users WHERE equipment IS NOT NULL').fetchall():
            if key not in items.EQUIPMENT:
                db.execute('UPDATE users SET equipment = NULL WHERE equipment = ?', (key,))


remove_unknown_items()


def trade(first, first_offer, second, second_offer):
    sides = ((first, first_offer, second, second_offer), (second, second_offer, first, first_offer))
    for user_id, offer, _, received in sides:
        owned = get_items(user_id)
        equipment = get_equipment(user_id)
        if (get_coins(user_id) < offer['coins']
                or any(owned.get(key, 0) < amount for key, amount in offer['items'].items())
                or (offer['equipment'] and offer['equipment'] != equipment)):
            return user_id, '{} no longer has everything they offered.'
        if received['equipment'] and equipment and not offer['equipment']:
            return user_id, '{} already holds equipment and must trade it away to receive another.'

    with db:
        for user_id, offer, _, _ in sides:
            if offer['equipment']:
                db.execute('UPDATE users SET equipment = NULL WHERE user_id = ?', (user_id,))
        for user_id, offer, other_id, _ in sides:
            db.execute('UPDATE users SET coins = coins - ? WHERE user_id = ?', (offer['coins'], user_id))
            db.execute('UPDATE users SET coins = coins + ? WHERE user_id = ?', (offer['coins'], other_id))
            if offer['equipment']:
                db.execute('UPDATE users SET equipment = ? WHERE user_id = ?', (offer['equipment'], other_id))
            for key, amount in offer['items'].items():
                db.execute('UPDATE items SET amount = amount - ? WHERE user_id = ? AND item = ?',
                           (amount, user_id, key))
                db.execute('INSERT INTO items VALUES (?, ?, ?) '
                           'ON CONFLICT (user_id, item) DO UPDATE SET amount = amount + ?',
                           (other_id, key, amount, amount))
        db.execute('DELETE FROM items WHERE amount <= 0')
    return None


def reset_timer(user_id, name):
    with db:
        db.execute('DELETE FROM timers WHERE user_id = ? AND name = ?', (user_id, name))


def wipe(user_id):
    with db:
        for table in ('users', 'items', 'timers'):
            db.execute(f'DELETE FROM {table} WHERE user_id = ?', (user_id,))