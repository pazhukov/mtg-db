# MTG Card Database

Load Magic: The Gathering cards from [Scryfall](https://scryfall.com/) into Elasticsearch and browse them with a Flask web app.

## Features

### Indexer (`indexer.py`)

- Downloads Scryfall **default_cards** bulk data or loads from a local JSON file
- Streams large files without loading everything into memory
- Combines multiface card fields (`name`, `mana_cost`, `type_line`, etc.) with ` // `
- Adds `is_multiface` and `last_loaded_at` on each document
- Idempotent reloads with configurable document ID (`id` or `oracle_id`)
- Optional index reset before each run

### Web app (`app.py`)

| Page | URL | Description |
|------|-----|-------------|
| Home | `/` | Navigation hub |
| Sets | `/sets` | All sets in the index |
| Set cards | `/sets/<code>` | Cards in a set, paginated |
| Search | `/search` | Search by name or oracle text, optional color filter |
| Card detail | `/cards/<id>` | Full card info, prices, legality |
| Top expensive | `/top/expensive?limit=` | Top cards by non-foil USD (100 / 250 / 500 / 1000) |
| Deck | `/deck` | Build a deck (localStorage): cards, legality, total USD price |

## Requirements

- Python 3.9+
- Elasticsearch 8.x or 9.x (HTTPS + auth recommended)
- Internet access (for Scryfall download)

This project uses **Elasticsearch only** (no Logstash). Kibana is optional if you want a UI to inspect indices.

## Elasticsearch setup

Elasticsearch 8+ enables **security (HTTPS + authentication) by default**. Plain HTTP on port 9200 is usually rejected — use `https://` in `.env`.

### Option A: Docker (recommended for local dev)

**Requirements:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine + Compose)

1. Create `docker-compose.yml` in the project root (or any directory):

```yaml
services:
  elasticsearch:
    image: docker.elastic.co/elasticsearch/elasticsearch:8.15.0
    container_name: mtg-elasticsearch
    environment:
      - discovery.type=single-node
      - xpack.security.enabled=true
      - ELASTIC_PASSWORD=changeme
      - ES_JAVA_OPTS=-Xms1g -Xmx1g
    ports:
      - "9200:9200"
    volumes:
      - esdata:/usr/share/elasticsearch/data

volumes:
  esdata:
```

2. Start Elasticsearch:

```bash
docker compose up -d
```

3. Wait until the node is ready (30–60 seconds), then verify:

```bash
# Linux/macOS
curl -k -u elastic:changeme https://localhost:9200

# Windows PowerShell
curl.exe -k -u elastic:changeme https://localhost:9200
```

You should see JSON with `"tagline": "You Know, for Search"`.

4. Configure `.env`:

```env
ELASTICSEARCH_HOSTS=https://localhost:9200
ELASTICSEARCH_USERNAME=elastic
ELASTICSEARCH_PASSWORD=changeme
ELASTICSEARCH_INDEX=mtg_cards
ELASTICSEARCH_USE_SSL=True
ELASTICSEARCH_VERIFY_CERTS=False
```

Use `ELASTICSEARCH_VERIFY_CERTS=True` and `ELASTICSEARCH_CA_CERTS` only if you install proper CA certificates.

**Useful Docker commands:**

```bash
docker compose logs -f elasticsearch   # view logs
docker compose down                    # stop
docker compose down -v                 # stop and delete data volume
```

### Option B: Standalone install

**Linux (Debian/Ubuntu example):**

```bash
# Import Elastic GPG key and add repository
# See: https://www.elastic.co/guide/en/elasticsearch/reference/current/install-elasticsearch.html

sudo apt-get update
sudo apt-get install elasticsearch

# Enable and start service
sudo systemctl enable elasticsearch
sudo systemctl start elasticsearch
```

**Windows:**

1. Download the ZIP or MSI from [Elastic downloads](https://www.elastic.co/downloads/elasticsearch).
2. Extract and run `bin\elasticsearch.bat` (or install as a service via MSI).
3. On first start, Elasticsearch prints the **`elastic` user password** to the console — save it.

**macOS (Homebrew):**

```bash
brew tap elastic/tap
brew install elastic/tap/elasticsearch-full
brew services start elasticsearch-full
```

**After install:**

1. Confirm HTTPS works (replace host/password):

```bash
curl -k -u elastic:YOUR_PASSWORD https://localhost:9200
```

2. Put the same values in `.env` as in the Docker section above.

**Remote server (e.g. VM):**

```env
ELASTICSEARCH_HOSTS=https://192.168.1.100:9200
ELASTICSEARCH_USERNAME=elastic
ELASTICSEARCH_PASSWORD=your-password
ELASTICSEARCH_USE_SSL=True
ELASTICSEARCH_VERIFY_CERTS=False
```

Ensure port `9200` is reachable from the machine running `indexer.py` and `app.py`.

### Optional: Kibana (browse indices in a UI)

Kibana is not required for this project. To add it with Docker:

```yaml
  kibana:
    image: docker.elastic.co/kibana/kibana:8.15.0
    ports:
      - "5601:5601"
    environment:
      - ELASTICSEARCH_HOSTS=https://elasticsearch:9200
      - ELASTICSEARCH_USERNAME=elastic
      - ELASTICSEARCH_PASSWORD=changeme
      - ELASTICSEARCH_SSL_VERIFICATIONMODE=none
    depends_on:
      - elasticsearch
```

Open http://localhost:5601 and log in with `elastic` / your password. Use **Dev Tools** or **Discover** to query the `mtg_cards` index.

### Verify before indexing

```bash
# Cluster health
curl -k -u elastic:changeme https://localhost:9200/_cluster/health

# After running indexer.py — document count
curl -k -u elastic:changeme https://localhost:9200/mtg_cards/_count
```

## Setup

```bash
# Clone and enter project
cd mtg-db

# Create virtual environment
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (Linux/macOS)
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
copy .env.example .env   # Windows
# cp .env.example .env   # Linux/macOS
# Edit .env with your Elasticsearch credentials
```

### Elasticsearch connection

Elasticsearch 8+ usually requires **HTTPS** and authentication:

```env
ELASTICSEARCH_HOSTS=https://your-host:9200
ELASTICSEARCH_USERNAME=elastic
ELASTICSEARCH_PASSWORD=your-password
ELASTICSEARCH_INDEX=mtg_cards
ELASTICSEARCH_USE_SSL=True
ELASTICSEARCH_VERIFY_CERTS=False
```

## Usage

### Index cards

```bash
# Download from Scryfall and load into Elasticsearch
python indexer.py

# Load from local file
# Set in .env: JSON_FILE=data/default-cards.json
python indexer.py

# Keep existing index (no delete)
# Set in .env: CLEAR_INDEX=False
```

### Run web app

```bash
python app.py
```

Open http://127.0.0.1:5000

## Configuration

See `.env.example` for all options.

| Variable | Default | Description |
|----------|---------|-------------|
| `ELASTICSEARCH_HOSTS` | — | Comma-separated ES URLs |
| `ELASTICSEARCH_INDEX` | — | Index name |
| `JSON_FILE` | — | Local Scryfall JSON instead of download |
| `CLEAR_INDEX` | `True` | Delete and recreate index before load |
| `DOCUMENT_ID` | `id` | `id` = per printing, `oracle_id` = deduplicated |
| `BATCH_SIZE` | `1000` | Bulk index batch size |
| `PAGE_SIZE` | `100` | Web app pagination size |
| `WEB_HOST` | `127.0.0.1` | Web server host |
| `WEB_PORT` | `5000` | Web server port |

## Project structure

```
mtg-db/
├── app.py              # Flask web application
├── indexer.py          # Scryfall → Elasticsearch loader
├── es_client.py        # Shared Elasticsearch client
├── requirements.txt
├── .env.example
├── templates/          # HTML templates
├── static/css/         # Stylesheets
└── task.md             # Original specification
```

## Notes

- **Document count**: With `DOCUMENT_ID=id` you get one document per printing (~115k). With `oracle_id` you get unique cards only (~38k).
- **Prices**: Shown from bulk data; may not be real-time. Top expensive uses non-foil USD.
- **Last loaded**: Re-run `indexer.py` to refresh `last_loaded_at` on all cards.

## License

Card data © Wizards of the Coast. Card images and data via [Scryfall API](https://scryfall.com/docs/api).
