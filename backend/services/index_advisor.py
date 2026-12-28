"""
Index Advisor Service for MySQLens.
Analyzes index usage and provides recommendations.

Errors are raised, not turned into empty results: "nothing found" must mean that the check ran.
"""

from collections import defaultdict
from typing import Any, Dict, List, Tuple

from connection_manager import connection_manager

# Usage counters start at zero when the server starts. Below this uptime, "unused" proves little.
MIN_UPTIME_DAYS = 7


def quote(name: str) -> str:
    """Quote an identifier for MySQL."""
    return "`" + name.replace("`", "``") + "`"


def drop_index_sql(table: str, index: str) -> str:
    return f"DROP INDEX {quote(index)} ON {quote(table)};"


def find_redundant(indexes: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Return (redundant index, index that covers it) pairs for the indexes of one table.

    An index is redundant if its columns are the first columns of another index. A unique index also
    enforces a rule, so only another unique index on exactly the same columns can replace it.
    """

    def covers(keep: Dict[str, Any], drop: Dict[str, Any]) -> bool:
        if keep is drop or drop["name"] == "PRIMARY" or not keep["visible"]:
            return False
        if keep["type"] != "BTREE" or drop["type"] != "BTREE":
            return False
        if keep["parts"][: len(drop["parts"])] != drop["parts"]:
            return False
        if len(keep["parts"]) > len(drop["parts"]):
            return not drop["unique"]
        if keep["unique"] != drop["unique"]:
            return keep["unique"]
        # Two equal indexes: keep the primary key, or else the first name.
        return keep["name"] == "PRIMARY" or keep["name"] < drop["name"]

    pairs = []
    for drop in indexes:
        keepers = [keep for keep in indexes if covers(keep, drop)]
        # Name an index that stays, not one that this check also reports.
        final = [keep for keep in keepers if not any(covers(other, keep) for other in indexes)]
        if final:
            pairs.append((drop, final[0]))
    return pairs


class IndexAdvisorService:
    """Service for analyzing indexes and providing recommendations."""

    async def _load_indexes(self, cursor) -> Dict[str, List[Dict[str, Any]]]:
        """Load the indexes of the current database, grouped by table."""
        # SELECT * because IS_VISIBLE and EXPRESSION do not exist before MySQL 8.0.
        await cursor.execute("""
            SELECT * FROM information_schema.statistics
            WHERE table_schema = DATABASE()
            ORDER BY table_name, index_name, seq_in_index
        """)
        tables: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
        for raw in await cursor.fetchall():
            row = {key.upper(): value for key, value in raw.items()}
            index = tables[row["TABLE_NAME"]].setdefault(row["INDEX_NAME"], {
                "name": row["INDEX_NAME"],
                "type": row["INDEX_TYPE"],
                "unique": int(row["NON_UNIQUE"]) == 0,
                "visible": row.get("IS_VISIBLE", "YES") == "YES",
                "parts": [],
            })
            column = row["COLUMN_NAME"] or f"({row.get('EXPRESSION')})"
            index["parts"].append((column, row["SUB_PART"], row["COLLATION"]))
        return {table: list(indexes.values()) for table, indexes in tables.items()}

    async def _load_index_sizes(self, cursor) -> Dict[Tuple[str, str], float]:
        """Size in MB of each InnoDB index. Empty if the user cannot read mysql.innodb_index_stats."""
        try:
            await cursor.execute("""
                SELECT table_name AS table_name, index_name AS index_name,
                       stat_value * @@innodb_page_size / 1024 / 1024 AS size_mb
                FROM mysql.innodb_index_stats
                WHERE database_name = DATABASE() AND stat_name = 'size'
            """)
        except Exception as e:
            # 1142: SELECT denied, 1044: access denied to the database, 1146: no such table
            if e.args and e.args[0] in (1044, 1142, 1146):
                return {}
            raise
        sizes: Dict[Tuple[str, str], float] = defaultdict(float)
        for row in await cursor.fetchall():
            # Each partition has its own row: "table#P#name", in lower case since MySQL 8.0.
            table = row["table_name"].split("#P#")[0].split("#p#")[0]
            sizes[table, row["index_name"]] += float(row["size_mb"])
        return sizes

    async def analyze_unused_indexes(self, min_size_mb: float = 1.0) -> List[Dict[str, Any]]:
        """
        Find indexes that were not read since the server started.

        Unique indexes and indexes that a foreign key needs are left out: they have a use without reads.
        So are indexes that a used but redundant index can be replaced with.

        Args:
            min_size_mb: Minimum index size to report (default 1MB). Indexes of unknown size are reported.
        """
        async with connection_manager.cursor() as cursor:
            await cursor.execute("SELECT @@performance_schema AS enabled")
            if not (await cursor.fetchone())["enabled"]:
                raise RuntimeError("performance_schema is off, so index usage is not known")

            await cursor.execute("""
                SELECT variable_value AS uptime FROM performance_schema.global_status
                WHERE variable_name = 'Uptime'
            """)
            uptime_days = int((await cursor.fetchone())["uptime"]) / 86400

            await cursor.execute("""
                SELECT object_name AS table_name, index_name AS index_name
                FROM performance_schema.table_io_waits_summary_by_index_usage
                WHERE object_schema = DATABASE() AND index_name IS NOT NULL AND count_star > 0
            """)
            used = {(row["table_name"], row["index_name"]) for row in await cursor.fetchall()}

            await cursor.execute("""
                SELECT table_schema = DATABASE() AS is_child,
                       referenced_table_schema = DATABASE() AS is_parent,
                       table_schema AS table_schema, table_name AS table_name,
                       constraint_name AS constraint_name, column_name AS column_name,
                       referenced_table_name AS referenced_table_name,
                       referenced_column_name AS referenced_column_name
                FROM information_schema.key_column_usage
                WHERE referenced_table_name IS NOT NULL
                  AND (table_schema = DATABASE() OR referenced_table_schema = DATABASE())
                ORDER BY ordinal_position
            """)
            foreign_keys: Dict[Tuple, List[str]] = defaultdict(list)
            for row in await cursor.fetchall():
                constraint = (row["table_schema"], row["table_name"], row["constraint_name"])
                if row["is_child"]:
                    foreign_keys[(row["table_name"], "child", *constraint)].append(row["column_name"])
                if row["is_parent"]:
                    foreign_keys[(row["referenced_table_name"], "parent", *constraint)].append(
                        row["referenced_column_name"])

            tables = await self._load_indexes(cursor)
            sizes = await self._load_index_sizes(cursor)

        needed = defaultdict(list)
        for key, columns in foreign_keys.items():
            needed[key[0]].append({column.lower() for column in columns})

        since = "less than a day ago" if uptime_days < 1 else f"{uptime_days:.0f} days ago"
        recommendations = []
        for table, indexes in tables.items():
            # An unused index takes over the reads of a used one that we call redundant, so it has to stay.
            replacements = {keep["name"] for drop, keep in find_redundant(indexes) if (table, drop["name"]) in used}
            for index in indexes:
                name = index["name"]
                if index["unique"] or (table, name) in used or name in replacements:
                    continue
                columns = [part[0].lower() for part in index["parts"]]
                if any(set(columns[: len(key)]) == key for key in needed[table]):
                    continue
                size_mb = sizes.get((table, name))
                if size_mb is not None and size_mb < min_size_mb:
                    continue
                size = "" if size_mb is None else f" to save {size_mb:.2f} MB"
                recommendation = f"No reads of index {name} on table {table} since the server started {since}."
                if uptime_days < MIN_UPTIME_DAYS:
                    recommendation += f" That is too short to be sure: check again after {MIN_UPTIME_DAYS} days."
                else:
                    recommendation += f" Consider dropping it{size}. Check replicas and rare jobs first."
                recommendations.append({
                    "type": "unused_index",
                    "table": table,
                    "index": name,
                    "size_mb": None if size_mb is None else round(size_mb, 2),
                    "uptime_days": round(uptime_days, 1),
                    "recommendation": recommendation,
                    "sql": drop_index_sql(table, name),
                    "risk_level": "high" if uptime_days < MIN_UPTIME_DAYS else "medium",
                })
        return sorted(recommendations, key=lambda r: -(r["size_mb"] or 0))

    async def analyze_redundant_indexes(self) -> List[Dict[str, Any]]:
        """Find indexes that another index of the same table covers."""
        async with connection_manager.cursor() as cursor:
            tables = await self._load_indexes(cursor)
        return [
            {
                "type": "redundant_index",
                "table": table,
                "index": drop["name"],
                "redundant_with": keep["name"],
                "recommendation": f"Index {drop['name']} on table {table} is covered by {keep['name']}",
                "sql": drop_index_sql(table, drop["name"]),
                "risk_level": "medium",
            }
            for table, indexes in tables.items()
            for drop, keep in find_redundant(indexes)
        ]

    async def analyze_missing_indexes(self) -> List[Dict[str, Any]]:
        """Find queries on the current database that read many rows without an index."""
        async with connection_manager.cursor() as cursor:
            await cursor.execute("""
                SELECT digest_text AS query,
                       count_star AS executions,
                       sum_no_index_used AS no_index_count,
                       ROUND(sum_rows_examined / count_star) AS avg_rows_examined,
                       ROUND(sum_timer_wait / 1000000000, 2) AS total_time_ms
                FROM performance_schema.events_statements_summary_by_digest
                WHERE schema_name = DATABASE()
                  AND sum_no_index_used > 0
                  AND sum_rows_examined >= 100 * count_star
                  AND digest_text REGEXP '^(SELECT|UPDATE|DELETE|WITH|INSERT|REPLACE)'
                  AND digest_text REGEXP ' (WHERE|JOIN|ORDER BY|GROUP BY) '
                  AND digest_text NOT REGEXP 'information_schema|performance_schema'
                ORDER BY sum_timer_wait DESC
                LIMIT 20
            """)
            rows = await cursor.fetchall()
        return [
            {
                "type": "missing_index",
                "query": row["query"][:200] + "..." if len(row["query"]) > 200 else row["query"],
                "executions": row["executions"],
                "no_index_used": row["no_index_count"],
                "avg_rows_examined": int(row["avg_rows_examined"]),
                "total_time_ms": float(row["total_time_ms"]),
                "recommendation": "This query reads rows without an index. Consider an index on its WHERE or JOIN columns.",
                "severity": "high" if row["avg_rows_examined"] >= 10000 else "medium",
                "risk_level": "low",
            }
            for row in rows
        ]

    async def run_full_analysis(self) -> Dict[str, Any]:
        """Run all index checks."""
        unused = await self.analyze_unused_indexes()
        redundant = await self.analyze_redundant_indexes()
        missing = await self.analyze_missing_indexes()
        return {
            "summary": {
                "unused_indexes": len(unused),
                "redundant_indexes": len(redundant),
                "missing_indexes": len(missing),
                "total_wasted_space_mb": round(sum(index["size_mb"] or 0 for index in unused), 2),
            },
            "unused": unused,
            "redundant": redundant,
            "missing": missing,
        }

    async def get_database_index_stats(self) -> Dict[str, Any]:
        """Get overall index statistics of the current database."""
        async with connection_manager.cursor() as cursor:
            await cursor.execute("""
                SELECT DATABASE() AS db_name, COUNT(*) AS total_tables,
                       ROUND(COALESCE(SUM(index_length), 0) / 1024 / 1024, 2) AS size_mb
                FROM information_schema.tables
                WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'
            """)
            stats = await cursor.fetchone()
            await cursor.execute("""
                SELECT COUNT(*) AS tracked, COALESCE(SUM(count_star = 0), 0) AS unused
                FROM performance_schema.table_io_waits_summary_by_index_usage
                WHERE object_schema = DATABASE() AND index_name IS NOT NULL AND index_name != 'PRIMARY'
            """)
            usage = await cursor.fetchone()
            tables = await self._load_indexes(cursor)
        return {
            "database": stats["db_name"],
            "total_tables": stats["total_tables"],
            "total_indexes": sum(len(indexes) for indexes in tables.values()),
            # InnoDB counts only secondary indexes here; the primary key is the table itself.
            "total_index_size_mb": float(stats["size_mb"]),
            "tracked_indexes": usage["tracked"],
            "unused_indexes": int(usage["unused"]),
        }


# Global service instance
index_advisor_service = IndexAdvisorService()
