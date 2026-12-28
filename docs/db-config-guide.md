---
layout: default
title: Database Configuration Guide
permalink: /docs/db-config-guide/
---

# Database Configuration Guide

MySQLens supports saving database connection configurations so you don't have to enter credentials every time.

## 📁 Configuration File

The database connections are stored in `data/db-config.json`, next to `docker-compose.yml`.

### ⚠️ Security Note

- Passwords are encrypted in the file. You can write a plain password by hand: MySQLens encrypts it the first time it reads the file.
- The key is in `data/.encryption_key`. Anyone who has both files can read the passwords, so keep the `data` folder private and do not back up both to the same place.
- If the key is lost, save the connections again.
- The `data` folder is in `.gitignore`.

### Moving from an older version

The file used to be `db-config.json` in the project root. Move it: `mkdir -p data && mv db-config.json data/`.

## 🚀 Quick Start

### Option 1: Manual Configuration

1. Copy the example file:
```bash
mkdir -p data && cp db-config.example.json data/db-config.json
```

2. Edit `data/db-config.json` with your database credentials:
```json
{
  "connections": [
    {
      "name": "Production MySQL",
      "host": "your-mysql-host.com",
      "port": 3306,
      "user": "cdc_user",
      "password": "your_password_here",
      "database": "mysql",
      "is_default": true
    }
  ]
}
```

3. Start Docker Compose:
```bash
docker compose up -d
```

The `data` folder is mounted into the backend container.

### Option 2: API

Use `POST /api/connection/save`, see below.

## 📊 Configuration Format

```json
{
  "connections": [
    {
      "name": "Connection Name",         // Friendly name for this connection
      "host": "mysql-host.example.com",  // MySQL host (IP or hostname)
      "port": 3306,                      // MySQL port (default: 3306)
      "user": "mysql_user",              // MySQL username
      "password": "secret_password",      // MySQL password (encrypted on first read)
      "database": "database_name",       // Default database to connect to
      "is_default": true                 // If true, this connection loads by default
    }
  ]
}
```

### Multiple Connections

You can save multiple connections:

```json
{
  "connections": [
    {
      "name": "Production",
      "host": "prod-mysql.example.com",
      "port": 3306,
      "user": "prod_user",
      "password": "prod_password",
      "database": "prod_db",
      "is_default": true
    },
    {
      "name": "Staging",
      "host": "staging-mysql.example.com",
      "port": 3306,
      "user": "staging_user",
      "password": "staging_password",
      "database": "staging_db",
      "is_default": false
    },
    {
      "name": "Development",
      "host": "localhost",
      "port": 3306,
      "user": "dev_user",
      "password": "dev_password",
      "database": "dev_db",
      "is_default": false
    }
  ]
}
```

## 🔌 API Endpoints

MySQLens provides API endpoints to manage saved connections:

### Get All Saved Connections
```bash
GET /api/connection/saved
```

Returns all saved connections (without passwords).

### Get Specific Connection
```bash
GET /api/connection/saved/{name}
```

Returns a specific saved connection (without password).

### Save Connection
```bash
POST /api/connection/save?name=MyConnection&set_as_default=true
Content-Type: application/json

{
  "host": "mysql-host.example.com",
  "port": 3306,
  "user": "mysql_user",
  "password": "password",
  "database": "database_name"
}
```

### Delete Connection
```bash
DELETE /api/connection/saved/{name}
```

### Connect Using Saved Connection
```bash
POST /api/connection/connect-saved/{name}
```

Connects to MySQL using a saved connection.

## 🔒 Security Best Practices

MySQLens creates `db-config.json` and `.encryption_key` so that only their owner can read them. If you write the file by hand, run `chmod 600 data/db-config.json`.

Use a MySQL user that can only read: MySQLens never needs to change your data.

## 📝 Example Configurations

### Remote RDS Connection
```json
{
  "connections": [
    {
      "name": "AWS RDS Production",
      "host": "my-db.abc123.us-east-1.rds.amazonaws.com",
      "port": 3306,
      "user": "admin",
      "password": "my_rds_password",
      "database": "production",
      "is_default": true
    }
  ]
}
```

### Local Development
```json
{
  "connections": [
    {
      "name": "Local MySQL",
      "host": "host.docker.internal",
      "port": 3306,
      "user": "root",
      "password": "root",
      "database": "test",
      "is_default": true
    }
  ]
}
```

### CDC User (Binlog Access)
```json
{
  "connections": [
    {
      "name": "CDC User Connection",
      "host": "mysql-host.example.com",
      "port": 3306,
      "user": "cdc_user",
      "password": "cdc_password",
      "database": "mysql",
      "is_default": true
    }
  ]
}
```

## 🔧 Troubleshooting

### Connection Saved But Not Loading

1. Check file permissions:
```bash
ls -la data/db-config.json
```

2. Check JSON syntax:
```bash
cat data/db-config.json | jq .
```

3. Check Docker logs:
```bash
docker compose logs -f mysqlens-api
```

### File Not Found Error

Make sure `data/db-config.json` exists:
```bash
ls -la data/db-config.json
```

If missing, create from example:
```bash
mkdir -p data && cp db-config.example.json data/db-config.json
```

### Passwords Not Working

- Ensure special characters in passwords are properly escaped in JSON
- Use double quotes, not single quotes
- Escape backslashes: `"my\\password"`
- Escape double quotes: `"my\"password"`

## 🎯 Next Steps

1. **Start simple**: Save one connection and test it
2. **Add multiple environments**: Production, staging, development
3. **Keep the `data` folder private**: It holds the passwords and their key

---

## 📞 Support

If you have issues with database configuration:

- Check the [README](./README.md) for general setup
- Review [Deployment Guide]({{ '/docs/deployment/' | relative_url }}) for production tips
- Open an issue: https://github.com/a-kash-singh/mysqlens/issues

---

<div align="center">

**Built with 🔍 for better MySQL performance**

<a href="{{ '/' | relative_url }}">← Back to Home</a>

</div>

