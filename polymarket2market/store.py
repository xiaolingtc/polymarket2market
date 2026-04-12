"""
SQLite storage for discovered pairs, analysis results, and signals.

Provides trend tracking: how does the lead-lag relationship change over time?
"""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .analysis.correlation import LeadLagResult
from .discovery import MarketPair
from .signals import Signal


DB_DEFAULT_PATH = "polymarket2market.db"


class Store:
    """Persistent storage backed by SQLite."""

    def __init__(self, db_path: str = DB_DEFAULT_PATH):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_tables()

    def _init_tables(self):
        cur = self.conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS discovered_pairs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                discovered_at   TEXT NOT NULL,
                poly_question   TEXT NOT NULL,
                poly_condition_id TEXT NOT NULL,
                poly_token_id   TEXT NOT NULL,
                category        TEXT,
                asset_type      TEXT,
                asset_id        TEXT,
                asset_label     TEXT,
                poly_volume     REAL DEFAULT 0,
                match_rule      TEXT,
                UNIQUE(poly_condition_id, asset_id)
            );

            CREATE TABLE IF NOT EXISTS analysis_runs (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at          TEXT NOT NULL,
                poly_condition_id TEXT NOT NULL,
                asset_id        TEXT NOT NULL,
                best_lag        INTEGER,
                best_lag_corr   REAL,
                zero_lag_corr   REAL,
                granger_poly_leads_p  REAL,
                granger_market_leads_p REAL,
                aligned_points  INTEGER,
                lags_json       TEXT,
                corrs_json      TEXT
            );

            CREATE TABLE IF NOT EXISTS signals (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                detected_at     TEXT NOT NULL,
                poly_condition_id TEXT NOT NULL,
                poly_question   TEXT,
                asset_id        TEXT,
                asset_label     TEXT,
                lead_side       TEXT,
                direction       TEXT,
                strength        TEXT,
                best_lag        INTEGER,
                best_lag_corr   REAL,
                granger_significant INTEGER,
                granger_best_p  REAL,
                poly_recent_return REAL,
                market_recent_return REAL,
                implication     TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_analysis_asset
                ON analysis_runs(poly_condition_id, asset_id, run_at);
            CREATE INDEX IF NOT EXISTS idx_signals_time
                ON signals(detected_at);
        """)
        self.conn.commit()

    # ------------------------------------------------------------------
    # Discovered pairs
    # ------------------------------------------------------------------

    def upsert_pair(self, pair: MarketPair):
        """Insert or update a discovered pair."""
        self.conn.execute("""
            INSERT INTO discovered_pairs
                (discovered_at, poly_question, poly_condition_id, poly_token_id,
                 category, asset_type, asset_id, asset_label, poly_volume, match_rule)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(poly_condition_id, asset_id) DO UPDATE SET
                poly_volume = excluded.poly_volume,
                poly_question = excluded.poly_question,
                discovered_at = excluded.discovered_at
        """, (
            datetime.now(timezone.utc).isoformat(),
            pair.poly_question,
            pair.poly_condition_id,
            pair.poly_token_id,
            pair.category,
            pair.asset_type,
            pair.asset_id,
            pair.asset_label,
            pair.poly_volume,
            pair.match_rule,
        ))
        self.conn.commit()

    def get_active_pairs(self) -> list[dict]:
        """Return all discovered pairs."""
        cur = self.conn.execute(
            "SELECT * FROM discovered_pairs ORDER BY poly_volume DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Analysis runs
    # ------------------------------------------------------------------

    def save_analysis(self, pair: MarketPair, result: LeadLagResult,
                      aligned_len: int):
        """Record an analysis run."""
        # Best Granger p-values
        poly_p = _best_granger_p(result.granger_poly_leads)
        mkt_p = _best_granger_p(result.granger_market_leads)

        self.conn.execute("""
            INSERT INTO analysis_runs
                (run_at, poly_condition_id, asset_id, best_lag, best_lag_corr,
                 zero_lag_corr, granger_poly_leads_p, granger_market_leads_p,
                 aligned_points, lags_json, corrs_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.now(timezone.utc).isoformat(),
            pair.poly_condition_id,
            pair.asset_id,
            result.best_lag,
            result.best_lag_corr,
            result.zero_lag_corr,
            poly_p,
            mkt_p,
            aligned_len,
            json.dumps(result.lags),
            json.dumps(result.correlations),
        ))
        self.conn.commit()

    def get_lag_trend(self, poly_condition_id: str, asset_id: str,
                      limit: int = 100) -> list[dict]:
        """Get historical best-lag values for a pair — shows how the
        lead-lag relationship evolves over time."""
        cur = self.conn.execute("""
            SELECT run_at, best_lag, best_lag_corr, zero_lag_corr,
                   granger_poly_leads_p, granger_market_leads_p
            FROM analysis_runs
            WHERE poly_condition_id = ? AND asset_id = ?
            ORDER BY run_at DESC LIMIT ?
        """, (poly_condition_id, asset_id, limit))
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Signals
    # ------------------------------------------------------------------

    def save_signal(self, signal: Signal):
        """Record a detected signal."""
        self.conn.execute("""
            INSERT INTO signals
                (detected_at, poly_condition_id, poly_question, asset_id,
                 asset_label, lead_side, direction, strength, best_lag,
                 best_lag_corr, granger_significant, granger_best_p,
                 poly_recent_return, market_recent_return, implication)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            signal.timestamp.isoformat(),
            signal.pair.poly_condition_id,
            signal.pair.poly_question,
            signal.pair.asset_id,
            signal.pair.asset_label,
            signal.lead_side.value,
            signal.direction.value,
            signal.strength,
            signal.best_lag,
            signal.best_lag_corr,
            1 if signal.granger_significant else 0,
            signal.granger_best_p,
            signal.poly_recent_return,
            signal.market_recent_return,
            signal.implication,
        ))
        self.conn.commit()

    def get_recent_signals(self, hours: int = 24, strength: Optional[str] = None
                           ) -> list[dict]:
        """Fetch signals from the last N hours."""
        sql = """
            SELECT * FROM signals
            WHERE detected_at >= datetime('now', ?)
        """
        params: list = [f"-{hours} hours"]
        if strength:
            sql += " AND strength = ?"
            params.append(strength)
        sql += " ORDER BY detected_at DESC"

        cur = self.conn.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]

    def close(self):
        self.conn.close()


def _best_granger_p(gc: Optional[dict]) -> float:
    if not gc:
        return 1.0
    return min((v["p_value"] for v in gc.values()), default=1.0)
