---
layout: default
title: Quick Start Guide
permalink: /docs/quick-start/
---

# 🚀 MySQLens Quick Start Guide

Get MySQLens up and running in **5 minutes** with local AI-powered MySQL optimization!

---

## Prerequisites

- **Docker** and **Docker Compose** installed
- **MySQL 8.0+** with `performance_schema` enabled
- **8GB+ RAM** only if you run a local LLM (16GB recommended)

---

## Step 1: Get MySQLens

You do not need to clone or build anything. This one file runs the published images from the GitHub Container Registry (GHCR), on Intel and ARM:

```bash
mkdir mysqlens && cd mysqlens
curl -O https://raw.githubusercontent.com/a-kash-singh/mysqlens/main/docker-compose.yml
```

---

## Step 2: Choose Your LLM Provider (Optional)

The dashboard, health scan and index advice work without an LLM. Only the AI analysis needs one, so you can skip this step.

### Option A: Local LLM with Ollama (Recommended - Private & Free)

**Why Ollama?**
- ✅ Complete privacy - data never leaves your machine
- ✅ No API costs
- ✅ Works offline
- ✅ No rate limits

**Install Ollama:**

```bash
# macOS
brew install ollama

# Linux
curl -fsSL https://ollama.com/install.sh | sh

# Windows - Download from https://ollama.com/download
```

**Start Ollama and pull a model:**

```bash
# Start Ollama (in one terminal)
ollama serve

# Pull a model (in another terminal)
ollama pull llama3.2:latest  # Recommended (4.7GB)
# OR
ollama pull sqlcoder:7b      # SQL-specialized (4.1GB)
# OR
ollama pull llama3.2:1b      # Lightweight (1.3GB)

# Verify installation
ollama list
```

**Configure MySQLens:**

Create a `.env` file next to `docker-compose.yml`:

```bash
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_MODEL=llama3.2:latest
```

### Option B: Cloud LLM Providers

If you prefer cloud providers, create `.env`:

```bash
# Choose one:
LLM_PROVIDER=gemini          # or openai, deepseek

# Add your API key:
GEMINI_API_KEY=your_key_here
# OR
OPENAI_API_KEY=your_key_here
# OR
DEEPSEEK_API_KEY=your_key_here
```

**Get API keys:**
- **OpenAI**: https://platform.openai.com/api-keys
- **Gemini**: https://makersuite.google.com/app/apikey
- **DeepSeek**: https://platform.deepseek.com/

---

## Step 3: Start MySQLens

```bash
# Download the images from GHCR and start them
docker compose up -d

# Check if everything is running
docker compose ps

# View logs (optional)
docker compose logs -f
```

> **Docker Compose Note:** This guide uses `docker compose` (V2, built into modern Docker). If you have an older installation, use `docker-compose` with a hyphen instead.

`docker compose ps` should list `mysqlens-api` and `mysqlens-ui` as running.

**Update to the latest version:**
```bash
docker compose pull && docker compose up -d
```

**Without Docker Compose:**
```bash
docker run -d --name mysqlens-api -p 127.0.0.1:8080:8080 -v "$PWD/data:/data" \
  --add-host host.docker.internal:host-gateway -e LLM_PROVIDER=ollama \
  ghcr.io/a-kash-singh/mysqlens-api:latest
docker run -d --name mysqlens-ui -p 127.0.0.1:3000:3000 ghcr.io/a-kash-singh/mysqlens-ui:latest
```

**Build from source instead**, for example to change the code:
```bash
git clone https://github.com/a-kash-singh/mysqlens.git
cd mysqlens
docker compose up -d --build
```

**Check logs for Ollama (if using):**
```bash
docker compose logs mysqlens-api | grep -i ollama
# Should see: "Creating Ollama provider for local LLM"
```

---

## Step 4: Access the Dashboard

Open your browser:
- **Frontend**: http://localhost:3000
- **API Docs**: http://localhost:8080/docs

---

## Step 5: Connect to Your MySQL Database

### Option A: Connect via UI (Easiest)

1. Click **"Connect to Database"** button
2. Enter your MySQL credentials:
   ```
   Host: your-mysql-host.com
   Port: 3306
   User: your_username
   Password: your_password
   Database: your_database
   ```
3. Click **"Connect"**

**For Docker users:**
- If MySQL is on your host machine, use: `host.docker.internal` (macOS/Windows)
- For Linux Docker, use: `172.17.0.1` or your host IP

### Option B: Save Connection in Config File

Create `data/db-config.json` next to `docker-compose.yml`:

```json
{
  "connections": [
    {
      "name": "Production",
      "host": "your-mysql-host.com",
      "port": 3306,
      "user": "your_username",
      "password": "your_password",
      "database": "your_database",
      "is_default": true
    }
  ]
}
```

Then connect:
```bash
curl -X POST http://localhost:8080/api/connection/connect-saved/Production
```

**Security:** MySQLens encrypts the password in this file the first time it reads it.

---

## ✅ Verification Checklist

After connecting, you should see:

- [x] **Dashboard loads** with real-time metrics
- [x] **QPS (Queries Per Second)** displayed
- [x] **Buffer Pool Hit Ratio** shown
- [x] **Active Connections** count
- [x] **Top Slow Queries** list populated
- [x] **AI Analysis** button available (if LLM configured)

---

## 🎯 Next Steps

### 1. Test AI Analysis (if using Ollama)

```bash
docker compose exec mysqlens-api python test_ollama.py
```

Should see: `✅ All tests passed!`

### 2. Explore Features

- **Index Analysis**: Check for unused, redundant, and missing indexes
- **Query Optimization**: Get AI-powered recommendations for slow queries
- **Health Scans**: Run comprehensive database health checks
- **Real-time Monitoring**: Watch live performance metrics

### 3. Configure MySQL User Permissions

For full functionality, grant these permissions:

```sql
GRANT SELECT, PROCESS, REPLICATION CLIENT ON *.* TO 'your_user'@'%';
GRANT SELECT ON performance_schema.* TO 'your_user'@'%';
GRANT SELECT ON information_schema.* TO 'your_user'@'%';
GRANT SELECT ON mysql.* TO 'your_user'@'%';
FLUSH PRIVILEGES;
```

---

## 🐛 Troubleshooting

### Ollama Connection Issues

**Problem:** "Cannot connect to Ollama"

```bash
# Check if Ollama is running
curl http://localhost:11434/api/tags

# If not, start it:
ollama serve

# Check if model is installed
ollama list

# Pull model if missing
ollama pull llama3.2:latest
```

**For Docker on Linux:**
```bash
# Update .env to use host IP instead of host.docker.internal
OLLAMA_BASE_URL=http://172.17.0.1:11434
```

### MySQL Connection Issues

**Problem:** "Connection refused"

```bash
# 1. Check MySQL is running and accessible
mysql -h your-mysql-host.com -u your_user -p

# 2. Verify MySQL allows remote connections
# In my.cnf:
bind-address = 0.0.0.0  # Not 127.0.0.1

# 3. Check firewall
sudo ufw allow 3306
```

**Problem:** "Access denied"

```sql
-- Check user permissions
SHOW GRANTS FOR 'your_user'@'%';

-- Grant required permissions (see above)
```

### Container Issues

**Problem:** Containers won't start

```bash
# Check logs
docker compose logs mysqlens-api
docker compose logs mysqlens-ui

# Get fresh images and start again
docker compose down
docker compose pull
docker compose up -d

# Check Docker resources (8GB+ RAM needed)
docker stats
```

### Performance Schema Not Enabled

```sql
-- Check if enabled
SHOW VARIABLES LIKE 'performance_schema';

-- If OFF, add to my.cnf and restart MySQL:
[mysqld]
performance_schema = ON
```

---

## 📖 Additional Resources

- **Ollama Deep Dive**: [Ollama Setup]({{ '/docs/ollama-setup/' | relative_url }}) - Comprehensive guide
- **Architecture**: [Architecture]({{ '/docs/architecture/' | relative_url }}) - Technical details
- **API Reference**: [API Reference]({{ '/docs/api/' | relative_url }}) - All endpoints
- **Deployment**: [Deployment Guide]({{ '/docs/deployment/' | relative_url }}) - Production setup
- **DB Config**: [DB Config Guide]({{ '/docs/db-config-guide/' | relative_url }}) - Advanced config

---

## 🎓 Learn More

### Ollama Model Selection

| Model | Size | Best For | Speed |
|-------|------|----------|-------|
| **llama3.2:latest** | 4.7GB | General use (recommended) | ⭐⭐⭐⭐ |
| **sqlcoder:7b** | 4.1GB | SQL optimization | ⭐⭐⭐ |
| **llama3.2:1b** | 1.3GB | Limited resources | ⭐⭐⭐⭐⭐ |
| **deepseek-coder-v2** | 8.9GB | Best quality | ⭐⭐⭐ |

See [Ollama Setup]({{ '/docs/ollama-setup/' | relative_url }}) for detailed comparisons.

### Multiple Database Connections

Edit `data/db-config.json` to manage multiple databases:

```json
{
  "connections": [
    {
      "name": "Production",
      "host": "prod.example.com",
      "is_default": true
    },
    {
      "name": "Staging",
      "host": "staging.example.com",
      "is_default": false
    }
  ]
}
```

Switch via API:
```bash
curl -X POST http://localhost:8080/api/connection/connect-saved/Staging
```

---

## 🔧 Useful Commands

```bash
# View logs
docker compose logs -f mysqlens-api
docker compose logs -f mysqlens-ui

# Restart services
docker compose restart

# Stop everything
docker compose down

# Update to the latest images
docker compose pull && docker compose up -d

# Check status
docker compose ps

# Access backend shell
docker compose exec mysqlens-api bash

# Test Ollama integration
docker compose exec mysqlens-api python test_ollama.py
```

---

## 💡 Pro Tips

1. **Use Ollama for privacy** - Keep sensitive data local
2. **Start with llama3.2:latest** - Good balance of speed and quality
3. **Set up saved connections** - Manage multiple databases easily
4. **Run health scans regularly** - Catch issues early
5. **Check index recommendations** - Easy performance wins

---

## 🎉 You're All Set!

MySQLens is now running and ready to optimize your MySQL database!

**What's Next?**
1. Run your first AI query analysis
2. Check for unused indexes
3. Perform a health scan
4. Monitor real-time performance

**Need Help?**
- **Issues**: https://github.com/a-kash-singh/mysqlens/issues
- **Discussions**: https://github.com/a-kash-singh/mysqlens/discussions
- **Documentation**: See links above

---

<div align="center">

**Happy Optimizing! 🔍**

**Inspired by [OptiSchema-Slim](https://github.com/arnab2001/Optischema-Slim)**

</div>
