"""Run the checks on a real MySQL server with known problems. Needs MYSQL_HOST; CI sets it."""

import os
import sys
from pathlib import Path

import pymysql
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))
from main import app  # noqa: E402

pytestmark = pytest.mark.skipif(not os.getenv("MYSQL_HOST"), reason="set MYSQL_HOST to a disposable MySQL server")

DB = "mysqlens_checks"
SERVER = {
    "host": os.getenv("MYSQL_HOST", ""),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
}
SCHEMA = f"""
DROP DATABASE IF EXISTS {DB};
CREATE DATABASE {DB};
USE {DB};
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY, email VARCHAR(100), name VARCHAR(100), bio VARCHAR(100), age INT,
    UNIQUE KEY uq_email (email),
    KEY k_email_name (email, name),
    KEY k_name (name),
    KEY k_name_again (name),
    KEY k_name_bio (name, bio),
    KEY k_name_prefix (name(5)),
    KEY k_id (id),
    KEY k_age_desc (age DESC),
    KEY k_age_name (age, name),
    KEY `k odd``name` (bio)
);
CREATE TABLE orders (user_id INT, total INT, note VARCHAR(100),
    UNIQUE KEY uq_total_note (total, note),
    KEY k_user (user_id),
    KEY k_user_expr (user_id, (total + 1)),
    KEY k_expr (note, (total + 1)),
    KEY k_expr_other (note, (total + 2), user_id),
    CONSTRAINT fk_user FOREIGN KEY (user_id) REFERENCES users (id));
CREATE TABLE hidden (a INT, b INT, KEY k_a (a), KEY k_a_b (a, b) INVISIBLE);
CREATE TABLE parts (id INT PRIMARY KEY, a INT, KEY k_part (a)) PARTITION BY HASH (id) PARTITIONS 2;
INSERT INTO users (email, name, bio, age)
    WITH RECURSIVE n AS (SELECT 1 AS i UNION ALL SELECT i + 1 FROM n WHERE i < 900)
    SELECT CONCAT('user', i), 'name', 'bio', i FROM n;
INSERT INTO orders SELECT id, id, 'note' FROM users;
INSERT INTO parts SELECT id, id FROM users;
ANALYZE TABLE users, orders, hidden, parts;
TRUNCATE TABLE performance_schema.table_io_waits_summary_by_index_usage;
TRUNCATE TABLE performance_schema.events_statements_summary_by_digest;
SELECT COUNT(*) FROM users FORCE INDEX (k_name) WHERE name = 'name';
SELECT COUNT(*) FROM users WHERE bio LIKE '%x%' AND age + 1 = 5;
SELECT COUNT(*) FROM information_schema.columns WHERE column_name LIKE '%x%';
"""


def run_sql(script, **options):
    with pymysql.connect(**SERVER, autocommit=True, **options) as connection:
        with connection.cursor() as cursor:
            for statement in script.split(";\n"):
                if statement.strip():
                    cursor.execute(statement)


@pytest.fixture(scope="module")
def client():
    run_sql(SCHEMA)
    with TestClient(app, base_url="http://localhost:8080") as client:
        assert client.post("/api/connection/connect", json={**SERVER, "database": DB}).status_code == 200
        yield client
    run_sql(f"DROP DATABASE {DB}")


def get(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_redundant_indexes(client):
    """Only indexes that another visible index can fully replace are reported."""
    found = {(r["table"], r["index"]): r["redundant_with"] for r in get(client, "/api/analysis/indexes/redundant")["recommendations"]}
    assert found == {
        ("users", "k_id"): "PRIMARY",
        ("users", "k_name"): "k_name_bio",
        ("users", "k_name_again"): "k_name_bio",
        ("orders", "k_user"): "k_user_expr",
    }


def test_unused_indexes(client):
    """Used, unique and foreign key indexes are not reported, and each index has its own size."""
    found = {(r["table"], r["index"]): r for r in get(client, "/api/analysis/indexes/unused?min_size_mb=0")["recommendations"]}
    assert set(found) == {
        ("users", name) for name in
        ("k_email_name", "k_name_again", "k_name_prefix", "k_age_desc", "k_age_name", "k odd`name")
    } | {("orders", "k_expr"), ("orders", "k_expr_other"), ("hidden", "k_a"), ("hidden", "k_a_b"), ("parts", "k_part")}
    sizes = [found["users", name]["size_mb"] for name in ("k_age_desc", "k_email_name")]
    assert 0 < sizes[0] < sizes[1]
    assert found["parts", "k_part"]["size_mb"] > 0
    assert found["users", "k_age_desc"]["risk_level"] == "high", "the server only just started"
    assert found["users", "k odd`name"]["sql"] == "DROP INDEX `k odd``name` ON `users`;"
    assert get(client, "/api/analysis/indexes/unused?min_size_mb=1000")["recommendations"] == []


def test_suggested_statements_run_and_keep_the_rules(client):
    """Every suggested statement is valid. Unique keys, foreign keys and the used index survive all of them."""
    paths = ("/api/analysis/indexes/unused?min_size_mb=0", "/api/analysis/indexes/redundant")
    statements = {r["sql"] for path in paths for r in get(client, path)["recommendations"]}
    try:
        run_sql("\n".join(sorted(statements)), database=DB)
        run_sql("SELECT COUNT(*) FROM users FORCE INDEX (k_name_bio) WHERE name = 'name'", database=DB)
        with pytest.raises(pymysql.err.IntegrityError):
            run_sql("INSERT INTO users (email) VALUES ('user1')", database=DB)
        with pytest.raises(pymysql.err.IntegrityError):
            run_sql("INSERT INTO orders VALUES (99999, -1, 'x')", database=DB)
    finally:
        run_sql(SCHEMA)


def test_missing_indexes(client):
    """The slow scan is found; statistics queries and the tool's own queries are not."""
    queries = [r["query"] for r in get(client, "/api/analysis/indexes/missing")["recommendations"]]
    assert len(queries) == 1 and "`bio` LIKE" in queries[0], queries


def test_top_queries_leave_out_statistics_queries(client):
    get(client, "/api/health/scan")
    queries = [m["digest_text"] for m in get(client, "/api/metrics/queries")["metrics"]]
    assert any("`bio` LIKE" in query for query in queries)
    assert not any("_schema" in query for query in queries), queries


def test_index_stats(client):
    stats = get(client, "/api/analysis/indexes/stats")
    assert (stats["total_tables"], stats["total_indexes"]) == (4, 20)
    assert 0 < stats["total_index_size_mb"] < 5


def test_health_scan(client):
    """The score comes from the database, and each planted problem is listed."""
    scan = get(client, "/api/health/scan")
    issues = {(i.get("table"), i["issue"]) for check in scan["checks"].values() for i in check["issues"]}
    assert ("orders", "No primary key") in issues
    assert ("users", "Redundant index") in issues
    assert scan["summary"]["failed_checks"] == []
    assert 0 <= scan["health_score"] < 100


def test_failed_check_is_not_reported_as_healthy(client):
    """A user without access to performance_schema gets an error, not an empty list or a good score."""
    run_sql(f"DROP USER IF EXISTS lens_limited;\nCREATE USER lens_limited IDENTIFIED BY 'x';\nGRANT SELECT ON {DB}.* TO lens_limited")
    try:
        login = {**SERVER, "user": "lens_limited", "password": "x", "database": DB}
        assert client.post("/api/connection/connect", json=login).status_code == 200
        assert client.get("/api/analysis/indexes/missing").status_code == 500
        assert client.get("/api/metrics/queries").status_code == 500
        scan = client.get("/api/health/scan").json()
        assert scan["success"] is False
        assert scan["data"]["health_score"] is None
        assert scan["data"]["summary"]["failed_checks"] == ["indexes"]
        assert len(client.get("/api/analysis/indexes/redundant").json()["data"]["recommendations"]) == 4
    finally:
        client.post("/api/connection/connect", json={**SERVER, "database": DB})
        run_sql("DROP USER lens_limited")


def test_without_connection(client):
    client.delete("/api/connection/disconnect")
    try:
        assert client.get("/api/health/scan").status_code == 503
        assert client.get("/api/analysis/indexes/unused").status_code == 503
    finally:
        client.post("/api/connection/connect", json={**SERVER, "database": DB})
