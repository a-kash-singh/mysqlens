"""
Health Scan Service for MySQLens.
Performs database health checks and identifies issues.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from connection_manager import NotConnectedError, connection_manager
from services.index_advisor import index_advisor_service

logger = logging.getLogger(__name__)

PENALTIES = {"high": 15, "medium": 5, "low": 1}


class HealthScanService:
    """Service for database health scanning."""

    async def perform_health_scan(self) -> Dict[str, Any]:
        """
        Run all health checks on the current database.

        If a check fails, its error is reported and there is no score: a partial scan proves nothing.
        """
        checks = {"tables": self._check_tables, "indexes": self._check_indexes, "config": self._check_config}
        results: Dict[str, Any] = {}
        for name, check in checks.items():
            try:
                results[name] = {"status": "ok", "issues": await check()}
            except NotConnectedError:
                raise
            except Exception as e:
                logger.exception("Health check %s failed", name)
                results[name] = {"status": "error", "issues": [], "error": str(e)}

        issues = [issue for result in results.values() for issue in result["issues"]]
        failed = [name for name, result in results.items() if result["status"] == "error"]
        return {
            "scan_timestamp": datetime.now(timezone.utc).isoformat(),
            "health_score": None if failed else max(0, 100 - sum(PENALTIES[issue["severity"]] for issue in issues)),
            "checks": results,
            "summary": {
                "total_issues": len(issues),
                "critical_issues": sum(issue["severity"] == "high" for issue in issues),
                "failed_checks": failed,
            },
        }

    async def _check_tables(self) -> List[Dict[str, Any]]:
        """Find tables without a primary key and very large tables."""
        async with connection_manager.cursor() as cursor:
            await cursor.execute("""
                SELECT t.table_name AS table_name, t.table_rows AS table_rows,
                       (t.data_length + t.index_length) / 1024 / 1024 AS size_mb,
                       EXISTS (
                           SELECT 1 FROM information_schema.table_constraints c
                           WHERE c.table_schema = t.table_schema AND c.table_name = t.table_name
                             AND c.constraint_type = 'PRIMARY KEY'
                       ) AS has_primary_key
                FROM information_schema.tables t
                WHERE t.table_schema = DATABASE() AND t.table_type = 'BASE TABLE'
                ORDER BY size_mb DESC, table_name
            """)
            tables = await cursor.fetchall()

        issues = []
        for table in tables:
            if not table["has_primary_key"] and (table["table_rows"] or 0) > 100:
                issues.append({
                    "table": table["table_name"],
                    "severity": "high",
                    "issue": "No primary key",
                    "recommendation": f"Add a primary key to table {table['table_name']}: row-based replication and updates are slow without one",
                })
            if (table["size_mb"] or 0) > 1024:
                issues.append({
                    "table": table["table_name"],
                    "severity": "medium",
                    "issue": f"Large table ({table['size_mb']:.0f} MB)",
                    "recommendation": "Consider partitioning or archiving old data",
                })
        return issues

    async def _check_indexes(self) -> List[Dict[str, Any]]:
        """Find unused and redundant indexes."""
        found = await index_advisor_service.analyze_unused_indexes() + await index_advisor_service.analyze_redundant_indexes()
        return [
            {
                "table": index["table"],
                "index": index["index"],
                # Usage counters of a server that just started are only a hint.
                "severity": "low" if index["risk_level"] == "high" else "medium",
                "issue": "Unused index" if index["type"] == "unused_index" else "Redundant index",
                "recommendation": index["recommendation"],
            }
            for index in found
        ]

    async def _check_config(self) -> List[Dict[str, Any]]:
        """Find settings that are too small."""
        async with connection_manager.cursor() as cursor:
            await cursor.execute("""
                SELECT @@innodb_buffer_pool_size AS innodb_buffer_pool_size, @@global.tmp_table_size AS tmp_table_size
            """)
            config = await cursor.fetchone()

        issues = []
        if config["innodb_buffer_pool_size"] < 128 * 1024 * 1024:
            issues.append({
                "setting": "innodb_buffer_pool_size",
                "current_value": f"{config['innodb_buffer_pool_size'] / 1024 / 1024:.0f} MB",
                "severity": "high",
                "issue": "InnoDB buffer pool too small",
                "recommendation": "Increase innodb_buffer_pool_size to at least 512MB or 70% of available RAM",
            })
        if config["tmp_table_size"] < 16 * 1024 * 1024:
            issues.append({
                "setting": "tmp_table_size",
                "current_value": f"{config['tmp_table_size'] / 1024 / 1024:.0f} MB",
                "severity": "medium",
                "issue": "Temporary table size too small",
                "recommendation": "Increase tmp_table_size to at least 64MB",
            })
        return issues


health_scan_service = HealthScanService()
