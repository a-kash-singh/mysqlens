"""
Database Configuration Manager for MySQLens.
Manages saved database connections in db-config.json. Passwords are encrypted with a key in .encryption_key.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken

from config import settings

logger = logging.getLogger(__name__)

DATA_DIR = Path(settings.data_dir)


class DBConfigManager:
    """Manages database connection configurations."""

    def __init__(self, data_dir: Path = DATA_DIR):
        self.config_file = data_dir / "db-config.json"
        self.key_file = data_dir / ".encryption_key"

    def _cipher(self) -> Fernet:
        """Load the key of this installation. Create it on first use, readable only by its owner."""
        if not self.key_file.exists():
            self._replace(self.key_file, Fernet.generate_key())
        return Fernet(self.key_file.read_bytes())

    def _replace(self, path: Path, content: bytes) -> None:
        """Write a private file in one step, so that a crash cannot leave half a file."""
        temporary = path.with_name(path.name + ".tmp")
        temporary.unlink(missing_ok=True)
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(content)
        temporary.replace(path)

    def _read_config(self) -> Dict[str, Any]:
        """Read the configuration. Passwords that were written by hand get encrypted in the file."""
        if not self.config_file.exists():
            return {"connections": [], "auto_connect": False}
        config = json.loads(self.config_file.read_text())
        plain = [conn for conn in config.get("connections", []) if "password" in conn]
        if plain:
            self._write_config(config)
            logger.info(f"Encrypted {len(plain)} saved password(s)")
        return config

    def _write_config(self, config: Dict[str, Any]) -> None:
        """Write the configuration, with every password encrypted."""
        for conn in config.get("connections", []):
            if "password" in conn:
                conn["password_encrypted"] = self._cipher().encrypt((conn.pop("password") or "").encode()).decode()
        self._replace(self.config_file, json.dumps(config, indent=2).encode())

    def _with_password(self, conn: Dict[str, Any]) -> Dict[str, Any]:
        conn = dict(conn)
        try:
            conn["password"] = self._cipher().decrypt(conn.pop("password_encrypted", "").encode()).decode()
        except InvalidToken:
            raise ValueError(f"The password of '{conn.get('name')}' cannot be decrypted with this .encryption_key. Save the connection again.")
        return conn

    def get_all_connections(self) -> List[Dict[str, Any]]:
        """Get all saved connections (without passwords)."""
        return [
            {
                "name": conn.get("name", "Unnamed"),
                "host": conn.get("host", ""),
                "port": conn.get("port", 3306),
                "user": conn.get("user", ""),
                "database": conn.get("database", ""),
                "is_default": conn.get("is_default", False),
            }
            for conn in self._read_config().get("connections", [])
        ]

    def get_connection(self, name: str) -> Optional[Dict[str, Any]]:
        """Get a specific connection by name (with password)."""
        for conn in self._read_config().get("connections", []):
            if conn.get("name") == name:
                return self._with_password(conn)
        return None

    def save_connection(self, connection: Dict[str, Any]) -> None:
        """Save or update a connection."""
        config = self._read_config()
        others = [conn for conn in config.get("connections", []) if conn.get("name") != connection.get("name")]
        if connection.get("is_default", False):
            for conn in others:
                conn["is_default"] = False
        config["connections"] = others + [dict(connection)]
        self._write_config(config)

    def delete_connection(self, name: str) -> bool:
        """Delete a connection by name. Returns False if there is none."""
        config = self._read_config()
        connections = config.get("connections", [])
        config["connections"] = [conn for conn in connections if conn.get("name") != name]
        if len(config["connections"]) == len(connections):
            return False
        self._write_config(config)
        return True


# Global instance
db_config_manager = DBConfigManager()
