import sqlite3
from datetime import datetime, timezone

# v2 stores everything per server (guild_id on every table).
# PRAGMA user_version records which layout the database file uses.
SCHEMA_VERSION = 2
V1_TABLES = ('warnings', 'users', 'shop', 'inventory', 'cooldowns')


def now_iso():
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path='bot.db'):
        self.connection = sqlite3.connect(db_path)
        self.cursor = self.connection.cursor()
        self.migrate()
        self.create_tables()

    def migrate(self):
        # v1 tables had no server id, so their rows can't be given one.
        # Rename them to legacy_* (nothing is deleted) and start v2 fresh.
        version = self.cursor.execute('PRAGMA user_version').fetchone()[0]
        if version >= SCHEMA_VERSION:
            return
        existing = {
            row[0] for row in self.cursor.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        for table in V1_TABLES:
            if table in existing:
                self.cursor.execute(f'ALTER TABLE {table} RENAME TO legacy_{table}')
                print(f'Database: kept old v1 table as legacy_{table}')
        self.cursor.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        self.connection.commit()

    def create_tables(self):
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS warnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                moderator_id TEXT,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                balance INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
        ''')
        # COLLATE NOCASE: "Sword" and "sword" count as the same item
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS shop (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                item_name TEXT NOT NULL COLLATE NOCASE,
                price INTEGER NOT NULL,
                description TEXT NOT NULL,
                UNIQUE (guild_id, item_name)
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                item_name TEXT NOT NULL
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS cooldowns (
                guild_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                last_daily TEXT NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
        ''')
        self.cursor.execute(
            'CREATE INDEX IF NOT EXISTS idx_warnings_member ON warnings (guild_id, user_id)'
        )
        self.cursor.execute(
            'CREATE INDEX IF NOT EXISTS idx_inventory_member ON inventory (guild_id, user_id)'
        )
        self.connection.commit()

    # --- WARNINGS ---
    def add_warning(self, guild_id, user_id, reason, moderator_id=None):
        # saves the warning and returns the member's new total
        with self.connection:
            self.cursor.execute(
                'INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at) '
                'VALUES (?, ?, ?, ?, ?)',
                (str(guild_id), str(user_id),
                 str(moderator_id) if moderator_id else None, reason, now_iso())
            )
        return self.count_warnings(guild_id, user_id)

    def get_warnings(self, guild_id, user_id):
        # returns (reason, moderator_id, created_at) rows, oldest first
        self.cursor.execute(
            'SELECT reason, moderator_id, created_at FROM warnings '
            'WHERE guild_id = ? AND user_id = ? ORDER BY id',
            (str(guild_id), str(user_id))
        )
        return self.cursor.fetchall()

    def count_warnings(self, guild_id, user_id):
        self.cursor.execute(
            'SELECT COUNT(*) FROM warnings WHERE guild_id = ? AND user_id = ?',
            (str(guild_id), str(user_id))
        )
        return self.cursor.fetchone()[0]

    def clear_warnings(self, guild_id, user_id):
        # returns how many warnings were removed
        with self.connection:
            self.cursor.execute(
                'DELETE FROM warnings WHERE guild_id = ? AND user_id = ?',
                (str(guild_id), str(user_id))
            )
        return self.cursor.rowcount

    # --- BALANCES ---
    def get_balance(self, guild_id, user_id):
        self.cursor.execute(
            'SELECT balance FROM users WHERE guild_id = ? AND user_id = ?',
            (str(guild_id), str(user_id))
        )
        row = self.cursor.fetchone()
        return row[0] if row else 0

    def _add_to_balance(self, guild_id, user_id, amount):
        # creates the row on first use, otherwise adds to it (no commit here)
        self.cursor.execute(
            'INSERT INTO users (guild_id, user_id, balance) VALUES (?, ?, ?) '
            'ON CONFLICT (guild_id, user_id) DO UPDATE SET balance = balance + excluded.balance',
            (str(guild_id), str(user_id), amount)
        )

    def update_balance(self, guild_id, user_id, amount):
        with self.connection:
            self._add_to_balance(guild_id, user_id, amount)

    def transfer(self, guild_id, from_id, to_id, amount):
        # moves coins in one transaction; returns False if the sender can't afford it
        with self.connection:
            if self.get_balance(guild_id, from_id) < amount:
                return False
            self._add_to_balance(guild_id, from_id, -amount)
            self._add_to_balance(guild_id, to_id, amount)
        return True

    def get_leaderboard(self, guild_id, limit=10):
        self.cursor.execute(
            'SELECT user_id, balance FROM users WHERE guild_id = ? '
            'ORDER BY balance DESC LIMIT ?',
            (str(guild_id), limit)
        )
        return self.cursor.fetchall()

    # --- DAILY ---
    def get_last_daily(self, guild_id, user_id):
        self.cursor.execute(
            'SELECT last_daily FROM cooldowns WHERE guild_id = ? AND user_id = ?',
            (str(guild_id), str(user_id))
        )
        result = self.cursor.fetchone()
        return result[0] if result else None

    def claim_daily(self, guild_id, user_id, amount):
        # pays the reward and starts the cooldown together, so one can't happen without the other
        with self.connection:
            self._add_to_balance(guild_id, user_id, amount)
            self.cursor.execute(
                'INSERT OR REPLACE INTO cooldowns (guild_id, user_id, last_daily) VALUES (?, ?, ?)',
                (str(guild_id), str(user_id), now_iso())
            )

    # --- SHOP ---
    def get_shop(self, guild_id):
        self.cursor.execute(
            'SELECT item_name, price, description FROM shop WHERE guild_id = ? ORDER BY price',
            (str(guild_id),)
        )
        return self.cursor.fetchall()

    def add_shop_item(self, guild_id, item_name, price, description):
        # returns False if the server's shop already has an item with that name
        with self.connection:
            self.cursor.execute(
                'INSERT OR IGNORE INTO shop (guild_id, item_name, price, description) '
                'VALUES (?, ?, ?, ?)',
                (str(guild_id), item_name, price, description)
            )
        return self.cursor.rowcount == 1

    def buy_item(self, guild_id, user_id, item_name):
        # returns (status, item name as stored in the shop)
        self.cursor.execute(
            'SELECT item_name, price FROM shop WHERE guild_id = ? AND item_name = ?',
            (str(guild_id), item_name)
        )
        item = self.cursor.fetchone()
        if not item:
            return 'item_not_found', item_name
        name, price = item
        with self.connection:
            if self.get_balance(guild_id, user_id) < price:
                return 'insufficient_funds', name
            self._add_to_balance(guild_id, user_id, -price)
            self.cursor.execute(
                'INSERT INTO inventory (guild_id, user_id, item_name) VALUES (?, ?, ?)',
                (str(guild_id), str(user_id), name)
            )
        return 'success', name

    def get_inventory(self, guild_id, user_id):
        self.cursor.execute(
            'SELECT item_name FROM inventory WHERE guild_id = ? AND user_id = ? ORDER BY id',
            (str(guild_id), str(user_id))
        )
        return self.cursor.fetchall()

    def close(self):
        self.connection.close()


# Every cog shares one connection instead of opening its own.
_shared = None


def get_database(db_path='bot.db'):
    global _shared
    if _shared is None:
        _shared = Database(db_path)
    return _shared
