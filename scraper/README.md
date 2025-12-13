# 🎲 Dice.com Job Scraper

A production-ready web scraper for Dice.com job listings with an interactive real-time dashboard featuring animated data flow visualization, live logs, and responsive design.

![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-0.108+-green.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)

## ✨ Features

### Backend
- **Async Architecture** - Built with `aiohttp` and `asyncio` for high-performance concurrent scraping
- **Intelligent Scraping** - Multi-strategy HTML parsing with fallback mechanisms
- **Rate Limiting** - Token bucket algorithm with adaptive rate adjustment
- **File-based Caching** - SHA256-keyed cache with configurable TTL
- **MongoDB Integration** - Async Motor driver with automatic indexing
- **Error Handling** - Comprehensive retry logic with exponential backoff
- **Rotating Logs** - Daily rotation with configurable retention

### Web Dashboard
- **Real-Time Updates** - WebSocket-powered live progress visualization
- **Animated Pipeline** - Visual data flow through scraping stages with particle animations
- **Live Statistics** - Counter animations, success rates, requests/second gauge
- **Log Console** - Color-coded, filterable, searchable terminal-style logs
- **Job Results Table** - Sortable columns, expandable rows, CSV/JSON export
- **Activity Timeline** - Visual timeline of scraping events
- **Dark Mode** - Toggle between light and dark themes
- **Responsive Design** - Mobile-first design with breakpoints for tablet/desktop

### CLI
- **Simple Interface** - Intuitive command-line interface with argparse
- **Flexible Options** - Control details fetching, caching, concurrency
- **Formatted Output** - Clean statistics display with progress indicators

## 🚀 Quick Start

### Prerequisites
- Python 3.11 or higher
- MongoDB (local or Atlas)
- pip package manager

### Installation

1. **Clone or download the project**
```bash
cd dice_scraper
```

2. **Install dependencies**
```bash
pip install -r requirements.txt
```

3. **Configure environment**
```bash
# Copy the example environment file
cp .env.example .env

# Edit .env with your configuration
# At minimum, set your MongoDB connection string
```

4. **Run the scraper**

**CLI Mode:**
```bash
python main.py "python developer" --limit 20
```

**Web Dashboard:**
```bash
python api/main.py
# Open http://localhost:8000 in your browser
```

## 📋 Usage

### CLI Usage

**Basic scraping:**
```bash
python main.py "react engineer" --limit 50
```

**Scrape without fetching details (faster):**
```bash
python main.py "devops" --limit 100 --no-details
```

**Disable cache for fresh results:**
```bash
python main.py "data scientist" --no-cache
```

**Clear cache before scraping:**
```bash
python main.py "java developer" --clear-cache
```

**Adjust concurrency:**
```bash
python main.py "full stack" --limit 30 --concurrent 10
```

**Command-line options:**
```
positional arguments:
  query                 Job search query (e.g., "Python Developer")

optional arguments:
  -h, --help            show this help message and exit
  --limit LIMIT         Maximum number of jobs to scrape (default: 20)
  --no-details          Skip fetching detailed job information
  --no-cache            Disable caching for this run
  --clear-cache         Clear cache before scraping
  --concurrent N        Number of concurrent requests (default: 5)
```

### Web Dashboard Usage

1. **Start the server:**
```bash
python api/main.py
```
Or with uvicorn:
```bash
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

2. **Open your browser:**
```
http://localhost:8000
```

3. **Start scraping:**
   - Enter a job title/keywords (e.g., "Python Developer")
   - Adjust the limit slider (1-100 jobs)
   - Click "Start Scraping"
   - Watch real-time progress in the animated pipeline
   - View live logs and statistics
   - Export results to CSV or JSON

### API Endpoints

The FastAPI server exposes these REST endpoints:

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/` | GET | Web dashboard UI |
| `/health` | GET | Health check with status |
| `/scrape` | POST | Start scraping job (non-blocking) |
| `/scrape/stop` | POST | Stop current scraping job |
| `/status` | GET | Get scraping status |
| `/jobs` | GET | Get jobs from database |
| `/stats` | GET | Get system statistics |
| `/cache` | DELETE | Clear cache |
| `/ws` | WebSocket | Real-time updates |

**Example API usage:**
```bash
# Start scraping
curl -X POST http://localhost:8000/scrape \
  -H "Content-Type: application/json" \
  -d '{"query": "python developer", "limit": 20}'

# Get status
curl http://localhost:8000/status

# Get recent jobs
curl http://localhost:8000/jobs?limit=10

# Clear cache
curl -X DELETE http://localhost:8000/cache
```

## ⚙️ Configuration

Configuration is managed via environment variables (`.env` file):

### MongoDB Settings
```env
MONGO_URI=mongodb://localhost:27017/
MONGO_DB=dicescraper
MONGO_COLLECTION=jobs
```

### HTTP Client Settings
```env
USER_AGENT=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
REQUEST_TIMEOUT=30
MAX_RETRIES=3
RETRY_DELAY=1.0
```

### Rate Limiting
```env
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS=10
RATE_LIMIT_PERIOD=1.0
```

### Caching
```env
CACHE_ENABLED=true
CACHE_DIR=./cache
CACHE_TTL_HOURS=24
```

### Logging
```env
LOG_LEVEL=INFO
LOG_DIR=./logs
LOG_RETENTION_DAYS=7
```

### Scraper Settings
```env
CONCURRENT_REQUESTS=5
PAGE_SIZE=20
```

### API Settings
```env
API_HOST=0.0.0.0
API_PORT=8000
```

## 🏗️ Architecture

### Project Structure
```
dice_scraper/
├── api/
│   ├── __init__.py
│   └── main.py              # FastAPI app with WebSocket
├── config/
│   ├── __init__.py
│   └── settings.py          # Pydantic settings
├── core/
│   ├── __init__.py
│   ├── http_client.py       # Async HTTP client
│   ├── cache.py             # File-based cache
│   ├── queue.py             # Async task queue
│   ├── logger.py            # Rotating logs + WebSocket broadcasting
│   └── rate_limiter.py      # Token bucket limiter
├── scraper/
│   ├── __init__.py
│   ├── dice_search.py       # Search page scraper
│   ├── dice_detail.py       # Detail page scraper
│   ├── schema.py            # Pydantic models
│   └── orchestrator.py      # Workflow coordinator
├── db/
│   ├── __init__.py
│   └── mongo.py             # MongoDB operations
├── static/
│   ├── css/
│   │   └── styles.css       # Responsive styles + animations
│   └── js/
│       └── app.js           # WebSocket client + UI logic
├── templates/
│   └── index.html           # Dashboard template
├── logs/                    # Log files (auto-created)
├── cache/                   # Cache files (auto-created)
├── main.py                  # CLI entry point
├── .env.example             # Environment template
├── requirements.txt         # Python dependencies
└── README.md               # This file
```

### Data Flow

```
┌─────────────┐
│  CLI/API    │
└──────┬──────┘
       │
       ↓
┌─────────────────┐
│  Orchestrator   │ ← Coordinates 3-phase workflow
└────────┬────────┘
         │
    ┌────┴────┬─────────────┬──────────┐
    ↓         ↓             ↓          ↓
┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐
│ Logger │ │ Cache  │ │ Rate   │ │  DB    │
│        │ │        │ │ Limit  │ │        │
└────────┘ └────────┘ └────────┘ └────────┘
    ↓         ↓             ↓          ↓
┌───────────────────────────────────────────┐
│            HTTP Client                     │
└───────────────┬───────────────────────────┘
                │
        ┌───────┴───────┐
        ↓               ↓
┌───────────────┐ ┌───────────────┐
│ DiceSearch    │ │ DiceDetail    │
└───────────────┘ └───────────────┘
        │               │
        └───────┬───────┘
                ↓
        ┌──────────────┐
        │  dice.com    │
        └──────────────┘
```

### Scraping Workflow

**Phase 1: Search**
1. Fetch search results pages with pagination
2. Parse job listings (4 fallback strategies)
3. Extract: ID, title, company, location, salary, etc.
4. Add jobs to queue

**Phase 2: Detail Fetching**
5. Worker pool processes queue concurrently
6. Fetch individual job detail pages
7. Extract: description, skills, requirements, benefits
8. Update job objects

**Phase 3: Storage**
9. Bulk upsert to MongoDB
10. Return statistics and results

## 🎨 Dashboard Features

### Animated Pipeline Visualization
- Visual representation of data flow through scraping stages
- Animated particles flowing through pipes
- Pulse animations on active stages
- Real-time status updates for each stage

### Live Statistics Cards
- **Jobs Found** - Total jobs discovered from search
- **Jobs Scraped** - Jobs with details fetched
- **Jobs Saved** - Successfully saved to database
- **Errors** - Failed requests or parsing errors
- **Elapsed Time** - Live timer with formatted duration
- **Requests/sec** - Current request rate gauge

### Log Console
- Color-coded log levels (DEBUG, INFO, WARNING, ERROR)
- Filter by log level
- Search within logs
- Auto-scroll toggle
- Terminal-style monospace font

### Job Results Table
- Real-time population as jobs are scraped
- Sortable columns (click header to sort)
- Expandable rows for full job details
- Export to CSV or JSON
- Responsive design with horizontal scroll on mobile

### Activity Timeline
- Visual timeline of scraping events
- Color-coded markers (success, error, warning, info)
- Timestamps for each event
- Auto-scrolling list

## 🔧 Technical Details

### Scraping Strategy

Dice.com uses Next.js with React Server Components. Job data is embedded as JSON within the HTML payload.

**Extraction strategies (in order):**
1. **`__NEXT_DATA__`** - JSON embedded in script tag
2. **Inline Scripts** - Brace-matched JSON extraction
3. **RSC Payload** - Regex patterns for job objects
4. **HTML Parsing** - BeautifulSoup fallback with selectors

**URLs:**
- Search: `https://www.dice.com/jobs?q={query}&countryCode=US&page={n}&pageSize=20`
- Detail: `https://www.dice.com/job-detail/{job_id}`

### Rate Limiting

Token bucket algorithm with these features:
- Configurable requests/period (default: 10 req/sec)
- Adaptive rate adjustment based on server responses
- Speeds up on success, slows down on 429 errors
- Tracks wait times and statistics

### Caching

File-based cache with SHA256 key hashing:
- Subdirectory structure (first 2 chars of hash) to avoid filesystem limits
- Configurable TTL (default: 24 hours)
- Automatic expiration checking
- Cache statistics (total entries, size, valid/expired)

### Database

MongoDB with async Motor driver:
- **Indexes:**
  - Unique on `id`
  - Index on `scraped_at` (DESC)
  - Index on `title`
  - Index on `company_name`
  - Compound index on `(is_remote, scraped_at)`
- **Operations:**
  - Bulk upsert with `UpdateOne` (ordered=False)
  - Upserts use `$set` for updates, `$setOnInsert` for creation timestamp

### WebSocket Events

**Server → Client:**
```javascript
{ type: "progress", data: { stage, current, total, message, percentage } }
{ type: "job", data: { id, title, company, ... } }
{ type: "log", data: { level, module, message, timestamp } }
{ type: "stats", data: { jobs_found, jobs_scraped, ... } }
{ type: "stage", data: { stage, active } }
{ type: "complete", data: { duration, total_saved, ... } }
{ type: "stopped", data: { message } }
{ type: "error", data: { message } }
```

**Client → Server:**
```javascript
{ type: "start", data: { query, limit } }
{ type: "stop" }
{ type: "ping" }
```

## 🐛 Troubleshooting

### MongoDB Connection Issues
```
⚠️  MongoDB connection failed. Continue anyway? (y/n):
```
- Check `MONGO_URI` in `.env` file
- Verify MongoDB is running (local) or accessible (Atlas)
- Check firewall rules and network connectivity
- For Atlas: Ensure IP whitelist is configured

### Import Errors
```
ModuleNotFoundError: No module named 'aiohttp'
```
- Run: `pip install -r requirements.txt`
- Verify Python version: `python --version` (must be 3.11+)

### WebSocket Connection Fails
```
WebSocket disconnected
```
- Check if API server is running
- Verify port 8000 is not blocked by firewall
- Try: `curl http://localhost:8000/health`

### Scraping Returns No Results
- Dice.com may have changed their HTML structure
- Check logs for parsing errors
- Verify search query is valid
- Try a more common search term (e.g., "Python Developer")

## 📊 Performance

**Typical Performance Metrics:**
- **Search speed:** ~2-3 seconds per page (20 jobs)
- **Detail fetching:** ~5-10 concurrent workers
- **Rate limit:** 10 requests/second (adjustable)
- **Memory usage:** ~50-100 MB
- **Database writes:** Bulk upsert in batches

**Optimization Tips:**
- Increase `CONCURRENT_REQUESTS` for faster detail fetching (default: 5)
- Enable caching to avoid redundant requests
- Use `--no-details` flag for faster search-only scraping
- Adjust `RATE_LIMIT_REQUESTS` based on your network capacity

## 📝 License

MIT License - See LICENSE file for details

## 🤝 Contributing

Contributions welcome! Please follow these guidelines:
1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## ⚠️ Disclaimer

This tool is for educational purposes only. Always respect website terms of service and robots.txt. Use responsibly and ethically. The authors are not responsible for misuse of this software.

## 📧 Support

For issues, questions, or suggestions:
- Open an issue on GitHub
- Check existing documentation
- Review troubleshooting section

## 🎯 Roadmap

- [ ] Add support for additional job sites
- [ ] Implement job change detection and notifications
- [ ] Add authentication for web dashboard
- [ ] Create Docker container for easy deployment
- [ ] Add unit tests and integration tests
- [ ] Implement job matching/filtering based on preferences
- [ ] Add email alerts for new matching jobs

---

**Built with ❤️ using Python, FastAPI, MongoDB, and vanilla JavaScript**
